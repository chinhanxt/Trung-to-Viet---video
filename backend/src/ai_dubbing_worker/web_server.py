from __future__ import annotations

import cgi
import json
import mimetypes
import os
import shutil
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from ai_dubbing_worker.config import AppConfig
from ai_dubbing_worker.cli import default_asr_compute_type, default_rvc_command_template
from ai_dubbing_worker.models import Segment
from ai_dubbing_worker.pipeline import DubbingRequest, render_reviewed_segments, run_analysis, run_pipeline


PROJECT_ROOT = Path(__file__).resolve().parents[3]
CONFIG = AppConfig.from_project_root(PROJECT_ROOT)
UPLOAD_DIR = CONFIG.paths.cache_dir / "web_uploads"
WEB_OUTPUT_DIR = CONFIG.paths.output_dir / "web"


class DubbingWebHandler(BaseHTTPRequestHandler):
    server_version = "AiDubbingWeb/0.1"

    def do_OPTIONS(self) -> None:
        self._send_empty(204)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path.startswith("/media/"):
            self._serve_media(parsed.path.removeprefix("/media/"))
            return
        if parsed.path == "/health":
            self._send_json({"status": "ok"})
            return
        self._send_json({"error": "Not found"}, status=404)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/dub":
            try:
                result = self._run_dubbing_from_upload()
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=500)
                return
            self._send_json(result)
            return
        if parsed.path == "/api/analyze":
            try:
                result = self._run_analysis_from_upload()
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=500)
                return
            self._send_json(result)
            return
        if parsed.path == "/api/render":
            try:
                result = self._run_render_from_review()
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=500)
                return
            self._send_json(result)
            return
        else:
            self._send_json({"error": "Not found"}, status=404)
            return

    def _run_dubbing_from_upload(self) -> dict[str, object]:
        form = cgi.FieldStorage(
            fp=self.rfile,
            headers=self.headers,
            environ={
                "REQUEST_METHOD": "POST",
                "CONTENT_TYPE": self.headers.get("Content-Type", ""),
            },
        )
        file_item = form["video"] if "video" in form else None
        if file_item is None or not getattr(file_item, "filename", None):
            raise RuntimeError("Missing uploaded video file.")

        UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        WEB_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

        upload_path = UPLOAD_DIR / _safe_filename(file_item.filename)
        with upload_path.open("wb") as output:
            shutil.copyfileobj(file_item.file, output)

        device = _field_value(form, "device", "cpu")
        request = DubbingRequest(
            input_video=upload_path,
            whisper_model=_field_value(form, "whisperModel", CONFIG.default_whisper_model),
            rvc_voice=_field_value(form, "rvcVoice", "v1"),
            enable_ocr=_field_value(form, "enableOcr", "false") == "true",
            output_folder=WEB_OUTPUT_DIR,
            tts_voice=_field_value(form, "ttsVoice", "diem_trinh"),
            tts_device=device,
            asr_device=device,
            asr_compute_type=default_asr_compute_type(device),
            rvc_device="cuda:0" if device == "cuda" else "cpu",
            rvc_command_template=default_rvc_command_template(CONFIG.paths.project_root),
            translation_provider=_analysis_provider(),
        )
        result = run_pipeline(request, config=CONFIG)
        return _job_payload(result)

    def _run_analysis_from_upload(self) -> dict[str, object]:
        form = _multipart_form(self)
        file_item = form["video"] if "video" in form else None
        if file_item is None or not getattr(file_item, "filename", None):
            raise RuntimeError("Missing uploaded video file.")

        UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        WEB_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

        upload_path = UPLOAD_DIR / _safe_filename(file_item.filename)
        with upload_path.open("wb") as output:
            shutil.copyfileobj(file_item.file, output)

        request = _request_from_form(form, upload_path)
        result = run_analysis(request, config=CONFIG)
        return {
            "job_id": result.job_id,
            "status": result.status,
            "job_dir": str(result.job_dir),
            "input_video": str(result.input_video),
            "segments": [segment.to_dict() for segment in result.segments],
        }

    def _run_render_from_review(self) -> dict[str, object]:
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length).decode("utf-8"))
        job_id = str(payload["jobId"])
        job_dir = CONFIG.paths.cache_dir / job_id
        manifest_path = job_dir / "analysis_manifest.json"
        if not manifest_path.exists():
            raise RuntimeError(f"Analysis job not found: {job_id}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        input_video = Path(manifest["input_video"])

        options = payload.get("options", {})
        request = DubbingRequest(
            input_video=input_video,
            whisper_model=str(options.get("whisperModel", CONFIG.default_whisper_model)),
            rvc_voice=str(options.get("rvcVoice", "v1")),
            enable_ocr=bool(options.get("enableOcr", False)),
            output_folder=WEB_OUTPUT_DIR,
            tts_voice=str(options.get("ttsVoice", "diem_trinh")),
            tts_device=str(options.get("device", "cpu")),
            asr_device=str(options.get("device", "cpu")),
            asr_compute_type=default_asr_compute_type(str(options.get("device", "cpu"))),
            rvc_device="cuda:0" if str(options.get("device", "cpu")) == "cuda" else "cpu",
            rvc_command_template=default_rvc_command_template(CONFIG.paths.project_root),
            keep_source_audio=bool(options.get("keepSourceAudio", False)),
        )
        segments = [_segment_from_payload(item) for item in payload.get("segments", [])]
        if not segments:
            raise RuntimeError("No reviewed segments were provided.")
        result = render_reviewed_segments(request, config=CONFIG, job_id=job_id, segments=segments)
        return _job_payload(result)

    def _serve_media(self, raw_name: str) -> None:
        parsed = urlparse(self.path)
        file_name = Path(unquote(raw_name)).name
        media_path = (WEB_OUTPUT_DIR / file_name).resolve()
        if not media_path.is_file() or WEB_OUTPUT_DIR.resolve() not in media_path.parents:
            self._send_json({"error": "Media not found"}, status=404)
            return

        content_type = mimetypes.guess_type(media_path.name)[0] or "application/octet-stream"
        self.send_response(200)
        self._send_cors_headers()
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(media_path.stat().st_size))
        if "download=1" in parsed.query:
            self.send_header("Content-Disposition", f'attachment; filename="{media_path.name}"')
        self.end_headers()
        with media_path.open("rb") as input_file:
            shutil.copyfileobj(input_file, self.wfile)

    def _send_json(self, payload: object, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self._send_cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_empty(self, status: int) -> None:
        self.send_response(status)
        self._send_cors_headers()
        self.end_headers()

    def _send_cors_headers(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")


def _field_value(form: cgi.FieldStorage, name: str, default: str) -> str:
    if name not in form:
        return default
    value = form.getvalue(name)
    if value is None:
        return default
    return str(value)


def _multipart_form(handler: BaseHTTPRequestHandler) -> cgi.FieldStorage:
    return cgi.FieldStorage(
        fp=handler.rfile,
        headers=handler.headers,
        environ={
            "REQUEST_METHOD": "POST",
            "CONTENT_TYPE": handler.headers.get("Content-Type", ""),
        },
    )


def _request_from_form(form: cgi.FieldStorage, upload_path: Path) -> DubbingRequest:
    device = _field_value(form, "device", "cpu")
    return DubbingRequest(
        input_video=upload_path,
        whisper_model=_field_value(form, "whisperModel", CONFIG.default_whisper_model),
        rvc_voice=_field_value(form, "rvcVoice", "v1"),
        enable_ocr=_field_value(form, "enableOcr", "false") == "true",
        output_folder=WEB_OUTPUT_DIR,
        tts_voice=_field_value(form, "ttsVoice", "diem_trinh"),
        tts_device=device,
        asr_device=device,
        asr_compute_type=default_asr_compute_type(device),
        rvc_device="cuda:0" if device == "cuda" else "cpu",
        rvc_command_template=default_rvc_command_template(CONFIG.paths.project_root),
        keep_source_audio=_field_value(form, "keepSourceAudio", "false") == "true",
        translation_provider=_analysis_provider(),
    )


def _segment_from_payload(payload: dict[str, object]) -> Segment:
    return Segment(
        id=int(payload["id"]),
        start=float(payload["start"]),
        end=float(payload["end"]),
        source_text=str(payload["source_text"]),
        translated_text=str(payload.get("translated_text", "")),
        extra_duration=float(payload.get("extra_duration", 0.0)),
        proper_names=str(payload.get("proper_names", "")),
    )


def _job_payload(result) -> dict[str, object]:
    return {
        "job_id": result.job_id,
        "status": result.status,
        "job_dir": str(result.job_dir),
        "output_video": str(result.output_video),
        "output_url": f"/media/{result.output_video.name}",
        "download_url": f"/media/{result.output_video.name}?download=1",
    }


def _analysis_provider() -> str:
    return os.environ.get("AI_DUBBING_ANALYSIS_PROVIDER", "google").strip().lower()


def _safe_filename(name: str) -> str:
    stem = Path(name).stem.replace(" ", "_")[:80] or "upload"
    suffix = Path(name).suffix.lower() or ".mp4"
    allowed = "".join(character for character in stem if character.isalnum() or character in "._-")
    return f"{allowed}{suffix}"


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    host = args[0] if len(args) >= 1 else "127.0.0.1"
    port = int(args[1]) if len(args) >= 2 else 8765
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    WEB_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer((host, port), DubbingWebHandler)
    print(f"AI dubbing web API listening on http://{host}:{port}", flush=True)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
