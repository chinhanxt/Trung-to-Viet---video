import sys
import tempfile
import types
import unittest
from pathlib import Path

from ai_dubbing_worker.steps.tts import KokoroTtsRequest, synthesize_with_kokoro


class KokoroTtsStepTest(unittest.TestCase):
    def test_synthesize_with_kokoro_writes_wav_and_returns_metadata(self) -> None:
        writes = []

        class FakeKokoroVietnamese:
            def __init__(self, **kwargs):
                self.kwargs = kwargs

            def synthesize(self, text, speed, normalize_peak):
                self.text = text
                return [0.0, 0.1, -0.1, 0.0], "fake phonemes"

        fake_kokoro = types.SimpleNamespace(
            KokoroVietnamese=FakeKokoroVietnamese,
            SAMPLE_RATE=24000,
        )
        fake_soundfile = types.SimpleNamespace(
            write=lambda path, audio, sample_rate: writes.append((path, audio, sample_rate))
        )
        old_kokoro = sys.modules.get("kokoro_vietnamese")
        old_soundfile = sys.modules.get("soundfile")
        sys.modules["kokoro_vietnamese"] = fake_kokoro
        sys.modules["soundfile"] = fake_soundfile

        try:
            with tempfile.TemporaryDirectory() as raw_tmp:
                output = Path(raw_tmp) / "tts.wav"
                result = synthesize_with_kokoro(
                    KokoroTtsRequest(
                        text="Xin chao",
                        output_path=output,
                        voice="diem_trinh",
                        device="cpu",
                    )
                )
        finally:
            _restore_module("kokoro_vietnamese", old_kokoro)
            _restore_module("soundfile", old_soundfile)

        self.assertEqual(result.output_path, output)
        self.assertEqual(result.sample_rate, 24000)
        self.assertEqual(result.duration_seconds, 4 / 24000)
        self.assertEqual(result.phonemes, "fake phonemes")
        self.assertEqual(writes, [(output, [0.0, 0.1, -0.1, 0.0], 24000)])


def _restore_module(name, previous):
    if previous is None:
        sys.modules.pop(name, None)
    else:
        sys.modules[name] = previous


if __name__ == "__main__":
    unittest.main()
