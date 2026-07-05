from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from ai_dubbing_worker.config import AppConfig, AudioMixMode
from ai_dubbing_worker.models import JobResult, Segment
from ai_dubbing_worker.steps.align import (
    TimelineAudioRequest,
    assemble_timeline_audio,
    stretch_wav_to_duration,
)
from ai_dubbing_worker.steps.asr import AsrRequest, transcribe_with_faster_whisper
from ai_dubbing_worker.steps.audio_extract import AudioExtractRequest, extract_source_audio
from ai_dubbing_worker.steps.ocr import OcrRequest, extract_hardsub_segments, merge_ocr_with_asr
from ai_dubbing_worker.steps.render import RenderRequest, render_dubbed_video
from ai_dubbing_worker.steps.rvc import LocalRvcRequest, run_local_rvc
from ai_dubbing_worker.steps.translate import translate_segments_to_vietnamese
from ai_dubbing_worker.steps.tts import KokoroTtsRequest, synthesize_with_kokoro


@dataclass(frozen=True)
class DubbingRequest:
    input_video: Path
    whisper_model: str
    rvc_voice: str
    enable_ocr: bool
    output_folder: Path
    tts_voice: str = "diem_trinh"
    tts_device: str = "cpu"
    asr_device: str = "cpu"
    asr_compute_type: str = "int8"
    rvc_device: str = "cpu"
    rvc_command_template: list[str] | None = None
    rvc_model_path: Path | None = None
    rvc_index_path: Path | None = None
    keep_source_audio: bool = False
    auto_silence: bool = False
    auto_ducking: bool = False
    duck_background_volume: float = 0.2
    duck_voice_volume: float = 1.0
    translation_provider: str = "google"


@dataclass(frozen=True)
class AnalysisResult:
    job_id: str
    status: str
    job_dir: Path
    input_video: Path
    segments: list[Segment]


def run_pipeline(request: DubbingRequest, config: AppConfig) -> JobResult:
    analysis = run_analysis(request, config=config)
    return render_reviewed_segments(
        request=request,
        config=config,
        job_id=analysis.job_id,
        segments=analysis.segments,
    )


def run_analysis(request: DubbingRequest, config: AppConfig) -> AnalysisResult:
    if not request.input_video.exists():
        raise FileNotFoundError(request.input_video)

    job_id = _new_job_id()
    job_dir = config.paths.cache_dir / job_id
    output_folder = request.output_folder

    for path in (job_dir, output_folder):
        path.mkdir(parents=True, exist_ok=True)

    source_audio = extract_source_audio(
        AudioExtractRequest(
            input_video=request.input_video,
            output_audio=job_dir / "source_audio.wav",
            ffmpeg_path=_packaged_tool(config, "ffmpeg"),
        )
    )
    segments = transcribe_with_faster_whisper(
        AsrRequest(
            audio_path=source_audio,
            model_name=request.whisper_model,
            language=config.default_source_language,
            device=request.asr_device,
            compute_type=request.asr_compute_type,
        )
    )
    _write_json(job_dir / "segments_asr.json", [segment.to_dict() for segment in segments])
    ocr_segments = (
        extract_hardsub_segments(OcrRequest(input_video=request.input_video, segments=segments))
        if request.enable_ocr
        else []
    )
    merged_segments = merge_ocr_with_asr(segments, ocr_segments)
    _write_json(job_dir / "segments_ocr.json", [segment.to_dict() for segment in ocr_segments])
    _write_json(job_dir / "segments_merged.json", [segment.to_dict() for segment in merged_segments])

    translated_segments = translate_segments_to_vietnamese(
        merged_segments,
        cache_path=config.paths.cache_dir / "translation_cache.json",
        provider=request.translation_provider,
    )
    _write_json(
        job_dir / "translated_vi.json",
        [segment.to_dict() for segment in translated_segments],
    )
    _write_analysis_manifest(job_dir, job_id, request, translated_segments)
    return AnalysisResult(
        job_id=job_id,
        status="analyzed",
        job_dir=job_dir,
        input_video=request.input_video,
        segments=translated_segments,
    )


