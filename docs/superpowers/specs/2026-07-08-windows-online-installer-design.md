# Windows Online Installer Design

## Goal

Produce one unsigned `TrungVietViDep-Setup.exe` for customer trials on 64-bit Windows. The installer requires Internet access, does not require administrator rights, creates no shortcuts, and installs a normal executable that opens the existing Qt interface.

## Customer Experience

1. The customer opens `TrungVietViDep-Setup.exe`.
2. Windows SmartScreen may show an unknown-publisher warning.
3. The installer selects `%LOCALAPPDATA%\TrungVietViDep` by default.
4. Setup installs the application payload and downloads the Windows runtime, FFmpeg, Python dependencies, and required model assets.
5. Setup runs a self-check and reports actionable errors without silently completing.
6. The final page offers **Chạy ứng dụng**.
7. Later, the customer opens `TrungVietViDep.exe` directly from the installation folder.

The installer creates no Desktop or Start Menu shortcut. It registers an uninstaller in Windows Apps so the customer can remove the installed files.

## CPU and GPU Behavior

One installation supports both CPU and NVIDIA GPU execution. The existing CPU/GPU controls remain in the Qt interface; setup does not force a permanent mode.

The runtime uses a CUDA-capable PyTorch build that can also execute on CPU. Setup checks whether an NVIDIA driver is visible and reports the result, but absence of NVIDIA hardware does not block installation. Selecting GPU without a compatible NVIDIA runtime produces a clear message directing the user to use CPU or update the driver.

## Installer Architecture

The repository contains:

- A small Windows launcher built as `TrungVietViDep.exe`. It locates the installation root, sets the required environment variables, and launches the bundled Python runtime without showing a console window.
- A PowerShell provisioning script responsible for verified downloads, extraction, dependency installation, model preparation, and self-checks.
- An Inno Setup definition responsible for the per-user install/uninstall UI and invoking provisioning.
- A Vietnamese `HUONG_DAN_SU_DUNG.txt` installed beside the launcher.
- A Windows CI workflow that builds the launcher and installer on a real Windows runner, performs smoke checks, and publishes the single setup artifact.

The setup executable embeds the application source and lightweight local tools. Large third-party runtimes and models are downloaded during installation. Downloads use pinned versions and SHA-256 verification when the upstream publishes stable artifacts.

## Failure and Recovery

Provisioning writes a log in the installation directory and exits non-zero on failure. The installer displays the log location and does not report success when a required component fails.

Downloads are resumable where practical. A repeated setup run reuses valid files, repairs missing or corrupted components, and does not erase customer output. Uninstall removes the runtime and application files but asks before removing generated output.

Setup validates:

- 64-bit Windows support
- Internet access to required hosts
- Available disk space
- Python runtime startup
- FFmpeg and FFprobe startup
- Imports for Qt, Whisper, Kokoro, translation, OCR, and RVC dependencies
- Qt application startup in smoke-test mode
- CPU inference availability
- CUDA visibility when NVIDIA hardware is present

## Build and Verification

Linux development cannot validate a native Windows executable. The Windows CI build is therefore the authoritative build path.

Automated tests cover launcher path handling, provisioning argument construction, manifest/checksum validation, and installer source consistency. The Windows workflow:

1. Builds the launcher.
2. Compiles the Inno Setup installer.
3. Installs it silently into a temporary per-user folder.
4. Runs the installed self-check.
5. Uninstalls it.
6. Publishes `TrungVietViDep-Setup.exe` and its SHA-256 checksum.

The installer remains unsigned for the trial release, so SmartScreen warnings are expected.

## Scope

This trial packaging work does not add automatic updates, a hosted release server, code signing, shortcuts, or support for AMD/Intel GPU acceleration. CPU remains available on all supported machines; the GPU option targets NVIDIA.

