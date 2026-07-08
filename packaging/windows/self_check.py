from __future__ import annotations

import argparse
import importlib
import json
import os
import subprocess
import sys
from pathlib import Path


REQUIRED_IMPORTS = (
    "PySide6",
    "faster_whisper",
    "kokoro_vietnamese",
    "deep_translator",
    "paddleocr",
    "cv2",
    "torch",
)


def run_checks(install_dir: Path) -> dict[str, object]:
    checks: dict[str, object] = {}
    for executable in ("ffmpeg.exe", "ffprobe.exe"):
        path = install_dir / "bin" / executable
        try:
            result = subprocess.run(
                [str(path), "-version"],
                capture_output=True,
                text=True,
                timeout=20,
            )
            checks[executable] = result.returncode == 0
        except (OSError, subprocess.SubprocessError):
            checks[executable] = False

    for module_name in REQUIRED_IMPORTS:
        try:
            importlib.import_module(module_name)
            checks[f"import:{module_name}"] = True
        except Exception as exc:
            checks[f"import:{module_name}"] = str(exc)

    required_assets = (
        "Kokoro-Vietnamese-main",
        "tools/Retrieval-based-Voice-Conversion-WebUI",
        "RVC/v1.pth",
        "RVC/v1.index",
        "RVC/v2.pth",
        "RVC/v2.index",
    )
    for relative in required_assets:
        checks[f"asset:{relative}"] = (install_dir / relative).exists()

    try:
        import torch

        checks["torch:cpu"] = bool(torch.ones(1).sum().item() == 1)
        checks["torch:cuda"] = bool(torch.cuda.is_available())
        checks["torch:cuda_version"] = torch.version.cuda
    except Exception as exc:
        checks["torch:cpu"] = str(exc)
        checks["torch:cuda"] = False
    return checks


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check an installed Trung Việt ViDep runtime.")
    parser.add_argument(
        "--install-dir",
        type=Path,
        default=Path(os.environ.get("AI_DUBBING_PROJECT_ROOT", Path.cwd())),
    )
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    checks = run_checks(args.install_dir.resolve())
    failed = [
        name
        for name, value in checks.items()
        if name != "torch:cuda" and name != "torch:cuda_version" and value is not True
    ]
    payload = {"ok": not failed, "failed": failed, "checks": checks}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for name, value in checks.items():
            print(f"{name}: {value}")
    if failed:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
