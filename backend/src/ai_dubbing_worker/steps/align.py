from __future__ import annotations

import wave
from dataclasses import dataclass
from pathlib import Path

from ai_dubbing_worker.models import Segment


@dataclass(frozen=True)
class TimelineAudioRequest:
    segments: list[Segment]
    segment_audio_paths: list[Path]
    output_audio: Path
    sample_rate: int = 24000
    sample_width: int = 2
    channels: int = 1


def assemble_timeline_audio(request: TimelineAudioRequest) -> Path:
    if len(request.segments) != len(request.segment_audio_paths):
        raise ValueError("segments and segment_audio_paths must have the same length.")

    request.output_audio.parent.mkdir(parents=True, exist_ok=True)
    timeline = bytearray()
    bytes_per_second = request.sample_rate * request.sample_width * request.channels

    for segment, audio_path in zip(request.segments, request.segment_audio_paths):
        start_byte = int(segment.start * bytes_per_second)
        if len(timeline) < start_byte:
            timeline.extend(b"\x00" * (start_byte - len(timeline)))
        timeline.extend(_read_wav_payload(audio_path))

    with wave.open(str(request.output_audio), "wb") as output:
        output.setnchannels(request.channels)
        output.setsampwidth(request.sample_width)
        output.setframerate(request.sample_rate)
        output.writeframes(bytes(timeline))
    return request.output_audio


def stretch_wav_to_duration(
    input_audio: Path,
    output_audio: Path,
    target_duration_seconds: float,
    min_speed: float = 0.95,
    max_speed: float = 1.35,
) -> Path:
    if target_duration_seconds <= 0:
        raise ValueError("target_duration_seconds must be greater than 0.")
    if min_speed <= 0:
        raise ValueError("min_speed must be greater than 0.")
    if max_speed <= 0:
        raise ValueError("max_speed must be greater than 0.")

    with wave.open(str(input_audio), "rb") as source:
        params = source.getparams()
        frame_count = source.getnframes()
        frames = source.readframes(frame_count)

    target_frame_count = max(1, round(target_duration_seconds * params.framerate))
    fitted_frame_count = target_frame_count
    if frame_count > 0 and target_frame_count > frame_count:
        slowest_frame_count = max(frame_count, round(frame_count / min_speed))
        fitted_frame_count = min(target_frame_count, slowest_frame_count)
    elif frame_count > 0 and target_frame_count < frame_count:
        fastest_frame_count = max(1, round(frame_count / max_speed))
        fitted_frame_count = max(target_frame_count, fastest_frame_count)
    stretched = _resize_frames(
        frames=frames,
        source_frame_count=frame_count,
        target_frame_count=fitted_frame_count,
        frame_width=params.sampwidth * params.nchannels,
    )
    if fitted_frame_count < target_frame_count:
        stretched += b"\x00" * (target_frame_count - fitted_frame_count) * params.sampwidth * params.nchannels

    output_audio.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(output_audio), "wb") as output:
        output.setparams(params)
        output.writeframes(stretched)
    return output_audio


def _resize_frames(
    frames: bytes,
    source_frame_count: int,
    target_frame_count: int,
    frame_width: int,
) -> bytes:
    if source_frame_count == 0:
        return b"\x00" * target_frame_count * frame_width
    if source_frame_count == target_frame_count:
        return frames

    resized = bytearray()
    for target_index in range(target_frame_count):
        source_index = min(
            source_frame_count - 1,
            int(target_index * source_frame_count / target_frame_count),
        )
        start = source_index * frame_width
        resized.extend(frames[start : start + frame_width])
    return bytes(resized)


def _read_wav_payload(path: Path) -> bytes:
    with wave.open(str(path), "rb") as source:
        return source.readframes(source.getnframes())
