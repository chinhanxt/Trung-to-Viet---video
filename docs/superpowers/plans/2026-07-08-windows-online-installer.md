# Windows Online Installer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build one unsigned, per-user Windows `Setup.exe` that provisions the full Qt dubbing tool and installs a normal no-console launcher without creating shortcuts.

**Architecture:** Inno Setup embeds application and model payloads, a small C# launcher, `uv.exe`, and a PowerShell provisioner. Provisioning creates an isolated Python 3.11 runtime, installs a CUDA-capable dependency set that also supports CPU execution, downloads verified FFmpeg, and runs a Python self-check; a Windows GitHub Actions job is the authoritative native build.

**Tech Stack:** Inno Setup, PowerShell 5.1, C#/.NET launcher, uv, Python 3.11, PySide6, GitHub Actions.

---

### Task 1: Packaging manifest and validation

**Files:**
- Create: `packaging/windows/package-manifest.json`
- Create: `packaging/windows/validate_package.py`
- Create: `backend/tests/test_windows_packaging.py`

- [ ] Write failing tests that load the manifest and assert pinned Python/uv/FFmpeg values, SHA-256 format, required payload paths, no shortcut declaration, and no placeholder values.
- [ ] Run `PYTHONPATH=backend/src .venv/bin/python -m unittest backend/tests/test_windows_packaging.py -v`; confirm failure because packaging files do not exist.
- [ ] Add the manifest and validator. The validator must print every missing path and return non-zero, with `--allow-missing-local-assets` limited to source-only CI linting.
- [ ] Run the focused tests and validator source-only mode; confirm both pass.

### Task 2: Runtime provisioning and self-check

**Files:**
- Create: `packaging/windows/install-runtime.ps1`
- Create: `packaging/windows/self_check.py`
- Create: `packaging/windows/requirements-windows.txt`
- Test: `backend/tests/test_windows_packaging.py`

- [ ] Add failing source-contract tests asserting strict PowerShell error handling, per-install uv directories, CUDA PyTorch index use, verified FFmpeg download, log creation, and a non-zero self-check failure path.
- [ ] Run the focused tests and confirm the required contracts are absent.
- [ ] Implement idempotent provisioning: `uv python install 3.11`, create `runtime`, install pinned Windows requirements and the local Kokoro package, install CUDA PyTorch from `https://download.pytorch.org/whl/cu128`, extract FFmpeg, and call the self-check.
- [ ] Implement self-checks for Python, FFmpeg/FFprobe, required imports, packaged assets, CPU Torch, optional CUDA status, and `--json` output.
- [ ] Run focused tests and compile the Python self-check.

### Task 3: Native launcher and Inno Setup installer

**Files:**
- Create: `packaging/windows/Launcher.cs`
- Create: `packaging/windows/installer.iss`
- Create: `packaging/windows/HUONG_DAN_SU_DUNG.txt`
- Test: `backend/tests/test_windows_packaging.py`

- [ ] Add failing source-contract tests for `pythonw.exe`, installation-root environment variables, log-based launch errors, per-user install mode, no shortcut sections, provisioning invocation, uninstall registration, and post-install launch.
- [ ] Run focused tests and confirm failure.
- [ ] Implement the no-console launcher and Inno Setup definition targeting `%LOCALAPPDATA%\TrungVietViDep`.
- [ ] Add concise Vietnamese instructions covering SmartScreen, first-run download size/time, CPU/GPU selection, workflow, output location, logs, repair, and uninstall.
- [ ] Run focused tests and Inno source validation.

### Task 4: Reproducible Windows build

**Files:**
- Create: `packaging/windows/build.ps1`
- Create: `.github/workflows/build-windows-installer.yml`
- Modify: `.gitignore`
- Test: `backend/tests/test_windows_packaging.py`

- [ ] Add failing tests asserting the build script compiles C# with `/target:winexe`, pins/downloads uv, runs package validation, compiles Inno Setup, and emits installer plus SHA-256.
- [ ] Run focused tests and confirm failure.
- [ ] Implement `build.ps1` with fail-fast tool checks and a `-SourceOnly` validation mode usable on non-Windows hosts.
- [ ] Add a manually triggered Windows workflow that restores the optional private asset bundle, builds, validates installer metadata, and uploads `TrungVietViDep-Setup.exe` plus checksum.
- [ ] Ignore generated packaging work/output directories and rerun focused tests.

### Task 5: Documentation and full verification

**Files:**
- Modify: `PACKAGING.md`
- Modify: `README.md`

- [ ] Replace the old ZIP-only packaging path with exact local Windows and GitHub Actions build commands, asset-bundle layout, expected outputs, clean-Windows test procedure, and unsigned SmartScreen behavior.
- [ ] Run `PYTHONPATH=backend/src .venv/bin/python -m unittest discover -s backend/tests -v`.
- [ ] Run `.venv/bin/python -m compileall -q backend/src packaging/windows`.
- [ ] Run `.venv/bin/python packaging/windows/validate_package.py --allow-missing-local-assets`.
- [ ] Run `git diff --check` and inspect the final diff for secrets, machine paths, generated binaries, and unintended edits.

