from __future__ import annotations

import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from ai_dubbing_worker.cli import default_asr_compute_type, default_rvc_command_template
from ai_dubbing_worker.models import Segment
from ai_dubbing_worker.pipeline import DubbingRequest


TimeField = Literal["start", "end"]


@dataclass(frozen=True)
class VoiceOption:
    value: str
    label: str


@dataclass(frozen=True)
class GuiOptions:
    input_video: Path
    output_folder: Path
    whisper_model: str
    rvc_voice: str
    tts_voice: str
    device: str
    source_language: str = "zh"
    enable_ocr: bool = False
    force_long_video: bool = False
    keep_source_audio: bool = False
    auto_silence: bool = False
    auto_ducking: bool = False
    duck_background_volume: float = 0.2
    duck_voice_volume: float = 1.0
    rvc_command: str = ""


VOICE_OPTIONS = [
    VoiceOption("diem_trinh", "Diễm Trinh"),
    VoiceOption("hung_thinh", "Hưng Thịnh"),
    VoiceOption("mai_linh", "Mai Linh"),
    VoiceOption("mai_loan", "Mai Loan"),
    VoiceOption("manh_dung", "Mạnh Dũng"),
    VoiceOption("my_yen", "Mỹ Yến"),
    VoiceOption("ngoc_huyen", "Ngọc Huyền"),
    VoiceOption("phat_tai", "Phát Tài"),
    VoiceOption("thanh_dat", "Thành Đạt"),
    VoiceOption("thuc_trinh", "Thục Trinh"),
    VoiceOption("tuan_ngoc", "Tuấn Ngọc"),
    VoiceOption("storyvert", "Storyvert"),
    VoiceOption("duc_an", "Đức An"),
    VoiceOption("duc_duy", "Đức Duy"),
]

RVC_OPTIONS = [
    VoiceOption("none", "Bình thường"),
    VoiceOption("v1", "Phong cách 1"),
    VoiceOption("v2", "Phong cách 2"),
]

WHISPER_MODELS = ["tiny", "small", "medium", "large-v3"]
SOURCE_LANGUAGE_OPTIONS = [
    VoiceOption("zh", "Tiếng Trung"),
    VoiceOption("en", "Tiếng Anh"),
    VoiceOption("auto", "Tự động"),
]
DEVICES = ["cpu", "cuda"]


def build_dubbing_request(options: GuiOptions, project_root: Path) -> DubbingRequest:
    device = options.device.strip().lower() or "cpu"
    rvc_template = (
        shlex.split(options.rvc_command)
        if options.rvc_command.strip()
        else default_rvc_command_template(project_root)
    )
    return DubbingRequest(
        input_video=options.input_video,
        whisper_model=options.whisper_model,
        source_language=options.source_language,
        rvc_voice=options.rvc_voice,
        enable_ocr=options.enable_ocr,
        output_folder=options.output_folder,
        force_long_video=options.force_long_video,
        tts_voice=options.tts_voice,
        tts_device=device,
        asr_device=device,
        asr_compute_type=default_asr_compute_type(device),
        rvc_device="cuda:0" if device == "cuda" else "cpu",
        rvc_command_template=rvc_template,
        keep_source_audio=options.keep_source_audio,
        auto_silence=options.auto_silence,
        auto_ducking=options.auto_ducking,
        duck_background_volume=options.duck_background_volume,
        duck_voice_volume=options.duck_voice_volume,
    )


def split_text_near_middle(text: str) -> tuple[str, str]:
    clean = text.strip()
    if not clean:
        return "", ""
    middle = len(clean) // 2
    right_space = clean.find(" ", middle)
    left_space = clean.rfind(" ", 0, middle + 1)
    split_at = middle
    if left_space > 0 and right_space > 0:
        split_at = left_space if middle - left_space <= right_space - middle else right_space
    elif left_space > 0:
        split_at = left_space
    elif right_space > 0:
        split_at = right_space
    return clean[:split_at].strip(), clean[split_at:].strip()


def join_segment_text(first: str, second: str) -> str:
    return " ".join(part.strip() for part in (first, second) if part.strip())


def join_proper_names(first: str | None, second: str | None) -> str:
    names = []
    for value in (first or "", second or ""):
        for item in value.replace("\n", ",").split(","):
            name = item.strip()
            if name and name not in names:
                names.append(name)
    return ", ".join(names)


def update_segment_time(
    segments: list[Segment],
    segment_id: int,
    field: TimeField,
    value: float,
) -> list[Segment]:
    index = next((position for position, item in enumerate(segments) if item.id == segment_id), -1)
    if index < 0:
        return segments
    if value != value:
        return segments

    previous_end = segments[index - 1].end if index > 0 else 0.0
    next_start = segments[index + 1].start if index < len(segments) - 1 else float("inf")
    segment = segments[index]
    minimum_duration = 0.05
    start = segment.start
    end = segment.end

    if field == "start":
        max_start = min(end - minimum_duration, next_start - minimum_duration)
        start = clamp(value, previous_end, max_start)
    else:
        min_end = max(start + minimum_duration, previous_end + minimum_duration)
        end = clamp(value, min_end, next_start)

    return [
        Segment(
            id=item.id,
            start=start if item.id == segment_id else item.start,
            end=end if item.id == segment_id else item.end,
            source_text=item.source_text,
            translated_text=item.translated_text,
            extra_duration=item.extra_duration,
            proper_names=item.proper_names,
        )
        for item in segments
    ]


def clamp(value: float, minimum: float, maximum: float) -> float:
    if maximum < minimum:
        return minimum
    return min(maximum, max(minimum, value))


def round_time(value: float) -> float:
    return round(value * 100) / 100
