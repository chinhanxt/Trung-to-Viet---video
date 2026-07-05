from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ai_dubbing_worker.models import Segment


@dataclass(frozen=True)
class AsrRequest:
    audio_path: Path
    model_name: str = "small"
    language: str = "zh"
    device: str = "cpu"
    compute_type: str = "int8"


def transcribe_with_faster_whisper(request: AsrRequest) -> list[Segment]:
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError(
            "faster-whisper is not installed. Install it before running the real pipeline."
        ) from exc

    model = WhisperModel(
        request.model_name,
        device=request.device,
        compute_type=request.compute_type,
    )
    raw_segments, _info = model.transcribe(str(request.audio_path), language=request.language)
    segments: list[Segment] = []
    for index, raw_segment in enumerate(raw_segments, start=1):
        text = raw_segment.text.strip()
        if not text:
            continue
        segments.append(
            Segment(
                id=index,
                start=float(raw_segment.start),
                end=float(raw_segment.end),
                source_text=text,
            )
        )
    return segments
