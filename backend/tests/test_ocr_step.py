import sys
import tempfile
import types
import unittest
from pathlib import Path

from ai_dubbing_worker.models import Segment
from ai_dubbing_worker.steps.ocr import OcrRequest, extract_hardsub_segments


class OcrStepTest(unittest.TestCase):
    def test_extract_hardsub_segments_uses_paddleocr_on_segment_midpoints(self) -> None:
        class FakeCapture:
            def __init__(self, path):
                self.path = path
                self.positions = []

            def isOpened(self):
                return True

            def set(self, prop, value):
                self.positions.append((prop, value))

            def read(self):
                return True, [["frame"]]

            def release(self):
                pass

        class FakePaddleOCR:
            def __init__(self, **kwargs):
                self.kwargs = kwargs

            def ocr(self, image, cls):
                return [[[[0, 0], [1, 1]], ("你好", 0.97)]]

        fake_capture = FakeCapture
        fake_cv2 = types.SimpleNamespace(
            CAP_PROP_POS_MSEC=0,
            VideoCapture=lambda path: fake_capture(path),
        )
        fake_paddleocr = types.SimpleNamespace(PaddleOCR=FakePaddleOCR)
        old_cv2 = sys.modules.get("cv2")
        old_paddleocr = sys.modules.get("paddleocr")
        sys.modules["cv2"] = fake_cv2
        sys.modules["paddleocr"] = fake_paddleocr

        try:
            with tempfile.TemporaryDirectory() as raw_tmp:
                video = Path(raw_tmp) / "input.mp4"
                video.write_bytes(b"video")
                result = extract_hardsub_segments(
                    OcrRequest(
                        input_video=video,
                        segments=[Segment(id=1, start=1.0, end=3.0, source_text="ASR")],
                    )
                )
        finally:
            _restore_module("cv2", old_cv2)
            _restore_module("paddleocr", old_paddleocr)

        self.assertEqual(
            result,
            [Segment(id=1, start=1.0, end=3.0, source_text="你好")],
        )

    def test_extract_hardsub_segments_reports_missing_paddleocr_immediately(self) -> None:
        old_paddleocr = sys.modules.get("paddleocr")
        sys.modules["paddleocr"] = None
        try:
            with self.assertRaisesRegex(RuntimeError, "PaddleOCR is not installed"):
                extract_hardsub_segments(
                    OcrRequest(
                        input_video=Path("input.mp4"),
                        segments=[Segment(id=1, start=0.0, end=1.0, source_text="ASR")],
                    )
                )
        finally:
            _restore_module("paddleocr", old_paddleocr)

    def test_extract_hardsub_segments_supports_paddleocr_without_cls_argument(self) -> None:
        class FakeCapture:
            def isOpened(self):
                return True

            def set(self, prop, value):
                pass

            def read(self):
                return True, [["frame"]]

            def release(self):
                pass

        class FakePaddleOCR:
            def __init__(self, **kwargs):
                pass

            def ocr(self, image, **kwargs):
                if "cls" in kwargs:
                    raise TypeError("PaddleOCR.predict() got an unexpected keyword argument 'cls'")
                return [[[[0, 0], [1, 1]], ("字幕", 0.95)]]

        fake_cv2 = types.SimpleNamespace(
            CAP_PROP_POS_MSEC=0,
            VideoCapture=lambda path: FakeCapture(),
        )
        fake_paddleocr = types.SimpleNamespace(PaddleOCR=FakePaddleOCR)
        old_cv2 = sys.modules.get("cv2")
        old_paddleocr = sys.modules.get("paddleocr")
        sys.modules["cv2"] = fake_cv2
        sys.modules["paddleocr"] = fake_paddleocr

        try:
            with tempfile.TemporaryDirectory() as raw_tmp:
                video = Path(raw_tmp) / "input.mp4"
                video.write_bytes(b"video")
                result = extract_hardsub_segments(
                    OcrRequest(
                        input_video=video,
                        segments=[Segment(id=1, start=1.0, end=3.0, source_text="ASR")],
                    )
                )
        finally:
            _restore_module("cv2", old_cv2)
            _restore_module("paddleocr", old_paddleocr)

        self.assertEqual(result[0].source_text, "字幕")


def _restore_module(name, previous):
    if previous is None:
        sys.modules.pop(name, None)
    else:
        sys.modules[name] = previous


if __name__ == "__main__":
    unittest.main()
