from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class KokoroTtsRequest:
    text: str
    output_path: Path
    voice: str = "diem_trinh"
    device: str = "cpu"
    speed: float = 1.0
    normalize_peak: float | None = 0.95
    model_path: Path | None = None
    voicepack_path: Path | None = None
    config_path: Path | None = None


@dataclass(frozen=True)
class KokoroTtsResult:
    output_path: Path
    phonemes: str
    sample_rate: int
    duration_seconds: float


def synthesize_with_kokoro(request: KokoroTtsRequest) -> KokoroTtsResult:
    text = request.text.strip()
    if not text:
        raise ValueError("Kokoro TTS text cannot be empty.")

    import soundfile as sf
    from kokoro_vietnamese import KokoroVietnamese, SAMPLE_RATE

    tts = KokoroVietnamese(
        voice=request.voice,
        model_path=request.model_path,
        voicepack_path=request.voicepack_path,
        config_path=request.config_path,
        device=request.device,
    )
    audio, phonemes = tts.synthesize(
        text,
        speed=request.speed,
        normalize_peak=request.normalize_peak,
    )
    if len(audio) == 0:
        raise RuntimeError("Kokoro generated empty audio.")

    request.output_path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(request.output_path, audio, SAMPLE_RATE)

    return KokoroTtsResult(
        output_path=request.output_path,
        phonemes=phonemes,
        sample_rate=SAMPLE_RATE,
        duration_seconds=len(audio) / SAMPLE_RATE,
    )