def render_reviewed_segments(
    request: DubbingRequest,
    config: AppConfig,
    job_id: str,
    segments: list[Segment],
) -> JobResult:
    if not request.input_video.exists():
        raise FileNotFoundError(request.input_video)

    job_dir = config.paths.cache_dir / job_id
    tts_dir = job_dir / "tts"
    rvc_dir = job_dir / "rvc"
    aligned_dir = job_dir / "aligned"
    output_folder = request.output_folder

    for path in (job_dir, tts_dir, rvc_dir, aligned_dir, output_folder):
        path.mkdir(parents=True, exist_ok=True)

    translated_segments = _apply_extra_duration(segments)
    _write_json(
        job_dir / "translated_vi_reviewed.json",
        [segment.to_dict() for segment in translated_segments],
    )

    aligned_paths: list[Path] = []
    for segment in translated_segments:
        file_stem = f"{segment.id:04d}.wav"
        tts_path = tts_dir / file_stem
        aligned_path = aligned_dir / file_stem
        _synthesize_with_tts_cache(
            segment=segment,
            output_path=tts_path,
            request=request,
            cache_dir=config.paths.cache_dir / "tts_segments",
        )
        stretch_wav_to_duration(
            tts_path,
            aligned_path,
            target_duration_seconds=max(0.01, segment.end - segment.start),
            max_speed=1.35,
        )
        aligned_paths.append(aligned_path)

    final_tts_audio = assemble_timeline_audio(
        TimelineAudioRequest(
            segments=translated_segments,
            segment_audio_paths=aligned_paths,
            output_audio=job_dir / "final_audio_tts.wav",
        )
    )
    final_audio = job_dir / "final_audio_vi.wav"
    if _rvc_enabled(request.rvc_voice):
        run_local_rvc(
            LocalRvcRequest(
                input_audio=final_tts_audio,
                output_audio=rvc_dir / "final_audio_vi.wav",
                voice=request.rvc_voice,
                model_path=_rvc_model_path(config, request),
                index_path=_rvc_index_path(config, request),
                command_template=_rvc_command_template(request),
                device=request.rvc_device,
            )
        )
        shutil.copyfile(rvc_dir / "final_audio_vi.wav", final_audio)
    else:
        shutil.copyfile(final_tts_audio, final_audio)
    output_video = output_folder / f"{job_id}_dubbed_vi.mp4"
    silence_ranges = _timeline_silence_ranges(translated_segments) if request.auto_silence else []
    timeline_end = translated_segments[-1].end if translated_segments else None
    render_dubbed_video(
        RenderRequest(
            input_video=request.input_video,
            dubbed_audio=final_audio,
            output_video=output_video,
            ffmpeg_path=_packaged_tool(config, "ffmpeg"),
            audio_mix_mode=AudioMixMode.DUCK_SOURCE if (request.keep_source_audio or request.auto_ducking) else config.audio_mix_mode,
            source_volume=request.duck_background_volume if (request.keep_source_audio or request.auto_ducking) else config.source_volume,
            dubbed_volume=request.duck_voice_volume,
            auto_ducking=request.auto_ducking,
            auto_silence=request.auto_silence,
            silence_ranges=silence_ranges,
            timeline_end=timeline_end,
        )
    )

    _write_manifest(job_dir, job_id, request, output_video, "completed")
    return JobResult(
        job_id=job_id,
        status="completed",
        job_dir=job_dir,
        output_video=output_video,
    )


def run_dry_pipeline(request: DubbingRequest, config: AppConfig) -> JobResult:
    if not request.input_video.exists():
        raise FileNotFoundError(request.input_video)

    job_id = _new_job_id()
    job_dir = config.paths.cache_dir / job_id
    tts_dir = job_dir / "tts"
    rvc_dir = job_dir / "rvc"
    aligned_dir = job_dir / "aligned"
    output_folder = request.output_folder

    for path in (job_dir, tts_dir, rvc_dir, aligned_dir, output_folder):
        path.mkdir(parents=True, exist_ok=True)

    segments = [
        Segment(
            id=1,
            start=0.0,
            end=2.5,
            source_text="dry-run source text",
            translated_text="day la cau tieng Viet mau",
        )
    ]
    output_video = output_folder / f"{job_id}_dubbed_vi.mp4"

    _write_json(job_dir / "segments_asr.json", [segment.to_dict() for segment in segments])
    _write_json(job_dir / "segments_ocr.json", [])
    _write_json(job_dir / "segments_merged.json", [segment.to_dict() for segment in segments])
    _write_json(job_dir / "translated_vi.json", [segment.to_dict() for segment in segments])
    _write_placeholder(job_dir / "source_audio.wav", b"dry-run source audio\n")
    _write_placeholder(tts_dir / "0001.wav", b"dry-run tts audio\n")
    _write_placeholder(rvc_dir / "0001.wav", b"dry-run rvc audio\n")
    _write_placeholder(aligned_dir / "0001.wav", b"dry-run aligned audio\n")
    _write_placeholder(job_dir / "final_audio_vi.wav", b"dry-run final audio\n")
    shutil.copyfile(request.input_video, output_video)

    _write_manifest(job_dir, job_id, request, output_video, "completed")

    return JobResult(
        job_id=job_id,
        status="completed",
        job_dir=job_dir,
        output_video=output_video,
    )


