from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Segment:
    id: int
    start: float
    end: float
    source_text: str
    translated_text: str = ""
    extra_duration: float = 0.0
    proper_names: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class JobResult:
    job_id: str
    status: str
    job_dir: Path
    output_video: Path
    chunks: list["VideoChunk"] = field(default_factory=list)


@dataclass(frozen=True)
class VideoChunk:
    index: int
    start: float
    end: float
    status: str = "pending"
    step: str = ""
    input_video: Path | None = None
    output_video: Path | None = None
    error_message: str = ""

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["input_video"] = str(self.input_video) if self.input_video is not None else ""
        data["output_video"] = str(self.output_video) if self.output_video is not None else ""
        return data
