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


@dataclass(frozen=True)
class AsrResult:
    segments: list[Segment]
    language: str


def transcribe_with_faster_whisper(request: AsrRequest) -> AsrResult:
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
    if request.language == "auto":
        raw_segments, info = model.transcribe(str(request.audio_path))
        resolved_language = str(getattr(info, "language", "")).strip().lower()
        if not resolved_language:
            raise RuntimeError("Whisper could not detect the video's primary language.")
    else:
        raw_segments, info = model.transcribe(str(request.audio_path), language=request.language)
        resolved_language = request.language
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
    return AsrResult(segments=segments, language=resolved_language)
