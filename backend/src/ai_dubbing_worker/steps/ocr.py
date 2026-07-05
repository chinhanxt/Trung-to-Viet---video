from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

from ai_dubbing_worker.models import Segment


@dataclass(frozen=True)
class OcrRequest:
    input_video: Path
    segments: list[Segment]
    language: str = "ch"
    subtitle_crop_top_ratio: float = 0.55
    min_confidence: float = 0.5


def extract_hardsub_segments(request: OcrRequest) -> list[Segment]:
    try:
        import cv2
    except ImportError as exc:
        raise RuntimeError("OpenCV is not installed. Install opencv-python for OCR.") from exc

    try:
        from paddleocr import PaddleOCR
    except ImportError as exc:
        raise RuntimeError("PaddleOCR is not installed. Install paddleocr to enable OCR.") from exc

    capture = cv2.VideoCapture(str(request.input_video))
    if not capture.isOpened():
        raise RuntimeError(f"Cannot open video for OCR: {request.input_video}")

    ocr = PaddleOCR(
        lang=request.language,
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
        enable_mkldnn=False,
    )
    results: list[Segment] = []
    try:
        for segment in request.segments:
            midpoint_ms = ((segment.start + segment.end) / 2) * 1000
            capture.set(cv2.CAP_PROP_POS_MSEC, midpoint_ms)
            ok, frame = capture.read()
            if not ok:
                raise RuntimeError(f"Cannot read OCR frame at {midpoint_ms:.0f} ms.")

            cropped = _crop_subtitle_region(frame, request.subtitle_crop_top_ratio)
            text = _read_ocr_text(_run_paddle_ocr(ocr, cropped), request.min_confidence)
            if text:
                results.append(replace(segment, source_text=text))
    finally:
        capture.release()

    return results


def merge_ocr_with_asr(asr_segments: list[Segment], ocr_segments: list[Segment]) -> list[Segment]:
    ocr_by_id = {segment.id: segment for segment in ocr_segments if segment.source_text.strip()}
    return [ocr_by_id.get(segment.id, segment) for segment in asr_segments]


def _crop_subtitle_region(frame, top_ratio: float):
    if not 0 <= top_ratio < 1:
        raise ValueError("subtitle_crop_top_ratio must be in the range [0, 1).")
    try:
        height = frame.shape[0]
        return frame[int(height * top_ratio) :, :]
    except AttributeError:
        return frame


def _read_ocr_text(raw_result, min_confidence: float) -> str:
    texts: list[str] = []
    for line in _iter_ocr_lines(raw_result):
        try:
            text = str(line[1][0]).strip()
            confidence = float(line[1][1])
        except (IndexError, TypeError, ValueError):
            continue
        if text and confidence >= min_confidence:
            texts.append(text)
    return " ".join(texts).strip()


def _run_paddle_ocr(ocr, image):
    try:
        return ocr.ocr(image, cls=True)
    except TypeError as exc:
        if "unexpected keyword argument 'cls'" not in str(exc):
            raise
        return ocr.ocr(image)


def _iter_ocr_lines(raw_result):
    for block in raw_result or []:
        if _looks_like_ocr_line(block):
            yield block
            continue
        for line in block or []:
            if _looks_like_ocr_line(line):
                yield line


def _looks_like_ocr_line(value) -> bool:
    return (
        isinstance(value, (list, tuple))
        and len(value) >= 2
        and isinstance(value[1], (list, tuple))
        and len(value[1]) >= 2
    )
