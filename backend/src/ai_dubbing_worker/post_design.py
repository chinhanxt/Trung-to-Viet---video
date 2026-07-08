from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class DesignRect:
    x: int
    y: int
    width: int
    height: int


@dataclass
class PostText:
    text: str
    rect: DesignRect
    font_size: int = 24
    color: str = "white"


@dataclass
class PostDesign:
    blur_rects: list[DesignRect] = field(default_factory=list)
    texts: list[PostText] = field(default_factory=list)
    mask_style: str = "blur"
    mask_color: str = "0x000000"
    mask_alpha: float = 0.62
    blur_style: str = "blur"
    blur_color: str = "0x000000"
    blur_alpha: float = 0.55



def _scale_rect(rect: DesignRect, canvas_size: tuple[int, int], video_size: tuple[int, int]) -> DesignRect:
    canvas_w, canvas_h = canvas_size
    video_w, video_h = video_size
    canvas_w = max(1, canvas_w)
    canvas_h = max(1, canvas_h)
    width = max(1, int(rect.width * video_w / canvas_w))
    height = max(1, int(rect.height * video_h / canvas_h))
    x = max(0, min(video_w - width, int(rect.x * video_w / canvas_w)))
    y = max(0, min(video_h - height, int(rect.y * video_h / canvas_h)))
    return DesignRect(x=x, y=y, width=width, height=height)


def _escape_drawtext(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace(":", "\\:")
        .replace("%", "\\%")
        .replace("'", "\\'")
        .replace("\n", "\\n")
    )


def build_extra_blur_filters(
    *,
    design: PostDesign,
    input_stream: str,
    canvas_size: tuple[int, int],
    video_size: tuple[int, int],
) -> tuple[list[str], str]:
    filters: list[str] = []
    last_stream = input_stream
    for index, rect in enumerate(design.blur_rects):
        scaled = _scale_rect(rect, canvas_size, video_size)
        crop_label = f"blur_extra_{index}"
        output_label = f"v_blur_extra_{index}"
        
        style = design.blur_style
        color = design.blur_color
        alpha = design.blur_alpha
        
        if style == "solid":
            # Solid color (no boxblur)
            filter_chain = (
                f"[crop_extra_{index}]crop=w={scaled.width}:h={scaled.height}:x={scaled.x}:y={scaled.y},"
                f"drawbox=color={color}@{alpha}:t=fill[{crop_label}]"
            )
        elif style == "mosaic":
            # Pixelate using scale filters (nearest neighbor)
            filter_chain = (
                f"[crop_extra_{index}]crop=w={scaled.width}:h={scaled.height}:x={scaled.x}:y={scaled.y},"
                f"scale=w='max(4,iw/16)':h='max(4,ih/16)',scale=w={scaled.width}:h={scaled.height}:flags=neighbor,"
                f"drawbox=color={color}@{alpha}:t=fill[{crop_label}]"
            )
        else: # "blur"
            radius = max(8, min(36, scaled.width // 5, scaled.height // 3))
            filter_chain = (
                f"[crop_extra_{index}]crop=w={scaled.width}:h={scaled.height}:x={scaled.x}:y={scaled.y},"
                f"boxblur={radius}:12,drawbox=color={color}@{alpha}:t=fill[{crop_label}]"
            )

        filters.append(
            f"[{last_stream}]split[base_extra_{index}][crop_extra_{index}];"
            f"{filter_chain};"
            f"[base_extra_{index}][{crop_label}]overlay=x={scaled.x}:y={scaled.y}[{output_label}]"
        )
        last_stream = output_label
    return filters, last_stream


def build_text_filters(
    *,
    design: PostDesign,
    input_stream: str,
    canvas_size: tuple[int, int],
    video_size: tuple[int, int],
) -> tuple[list[str], str]:
    filters: list[str] = []
    last_stream = input_stream
    for index, item in enumerate(design.texts):
        text = item.text.strip()
        if not text:
            continue
        scaled = _scale_rect(item.rect, canvas_size, video_size)
        canvas_w, _canvas_h = canvas_size
        video_w, _video_h = video_size
        font_size = max(8, int(item.font_size * video_w / max(1, canvas_w)))
        output_label = f"v_text_{index}"
        escaped = _escape_drawtext(text)
        filters.append(
            f"[{last_stream}]drawtext=text='{escaped}':"
            f"x={scaled.x}:y={scaled.y}:"
            f"fontsize={font_size}:fontcolor={item.color}:"
            f"box=0:borderw=2:bordercolor=black@0.85[{output_label}]"
        )
        last_stream = output_label
    return filters, last_stream
