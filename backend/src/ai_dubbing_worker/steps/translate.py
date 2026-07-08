from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

from ai_dubbing_worker.models import Segment


def translate_segments_to_vietnamese(
    segments: list[Segment],
    cache_path: Path | None = None,
    provider: str = "google",
    source_language: str = "zh",
) -> list[Segment]:
    if not segments:
        return []
    if provider == "qwen":
        from ai_dubbing_worker.steps.qwen_analyze import analyze_segments_with_qwen

        return analyze_segments_with_qwen(segments, source_language=source_language)
    if provider != "google":
        raise RuntimeError(f"Unknown translation provider: {provider}")

    cache = _load_translation_cache(cache_path)
    missing_segments = [
        segment
        for segment in segments
        if not segment.translated_text
        and _translation_cache_key(segment.source_text, source_language) not in cache
    ]

    translator = None
    if missing_segments:
        try:
            from deep_translator import GoogleTranslator
        except ImportError as exc:
            raise RuntimeError(
                "deep-translator is not installed. Install deep-translator before translation."
            ) from exc
        translator = GoogleTranslator(source=_google_source_language(source_language), target="vi")

    translated: list[Segment] = []
    for segment in segments:
        cache_key = _translation_cache_key(segment.source_text, source_language)
        if segment.translated_text:
            text = segment.translated_text
        elif cache_key in cache:
            text = cache[cache_key]
        else:
            if translator is None:
                raise RuntimeError("Translation engine is not available for uncached text.")
            text = translator.translate(segment.source_text).strip()
            cache[cache_key] = text
        translated.append(replace(segment, translated_text=text))

    _write_translation_cache(cache_path, cache)
    return translated


def _google_source_language(source_language: str) -> str:
    return "zh-CN" if source_language == "zh" else source_language


def _translation_cache_key(source_text: str, source_language: str = "zh") -> str:
    return f"google-{_google_source_language(source_language)}-vi-v2:{source_text}"


def _load_translation_cache(cache_path: Path | None) -> dict[str, str]:
    if cache_path is None or not cache_path.exists():
        return {}
    try:
        raw = json.loads(cache_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Translation cache is corrupted: {cache_path}") from exc
    if not isinstance(raw, dict):
        raise RuntimeError(f"Translation cache must be a JSON object: {cache_path}")
    return {str(source): str(target) for source, target in raw.items()}


def _write_translation_cache(cache_path: Path | None, cache: dict[str, str]) -> None:
    if cache_path is None:
        return
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = cache_path.with_suffix(cache_path.suffix + ".tmp")
    tmp_path.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_path.replace(cache_path)