def _new_job_id() -> str:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"{stamp}_{uuid4().hex[:8]}"


def _request_to_manifest(request: DubbingRequest) -> dict[str, object]:
    data = asdict(request)
    data["input_video"] = str(request.input_video)
    data["output_folder"] = str(request.output_folder)
    return data


def _timeline_silence_ranges(segments: list[Segment], minimum_gap: float = 1.0) -> list[tuple[float, float]]:
    if len(segments) < 2:
        return []
    ranges: list[tuple[float, float]] = []
    ordered = sorted(segments, key=lambda item: item.start)
    for previous, current in zip(ordered, ordered[1:]):
        if current.start - previous.end >= minimum_gap:
            ranges.append((previous.end, current.start))
    return ranges


def _write_manifest(
    job_dir: Path,
    job_id: str,
    request: DubbingRequest,
    output_video: Path,
    status: str,
) -> None:
    manifest = {
        "job_id": job_id,
        "status": status,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "input_video": str(request.input_video),
        "output_video": str(output_video),
        "request": _request_to_manifest(request),
    }
    _write_json(job_dir / "job_manifest.json", manifest)


def _write_analysis_manifest(
    job_dir: Path,
    job_id: str,
    request: DubbingRequest,
    segments: list[Segment],
) -> None:
    manifest = {
        "job_id": job_id,
        "status": "analyzed",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "input_video": str(request.input_video),
        "request": _request_to_manifest(request),
        "segments": [segment.to_dict() for segment in segments],
    }
    _write_json(job_dir / "analysis_manifest.json", manifest)


def _packaged_tool(config: AppConfig, name: str) -> Path | None:
    candidates = [config.paths.bin_dir / name, config.paths.bin_dir / f"{name}.exe"]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def _rvc_command_template(request: DubbingRequest) -> list[str]:
    if request.rvc_command_template is None:
        raise RuntimeError(
            "RVC is not configured. Pass --rvc-command with placeholders like "
            "'python infer.py --input {input} --output {output} --model {model} --index {index}'."
        )
    return request.rvc_command_template


def _rvc_enabled(voice: str) -> bool:
    return voice.strip().lower() not in {"", "none", "kokoro", "normal"}


def _rvc_model_path(config: AppConfig, request: DubbingRequest) -> Path:
    if request.rvc_model_path is not None:
        return request.rvc_model_path

    candidates = [
        config.paths.models_dir / "rvc" / f"{request.rvc_voice}.pth",
        config.paths.project_root / "RVC" / f"{request.rvc_voice}.pth",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[0]


def _rvc_index_path(config: AppConfig, request: DubbingRequest) -> Path | None:
    if request.rvc_index_path is not None:
        return request.rvc_index_path
    candidates = [
        config.paths.models_dir / "rvc" / f"{request.rvc_voice}.index",
        config.paths.project_root / "RVC" / f"{request.rvc_voice}.index",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def _synthesize_with_tts_cache(
    segment: Segment,
    output_path: Path,
    request: DubbingRequest,
    cache_dir: Path,
) -> Path:
    text = segment.translated_text or segment.source_text
    cache_path = cache_dir / f"{_tts_cache_key(text=text, voice=request.tts_voice)}.wav"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    cache_dir.mkdir(parents=True, exist_ok=True)

    if cache_path.exists():
        shutil.copyfile(cache_path, output_path)
        return output_path

    synthesize_with_kokoro(
        KokoroTtsRequest(
            text=text,
            output_path=output_path,
            voice=request.tts_voice,
            device=request.tts_device,
        )
    )
    shutil.copyfile(output_path, cache_path)
    return output_path


def _tts_cache_key(text: str, voice: str) -> str:
    payload = json.dumps(
        {
            "engine": "kokoro",
            "text": text,
            "voice": voice,
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _apply_extra_duration(segments: list[Segment]) -> list[Segment]:
    shifted: list[Segment] = []
    offset = 0.0
    for segment in segments:
        extra = max(0.0, float(segment.extra_duration))
        start = segment.start + offset
        end = segment.end + offset + extra
        shifted.append(
            Segment(
                id=segment.id,
                start=start,
                end=end,
                source_text=segment.source_text,
                translated_text=segment.translated_text,
                extra_duration=extra,
                proper_names=segment.proper_names,
            )
        )
        offset += extra
    return shifted


def _write_json(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _write_placeholder(path: Path, content: bytes) -> None:
    path.write_bytes(content)
