from __future__ import annotations

import sys
import types
import unittest
from pathlib import Path

from ai_dubbing_worker.steps.asr import AsrRequest, transcribe_with_faster_whisper


class AsrStepTest(unittest.TestCase):
    def test_explicit_language_is_forced_and_returned(self) -> None:
        calls: list[dict[str, str]] = []
        fake_module = _fake_faster_whisper(calls, detected_language="fr")

        with _temporary_module("faster_whisper", fake_module):
            result = transcribe_with_faster_whisper(
                AsrRequest(audio_path=Path("audio.wav"), language="en")
            )

        self.assertEqual(calls, [{"language": "en"}])
        self.assertEqual(result.language, "en")
        self.assertEqual(result.segments[0].source_text, "hello")

    def test_auto_language_is_detected_once_for_the_video(self) -> None:
        calls: list[dict[str, str]] = []
        fake_module = _fake_faster_whisper(calls, detected_language="en")

        with _temporary_module("faster_whisper", fake_module):
            result = transcribe_with_faster_whisper(
                AsrRequest(audio_path=Path("audio.wav"), language="auto")
            )

        self.assertEqual(calls, [{}])
        self.assertEqual(result.language, "en")


def _fake_faster_whisper(calls: list[dict[str, str]], detected_language: str):
    class FakeModel:
        def __init__(self, *_args, **_kwargs):
            pass

        def transcribe(self, _path, **kwargs):
            calls.append(kwargs)
            segments = [types.SimpleNamespace(start=0.0, end=1.0, text=" hello ")]
            return segments, types.SimpleNamespace(language=detected_language)

    return types.SimpleNamespace(WhisperModel=FakeModel)


class _temporary_module:
    def __init__(self, name: str, module) -> None:
        self.name = name
        self.module = module
        self.previous = None

    def __enter__(self):
        self.previous = sys.modules.get(self.name)
        sys.modules[self.name] = self.module

    def __exit__(self, *_args):
        if self.previous is None:
            sys.modules.pop(self.name, None)
        else:
            sys.modules[self.name] = self.previous


if __name__ == "__main__":
    unittest.main()
