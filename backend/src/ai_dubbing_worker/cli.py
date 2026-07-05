from __future__ import annotations

import argparse
import json
import shlex
from dataclasses import asdict
from pathlib import Path
import sys

from ai_dubbing_worker.config import AppConfig
from ai_dubbing_worker.pipeline import DubbingRequest, run_dry_pipeline, run_pipeline
from ai_dubbing_worker.steps.tts import KokoroTtsRequest, synthesize_with_kokoro


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Local AI dubbing worker")
    parser.add_argument("input_video", type=Path, nargs="?")
    parser.add_argument("--project-root", type=Path, default=Path.cwd())
    parser.add_argument("--output-folder", type=Path)
    parser.add_argument("--whisper-model", default="small")
    parser.add_argument("--rvc-voice", default="mien_nam_ke_chuyen")
    parser.add_argument("--enable-ocr", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--run", action="store_true", help="Run the real local dubbing pipeline.")
    parser.add_argument("--tts-smoke", action="store_true")
    parser.add_argument("--tts-text", default="Xin chào, đây là bài kiểm tra giọng đọc tiếng Việt bằng Kokoro.")
    parser.add_argument("--tts-output", type=Path)
    parser.add_argument("--tts-voice", default="diem_trinh")
    parser.add_argument("--tts-device", default="cpu", choices=["cpu", "cuda"])
    parser.add_argument("--asr-device", choices=["cpu", "cuda"])
    parser.add_argument("--asr-compute-type")
    parser.add_argument("--rvc-device")
    parser.add_argument(
        "--rvc-command",
        help=(
            "Local RVC command template. Supports {input}, {output}, {voice}, "
            "{model}, and {index} placeholders."
        ),
    )
    parser.add_argument("--rvc-model-path", type=Path)
    parser.add_argument("--rvc-index-path", type=Path)
    parser.add_argument("--rvc-webui-dir", type=Path)
    args = parser.parse_args(argv)

    config = AppConfig.from_project_root(args.project_root)
    output_folder = args.output_folder or config.paths.output_dir

    if args.tts_smoke:
        result = synthesize_with_kokoro(
            KokoroTtsRequest(
                text=args.tts_text,
                output_path=args.tts_output or config.paths.output_dir / "kokoro_smoke.wav",
                voice=args.tts_voice,
                device=args.tts_device,
            )
        )
        print(json.dumps(_result_to_json(result), ensure_ascii=False, indent=2))
        return 0

    if not args.dry_run and not args.run:
        parser.error("Pass --dry-run, --run, or --tts-smoke.")
    if args.input_video is None:
        parser.error("input_video is required for --dry-run or --run.")

    request = DubbingRequest(
        input_video=args.input_video,
        whisper_model=args.whisper_model,
        rvc_voice=args.rvc_voice,
        enable_ocr=args.enable_ocr,
        output_folder=output_folder,
        tts_voice=args.tts_voice,
        tts_device=args.tts_device,
        asr_device=args.asr_device or args.tts_device,
        asr_compute_type=args.asr_compute_type
        or default_asr_compute_type(args.asr_device or args.tts_device),
        rvc_device=args.rvc_device or _rvc_device_from_tts_device(args.tts_device),
        rvc_command_template=(
            shlex.split(args.rvc_command)
            if args.rvc_command
            else default_rvc_command_template(
                config.paths.project_root,
                rvc_webui_dir=args.rvc_webui_dir,
            )
        ),
        rvc_model_path=args.rvc_model_path,
        rvc_index_path=args.rvc_index_path,
    )
    result = run_pipeline(request, config=config) if args.run else run_dry_pipeline(request, config=config)
    print(json.dumps(_result_to_json(result), ensure_ascii=False, indent=2))
    return 0


def _result_to_json(result: object) -> dict[str, object]:
    data = asdict(result)
    return {
        key: str(value) if isinstance(value, Path) else value
        for key, value in data.items()
    }


def default_rvc_command_template(
    project_root: Path,
    python_bin: Path | None = None,
    rvc_webui_dir: Path | None = None,
) -> list[str]:
    python = python_bin or Path(sys.executable)
    webui_dir = rvc_webui_dir or project_root / "tools" / "Retrieval-based-Voice-Conversion-WebUI"
    return [
        str(python),
        str(project_root / "tools" / "rvc_webui_infer.py"),
        "--rvc-webui-dir",
        str(webui_dir),
        "--input",
        "{input}",
        "--output",
        "{output}",
        "--model",
        "{model}",
        "--index",
        "{index}",
        "--device",
        "{device}",
    ]


def _rvc_device_from_tts_device(device: str) -> str:
    return "cuda:0" if device == "cuda" else "cpu"


def default_asr_compute_type(device: str) -> str:
    return "int8_float16" if device == "cuda" else "int8"
