from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from ai_dubbing_worker.config import AudioMixMode


@dataclass(frozen=True)
class RenderRequest:
    input_video: Path
    dubbed_audio: Path
    output_video: Path
    ffmpeg_path: Path | None = None
    audio_mix_mode: AudioMixMode = AudioMixMode.MUTE_SOURCE
    source_volume: float = 0.0
    dubbed_volume: float = 1.0
    auto_ducking: bool = False
    auto_silence: bool = False
    silence_ranges: list[tuple[float, float]] | None = None
    timeline_end: float | None = None
    silence_speed: float = 2.0


def render_dubbed_video(request: RenderRequest) -> Path:
    ffmpeg = _resolve_executable("ffmpeg", request.ffmpeg_path)
    request.output_video.parent.mkdir(parents=True, exist_ok=True)

    if request.auto_silence and request.silence_ranges and request.timeline_end:
        audio_mix = _audio_mix_filter(request)
        silence_filters, video_label, audio_label = _silence_speedup_filters(
            audio_input="a_mix",
            ranges=request.silence_ranges,
            timeline_end=request.timeline_end,
            speed=request.silence_speed,
        )
        command = [
            str(ffmpeg),
            "-y",
            "-i",
            str(request.input_video),
            "-i",
            str(request.dubbed_audio),
            "-filter_complex",
            ";".join([audio_mix, *silence_filters]),
            "-map",
            f"[{video_label}]",
            "-map",
            f"[{audio_label}]",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-movflags",
            "+faststart",
            str(request.output_video),
        ]
    elif request.audio_mix_mode is AudioMixMode.MUTE_SOURCE:
        command = [
            str(ffmpeg),
            "-y",
            "-i",
            str(request.input_video),
            "-i",
            str(request.dubbed_audio),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-movflags",
            "+faststart",
            str(request.output_video),
        ]
    elif request.auto_ducking:
        command = [
            str(ffmpeg),
            "-y",
            "-i",
            str(request.input_video),
            "-i",
            str(request.dubbed_audio),
            "-filter_complex",
            (
                f"[1:a]volume={request.dubbed_volume},asplit=2[voice_sidechain][voice_mix];"
                "[0:a][voice_sidechain]sidechaincompress=threshold=0.015:ratio=12:attack=20:release=350[ducked];"
                f"[ducked]volume={request.source_volume}[ducked_bg];"
                "[ducked_bg][voice_mix]amix=inputs=2:duration=longest[a]"
            ),
            "-map",
            "0:v:0",
            "-map",
            "[a]",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-movflags",
            "+faststart",
            str(request.output_video),
        ]
    else:
        command = [
            str(ffmpeg),
            "-y",
            "-i",
            str(request.input_video),
            "-i",
            str(request.dubbed_audio),
            "-filter_complex",
            f"[0:a]volume={request.source_volume}[src];[1:a]volume={request.dubbed_volume}[voice];[src][voice]amix=inputs=2:duration=longest[a]",
            "-map",
            "0:v:0",
            "-map",
            "[a]",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-movflags",
            "+faststart",
            str(request.output_video),
        ]
    _run(command)
    return request.output_video


def _audio_mix_filter(request: RenderRequest) -> str:
    if request.audio_mix_mode is AudioMixMode.MUTE_SOURCE:
        return f"[1:a]volume={request.dubbed_volume}[a_mix]"
    if request.auto_ducking:
        return (
            f"[1:a]volume={request.dubbed_volume},asplit=2[voice_sidechain][voice_mix];"
            "[0:a][voice_sidechain]sidechaincompress=threshold=0.015:ratio=12:attack=20:release=350[ducked];"
            f"[ducked]volume={request.source_volume}[ducked_bg];"
            "[ducked_bg][voice_mix]amix=inputs=2:duration=longest[a_mix]"
        )
    return (
        f"[0:a]volume={request.source_volume}[src];"
        f"[1:a]volume={request.dubbed_volume}[voice];"
        "[src][voice]amix=inputs=2:duration=longest[a_mix]"
    )


def _silence_speedup_filters(
    *,
    audio_input: str,
    ranges: list[tuple[float, float]],
    timeline_end: float,
    speed: float,
) -> tuple[list[str], str, str]:
    clean_ranges = [(max(0.0, start), min(timeline_end, end)) for start, end in ranges if end > start]
    clean_ranges = [(start, end) for start, end in clean_ranges if end - start >= 0.05]
    boundaries: list[tuple[float, float, float]] = []
    cursor = 0.0
    for start, end in clean_ranges:
        if start > cursor:
            boundaries.append((cursor, start, 1.0))
        boundaries.append((start, end, speed))
        cursor = end
    if timeline_end > cursor:
        boundaries.append((cursor, timeline_end, 1.0))

    filters: list[str] = []
    count = len(boundaries)
    video_sources = "".join(f"[vsrc{index}]" for index in range(count))
    audio_sources = "".join(f"[asrc{index}]" for index in range(count))
    filters.append(f"[0:v]split={count}{video_sources}")
    filters.append(f"[{audio_input}]asplit={count}{audio_sources}")
    concat_inputs: list[str] = []
    for index, (start, end, factor) in enumerate(boundaries):
        v_label = f"sv{index}"
        a_label = f"sa{index}"
        filters.append(f"[vsrc{index}]trim=start={start}:end={end},setpts=(PTS-STARTPTS)/{factor}[{v_label}]")
        audio_filter = f"[asrc{index}]atrim=start={start}:end={end},asetpts=PTS-STARTPTS"
        if factor != 1.0:
            audio_filter += f",atempo={factor}"
        filters.append(f"{audio_filter}[{a_label}]")
        concat_inputs.append(f"[{v_label}][{a_label}]")

    filters.append(f"{''.join(concat_inputs)}concat=n={len(boundaries)}:v=1:a=1[v_out][a_out]")
    return filters, "v_out", "a_out"


def _resolve_executable(name: str, explicit_path: Path | None) -> Path:
    if explicit_path is not None:
        if not explicit_path.exists():
            raise FileNotFoundError(explicit_path)
        return explicit_path

    resolved = shutil.which(name)
    if resolved is None:
        raise FileNotFoundError(f"{name} was not found on PATH.")
    return Path(resolved)


def _run(command: list[str]) -> None:
    try:
        subprocess.run(command, check=True, capture_output=True, text=True)
    except subprocess.CalledProcessError as exc:
        stderr = exc.stderr.strip()
        raise RuntimeError(f"FFmpeg command failed: {stderr}") from exc
