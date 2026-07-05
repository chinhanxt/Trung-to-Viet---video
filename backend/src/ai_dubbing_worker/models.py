from __future__ import annotations

from dataclasses import asdict, dataclass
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
