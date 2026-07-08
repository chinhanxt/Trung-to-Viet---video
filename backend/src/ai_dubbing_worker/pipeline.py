from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable
from uuid import uuid4

from ai_dubbing_worker.config import AppConfig, AudioMixMode
from ai_dubbing_worker.media_chunks import (
    ChunkPlan,
    build_chunk_plan,
    concat_videos,
    probe_media_duration,
    split_video_into_chunks,
)
from ai_dubbing_worker.models import JobResult, Segment, VideoChunk
from ai_dubbing_worker.steps.align import (
    TimelineAudioRequest,
    assemble_timeline_audio,
    stretch_wav_to_duration,
)
from ai_dubbing_worker.steps.asr import AsrRequest, AsrResult, transcribe_with_faster_whisper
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
    source_language: str = "zh"
    force_long_video: bool = False
    long_video_chunk_seconds: int = 600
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
    chunks: list[VideoChunk] = field(default_factory=list)
    requested_source_language: str = "zh"
    resolved_source_language: str = "zh"


@dataclass(frozen=True)
class _AnalyzedSegments:
    segments: list[Segment]
    source_language: str


@dataclass(frozen=True)
class PipelineProgress:
    step: str
    status: str
    message: str
    chunk_index: int = 0
    total_chunks: int = 0
    progress: float = 0.0
    chunks: list[VideoChunk] = field(default_factory=list)


ProgressCallback = Callable[[PipelineProgress], None]


def run_pipeline(
    request: DubbingRequest,
    config: AppConfig,
    progress_callback: ProgressCallback | None = None,
) -> JobResult:
    analysis = run_analysis(request, config=config, progress_callback=progress_callback)
    return render_reviewed_segments(
        request=request,
        config=config,
        job_id=analysis.job_id,
        segments=analysis.segments,
        progress_callback=progress_callback,
    )


def run_analysis(
    request: DubbingRequest,
    config: AppConfig,
    progress_callback: ProgressCallback | None = None,
) -> AnalysisResult:
    if not request.input_video.exists():
        raise FileNotFoundError(request.input_video)
    if request.force_long_video:
        return _run_long_video_analysis(request, config, progress_callback)

    job_id = _new_job_id()
    job_dir = config.paths.cache_dir / job_id
    output_folder = request.output_folder

    for path in (job_dir, output_folder):
        path.mkdir(parents=True, exist_ok=True)

    analyzed = _analyze_video_segments(
        request=request,
        config=config,
        job_dir=job_dir,
        input_video=request.input_video,
    )
    _write_analysis_manifest(
        job_dir,
        job_id,
        request,
        analyzed.segments,
        resolved_source_language=analyzed.source_language,
    )
    return AnalysisResult(
        job_id=job_id,
        status="analyzed",
        job_dir=job_dir,
        input_video=request.input_video,
        segments=analyzed.segments,
        chunks=[],
        requested_source_language=request.source_language,
        resolved_source_language=analyzed.source_language,
    )


def render_reviewed_segments(
    request: DubbingRequest,
    config: AppConfig,
    job_id: str,
    segments: list[Segment],
    progress_callback: ProgressCallback | None = None,
) -> JobResult:
    if not request.input_video.exists():
        raise FileNotFoundError(request.input_video)
    if request.force_long_video:
        return _render_long_video_segments(request, config, job_id, segments, progress_callback)

    job_dir = config.paths.cache_dir / job_id
    output_folder = request.output_folder

    for path in (job_dir, output_folder):
        path.mkdir(parents=True, exist_ok=True)

    translated_segments = _render_segments_to_video(
        request=request,
        config=config,
        job_dir=job_dir,
        input_video=request.input_video,
        output_video=output_folder / f"{job_id}_dubbed_vi.mp4",
        segments=segments,
    )
    _write_json(
        job_dir / "translated_vi_reviewed.json",
        [segment.to_dict() for segment in translated_segments],
    )

    output_video = output_folder / f"{job_id}_dubbed_vi.mp4"

    _write_manifest(job_dir, job_id, request, output_video, "completed")
    return JobResult(
        job_id=job_id,
        status="completed",
        job_dir=job_dir,
        output_video=output_video,
    )


