from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


WINDOWS_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = WINDOWS_DIR.parents[1]
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def validate(allow_missing_local_assets: bool = False) -> list[str]:
    errors: list[str] = []
    manifest_path = WINDOWS_DIR / "package-manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"Cannot read {manifest_path}: {exc}"]

    if manifest.get("schema_version") != 1:
        errors.append("package-manifest.json must use schema_version 1")
    if manifest.get("python") != "3.11":
        errors.append("The supported Windows runtime must be Python 3.11")

    for component in ("uv", "ffmpeg"):
        item = manifest.get(component, {})
        if not str(item.get("url", "")).startswith("https://"):
            errors.append(f"{component}.url must use HTTPS")
        if not SHA256_RE.fullmatch(str(item.get("sha256", ""))):
            errors.append(f"{component}.sha256 must contain 64 lowercase hex characters")

    for relative in manifest.get("required_payload", []):
        if not (PROJECT_ROOT / relative).exists():
            errors.append(f"Missing required payload: {relative}")

    if not allow_missing_local_assets:
        for relative in manifest.get("required_local_assets", []):
            if not (PROJECT_ROOT / relative).exists():
                errors.append(f"Missing required local asset: {relative}")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate the Windows installer source payload.")
    parser.add_argument(
        "--allow-missing-local-assets",
        action="store_true",
        help="Validate tracked source only; a release build must not use this option.",
    )
    args = parser.parse_args(argv)
    errors = validate(allow_missing_local_assets=args.allow_missing_local_assets)
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print("Package source validation passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
