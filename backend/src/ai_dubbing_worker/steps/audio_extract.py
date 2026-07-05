from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AudioExtractRequest:
    input_video: Path
    output_audio: Path
    ffmpeg_path: Path | None = None
    sample_rate: int = 16000
    channels: int = 1


def extract_source_audio(request: AudioExtractRequest) -> Path:
    ffmpeg = _resolve_executable("ffmpeg", request.ffmpeg_path)
    request.output_audio.parent.mkdir(parents=True, exist_ok=True)
    command = [
        str(ffmpeg),
        "-y",
        "-i",
        str(request.input_video),
        "-vn",
        "-ac",
        str(request.channels),
        "-ar",
        str(request.sample_rate),
        "-f",
        "wav",
        str(request.output_audio),
    ]
    _run(command)
    return request.output_audio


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