def _run_long_video_analysis(
    request: DubbingRequest,
    config: AppConfig,
    progress_callback: ProgressCallback | None,
) -> AnalysisResult:
    job_id = _new_job_id()
    job_dir = config.paths.cache_dir / job_id
    chunks_dir = job_dir / "source_chunks"
    output_folder = request.output_folder

    for path in (job_dir, chunks_dir, output_folder):
        path.mkdir(parents=True, exist_ok=True)

    _emit_progress(progress_callback, "split", "processing", "Đang đọc thời lượng video dài")
    duration = probe_media_duration(request.input_video, _packaged_tool(config, "ffprobe"))
    plans = build_chunk_plan(duration, request.long_video_chunk_seconds)
    chunks = [
        VideoChunk(index=plan.index, start=plan.start, end=plan.end, status="pending", step="waiting")
        for plan in plans
    ]
    _write_chunks(job_dir, chunks)
    _emit_progress(
        progress_callback,
        "split",
        "processing",
        f"Đang tách video thành {len(plans)} đoạn",
        total_chunks=len(plans),
        chunks=chunks,
    )
    chunk_paths = split_video_into_chunks(
        request.input_video,
        plans,
        chunks_dir,
        ffmpeg_path=_packaged_tool(config, "ffmpeg"),
    )

    merged_segments: list[Segment] = []
    completed_chunks: list[VideoChunk] = []
    next_segment_id = 1
    resolved_source_language: str | None = None
    for plan, chunk_path in zip(plans, chunk_paths):
        _emit_progress(
            progress_callback,
            "analyze",
            "processing",
            f"Đang phân tích đoạn {plan.index}/{len(plans)}",
            chunk_index=plan.index,
            total_chunks=len(plans),
            progress=(plan.index - 1) / max(1, len(plans)),
            chunks=completed_chunks + chunks[len(completed_chunks) :],
        )
        chunk_work_dir = job_dir / "chunks" / f"{plan.index:04d}"
        try:
            chunk_request = (
                replace(request, source_language=resolved_source_language)
                if request.source_language == "auto" and resolved_source_language
                else request
            )
            analyzed = _analyze_video_segments(
                request=chunk_request,
                config=config,
                job_dir=chunk_work_dir,
                input_video=chunk_path,
            )
            if resolved_source_language is None:
                resolved_source_language = analyzed.source_language
        except Exception as exc:
            failed_chunk = VideoChunk(
                index=plan.index,
                start=plan.start,
                end=plan.end,
                status="failed",
                step="analyze",
                input_video=chunk_path,
                error_message=str(exc),
            )
            visible_chunks = completed_chunks + [failed_chunk] + chunks[len(completed_chunks) + 1 :]
            _write_chunks(job_dir, visible_chunks)
            _emit_progress(
                progress_callback,
                "analyze",
                "failed",
                f"Lỗi ở đoạn {plan.index}/{len(plans)}: {exc}",
                chunk_index=plan.index,
                total_chunks=len(plans),
                progress=(plan.index - 1) / max(1, len(plans)),
                chunks=visible_chunks,
            )
            raise
        offset_segments = _offset_segments(
            analyzed.segments,
            time_offset=plan.start,
            next_segment_id=next_segment_id,
        )
        next_segment_id += len(offset_segments)
        merged_segments.extend(offset_segments)
        completed_chunks.append(
            VideoChunk(
                index=plan.index,
                start=plan.start,
                end=plan.end,
                status="completed",
                step="analyzed",
                input_video=chunk_path,
            )
        )
        _write_chunks(job_dir, completed_chunks + chunks[len(completed_chunks) :])

    _write_json(job_dir / "translated_vi.json", [segment.to_dict() for segment in merged_segments])
    resolved_source_language = resolved_source_language or request.source_language
    _write_analysis_manifest(
        job_dir,
        job_id,
        request,
        merged_segments,
        completed_chunks,
        resolved_source_language=resolved_source_language,
    )
    _emit_progress(
        progress_callback,
        "analyze",
        "completed",
        "Đã phân tích xong toàn bộ video dài",
        chunk_index=len(plans),
        total_chunks=len(plans),
        progress=1.0,
        chunks=completed_chunks,
    )
    return AnalysisResult(
        job_id=job_id,
        status="analyzed",
        job_dir=job_dir,
        input_video=request.input_video,
        segments=merged_segments,
        chunks=completed_chunks,
        requested_source_language=request.source_language,
        resolved_source_language=resolved_source_language,
    )


