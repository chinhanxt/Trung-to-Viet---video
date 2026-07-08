# AI Dubbing Local

Local Python desktop tool for turning Chinese videos into Vietnamese dubbed videos.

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

## Setup

```bash
python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install -r backend/requirements-kokoro.txt
```

The primary GUI uses PySide6/Qt. A Tkinter fallback still exists for emergency use with `AI_DUBBING_GUI=tk`, but the customer-facing app should use the Qt GUI.

On Ubuntu/Linux dev machines, Qt may also need:

```bash
sudo apt install libxcb-cursor0
```

Or:

```bash
make setup
```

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
