from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path


class AudioMixMode(str, Enum):
    MUTE_SOURCE = "mute_source"
    DUCK_SOURCE = "duck_source"


@dataclass(frozen=True)
class AppPaths:
    project_root: Path
    bin_dir: Path
    models_dir: Path
    cache_dir: Path
    output_dir: Path


@dataclass(frozen=True)
class AppConfig:
    paths: AppPaths
    default_source_language: str = "zh"
    default_target_language: str = "vi"
    default_whisper_model: str = "small"
    audio_mix_mode: AudioMixMode = AudioMixMode.MUTE_SOURCE
    source_volume: float = 0.0

    @classmethod
    def from_project_root(cls, project_root: Path) -> "AppConfig":
        root = project_root.resolve()
        return cls(
            paths=AppPaths(
                project_root=root,
                bin_dir=root / "bin",
                models_dir=root / "models",
                cache_dir=root / "cache",
                output_dir=root / "output",
            )
        )
