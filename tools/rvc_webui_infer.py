from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run RVC WebUI myinfer.py in fail-fast mode.")
    parser.add_argument("--rvc-webui-dir", type=Path, required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--index", type=Path)
    parser.add_argument("--f0-up-key", type=int, default=0)
    parser.add_argument("--f0-method", default="rmvpe")
    parser.add_argument("--index-rate", type=float, default=0.75)
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--is-half", action="store_true")
    args = parser.parse_args(argv)

    command = build_infer_cli_command(
        rvc_webui_dir=args.rvc_webui_dir,
        input_audio=args.input,
        output_audio=args.output,
        model_path=args.model,
        index_path=args.index,
        f0_up_key=args.f0_up_key,
        f0_method=args.f0_method,
        index_rate=args.index_rate,
        device=args.device,
        is_half=args.is_half,
    )
    subprocess.run(command, cwd=args.rvc_webui_dir, check=True)
    if not args.output.exists():
        raise RuntimeError(f"RVC WebUI did not create output audio: {args.output}")
    return 0


def build_infer_cli_command(
    rvc_webui_dir: Path,
    input_audio: Path,
    output_audio: Path,
    model_path: Path,
    index_path: Path | None,
    f0_up_key: int,
    f0_method: str,
    index_rate: float,
    device: str,
    is_half: bool,
) -> list[str]:
    rvc_webui_dir = rvc_webui_dir.resolve()
    input_audio = input_audio.resolve()
    output_audio = output_audio.resolve()
    model_path = model_path.resolve()
    index_path = None if index_path is None else index_path.resolve()
    infer_cli = rvc_webui_dir / "tools" / "infer_cli.py"
    if not infer_cli.exists():
        raise FileNotFoundError(
            f"RVC WebUI engine not found: expected {infer_cli}. "
            "Clone RVC-Project/Retrieval-based-Voice-Conversion-WebUI into tools/ "
            "or pass --rvc-command to a working local RVC inference command."
        )
    if not model_path.exists():
        raise FileNotFoundError(model_path)
    if index_path is not None and not index_path.exists():
        raise FileNotFoundError(index_path)

    _ensure_model_in_weight_root(rvc_webui_dir, model_path)

    return [
        sys.executable,
        str(infer_cli),
        "--f0up_key",
        str(f0_up_key),
        "--input_path",
        str(input_audio),
        "--index_path",
        "" if index_path is None else str(index_path),
        "--f0method",
        f0_method,
        "--opt_path",
        str(output_audio),
        "--model_name",
        model_path.name,
        "--index_rate",
        str(index_rate),
        "--device",
        device,
        "--is_half",
        str(is_half),
    ]


def _ensure_model_in_weight_root(rvc_webui_dir: Path, model_path: Path) -> None:
    weight_root = rvc_webui_dir / "assets" / "weights"
    weight_root.mkdir(parents=True, exist_ok=True)
    target = weight_root / model_path.name
    if target.exists():
        return
    try:
        target.symlink_to(model_path.resolve())
    except OSError:
        import shutil

        shutil.copyfile(model_path, target)


if __name__ == "__main__":
    raise SystemExit(main())
