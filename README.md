# AI Dubbing Local

Local Python desktop tool for turning Chinese videos into Vietnamese dubbed videos.

![AI Dubbing Local UI Screenshot](docs/screenshot.png)

The app uses a Python Qt GUI instead of Tauri. The customer build is a per-user
Windows online installer: no Node, no Rust, no administrator permission, and no shortcuts.

## Architecture

```text
Python PySide6/Qt GUI
  -> Python worker
      -> FFmpeg
      -> faster-whisper
      -> optional OCR
      -> translator
      -> Kokoro-Vietnamese
      -> RVC
      -> audio alignment
      -> final FFmpeg render
```

## Structure

```text
backend/          Python GUI, worker, and pipeline modules
bin/              ffmpeg/ffprobe go here for packaged builds
models/           local Whisper, Kokoro, and RVC assets
RVC/              current local RVC voice model files
tools/            RVC wrapper and RVC WebUI engine
cache/            generated per-job intermediate files
output/           final rendered videos
```

## Setup & Restore Project

Follow these steps to restore and set up the project after cloning it from GitHub:

### 1. Initialize Submodules
Initialize the submodules required by the project:
```bash
git submodule update --init --recursive
```

### 2. Set Up Virtual Environment & Dependencies
You can use the provided `Makefile` to automatically set up the virtual environment `.venv` and install all required Python packages:
```bash
make setup
```

Alternatively, run the setup manually:
```bash
python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install -r backend/requirements-kokoro.txt
```

On Ubuntu/Linux dev machines, Qt may also need system dependencies (and `ffmpeg` is required for media processing):
```bash
sudo apt install libxcb-cursor0 ffmpeg -y
```

### 3. Clone Kokoro-Vietnamese (If Submodule is Empty)
If the `Kokoro-Vietnamese-main` folder is empty after updating submodules, clone it manually into the project root:
```bash
git clone https://github.com/asAlternative/Kokoro-Vietnamese Kokoro-Vietnamese-main
```

### 4. Download External AI Models (Not tracked by Git)
Since some model weights are large, they are not tracked by Git (except the RVC models, which are now tracked inside the `RVC/` directory). You need to download them manually:
* **Kokoro Vietnamese weights**:
  * Download [vietnamese_g2p.pt](https://huggingface.co/asAlternative/Kokoro-Vietnamese/resolve/main/vietnamese_g2p.pt) and place it under `models/kokoro_vi/`
  * Download [kokoro-v0_19.pth](https://huggingface.co/hexgrad/Kokoro-82M/resolve/main/kokoro-v0_19.pth) and place it under `models/kokoro_vi/`
* **Faster-Whisper weights**:
  * These are automatically downloaded to your local cache when running the app for the first time, or you can place them under `models/whisper/`.

---

## Run GUI

```bash
PYTHONPATH=backend/src .venv/bin/python -m ai_dubbing_worker.gui
```

Or:

```bash
make dev
```

## Windows trial installer

The native Windows build is produced by
`.github/workflows/build-windows-installer.yml`. It creates one unsigned
`TrungVietViDep-Setup.exe`, installs into `%LOCALAPPDATA%\TrungVietViDep`, and
downloads the isolated Python/FFmpeg/AI runtime during setup. See
[`PACKAGING.md`](PACKAGING.md) for the private asset-bundle layout, local build
command, CI procedure, and clean-Windows checklist.

The GUI keeps the previous workflow:

1. Choose the source video.
2. Choose the input language (`Tiếng Trung`, `Tiếng Anh`, or `Tự động`), Kokoro voice,
   RVC style, Whisper model, and CPU/GPU. Automatic mode detects one primary language
   for the job; long videos keep the first detected language for every following chunk.
3. Click `Phan tich`.
4. Review/edit the timeline.
5. Click `Render`.
6. Open the final video from `output/`.

## Backend Tests

```bash
PYTHONPATH=backend/src .venv/bin/python -m unittest discover -s backend/tests
```

Or:

```bash
make test
```

## Backend Dry Run

```bash
PYTHONPATH=backend/src .venv/bin/python -m ai_dubbing_worker --dry-run path/to/input.mp4
```

The dry run creates a job folder and placeholder artifacts so the UI and pipeline contract can be tested without the full AI stack.

## Backend Real Pipeline

Install FFmpeg on `PATH` or place `ffmpeg`/`ffmpeg.exe` and `ffprobe`/`ffprobe.exe` in `bin/`, then run:

```bash
PYTHONPATH=backend/src .venv/bin/python -m ai_dubbing_worker \
  --run \
  --project-root . \
  --whisper-model small \
  --tts-voice diem_trinh \
  --tts-device cuda \
  --asr-device cuda \
  --rvc-device cuda:0 \
  --rvc-voice v1 \
  path/to/input.mp4
```

The real pipeline performs audio extraction, faster-whisper ASR, Chinese to Vietnamese translation, Kokoro Vietnamese TTS, local RVC voice conversion, per-segment time-stretching, timeline assembly, and final FFmpeg muxing.

The worker is fail-fast: missing FFmpeg, faster-whisper, PaddleOCR, Kokoro, RVC WebUI, model files, or translator dependency stops the job with an explicit error.

By default, RVC model files are resolved from:

```text
models/rvc/<voice>.pth
models/rvc/<voice>.index
```

The repository also supports the current local `RVC/` folder layout:

```text
RVC/v1.pth
RVC/v1.index
RVC/v2.pth
RVC/v2.index
```

If `--rvc-command` is omitted, the CLI uses the bundled RVC WebUI wrapper:

```text
tools/rvc_webui_infer.py
```

That wrapper expects the official RVC WebUI engine at:

```text
tools/Retrieval-based-Voice-Conversion-WebUI/tools/infer_cli.py
```

## Kokoro TTS Smoke Test

```bash
PYTHONPATH=backend/src .venv/bin/python -m ai_dubbing_worker \
  --tts-smoke \
  --project-root . \
  --tts-output output/kokoro_worker_smoke.wav \
  --tts-voice diem_trinh \
  --tts-device cpu
```
