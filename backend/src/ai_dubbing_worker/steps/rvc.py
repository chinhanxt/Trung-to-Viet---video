from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class LocalRvcRequest:
    input_audio: Path
    output_audio: Path
    voice: str
    model_path: Path
    index_path: Path | None
    command_template: list[str]
    device: str = "cpu"


def run_local_rvc(request: LocalRvcRequest) -> Path:
    if not request.input_audio.exists():
        raise FileNotFoundError(request.input_audio)
    if not request.model_path.exists():
        raise FileNotFoundError(request.model_path)
    if request.index_path is not None and not request.index_path.exists():
        raise FileNotFoundError(request.index_path)
    if not request.command_template:
        raise ValueError("RVC command template cannot be empty.")

    request.output_audio.parent.mkdir(parents=True, exist_ok=True)
    command = [_replace_placeholders(part, request) for part in request.command_template]
    try:
        subprocess.run(command, check=True, capture_output=True, text=True)
    except subprocess.CalledProcessError as exc:
        stderr = exc.stderr.strip()
        raise RuntimeError(f"RVC command failed: {stderr}") from exc

    if not request.output_audio.exists():
        raise RuntimeError(f"RVC command did not create output audio: {request.output_audio}")
    return request.output_audio


def _replace_placeholders(value: str, request: LocalRvcRequest) -> str:
    index_path = "" if request.index_path is None else str(request.index_path)
    return value.format(
        input=request.input_audio,
        output=request.output_audio,
        voice=request.voice,
        model=request.model_path,
        index=index_path,
        device=request.device,
    )
