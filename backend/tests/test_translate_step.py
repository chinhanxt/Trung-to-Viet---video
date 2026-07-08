import sys
import tempfile
import types
import unittest
from pathlib import Path

from ai_dubbing_worker.models import Segment
from ai_dubbing_worker.steps.translate import translate_segments_to_vietnamese


class TranslateStepTest(unittest.TestCase):
    def test_english_translation_uses_english_source_and_distinct_cache_key(self) -> None:
        created = []

        class FakeTranslator:
            def __init__(self, source, target):
                created.append((source, target))

            def translate(self, text):
                return "Xin chào"

        with tempfile.TemporaryDirectory() as raw_tmp:
            cache_path = Path(raw_tmp) / "translation_cache.json"
            previous = sys.modules.get("deep_translator")
            sys.modules["deep_translator"] = types.SimpleNamespace(GoogleTranslator=FakeTranslator)
            try:
                translate_segments_to_vietnamese(
                    [Segment(id=1, start=0.0, end=1.0, source_text="Hello")],
                    cache_path=cache_path,
                    source_language="en",
                )
            finally:
                _restore_module("deep_translator", previous)

            cache_text = cache_path.read_text(encoding="utf-8")

        self.assertEqual(created, [("en", "vi")])
        self.assertIn("google-en-vi-v2:Hello", cache_text)

    def test_translate_segments_preserves_plain_translator_output(self) -> None:
        class FakeTranslator:
            def __init__(self, source, target):
                self.source = source
                self.target = target

            def translate(self, text):
                return {
                    "陛下": "Hoàng thượng",
                    "我不知道": "Tôi không biết",
                }[text]

        fake_deep_translator = types.SimpleNamespace(GoogleTranslator=FakeTranslator)
        old_deep_translator = sys.modules.get("deep_translator")
        sys.modules["deep_translator"] = fake_deep_translator
        try:
            result = translate_segments_to_vietnamese(
                [
                    Segment(id=1, start=0.0, end=1.0, source_text="陛下"),
                    Segment(id=2, start=1.0, end=2.0, source_text="我不知道"),
                ]
            )
        finally:
            _restore_module("deep_translator", old_deep_translator)

        self.assertEqual(result[0].translated_text, "Hoàng thượng")
        self.assertEqual(result[1].translated_text, "Tôi không biết")

    def test_translate_segments_reports_missing_translator_immediately(self) -> None:
        old_deep_translator = sys.modules.get("deep_translator")
        sys.modules["deep_translator"] = None
        try:
            with self.assertRaisesRegex(RuntimeError, "deep-translator is not installed"):
                translate_segments_to_vietnamese(
                    [Segment(id=1, start=0.0, end=1.0, source_text="你好")]
                )
        finally:
            _restore_module("deep_translator", old_deep_translator)

    def test_translate_segments_uses_cache_without_translator_dependency(self) -> None:
        with tempfile.TemporaryDirectory() as raw_tmp:
            cache_path = Path(raw_tmp) / "translation_cache.json"
            cache_path.write_text('{"google-zh-CN-vi-v2:你好": "Xin chào"}', encoding="utf-8")
            old_deep_translator = sys.modules.get("deep_translator")
            sys.modules["deep_translator"] = None
            try:
                result = translate_segments_to_vietnamese(
                    [Segment(id=1, start=0.0, end=1.0, source_text="你好")],
                    cache_path=cache_path,
                )
            finally:
                _restore_module("deep_translator", old_deep_translator)

        self.assertEqual(result[0].translated_text, "Xin chào")


def _restore_module(name, previous):
    if previous is None:
        sys.modules.pop(name, None)
    else:
        sys.modules[name] = previous


if __name__ == "__main__":
    unittest.main()