def _render_long_video_segments(
    request: DubbingRequest,
    config: AppConfig,
    job_id: str,
    segments: list[Segment],
    progress_callback: ProgressCallback | None,
) -> JobResult:
    job_dir = config.paths.cache_dir / job_id
    source_chunks_dir = job_dir / "render_source_chunks"
    rendered_chunks_dir = job_dir / "rendered_chunks"
    output_folder = request.output_folder
    for path in (job_dir, source_chunks_dir, rendered_chunks_dir, output_folder):
        path.mkdir(parents=True, exist_ok=True)

    duration = probe_media_duration(request.input_video, _packaged_tool(config, "ffprobe"))
    plans = build_chunk_plan(duration, request.long_video_chunk_seconds)
    pending_render_chunks = [
        VideoChunk(index=plan.index, start=plan.start, end=plan.end, status="pending", step="waiting")
        for plan in plans
    ]
    _emit_progress(
        progress_callback,
        "render",
        "processing",
        f"Đang chuẩn bị xuất {len(plans)} đoạn",
        total_chunks=len(plans),
        chunks=pending_render_chunks,
    )
    chunk_paths = split_video_into_chunks(
        request.input_video,
        plans,
        source_chunks_dir,
        ffmpeg_path=_packaged_tool(config, "ffmpeg"),
    )

    rendered_paths: list[Path] = []
    rendered_chunks: list[VideoChunk] = []
    for plan, chunk_path in zip(plans, chunk_paths):
        _emit_progress(
            progress_callback,
            "render",
            "processing",
            f"Đang xuất đoạn {plan.index}/{len(plans)}",
            chunk_index=plan.index,
            total_chunks=len(plans),
            progress=(plan.index - 1) / max(1, len(plans)),
            chunks=rendered_chunks + pending_render_chunks[len(rendered_chunks) :],
        )
        local_segments = _segments_for_chunk(segments, plan)
        output_video = rendered_chunks_dir / f"chunk_{plan.index:04d}_dubbed_vi.mp4"
        chunk_request = _request_for_chunk(request, chunk_path)
        try:
            translated_segments = _render_segments_to_video(
                request=chunk_request,
                config=config,
                job_dir=job_dir / "render_chunks" / f"{plan.index:04d}",
                input_video=chunk_path,
                output_video=output_video,
                segments=local_segments,
            )
        except Exception as exc:
            failed_chunk = VideoChunk(
                index=plan.index,
                start=plan.start,
                end=plan.end,
                status="failed",
                step="render",
                input_video=chunk_path,
                error_message=str(exc),
            )
            visible_chunks = rendered_chunks + [failed_chunk] + pending_render_chunks[len(rendered_chunks) + 1 :]
            _write_chunks(job_dir, visible_chunks, file_name="long_video_render_chunks.json")
            _emit_progress(
                progress_callback,
                "render",
                "failed",
                f"Lỗi khi xuất đoạn {plan.index}/{len(plans)}: {exc}",
                chunk_index=plan.index,
                total_chunks=len(plans),
                progress=(plan.index - 1) / max(1, len(plans)),
                chunks=visible_chunks,
            )
            raise
        _write_json(
            job_dir / "render_chunks" / f"{plan.index:04d}" / "translated_vi_reviewed.json",
            [segment.to_dict() for segment in translated_segments],
        )
        rendered_paths.append(output_video)
        rendered_chunks.append(
            VideoChunk(
                index=plan.index,
                start=plan.start,
                end=plan.end,
                status="completed",
                step="rendered",
                input_video=chunk_path,
                output_video=output_video,
            )
        )
        _write_chunks(job_dir, rendered_chunks, file_name="long_video_render_chunks.json")

    output_video = output_folder / f"{job_id}_dubbed_vi.mp4"
    _emit_progress(progress_callback, "merge", "processing", "Đang ghép video cuối")
    concat_videos(rendered_paths, output_video, ffmpeg_path=_packaged_tool(config, "ffmpeg"))
    _write_manifest(job_dir, job_id, request, output_video, "completed")
    _emit_progress(progress_callback, "merge", "completed", "Đã ghép video cuối", progress=1.0)
    return JobResult(
        job_id=job_id,
        status="completed",
        job_dir=job_dir,
        output_video=output_video,
        chunks=rendered_chunks,
    )


def _analyze_video_segments(
    request: DubbingRequest,
    config: AppConfig,
    job_dir: Path,
    input_video: Path,
) -> _AnalyzedSegments:
    job_dir.mkdir(parents=True, exist_ok=True)
    source_audio = extract_source_audio(
        AudioExtractRequest(
            input_video=input_video,
            output_audio=job_dir / "source_audio.wav",
            ffmpeg_path=_packaged_tool(config, "ffmpeg"),
        )
    )
    asr_output = transcribe_with_faster_whisper(
        AsrRequest(
            audio_path=source_audio,
            model_name=request.whisper_model,
            language=request.source_language,
            device=request.asr_device,
            compute_type=request.asr_compute_type,
        )
    )
    if isinstance(asr_output, AsrResult):
        segments = asr_output.segments
        resolved_source_language = asr_output.language
    else:
        # Preserve compatibility with integrations that still return the legacy segment list.
        segments = asr_output
        resolved_source_language = request.source_language
    _write_json(job_dir / "segments_asr.json", [segment.to_dict() for segment in segments])
    ocr_segments = (
        extract_hardsub_segments(OcrRequest(input_video=input_video, segments=segments))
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
        source_language=resolved_source_language,
    )
    _write_json(
        job_dir / "translated_vi.json",
        [segment.to_dict() for segment in translated_segments],
    )
    return _AnalyzedSegments(
        segments=translated_segments,
        source_language=resolved_source_language,
    )


