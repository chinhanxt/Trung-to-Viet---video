from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
WINDOWS = ROOT / "packaging" / "windows"


class WindowsPackagingTest(unittest.TestCase):
    def test_manifest_pins_runtime_and_required_payload(self) -> None:
        manifest = json.loads((WINDOWS / "package-manifest.json").read_text(encoding="utf-8"))

        self.assertEqual(manifest["schema_version"], 1)
        self.assertEqual(manifest["python"], "3.11")
        self.assertRegex(manifest["uv"]["version"], r"^\d+\.\d+\.\d+$")
        self.assertRegex(manifest["ffmpeg"]["sha256"], r"^[0-9a-f]{64}$")
        self.assertTrue(manifest["ffmpeg"]["url"].startswith("https://"))
        self.assertIn("backend/src", manifest["required_payload"])
        self.assertIn("Kokoro-Vietnamese-main", manifest["required_local_assets"])
        self.assertIn("RVC/v1.pth", manifest["required_local_assets"])

    def test_validator_accepts_source_checkout_without_private_assets(self) -> None:
        result = subprocess.run(
            [
                sys.executable,
                str(WINDOWS / "validate_package.py"),
                "--allow-missing-local-assets",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Package source validation passed", result.stdout)

    def test_provisioner_is_fail_fast_verified_and_install_local(self) -> None:
        source = (WINDOWS / "install-runtime.ps1").read_text(encoding="utf-8")

        self.assertIn("$ErrorActionPreference = \"Stop\"", source)
        self.assertIn("Start-Transcript", source)
        self.assertIn("Get-FileHash", source)
        self.assertIn("UV_PYTHON_INSTALL_DIR", source)
        self.assertIn("download.pytorch.org/whl/cu128", source)
        self.assertIn("requirements-windows.txt", source)
        self.assertIn("requirements-py311.txt", source)
        self.assertIn("self_check.py", source)
        self.assertIn("exit $LASTEXITCODE", source)

    def test_self_check_reports_required_components(self) -> None:
        source = (WINDOWS / "self_check.py").read_text(encoding="utf-8")

        for required in (
            "ffmpeg.exe",
            "ffprobe.exe",
            "PySide6",
            "faster_whisper",
            "kokoro_vietnamese",
            "deep_translator",
            "paddleocr",
            "torch.cuda.is_available",
        ):
            self.assertIn(required, source)
        self.assertIn("return 1", source)

    def test_launcher_starts_bundled_python_without_a_console(self) -> None:
        source = (WINDOWS / "Launcher.cs").read_text(encoding="utf-8")

        self.assertIn(r'runtime\\Scripts\\pythonw.exe', source)
        self.assertIn("AI_DUBBING_PROJECT_ROOT", source)
        self.assertIn("PYTHONPATH", source)
        self.assertIn("UseShellExecute = false", source)
        self.assertIn("CreateNoWindow = true", source)
        self.assertIn("launcher.log", source)

    def test_inno_installer_is_per_user_without_shortcuts(self) -> None:
        source = (WINDOWS / "installer.iss").read_text(encoding="utf-8")

        self.assertIn("PrivilegesRequired=lowest", source)
        self.assertIn(r"DefaultDirName={localappdata}\TrungVietViDep", source)
        self.assertNotIn("[Icons]", source)
        self.assertIn("install-runtime.ps1", source)
        self.assertIn("TrungVietViDep.exe", source)
        self.assertIn("postinstall", source)
        self.assertIn("Uninstallable=yes", source)

    def test_customer_guide_covers_trial_setup_and_operation(self) -> None:
        guide = (WINDOWS / "HUONG_DAN_SU_DUNG.txt").read_text(encoding="utf-8")

        for phrase in ("SmartScreen", "CPU", "GPU", "Phân tích", "Render", "setup.log"):
            self.assertIn(phrase, guide)

    def test_build_script_creates_native_installer_and_checksum(self) -> None:
        source = (WINDOWS / "build.ps1").read_text(encoding="utf-8")

        for required in (
            "/target:winexe",
            "validate_package.py",
            "Get-FileHash",
            "uv-x86_64-pc-windows-msvc.zip",
            "ISCC.exe",
            "TrungVietViDep-Setup.exe.sha256",
        ):
            self.assertIn(required, source)

    def test_windows_workflow_builds_and_publishes_single_installer(self) -> None:
        source = (ROOT / ".github" / "workflows" / "build-windows-installer.yml").read_text(
            encoding="utf-8"
        )

        self.assertIn("windows-2022", source)
        self.assertIn("workflow_dispatch", source)
        self.assertIn("WINDOWS_ASSET_BUNDLE_URL", source)
        self.assertIn("packaging/windows/build.ps1", source)
        self.assertIn("TrungVietViDep-Setup.exe", source)
        self.assertIn("actions/upload-artifact@", source)


if __name__ == "__main__":
    unittest.main()
