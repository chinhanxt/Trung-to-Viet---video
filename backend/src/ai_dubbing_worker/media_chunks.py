from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ChunkPlan:
    index: int
    start: float
    end: float

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)


def build_chunk_plan(total_duration_seconds: float, chunk_seconds: int) -> list[ChunkPlan]:
    if total_duration_seconds <= 0:
        raise RuntimeError("Không đọc được thời lượng video.")
    if chunk_seconds <= 0:
        raise ValueError("chunk_seconds must be greater than zero.")

    chunks: list[ChunkPlan] = []
    cursor = 0.0
    index = 1
    while cursor < total_duration_seconds:
        end = min(total_duration_seconds, cursor + chunk_seconds)
        chunks.append(ChunkPlan(index=index, start=cursor, end=end))
        cursor = end
        index += 1
    return chunks


def probe_media_duration(input_video: Path, ffprobe_path: Path | None = None) -> float:
    ffprobe = _resolve_executable("ffprobe", ffprobe_path)
    command = [
        str(ffprobe),
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(input_video),
    ]
    try:
        completed = subprocess.run(command, check=True, capture_output=True, text=True)
    except subprocess.CalledProcessError as exc:
        stderr = exc.stderr.strip()
        raise RuntimeError(f"FFprobe command failed: {stderr}") from exc
    try:
        return float(completed.stdout.strip())
    except ValueError as exc:
        raise RuntimeError("Không đọc được thời lượng video từ FFprobe.") from exc


def split_video_into_chunks(
    input_video: Path,
    chunks: list[ChunkPlan],
    output_dir: Path,
    ffmpeg_path: Path | None = None,
) -> list[Path]:
    ffmpeg = _resolve_executable("ffmpeg", ffmpeg_path)
    output_dir.mkdir(parents=True, exist_ok=True)
    output_paths: list[Path] = []
    for chunk in chunks:
        output_path = output_dir / f"chunk_{chunk.index:04d}.mp4"
        command = [
            str(ffmpeg),
            "-y",
            "-ss",
            f"{chunk.start:.3f}",
            "-i",
            str(input_video),
            "-t",
            f"{chunk.duration:.3f}",
            "-map",
            "0",
            "-c",
            "copy",
            "-avoid_negative_ts",
            "make_zero",
            str(output_path),
        ]
        _run(command)
        output_paths.append(output_path)
    return output_paths


def concat_videos(
    input_videos: list[Path],
    output_video: Path,
    ffmpeg_path: Path | None = None,
) -> Path:
    if not input_videos:
        raise RuntimeError("Không có đoạn video nào để ghép.")
    ffmpeg = _resolve_executable("ffmpeg", ffmpeg_path)
    output_video.parent.mkdir(parents=True, exist_ok=True)
    list_path = output_video.parent / f"{output_video.stem}_concat.txt"
    list_path.write_text(
        "\n".join(f"file '{_concat_path(path)}'" for path in input_videos),
        encoding="utf-8",
    )
    command = [
        str(ffmpeg),
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(list_path),
        "-c",
        "copy",
        str(output_video),
    ]
    _run(command)
    return output_video


def _concat_path(path: Path) -> str:
    return str(path.resolve()).replace("'", "'\\''")


def _resolve_executable(name: str, explicit_path: Path | None) -> Path:
    if explicit_path is not None:
        if not explicit_path.exists():
            raise FileNotFoundError(explicit_path)
        return explicit_path

    resolved = shutil.which(name)
    if resolved is None:
        raise FileNotFoundError(f"{name} was not found on PATH.")
    return Path(resolved)


def _run(command: list[str]) -> None:
    try:
        subprocess.run(command, check=True, capture_output=True, text=True)
    except subprocess.CalledProcessError as exc:
        stderr = exc.stderr.strip()
        raise RuntimeError(f"FFmpeg command failed: {stderr}") from exc
