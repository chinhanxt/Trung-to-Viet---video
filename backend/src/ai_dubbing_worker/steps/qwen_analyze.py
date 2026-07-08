from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import replace

from ai_dubbing_worker.models import Segment


DEFAULT_QWEN_BASE_URL = "https://dashscope-intl.aliyuncs.com/compatible-mode/v1"
DEFAULT_QWEN_MODEL = "qwen-plus"


def analyze_segments_with_qwen(
    segments: list[Segment],
    source_language: str = "zh",
    api_key: str | None = None,
    base_url: str | None = None,
    model: str | None = None,
    batch_size: int = 30,
) -> list[Segment]:
    if not segments:
        return []

    resolved_key = api_key or os.environ.get("DASHSCOPE_API_KEY")
    if not resolved_key:
        raise RuntimeError(
            "DASHSCOPE_API_KEY is not set. Add your Qwen/DashScope API key before using Qwen analysis."
        )

    analyzed: list[Segment] = []
    for offset in range(0, len(segments), batch_size):
        batch = segments[offset : offset + batch_size]
        analyzed.extend(
            _analyze_batch(
                batch=batch,
                source_language=source_language,
                api_key=resolved_key,
                base_url=base_url or os.environ.get("QWEN_BASE_URL") or DEFAULT_QWEN_BASE_URL,
                model=model or os.environ.get("QWEN_MODEL") or DEFAULT_QWEN_MODEL,
            )
        )
    return analyzed


def _analyze_batch(
    batch: list[Segment],
    source_language: str,
    api_key: str,
    base_url: str,
    model: str,
) -> list[Segment]:
    payload = {
        "model": model,
        "temperature": 0.1,
        "response_format": {"type": "json_object"},
        "messages": [
            {
                "role": "system",
                "content": (
                    f"Bạn là biên tập viên lồng tiếng {_source_language_label(source_language)} "
                    "sang tiếng Việt. "
                    "Hãy dịch sát nghĩa, tự nhiên, giữ ngữ cảnh hội thoại. "
                    "Phát hiện tên riêng/biệt danh/địa danh/tên nhân vật và trả tên riêng dạng tiếng Việt dễ đọc. "
                    "Không thêm văn phong cổ trang nếu câu gốc không có."
                ),
            },
            {
                "role": "user",
                "content": (
                    "Trả về JSON object đúng dạng "
                    '{"segments":[{"id":1,"translated_text":"...","proper_names":"..."}]}. '
                    "proper_names là chuỗi rỗng nếu không có tên riêng. Dữ liệu:\n"
                    + json.dumps(
                        [
                            {
                                "id": segment.id,
                                "start": segment.start,
                                "end": segment.end,
                                "source_text": segment.source_text,
                            }
                            for segment in batch
                        ],
                        ensure_ascii=False,
                    )
                ),
            },
        ],
    }
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            raw = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Qwen API failed: HTTP {exc.code}: {body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Qwen API connection failed: {exc.reason}") from exc

    content = raw["choices"][0]["message"]["content"]
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Qwen returned non-JSON content: {content[:500]}") from exc

    by_id = {int(item["id"]): item for item in parsed.get("segments", [])}
    output: list[Segment] = []
    for segment in batch:
        item = by_id.get(segment.id, {})
        output.append(
            replace(
                segment,
                translated_text=str(item.get("translated_text", segment.translated_text)).strip(),
                proper_names=str(item.get("proper_names", "")).strip(),
            )
        )
    return output


def _source_language_label(source_language: str) -> str:
    return {
        "zh": "tiếng Trung",
        "en": "tiếng Anh",
    }.get(source_language, f"ngôn ngữ mã {source_language}")
