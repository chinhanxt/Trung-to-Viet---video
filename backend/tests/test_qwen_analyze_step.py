import json
import os
import unittest
from unittest.mock import patch

from ai_dubbing_worker.models import Segment
from ai_dubbing_worker.steps.qwen_analyze import analyze_segments_with_qwen


class QwenAnalyzeStepTest(unittest.TestCase):
    def test_analyze_segments_with_qwen_maps_translation_and_proper_names(self) -> None:
        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, traceback):
                return False

            def read(self):
                return json.dumps(
                    {
                        "choices": [
                            {
                                "message": {
                                    "content": json.dumps(
                                        {
                                            "segments": [
                                                {
                                                    "id": 1,
                                                    "translated_text": "Doraemon đang tới.",
                                                    "proper_names": "Doraemon",
                                                }
                                            ]
                                        },
                                        ensure_ascii=False,
                                    )
                                }
                            }
                        ]
                    },
                    ensure_ascii=False,
                ).encode("utf-8")

        with patch("urllib.request.urlopen", return_value=FakeResponse()):
            result = analyze_segments_with_qwen(
                [Segment(id=1, start=0.0, end=1.0, source_text="哆啦A梦来了")],
                api_key="test-key",
            )

        self.assertEqual(result[0].translated_text, "Doraemon đang tới.")
        self.assertEqual(result[0].proper_names, "Doraemon")

    def test_analyze_segments_with_qwen_reports_missing_api_key(self) -> None:
        old_key = os.environ.pop("DASHSCOPE_API_KEY", None)
        try:
            with self.assertRaisesRegex(RuntimeError, "DASHSCOPE_API_KEY is not set"):
                analyze_segments_with_qwen(
                    [Segment(id=1, start=0.0, end=1.0, source_text="你好")]
                )
        finally:
            if old_key is not None:
                os.environ["DASHSCOPE_API_KEY"] = old_key


if __name__ == "__main__":
    unittest.main()