def _render_segments_to_video(
    request: DubbingRequest,
    config: AppConfig,
    job_dir: Path,
    input_video: Path,
    output_video: Path,
    segments: list[Segment],
) -> list[Segment]:
    tts_dir = job_dir / "tts"
    rvc_dir = job_dir / "rvc"
    aligned_dir = job_dir / "aligned"
    for path in (job_dir, tts_dir, rvc_dir, aligned_dir, output_video.parent):
        path.mkdir(parents=True, exist_ok=True)

    translated_segments = _apply_extra_duration(segments)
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

    silence_ranges = _timeline_silence_ranges(translated_segments) if request.auto_silence else []
    timeline_end = translated_segments[-1].end if translated_segments else None
    render_dubbed_video(
        RenderRequest(
            input_video=input_video,
            dubbed_audio=final_audio,
            output_video=output_video,
            ffmpeg_path=_packaged_tool(config, "ffmpeg"),
            audio_mix_mode=AudioMixMode.DUCK_SOURCE
            if (request.keep_source_audio or request.auto_ducking)
            else config.audio_mix_mode,
            source_volume=request.duck_background_volume
            if (request.keep_source_audio or request.auto_ducking)
            else config.source_volume,
            dubbed_volume=request.duck_voice_volume,
            auto_ducking=request.auto_ducking,
            auto_silence=request.auto_silence,
            silence_ranges=silence_ranges,
            timeline_end=timeline_end,
        )
    )
    return translated_segments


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


def _emit_progress(
    callback: ProgressCallback | None,
    step: str,
    status: str,
    message: str,
    *,
    chunk_index: int = 0,
    total_chunks: int = 0,
    progress: float = 0.0,
    chunks: list[VideoChunk] | None = None,
) -> None:
    if callback is None:
        return
    callback(
        PipelineProgress(
            step=step,
            status=status,
            message=message,
            chunk_index=chunk_index,
            total_chunks=total_chunks,
            progress=progress,
            chunks=chunks or [],
        )
    )


def _offset_segments(
    segments: list[Segment],
    *,
    time_offset: float,
    next_segment_id: int,
) -> list[Segment]:
    return [
        Segment(
            id=next_segment_id + position,
            start=segment.start + time_offset,
            end=segment.end + time_offset,
            source_text=segment.source_text,
            translated_text=segment.translated_text,
            extra_duration=segment.extra_duration,
            proper_names=segment.proper_names,
        )
        for position, segment in enumerate(segments)
    ]


def _segments_for_chunk(segments: list[Segment], chunk: ChunkPlan) -> list[Segment]:
    local_segments: list[Segment] = []
    for segment in segments:
        if segment.end <= chunk.start or segment.start >= chunk.end:
            continue
        local_start = max(0.0, segment.start - chunk.start)
        local_end = min(chunk.duration, segment.end - chunk.start)
        if local_end <= local_start:
            continue
        local_segments.append(
            Segment(
                id=segment.id,
                start=local_start,
                end=local_end,
                source_text=segment.source_text,
                translated_text=segment.translated_text,
                extra_duration=segment.extra_duration,
                proper_names=segment.proper_names,
            )
        )
    return local_segments


def _request_for_chunk(request: DubbingRequest, input_video: Path) -> DubbingRequest:
    return replace(request, input_video=input_video, force_long_video=False)


def _write_chunks(job_dir: Path, chunks: list[VideoChunk], file_name: str = "long_video_chunks.json") -> None:
    _write_json(job_dir / file_name, [chunk.to_dict() for chunk in chunks])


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
    chunks: list[VideoChunk] | None = None,
    resolved_source_language: str | None = None,
) -> None:
    manifest = {
        "job_id": job_id,
        "status": "analyzed",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "input_video": str(request.input_video),
        "request": _request_to_manifest(request),
        "requested_source_language": request.source_language,
        "resolved_source_language": resolved_source_language or request.source_language,
        "segments": [segment.to_dict() for segment in segments],
        "chunks": [chunk.to_dict() for chunk in chunks or []],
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
