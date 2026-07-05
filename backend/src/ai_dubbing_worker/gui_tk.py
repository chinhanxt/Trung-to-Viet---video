from __future__ import annotations

import os
import platform
import queue
import subprocess
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from ai_dubbing_worker.config import AppConfig
from ai_dubbing_worker.gui_state import (
    DEVICES,
    RVC_OPTIONS,
    VOICE_OPTIONS,
    WHISPER_MODELS,
    GuiOptions,
    build_dubbing_request,
    join_proper_names,
    join_segment_text,
    round_time,
    split_text_near_middle,
    update_segment_time,
)
from ai_dubbing_worker.models import JobResult, Segment
from ai_dubbing_worker.pipeline import AnalysisResult, render_reviewed_segments, run_analysis


APP_TITLE = "AI Dubbing Local"
BG = "#080d1a"
SURFACE = "#101624"
SURFACE_2 = "#151b2b"
BORDER = "#252045"
TEXT = "#eef2ff"
MUTED = "#9aa4bb"
ACCENT = "#a100ff"
ACCENT_2 = "#6f38ff"
ERROR = "#ff5578"
SUCCESS = "#58d68d"


class DubbingGui(tk.Tk):
    def __init__(self, project_root: Path | None = None) -> None:
        super().__init__()
        self.project_root = (project_root or resolve_project_root()).resolve()
        self.config_data = AppConfig.from_project_root(self.project_root)
        self.events: queue.Queue[tuple[str, object]] = queue.Queue()
        self.analysis: AnalysisResult | None = None
        self.last_result: JobResult | None = None
        self.segments: list[Segment] = []
        self.selected_segment_id: int | None = None
        self.worker_running = False
        self.started_at: float | None = None

        self.title(APP_TITLE)
        self.geometry("1220x760")
        self.minsize(980, 640)
        self.configure(bg=BG)
        self._configure_styles()
        self._build_variables()
        self._build_layout()
        self._append_log("Sẵn sàng. Hãy chọn video gốc để bắt đầu.")
        self.after(120, self._poll_events)
        self.after(250, self._tick)

    def _configure_styles(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TFrame", background=BG)
        style.configure("Panel.TFrame", background=SURFACE, relief="flat")
        style.configure("Video.TFrame", background=SURFACE_2, relief="flat")
        style.configure("TLabel", background=BG, foreground=TEXT, font=("Segoe UI", 10))
        style.configure("Muted.TLabel", background=BG, foreground=MUTED, font=("Segoe UI", 9))
        style.configure("Panel.TLabel", background=SURFACE, foreground=TEXT, font=("Segoe UI", 10))
        style.configure("Title.TLabel", background=BG, foreground=TEXT, font=("Segoe UI", 20, "bold"))
        style.configure("Subtitle.TLabel", background=BG, foreground=MUTED, font=("Segoe UI", 10))
        style.configure("Section.TLabel", background=SURFACE, foreground=TEXT, font=("Segoe UI", 11, "bold"))
        style.configure("VideoTitle.TLabel", background=SURFACE_2, foreground=TEXT, font=("Segoe UI", 11, "bold"))
        style.configure("VideoMuted.TLabel", background=SURFACE_2, foreground=MUTED, font=("Segoe UI", 9))
        style.configure("Accent.Horizontal.TProgressbar", troughcolor="#1b1632", background=ACCENT, bordercolor=BG)
        style.configure("TCombobox", fieldbackground="#0d1320", background="#0d1320", foreground=TEXT)
        style.configure("Treeview", background="#0d1320", fieldbackground="#0d1320", foreground=TEXT, rowheight=28)
        style.configure("Treeview.Heading", background=SURFACE, foreground=TEXT, relief="flat")
        style.map("Treeview", background=[("selected", "#2a1e4f")], foreground=[("selected", TEXT)])
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure("TNotebook.Tab", background=SURFACE, foreground=MUTED, padding=(14, 8), font=("Segoe UI", 10, "bold"))
        style.map(
            "TNotebook.Tab",
            background=[("selected", SURFACE_2), ("disabled", BG)],
            foreground=[("selected", TEXT), ("disabled", "#4c5568")],
        )

    def _build_variables(self) -> None:
        self.input_video = tk.StringVar()
        self.output_folder = tk.StringVar(value=str(self.config_data.paths.output_dir))
        self.whisper_model = tk.StringVar(value="small")
        self.tts_voice = tk.StringVar(value="diem_trinh")
        self.rvc_voice = tk.StringVar(value="none")
        self.device = tk.StringVar(value="cuda")
        self.enable_ocr = tk.BooleanVar(value=False)
        self.keep_source_audio = tk.BooleanVar(value=False)
        self.speech_speed = tk.DoubleVar(value=1.0)
        self.crossfade_ms = tk.IntVar(value=50)
        self.status = tk.StringVar(value="Sẵn sàng")
        self.elapsed = tk.StringVar(value="0:00")
        self.progress = tk.DoubleVar(value=0)

    def _build_layout(self) -> None:
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True)

        self.translate_tab = ttk.Frame(self.notebook, padding=16)
        self.post_tab = ttk.Frame(self.notebook)
        self.notebook.add(self.translate_tab, text="Dịch video")
        self.notebook.add(self.post_tab, text="Hậu kỳ")
        self.notebook.tab(1, state="disabled")

        root = self.translate_tab
        root.columnconfigure(0, weight=1)
        root.columnconfigure(1, minsize=310)
        root.rowconfigure(1, weight=1)

        self._build_topbar(root)
        self._build_main(root)
        self._build_controls(root)
        self.post_prod_widget = PostProductionWidget(self.post_tab, self)
        self.post_prod_widget.pack(fill="both", expand=True)

    def _build_topbar(self, parent: ttk.Frame) -> None:
        topbar = ttk.Frame(parent)
        topbar.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 12))
        topbar.columnconfigure(0, weight=1)

        title_box = ttk.Frame(topbar)
        title_box.grid(row=0, column=0, sticky="w")
        ttk.Label(title_box, text=APP_TITLE, style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            title_box,
            text="Lồng tiếng video Trung sang tiếng Việt chạy trên máy local",
            style="Subtitle.TLabel",
        ).pack(anchor="w")

        actions = ttk.Frame(topbar)
        actions.grid(row=0, column=1, sticky="e")
        self.status_label = tk.Label(
            actions,
            textvariable=self.status,
            bg="#151b2b",
            fg=TEXT,
            padx=16,
            pady=8,
            font=("Segoe UI", 10, "bold"),
        )
        self.status_label.pack(side="left", padx=(0, 10))
        self.run_button = self._button(actions, "Phân tích", self._start_job, width=14)
        self.run_button.pack(side="left")

    def _build_main(self, parent: ttk.Frame) -> None:
        main = ttk.Frame(parent)
        main.grid(row=1, column=0, sticky="nsew", padx=(0, 12))
        main.columnconfigure(0, weight=1)
        main.rowconfigure(2, weight=1)

        videos = ttk.Frame(main)
        videos.grid(row=0, column=0, sticky="ew")
        videos.columnconfigure(0, weight=1)
        videos.columnconfigure(1, weight=1)
        self._build_video_pane(videos, 0, "Đầu vào", "Video gốc", self.input_video, self._choose_input, self._open_input)
        self._build_video_pane(
            videos,
            1,
            "Đầu ra",
            "Video đã dịch",
            tk.StringVar(value=""),
            self._choose_output,
            self._open_output,
            download_command=self._download_output,
            post_prod_command=self._open_post_production
        )

        self.output_path = tk.StringVar(value="Chưa có video đầu ra")
        self.output_path.trace_add("write", lambda *_: None)
        self.output_path_label.configure(textvariable=self.output_path)

        self._build_status_panel(main)
        self._build_timeline(main)

    def _build_video_pane(
        self,
        parent: ttk.Frame,
        column: int,
        eyebrow: str,
        title: str,
        path_var: tk.StringVar,
        choose_command,
        open_command,
        download_command=None,
        post_prod_command=None,
    ) -> None:
        pane = tk.Frame(parent, bg=SURFACE_2, highlightbackground=BORDER, highlightthickness=1)
        pane.grid(row=0, column=column, sticky="nsew", padx=(0, 10) if column == 0 else (0, 0))
        pane.columnconfigure(0, weight=1)

        head = tk.Frame(pane, bg=SURFACE_2)
        head.grid(row=0, column=0, sticky="ew", padx=12, pady=12)
        head.columnconfigure(0, weight=1)
        ttk.Label(head, text=eyebrow, style="VideoMuted.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(head, text=title, style="VideoTitle.TLabel").grid(row=1, column=0, sticky="w")
        
        btn_frame = tk.Frame(head, bg=SURFACE_2)
        btn_frame.grid(row=0, column=1, rowspan=2, sticky="e")
        self._button(btn_frame, "Chọn video" if column == 0 else "Chọn thư mục xuất", choose_command).grid(
            row=0, column=0, sticky="e"
        )
        if download_command:
            self._button(btn_frame, "Tải về", download_command).grid(
                row=0, column=1, sticky="e", padx=(6, 0)
            )
        if post_prod_command:
            self.post_prod_button = self._button(btn_frame, "Hậu kỳ", post_prod_command)
            self.post_prod_button.grid(row=0, column=2, sticky="e", padx=(6, 0))
            self.post_prod_button.grid_remove()

        preview = tk.Frame(pane, bg="#050915", height=210, highlightbackground="#31235f", highlightthickness=1)
        preview.grid(row=1, column=0, sticky="ew", padx=12)
        preview.grid_propagate(False)
        preview.columnconfigure(0, weight=1)
        preview.rowconfigure(0, weight=1)
        tk.Label(
            preview,
            text="Video preview\nMở bằng trình phát mặc định",
            bg="#050915",
            fg=MUTED,
            font=("Segoe UI", 12, "bold"),
            justify="center",
        ).grid(row=0, column=0)
        self._button(preview, "Phát", open_command, width=10).place(relx=1, rely=1, x=-14, y=-14, anchor="se")

        label = tk.Label(
            pane,
            textvariable=path_var,
            bg=SURFACE_2,
            fg=MUTED,
            anchor="w",
            padx=12,
            pady=10,
            font=("Consolas", 9),
        )
        label.grid(row=2, column=0, sticky="ew")
        if column == 1:
            self.output_path_label = label

    def _build_status_panel(self, parent: ttk.Frame) -> None:
        panel = self._panel(parent)
        panel.grid(row=1, column=0, sticky="ew", pady=12)
        panel.columnconfigure(0, weight=1)
        ttk.Label(panel, text="Trạng thái", style="Section.TLabel").grid(row=0, column=0, sticky="w")
        self.progress_bar = ttk.Progressbar(
            panel,
            style="Accent.Horizontal.TProgressbar",
            variable=self.progress,
            maximum=100,
        )
        self.progress_bar.grid(row=1, column=0, sticky="ew", pady=(10, 8))

        metrics = tk.Frame(panel, bg=SURFACE)
        metrics.grid(row=2, column=0, sticky="ew")
        for index, (label, value) in enumerate(
            [
                ("Đầu vào", "Trung"),
                ("Đầu ra", "Việt"),
                ("Thiết bị", self.device),
                ("Thời gian", self.elapsed),
            ]
        ):
            metrics.columnconfigure(index, weight=1)
            self._metric(metrics, index, label, value)

        self.log_text = tk.Text(
            panel,
            height=5,
            bg="#0d1320",
            fg="#cbd5e1",
            insertbackground=TEXT,
            relief="flat",
            wrap="word",
            font=("Consolas", 9),
        )
        self.log_text.grid(row=3, column=0, sticky="ew", pady=(10, 0))
        self.log_text.configure(state="disabled")

    def _build_timeline(self, parent: ttk.Frame) -> None:
        panel = self._panel(parent)
        panel.grid(row=2, column=0, sticky="nsew")
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(1, weight=1)
        ttk.Label(panel, text="Dòng thời gian (Timeline)", style="Section.TLabel").grid(row=0, column=0, sticky="w")

        body = tk.Frame(panel, bg=SURFACE)
        body.grid(row=1, column=0, sticky="nsew", pady=(10, 0))
        body.columnconfigure(0, weight=1)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)

        self.timeline = ttk.Treeview(
            body,
            columns=("start", "end", "source", "translated"),
            show="headings",
            selectmode="browse",
        )
        for name, title, width in (
            ("start", "Bắt đầu", 80),
            ("end", "Kết thúc", 80),
            ("source", "Gốc", 210),
            ("translated", "Dịch", 260),
        ):
            self.timeline.heading(name, text=title)
            self.timeline.column(name, width=width, anchor="w")
        self.timeline.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        self.timeline.bind("<<TreeviewSelect>>", self._load_selected_segment)

        editor = tk.Frame(body, bg=SURFACE)
        editor.grid(row=0, column=1, sticky="nsew")
        editor.columnconfigure(1, weight=1)
        self.start_var = tk.StringVar()
        self.end_var = tk.StringVar()
        self.extra_var = tk.StringVar(value="0")
        self.proper_var = tk.StringVar()
        self._field_spinbox(editor, "Bắt đầu", self.start_var, 0, from_=0.0, to=36000.0, increment=0.1)
        self._field_spinbox(editor, "Kết thúc", self.end_var, 1, from_=0.0, to=36000.0, increment=0.1)
        self._field_spinbox(editor, "Nối thêm", self.extra_var, 2, from_=0.0, to=100.0, increment=0.1)
        self._field(editor, "Tên riêng", self.proper_var, 3)
        ttk.Label(editor, text="Gốc", style="Panel.TLabel").grid(row=4, column=0, sticky="nw", pady=(8, 4))
        self.source_text = self._text(editor, 4)
        ttk.Label(editor, text="Dịch", style="Panel.TLabel").grid(row=5, column=0, sticky="nw", pady=(8, 4))
        self.translated_text = self._text(editor, 5)

        buttons = tk.Frame(editor, bg=SURFACE)
        buttons.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        for label, command in (
            ("Lưu câu", self._save_selected_segment),
            ("Tách", self._split_selected_segment),
            ("Gộp dưới", self._merge_selected_segment),
        ):
            self._button(buttons, label, command).pack(side="left", padx=(0, 8))

    def _build_controls(self, parent: ttk.Frame) -> None:
        controls = ttk.Frame(parent)
        controls.grid(row=1, column=1, sticky="nsew")
        controls.columnconfigure(0, weight=1)

        voice_panel = self._panel(controls)
        voice_panel.grid(row=0, column=0, sticky="ew")
        ttk.Label(voice_panel, text="Giọng đọc", style="Section.TLabel").pack(anchor="w")
        self._combo(voice_panel, "Giọng Kokoro tiếng Việt", self.tts_voice, VOICE_OPTIONS)
        self._combo(voice_panel, "Phong cách", self.rvc_voice, RVC_OPTIONS)
        self._combo(voice_panel, "Mô hình nhận diện tiếng Trung (ASR)", self.whisper_model, WHISPER_MODELS)

        device_box = tk.Frame(voice_panel, bg=SURFACE)
        device_box.pack(fill="x", pady=(12, 0))
        ttk.Label(device_box, text="Thiết bị xử lý", style="Panel.TLabel").pack(anchor="w")
        for device in DEVICES:
            tk.Radiobutton(
                device_box,
                text=device.upper(),
                variable=self.device,
                value=device,
                bg=SURFACE,
                fg=TEXT,
                selectcolor=SUCCESS,
                activebackground=SURFACE,
                activeforeground=TEXT,
            ).pack(side="left", padx=(0, 10), pady=(6, 0))

        timing_panel = self._panel(controls)
        timing_panel.grid(row=1, column=0, sticky="ew", pady=(12, 0))
        ttk.Label(timing_panel, text="Căn chỉnh thời gian", style="Section.TLabel").pack(anchor="w")
        self._scale(timing_panel, "Tốc độ đọc", self.speech_speed, 0.75, 1.35)
        self._scale(timing_panel, "Giao thoa âm (Crossfade)", self.crossfade_ms, 0, 200)
        self._check(timing_panel, "Quét phụ đề cứng bằng OCR", self.enable_ocr)
        self._check(timing_panel, "Giữ âm nền video gốc", self.keep_source_audio)

    def _panel(self, parent) -> tk.Frame:
        return tk.Frame(parent, bg=SURFACE, padx=14, pady=14, highlightbackground=BORDER, highlightthickness=1)

    def _button(self, parent, text: str, command, width: int | None = None) -> tk.Button:
        return tk.Button(
            parent,
            text=text,
            command=command,
            width=width or 12,
            bg=ACCENT,
            fg="white",
            activebackground=ACCENT_2,
            activeforeground="white",
            relief="flat",
            padx=10,
            pady=7,
            font=("Segoe UI", 10, "bold"),
            cursor="hand2",
        )

    def _metric(self, parent: tk.Frame, column: int, label: str, value) -> None:
        box = tk.Frame(parent, bg="#0d1320", padx=10, pady=8, highlightbackground="#1c2540", highlightthickness=1)
        box.grid(row=0, column=column, sticky="ew", padx=(0, 8))
        tk.Label(box, text=label, bg="#0d1320", fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w")
        tk.Label(box, textvariable=value if isinstance(value, tk.Variable) else None, text=None if isinstance(value, tk.Variable) else value, bg="#0d1320", fg=TEXT, font=("Segoe UI", 11, "bold")).pack(anchor="w")

    def _field(self, parent: tk.Frame, label: str, variable: tk.StringVar, row: int) -> None:
        ttk.Label(parent, text=label, style="Panel.TLabel").grid(row=row, column=0, sticky="w", pady=4)
        tk.Entry(parent, textvariable=variable, bg="#0d1320", fg=TEXT, insertbackground=TEXT, relief="flat").grid(
            row=row, column=1, sticky="ew", pady=4
        )

    def _field_spinbox(
        self,
        parent: tk.Frame,
        label: str,
        variable: tk.StringVar,
        row: int,
        from_: float,
        to: float,
        increment: float,
    ) -> None:
        ttk.Label(parent, text=label, style="Panel.TLabel").grid(row=row, column=0, sticky="w", pady=4)
        tk.Spinbox(
            parent,
            textvariable=variable,
            from_=from_,
            to=to,
            increment=increment,
            bg="#0d1320",
            fg=TEXT,
            insertbackground=TEXT,
            relief="flat",
            buttonbackground="#0d1320",
            buttonuprelief="flat",
            buttondownrelief="flat",
        ).grid(row=row, column=1, sticky="ew", pady=4)

    def _text(self, parent: tk.Frame, row: int) -> tk.Text:
        text = tk.Text(parent, height=4, bg="#0d1320", fg=TEXT, insertbackground=TEXT, relief="flat", wrap="word")
        text.grid(row=row, column=1, sticky="ew", pady=(8, 4))
        return text

    def _combo(self, parent: tk.Frame, label: str, variable: tk.StringVar, values) -> None:
        ttk.Label(parent, text=label, style="Panel.TLabel").pack(anchor="w", pady=(12, 4))
        if values and hasattr(values[0], "value"):
            display = [item.label for item in values]
            lookup = {item.label: item.value for item in values}
            reverse = {item.value: item.label for item in values}
            text_var = tk.StringVar(value=reverse.get(variable.get(), display[0]))

            def sync(*_args) -> None:
                variable.set(lookup.get(text_var.get(), text_var.get()))

            text_var.trace_add("write", sync)
            ttk.Combobox(parent, textvariable=text_var, values=display, state="readonly").pack(fill="x")
        else:
            ttk.Combobox(parent, textvariable=variable, values=list(values), state="readonly").pack(fill="x")

    def _scale(self, parent: tk.Frame, label: str, variable, minimum: float, maximum: float) -> None:
        row = tk.Frame(parent, bg=SURFACE)
        row.pack(fill="x", pady=(12, 0))
        tk.Label(row, text=label, bg=SURFACE, fg=TEXT).pack(side="left")
        tk.Label(row, textvariable=variable, bg=SURFACE, fg=ACCENT, font=("Segoe UI", 10, "bold")).pack(side="right")
        tk.Scale(
            parent,
            variable=variable,
            from_=minimum,
            to=maximum,
            orient="horizontal",
            resolution=0.05 if isinstance(variable, tk.DoubleVar) else 10,
            showvalue=False,
            bg=SURFACE,
            fg=TEXT,
            troughcolor="#1b1632",
            highlightthickness=0,
            activebackground=ACCENT,
        ).pack(fill="x")

    def _check(self, parent: tk.Frame, text: str, variable: tk.BooleanVar) -> None:
        tk.Checkbutton(
            parent,
            text=text,
            variable=variable,
            bg=SURFACE,
            fg=TEXT,
            selectcolor="#20153c",
            activebackground=SURFACE,
            activeforeground=TEXT,
        ).pack(anchor="w", pady=(10, 0))

    def _choose_input(self) -> None:
        selected = filedialog.askopenfilename(
            title="Chọn video gốc",
            filetypes=[("Video", "*.mp4 *.mkv *.mov *.avi *.webm"), ("Tất cả", "*.*")],
        )
        if selected:
            self.input_video.set(selected)
            self.analysis = None
            self.last_result = None
            self.segments = []
            self.output_path.set("Chưa có video đầu ra")
            self._refresh_timeline()
            self._set_progress(0, "Sẵn sàng")
            self._append_log(f"Đã chọn video: {selected}")
            self.run_button.configure(text="Phân tích")
            self.notebook.tab(1, state="disabled")
            self.post_prod_widget.clear()
            if hasattr(self, "post_prod_button"):
                self.post_prod_button.grid_remove()

    def _open_post_production(self) -> None:
        if not self.last_result or not self.last_result.output_video.is_file():
            messagebox.showwarning(APP_TITLE, "Không tìm thấy video đã dịch. Vui lòng xuất video trước.")
            return

        self.post_prod_widget.reload_data()
        self.notebook.tab(1, state="normal")
        self.notebook.select(1)

    def _choose_output(self) -> None:
        selected = filedialog.askdirectory(title="Chọn thư mục xuất")
        if selected:
            self.output_folder.set(selected)
            self._append_log(f"Thư mục xuất: {selected}")

    def _download_output(self) -> None:
        video_path = self.output_path.get()
        if not video_path or video_path == "Chưa có video đầu ra" or not Path(video_path).is_file():
            messagebox.showwarning(APP_TITLE, "Không tìm thấy video đã dịch. Vui lòng xuất video trước.")
            return

        suggested_name = Path(video_path).name
        selected = filedialog.asksaveasfilename(
            title="Tải video đã dịch",
            initialfile=suggested_name,
            filetypes=[("Video Files", "*.mp4 *.mkv *.avi"), ("All Files", "*.*")]
        )
        if selected:
            import shutil
            try:
                shutil.copy2(video_path, selected)
                self._append_log(f"Đã lưu video đã dịch vào: {selected}")
                messagebox.showinfo(APP_TITLE, f"Đã lưu video thành công!\nĐường dẫn: {selected}")
            except Exception as e:
                self._append_log(f"Lỗi khi lưu video: {e}")
                messagebox.showerror(APP_TITLE, f"Lỗi khi lưu video: {e}")

    def _open_input(self) -> None:
        self._open_path(self.input_video.get())

    def _open_output(self) -> None:
        if self.last_result:
            self._open_path(str(self.last_result.output_video))
        else:
            self._open_path(self.output_folder.get())

    def _open_path(self, raw_path: str) -> None:
        if not raw_path:
            return
        path = Path(raw_path)
        if not path.exists():
            messagebox.showwarning(APP_TITLE, f"Không tìm thấy: {path}")
            return
        if platform.system() == "Windows":
            os.startfile(path)  # type: ignore[attr-defined]
        elif platform.system() == "Darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])

    def _start_job(self) -> None:
        if self.worker_running:
            return
        input_path = Path(self.input_video.get())
        if not input_path.exists():
            messagebox.showwarning(APP_TITLE, "Hãy chọn video gốc trước.")
            return

        options = GuiOptions(
            input_video=input_path,
            output_folder=Path(self.output_folder.get() or self.config_data.paths.output_dir),
            whisper_model=self.whisper_model.get(),
            rvc_voice=self.rvc_voice.get(),
            tts_voice=self.tts_voice.get(),
            device=self.device.get(),
            enable_ocr=self.enable_ocr.get(),
            keep_source_audio=self.keep_source_audio.get(),
        )
        self.worker_running = True
        self.run_button.configure(state="disabled")
        self.started_at = time.time()
        if self.analysis and self.segments:
            self._set_progress(72, "Đang xuất video")
            target = self._render_worker
            args = (options,)
        else:
            self._set_progress(12, "Đang phân tích")
            target = self._analysis_worker
            args = (options,)
        threading.Thread(target=target, args=args, daemon=True).start()

    def _analysis_worker(self, options: GuiOptions) -> None:
        try:
            request = build_dubbing_request(options, self.project_root)
            self.events.put(("log", "Đang phân tích video và dịch nháp..."))
            result = run_analysis(request, config=self.config_data)
            self.events.put(("analysis_done", result))
        except Exception as exc:
            self.events.put(("error", str(exc)))

    def _render_worker(self, options: GuiOptions) -> None:
        try:
            if self.analysis is None:
                raise RuntimeError("Chưa có timeline phân tích.")
            request = build_dubbing_request(options, self.project_root)
            self.events.put(("log", "Đang xuất video từ timeline đã chỉnh..."))
            result = render_reviewed_segments(
                request=request,
                config=self.config_data,
                job_id=self.analysis.job_id,
                segments=self.segments,
            )
            self.events.put(("render_done", result))
        except Exception as exc:
            self.events.put(("error", str(exc)))

    def _poll_events(self) -> None:
        while True:
            try:
                event, payload = self.events.get_nowait()
            except queue.Empty:
                break
            if event == "log":
                self._append_log(str(payload))
            elif event == "analysis_done":
                self._on_analysis_done(payload)
            elif event == "render_done":
                self._on_render_done(payload)
            elif event == "error":
                self._on_error(str(payload))
        self.after(120, self._poll_events)

    def _on_analysis_done(self, result: AnalysisResult) -> None:
        self.analysis = result
        self.segments = list(result.segments)
        self._refresh_timeline()
        self._append_log(f"Tiến trình {result.job_id} đã phân tích xong")
        self._append_log(f"Số câu: {len(result.segments)}")
        self._set_progress(64, "Hoàn tất")
        self._finish_worker("Xuất video")

    def _on_render_done(self, result: JobResult) -> None:
        self.last_result = result
        self.output_path.set(str(result.output_video))
        self._append_log(f"Tiến trình {result.job_id} đã xuất video xong")
        self._append_log(f"Video đầu ra: {result.output_video}")
        self._set_progress(100, "Hoàn tất")
        self._finish_worker("Xuất lại video")
        self.notebook.tab(1, state="normal")
        self.post_prod_widget.reload_data()
        if hasattr(self, "post_prod_button"):
            self.post_prod_button.grid()

    def _on_error(self, message: str) -> None:
        self._append_log(message)
        self._set_progress(100, "Lỗi")
        self.status_label.configure(fg=ERROR)
        self._finish_worker("Thử lại")

    def _finish_worker(self, button_text: str) -> None:
        self.worker_running = False
        self.run_button.configure(state="normal", text=button_text)

    def _tick(self) -> None:
        if self.worker_running and self.started_at is not None:
            elapsed = int(time.time() - self.started_at)
            self.elapsed.set(f"{elapsed // 60}:{elapsed % 60:02d}")
            current = self.progress.get()
            if current < 92:
                self.progress.set(current + 0.4)
        self.after(250, self._tick)

    def _set_progress(self, value: float, status: str) -> None:
        self.progress.set(value)
        self.status.set(status)
        self.status_label.configure(fg=SUCCESS if status == "Hoàn tất" else TEXT)

    def _append_log(self, line: str) -> None:
        self.log_text.configure(state="normal")
        self.log_text.insert("end", f"{line}\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _refresh_timeline(self) -> None:
        self.timeline.delete(*self.timeline.get_children())
        for segment in self.segments:
            self.timeline.insert(
                "",
                "end",
                iid=str(segment.id),
                values=(
                    round_time(segment.start),
                    round_time(segment.end),
                    segment.source_text,
                    segment.translated_text,
                ),
            )

    def _load_selected_segment(self, _event=None) -> None:
        selected = self.timeline.selection()
        if not selected:
            return
        self.selected_segment_id = int(selected[0])
        segment = self._selected_segment()
        if not segment:
            return
        self.start_var.set(str(round_time(segment.start)))
        self.end_var.set(str(round_time(segment.end)))
        self.extra_var.set(str(segment.extra_duration))
        self.proper_var.set(segment.proper_names)
        self._replace_text(self.source_text, segment.source_text)
        self._replace_text(self.translated_text, segment.translated_text)

    def _save_selected_segment(self) -> None:
        segment = self._selected_segment()
        if not segment:
            return
        try:
            start = float(self.start_var.get())
            end = float(self.end_var.get())
            extra = float(self.extra_var.get() or 0)
        except ValueError:
            messagebox.showwarning(APP_TITLE, "Thời gian không hợp lệ.")
            return

        updated = update_segment_time(self.segments, segment.id, "start", start)
        updated = update_segment_time(updated, segment.id, "end", end)
        self.segments = [
            Segment(
                id=item.id,
                start=item.start,
                end=item.end,
                source_text=self.source_text.get("1.0", "end").strip() if item.id == segment.id else item.source_text,
                translated_text=self.translated_text.get("1.0", "end").strip()
                if item.id == segment.id
                else item.translated_text,
                extra_duration=extra if item.id == segment.id else item.extra_duration,
                proper_names=self.proper_var.get().strip() if item.id == segment.id else item.proper_names,
            )
            for item in updated
        ]
        self._refresh_timeline()
        self.timeline.selection_set(str(segment.id))
        self._append_log(f"Đã lưu câu #{segment.id}")

    def _split_selected_segment(self) -> None:
        segment = self._selected_segment()
        if not segment or segment.end - segment.start < 0.4:
            return
        midpoint = (segment.start + segment.end) / 2
        source_a, source_b = split_text_near_middle(segment.source_text)
        translated_a, translated_b = split_text_near_middle(segment.translated_text)
        next_id = max((item.id for item in self.segments), default=0) + 1
        replacement = [
            Segment(
                id=segment.id,
                start=segment.start,
                end=midpoint,
                source_text=source_a,
                translated_text=translated_a,
                proper_names=segment.proper_names,
            ),
            Segment(
                id=next_id,
                start=midpoint,
                end=segment.end,
                source_text=source_b,
                translated_text=translated_b,
                proper_names=segment.proper_names,
            ),
        ]
        self._replace_segment(segment.id, replacement)
        self._append_log(f"Đã tách câu #{segment.id}")

    def _merge_selected_segment(self) -> None:
        segment = self._selected_segment()
        if not segment:
            return
        index = next((position for position, item in enumerate(self.segments) if item.id == segment.id), -1)
        if index < 0 or index >= len(self.segments) - 1:
            return
        next_segment = self.segments[index + 1]
        merged = Segment(
            id=segment.id,
            start=segment.start,
            end=next_segment.end,
            source_text=join_segment_text(segment.source_text, next_segment.source_text),
            translated_text=join_segment_text(segment.translated_text, next_segment.translated_text),
            extra_duration=segment.extra_duration + next_segment.extra_duration,
            proper_names=join_proper_names(segment.proper_names, next_segment.proper_names),
        )
        self.segments = self.segments[:index] + [merged] + self.segments[index + 2 :]
        self._refresh_timeline()
        self.timeline.selection_set(str(merged.id))
        self._append_log(f"Đã gộp câu #{segment.id} với câu dưới")

    def _replace_segment(self, segment_id: int, replacement: list[Segment]) -> None:
        index = next((position for position, item in enumerate(self.segments) if item.id == segment_id), -1)
        if index < 0:
            return
        self.segments = self.segments[:index] + replacement + self.segments[index + 1 :]
        self._refresh_timeline()
        self.timeline.selection_set(str(replacement[0].id))

    def _selected_segment(self) -> Segment | None:
        if self.selected_segment_id is None:
            return None
        return next((item for item in self.segments if item.id == self.selected_segment_id), None)

    def _replace_text(self, widget: tk.Text, value: str) -> None:
        widget.delete("1.0", "end")
        widget.insert("1.0", value)


class InteractiveCanvas(tk.Canvas):
    def __init__(self, parent, width=640, height=360, **kwargs):
        kwargs.setdefault("bg", "#080d1a")
        kwargs.setdefault("highlightthickness", 1)
        kwargs.setdefault("highlightbackground", "#252045")
        super().__init__(parent, width=width, height=height, **kwargs)
        
        self.width = width
        self.height = height
        
        self.mask_rect = [50, 280, 590, 330]  # x1, y1, x2, y2
        self.logo_rect = [20, 20, 100, 100]
        self.enable_mask = True
        self.enable_logo = False
        
        self.bg_image = None  # PIL Image
        self.bg_photo = None  # ImageTk.PhotoImage
        self.logo_image = None
        self.logo_photo = None
        
        self.active_rect = None  # 'mask' or 'logo'
        self.active_handle = None  # 'move' or 'resize'
        self.drag_start = None
        
        self.bind("<ButtonPress-1>", self.on_press)
        self.bind("<B1-Motion>", self.on_drag)
        self.bind("<ButtonRelease-1>", self.on_release)
        self.bind("<Motion>", self.on_hover)
        
        self.redraw()

    def set_background(self, img_path):
        try:
            from PIL import Image, ImageTk
            self.bg_image = Image.open(img_path)
            self.update_bg_photo()
        except Exception:
            pass

    def set_logo(self, img_path):
        try:
            from PIL import Image, ImageTk
            self.logo_image = Image.open(img_path)
            self.update_logo_photo()
        except Exception:
            pass

    def update_bg_photo(self):
        if self.bg_image:
            from PIL import ImageTk, ImageFilter, Image
            resized = self.bg_image.resize((self.width, self.height))
            if self.enable_mask:
                x1, y1, x2, y2 = self.mask_rect
                x1 = max(0, min(int(x1), self.width))
                y1 = max(0, min(int(y1), self.height))
                x2 = max(0, min(int(x2), self.width))
                y2 = max(0, min(int(y2), self.height))
                if x2 - x1 > 4 and y2 - y1 > 4:
                    cropped = resized.crop((x1, y1, x2, y2))
                    blurred = cropped.filter(ImageFilter.GaussianBlur(radius=8))
                    black_box = Image.new("RGB", blurred.size(), (0, 0, 0))
                    blurred = Image.blend(blurred.convert("RGB"), black_box, 0.8)
                    resized.paste(blurred, (x1, y1))
            self.bg_photo = ImageTk.PhotoImage(resized)
            self.redraw()

    def update_logo_photo(self):
        if self.logo_image:
            from PIL import ImageTk
            w = int(self.logo_rect[2] - self.logo_rect[0])
            h = int(self.logo_rect[3] - self.logo_rect[1])
            resized = self.logo_image.resize((max(10, w), max(10, h)))
            self.logo_photo = ImageTk.PhotoImage(resized)
            self.redraw()

    def redraw(self):
        self.delete("all")
        # Draw background image
        if self.bg_photo:
            self.create_image(0, 0, anchor="nw", image=self.bg_photo)
        else:
            self.create_text(self.width//2, self.height//2, text="Không có hình ảnh preview", fill="#9aa4bb")

        # Draw Mask
        if self.enable_mask:
            self.create_rectangle(
                self.mask_rect[0], self.mask_rect[1],
                self.mask_rect[2], self.mask_rect[3],
                fill="", outline="#58d68d", width=2, dash=(4, 4), tags="mask"
            )
            # Draw resize handle
            self.create_rectangle(
                self.mask_rect[2]-6, self.mask_rect[3]-6,
                self.mask_rect[2], self.mask_rect[3],
                fill="#58d68d", outline=""
            )

        # Draw Logo
        if self.enable_logo:
            if self.logo_photo:
                self.create_image(self.logo_rect[0], self.logo_rect[1], anchor="nw", image=self.logo_photo, tags="logo")
                self.create_rectangle(
                    self.logo_rect[0], self.logo_rect[1],
                    self.logo_rect[2], self.logo_rect[3],
                    outline="#3498db", width=2, dash=(4, 4)
                )
            else:
                self.create_rectangle(
                    self.logo_rect[0], self.logo_rect[1],
                    self.logo_rect[2], self.logo_rect[3],
                    fill="#3498db", stipple="gray25", outline="#3498db", width=2, dash=(4, 4), tags="logo"
                )
                self.create_text(
                    (self.logo_rect[0]+self.logo_rect[2])//2,
                    (self.logo_rect[1]+self.logo_rect[3])//2,
                    text="LOGO", fill="white"
                )
            # Draw resize handle
            self.create_rectangle(
                self.logo_rect[2]-6, self.logo_rect[3]-6,
                self.logo_rect[2], self.logo_rect[3],
                fill="#3498db", outline=""
            )

    def on_press(self, event):
        x, y = event.x, event.y
        if self.enable_logo:
            if abs(x - self.logo_rect[2]) < 12 and abs(y - self.logo_rect[3]) < 12:
                self.active_rect = 'logo'
                self.active_handle = 'resize'
                return
            elif self.logo_rect[0] <= x <= self.logo_rect[2] and self.logo_rect[1] <= y <= self.logo_rect[3]:
                self.active_rect = 'logo'
                self.active_handle = 'move'
                self.drag_start = (x - self.logo_rect[0], y - self.logo_rect[1])
                return

        if self.enable_mask:
            if abs(x - self.mask_rect[2]) < 12 and abs(y - self.mask_rect[3]) < 12:
                self.active_rect = 'mask'
                self.active_handle = 'resize'
                return
            elif self.mask_rect[0] <= x <= self.mask_rect[2] and self.mask_rect[1] <= y <= self.mask_rect[3]:
                self.active_rect = 'mask'
                self.active_handle = 'move'
                self.drag_start = (x - self.mask_rect[0], y - self.mask_rect[1])
                return

    def on_drag(self, event):
        if not self.active_rect:
            return
        x, y = event.x, event.y
        rect = self.mask_rect if self.active_rect == 'mask' else self.logo_rect
        w = rect[2] - rect[0]
        h = rect[3] - rect[1]
        
        if self.active_handle == 'move':
            dx, dy = self.drag_start
            nx = max(0, min(x - dx, self.width - w))
            ny = max(0, min(y - dy, self.height - h))
            rect[0] = nx
            rect[1] = ny
            rect[2] = nx + w
            rect[3] = ny + h
        elif self.active_handle == 'resize':
            rect[2] = max(rect[0] + 20, min(x, self.width))
            rect[3] = max(rect[1] + 20, min(y, self.height))
            if self.active_rect == 'logo':
                self.update_logo_photo()
                
        if self.active_rect == 'mask':
            self.update_bg_photo()
        else:
            self.redraw()
        if hasattr(self.master, "on_canvas_rect_changed"):
            self.master.on_canvas_rect_changed()
        elif hasattr(self.master.master, "on_canvas_rect_changed"):
            self.master.master.on_canvas_rect_changed()

    def on_release(self, event):
        self.active_rect = None
        self.active_handle = None

    def on_hover(self, event):
        x, y = event.x, event.y
        near_mask_br = abs(x - self.mask_rect[2]) < 12 and abs(y - self.mask_rect[3]) < 12 if self.enable_mask else False
        near_logo_br = abs(x - self.logo_rect[2]) < 12 and abs(y - self.logo_rect[3]) < 12 if self.enable_logo else False
        
        if near_mask_br or near_logo_br:
            self.config(cursor="bottom_right_corner")
        elif (self.enable_mask and self.mask_rect[0] <= x <= self.mask_rect[2] and self.mask_rect[1] <= y <= self.mask_rect[3]) or \
             (self.enable_logo and self.logo_rect[0] <= x <= self.logo_rect[2] and self.logo_rect[1] <= y <= self.logo_rect[3]):
            self.config(cursor="fleur")
        else:
            self.config(cursor="")


class PostProductionWidget(tk.Frame):
    def __init__(self, parent, gui_instance):
        super().__init__(parent)
        self.gui = gui_instance
        self.configure(bg=BG)

        self.video_width = 1280
        self.video_height = 720
        self.logo_path = ""

        self.clear()

    def clear(self):
        for child in self.winfo_children():
            child.destroy()
        self.logo_path = ""
        self.columnconfigure(0, weight=1)
        self.columnconfigure(1, weight=0)
        self.rowconfigure(0, weight=1)
        placeholder = tk.Frame(self, bg=BG)
        placeholder.grid(row=0, column=0, sticky="nsew")
        placeholder.columnconfigure(0, weight=1)
        placeholder.rowconfigure(0, weight=1)
        tk.Label(
            placeholder,
            text="Xuất video xong thì tab Hậu kỳ sẽ sẵn sàng.",
            bg=BG,
            fg=MUTED,
            font=("Segoe UI", 12, "bold"),
        ).grid(row=0, column=0)

    def reload_data(self):
        if not self.gui.last_result or not self.gui.last_result.output_video.is_file():
            self.clear()
            return
        for child in self.winfo_children():
            child.destroy()
        self.video_width = 1280
        self.video_height = 720
        self.logo_path = ""
        self.setup_ui()
        self.load_preview_and_resolution()
        
    def setup_ui(self):
        style = ttk.Style()
        style.configure("Post.TFrame", background=SURFACE)
        style.configure("PostGroup.TLabelframe", background=SURFACE, foreground=TEXT)
        style.configure("PostGroup.TLabelframe.Label", background=SURFACE, foreground=TEXT, font=("Segoe UI", 10, "bold"))
        
        self.columnconfigure(0, weight=3)
        self.columnconfigure(1, weight=2)
        self.rowconfigure(0, weight=1)
        
        self.left_frame = tk.Frame(self, bg=SURFACE, highlightbackground=BORDER, highlightthickness=1)
        self.left_frame.grid(row=0, column=0, sticky="nsew", padx=15, pady=15)
        self.left_frame.columnconfigure(0, weight=1)
        self.left_frame.rowconfigure(0, weight=1)
        
        self.canvas = InteractiveCanvas(self.left_frame, width=640, height=360)
        self.canvas.grid(row=0, column=0, pady=10, padx=10, sticky="")
        
        self.coord_label = tk.Label(
            self.left_frame,
            text="Kéo thả các khung trên màn hình để di chuyển và thay đổi kích thước",
            bg=SURFACE, fg=MUTED, font=("Segoe UI", 9)
        )
        self.coord_label.grid(row=1, column=0, pady=(0, 5))

        # Play button
        play_frame = tk.Frame(self.left_frame, bg=SURFACE)
        play_frame.grid(row=2, column=0, pady=(0, 10))
        
        self.play_btn = tk.Button(
            play_frame, text=" ▶ Phát thử ", command=self.play_video_action,
            bg="#a100ff", fg="#58d68d", activebackground="#b22cff", activeforeground="#58d68d",
            font=("Segoe UI", 12, "bold"), relief="flat", padx=20, pady=4
        )
        self.play_btn.pack(padx=5)

        self.left_frame.bind("<Configure>", self.on_left_frame_configure)
        
        right_frame = tk.Frame(self, bg=SURFACE, highlightbackground=BORDER, highlightthickness=1)
        right_frame.grid(row=0, column=1, sticky="nsew", padx=(0, 15), pady=15)
        right_frame.columnconfigure(0, weight=1)
        
        audio_lf = ttk.LabelFrame(right_frame, text="Âm thanh", style="PostGroup.TLabelframe")
        audio_lf.grid(row=0, column=0, sticky="ew", padx=12, pady=8)
        audio_lf.columnconfigure(0, weight=1)
        
        src_lbl_frame = tk.Frame(audio_lf, bg=SURFACE)
        src_lbl_frame.grid(row=0, column=0, sticky="ew", padx=8, pady=(4, 0))
        tk.Label(src_lbl_frame, text="Âm lượng âm thanh gốc:", bg=SURFACE, fg=TEXT).pack(side="left")
        self.src_vol_val = tk.Label(src_lbl_frame, text="50%", bg=SURFACE, fg=TEXT)
        self.src_vol_val.pack(side="right")
        
        self.src_vol_scale = ttk.Scale(audio_lf, from_=0, to=200, command=self.on_volume_changed)
        self.src_vol_scale.set(50)
        self.src_vol_scale.grid(row=1, column=0, sticky="ew", padx=8, pady=(0, 8))
        
        dub_lbl_frame = tk.Frame(audio_lf, bg=SURFACE)
        dub_lbl_frame.grid(row=2, column=0, sticky="ew", padx=8, pady=(4, 0))
        tk.Label(dub_lbl_frame, text="Âm lượng giọng lồng:", bg=SURFACE, fg=TEXT).pack(side="left")
        self.dub_vol_val = tk.Label(dub_lbl_frame, text="100%", bg=SURFACE, fg=TEXT)
        self.dub_vol_val.pack(side="right")
        
        self.dub_vol_scale = ttk.Scale(audio_lf, from_=0, to=200, command=self.on_volume_changed)
        self.dub_vol_scale.set(100)
        self.dub_vol_scale.grid(row=3, column=0, sticky="ew", padx=8, pady=(0, 8))
        
        sub_lf = ttk.LabelFrame(right_frame, text="Che chữ gốc & Phụ đề", style="PostGroup.TLabelframe")
        sub_lf.grid(row=1, column=0, sticky="ew", padx=12, pady=8)
        sub_lf.columnconfigure(0, weight=1)
        
        self.mask_var = tk.BooleanVar(value=True)
        self.mask_check = tk.Checkbutton(
            sub_lf, text="Bật khung che chữ gốc (Màn đen mờ)",
            variable=self.mask_var, bg=SURFACE, fg=TEXT, selectcolor="#101624",
            activebackground=SURFACE, activeforeground=TEXT, command=self.on_mask_toggled
        )
        self.mask_check.grid(row=0, column=0, sticky="w", padx=8, pady=4)
        
        self.sub_var = tk.BooleanVar(value=True)
        self.sub_check = tk.Checkbutton(
            sub_lf, text="Chèn phụ đề tiếng Việt",
            variable=self.sub_var, bg=SURFACE, fg=TEXT, selectcolor="#101624",
            activebackground=SURFACE, activeforeground=TEXT
        )
        self.sub_check.grid(row=1, column=0, sticky="w", padx=8, pady=4)
        
        font_frame = tk.Frame(sub_lf, bg=SURFACE)
        font_frame.grid(row=2, column=0, sticky="w", padx=8, pady=4)
        tk.Label(font_frame, text="Kích thước chữ:", bg=SURFACE, fg=TEXT).pack(side="left")
        self.font_size_spin = tk.Spinbox(font_frame, from_=8, to=48, width=5, bg=SURFACE, fg=TEXT, buttonbackground=SURFACE)
        self.font_size_spin.delete(0, "end")
        self.font_size_spin.insert(0, "16")
        self.font_size_spin.pack(side="left", padx=5)
        
        logo_lf = ttk.LabelFrame(right_frame, text="Chèn Logo", style="PostGroup.TLabelframe")
        logo_lf.grid(row=2, column=0, sticky="ew", padx=12, pady=8)
        logo_lf.columnconfigure(1, weight=1)
        
        self.logo_var = tk.BooleanVar(value=False)
        self.logo_check = tk.Checkbutton(
            logo_lf, text="Bật chèn Logo",
            variable=self.logo_var, bg=SURFACE, fg=TEXT, selectcolor="#101624",
            activebackground=SURFACE, activeforeground=TEXT, command=self.on_logo_toggled
        )
        self.logo_check.grid(row=0, column=0, columnspan=2, sticky="w", padx=8, pady=4)
        
        self.logo_btn = tk.Button(
            logo_lf, text="Chọn ảnh Logo...", command=self.on_choose_logo,
            bg=SURFACE_2, fg=TEXT, highlightbackground=BORDER, activebackground=ACCENT_2, activeforeground=TEXT
        )
        self.logo_btn.grid(row=1, column=0, padx=8, pady=4, sticky="w")
        self.logo_status = tk.Label(logo_lf, text="Chưa chọn ảnh", bg=SURFACE, fg=MUTED)
        self.logo_status.grid(row=1, column=1, padx=8, pady=4, sticky="w")
        
        out_lf = tk.Frame(right_frame, bg=SURFACE)
        out_lf.grid(row=3, column=0, sticky="ew", padx=12, pady=8)
        out_lf.columnconfigure(1, weight=1)
        tk.Label(out_lf, text="Lưu tại:", bg=SURFACE, fg=TEXT).grid(row=0, column=0, sticky="w")
        
        self.out_path_var = tk.StringVar()
        suggested_out = self.gui.last_result.output_video.parent / f"{self.gui.last_result.job_id}_post_processed.mp4"
        self.out_path_var.set(str(suggested_out))
        
        self.out_entry = tk.Entry(out_lf, textvariable=self.out_path_var, bg=SURFACE_2, fg=TEXT, insertbackground=TEXT)
        self.out_entry.grid(row=0, column=1, sticky="ew", padx=5)
        
        self.out_btn = tk.Button(
            out_lf, text="...", command=self.on_choose_output_path,
            bg=SURFACE_2, fg=TEXT, highlightbackground=BORDER, activebackground=ACCENT_2, activeforeground=TEXT
        )
        self.out_btn.grid(row=0, column=2, sticky="e")
        
        self.progress_bar = ttk.Progressbar(right_frame, mode="indeterminate")
        
        self.status_lbl = tk.Label(right_frame, text="", bg=SURFACE, fg=SUCCESS)
        self.status_lbl.grid(row=4, column=0, pady=4)
        
        btn_row = tk.Frame(right_frame, bg=SURFACE)
        btn_row.grid(row=5, column=0, sticky="ew", padx=12, pady=8)
        btn_row.columnconfigure(0, weight=2)
        btn_row.columnconfigure(1, weight=1)
        
        self.export_btn = tk.Button(
            btn_row, text="Lưu & Xuất video", command=self.on_start_post_process,
            bg=ACCENT_2, fg=TEXT, font=("Segoe UI", 10, "bold"), activebackground=ACCENT, activeforeground=TEXT
        )
        self.export_btn.grid(row=0, column=0, sticky="ew", padx=(0, 4))
        
        self.download_btn = tk.Button(
            btn_row, text="Tải về", command=self.on_download_video, state="disabled",
            bg=ACCENT, fg=TEXT, font=("Segoe UI", 10, "bold"), activebackground=ACCENT_2, activeforeground=TEXT
        )
        self.download_btn.grid(row=0, column=1, sticky="ew", padx=4)
        
        self.close_btn = tk.Button(
            btn_row, text="Quay lại", command=self._return_to_main_tab,
            bg=SURFACE_2, fg=TEXT, activebackground="#ff5578", activeforeground=TEXT
        )
        self.close_btn.grid(row=0, column=2, sticky="e", padx=(4, 0))

    def _return_to_main_tab(self):
        self.gui.notebook.select(0)

    def on_volume_changed(self, _=None):
        self.src_vol_val.configure(text=f"{int(self.src_vol_scale.get())}%")
        self.dub_vol_val.configure(text=f"{int(self.dub_vol_scale.get())}%")
        
    def on_mask_toggled(self):
        self.canvas.enable_mask = self.mask_var.get()
        self.canvas.redraw()
        
    def on_logo_toggled(self):
        self.canvas.enable_logo = self.logo_var.get()
        self.canvas.redraw()
        
    def on_choose_logo(self):
        file_path = filedialog.askopenfilename(
            title="Chọn ảnh logo",
            filetypes=[("Hình ảnh", "*.png *.jpg *.jpeg *.bmp *.svg"), ("Tất cả", "*.*")]
        )
        if file_path:
            self.logo_path = file_path
            self.logo_status.configure(text=Path(file_path).name)
            self.canvas.set_logo(file_path)
            self.logo_var.set(True)
            self.on_logo_toggled()
            
    def on_choose_output_path(self):
        file_path = filedialog.asksaveasfilename(
            title="Chọn file lưu video",
            initialfile=self.out_path_var.get(),
            filetypes=[("Video Files", "*.mp4 *.mkv *.avi"), ("All Files", "*.*")]
        )
        if file_path:
            self.out_path_var.set(file_path)

    def on_canvas_rect_changed(self):
        mw = self.canvas.mask_rect
        lw = self.canvas.logo_rect
        msg = f"Khung che: X={int(mw[0])}, Y={int(mw[1])}, W={int(mw[2]-mw[0])}, H={int(mw[3]-mw[1])}"
        if self.canvas.enable_logo:
            msg += f" | Logo: X={int(lw[0])}, Y={int(lw[1])}"
        self.coord_label.configure(text=msg)

    def on_left_frame_configure(self, event):
        # Scale & resize the canvas based on left_frame bounds
        pw = event.width - 20
        ph = event.height - 90
        if pw <= 0 or ph <= 0:
            return
            
        aspect = self.video_width / self.video_height if self.video_height > 0 else 16/9
        cw = pw
        ch = int(pw / aspect)
        if ch > ph:
            ch = ph
            cw = int(ph * aspect)
            
        cw = max(320, cw)
        ch = max(180, ch)
        
        if self.canvas.width != cw or self.canvas.height != ch:
            old_w = self.canvas.width
            old_h = self.canvas.height
            
            if old_w > 1 and old_h > 1:
                rx = cw / old_w
                ry = ch / old_h
                
                self.canvas.mask_rect = [
                    int(self.canvas.mask_rect[0] * rx),
                    int(self.canvas.mask_rect[1] * ry),
                    int(self.canvas.mask_rect[2] * rx),
                    int(self.canvas.mask_rect[3] * ry)
                ]
                self.canvas.logo_rect = [
                    int(self.canvas.logo_rect[0] * rx),
                    int(self.canvas.logo_rect[1] * ry),
                    int(self.canvas.logo_rect[2] * rx),
                    int(self.canvas.logo_rect[3] * ry)
                ]
            
            self.canvas.config(width=cw, height=ch)
            self.canvas.width = cw
            self.canvas.height = ch
            self.canvas.update_bg_photo()
            self.canvas.update_logo_photo()

    def play_dubbed_video(self):
        if self.gui.last_result and self.gui.last_result.output_video.is_file():
            self.gui._open_path(str(self.gui.last_result.output_video))
            
    def play_post_video(self):
        out_path = self.out_path_var.get()
        if out_path and Path(out_path).is_file():
            self.gui._open_path(out_path)

    def play_video_action(self):
        out_path = self.out_path_var.get()
        if out_path and Path(out_path).is_file():
            self.play_post_video()
        else:
            reply = messagebox.askyesnocancel(
                "Phát thử",
                "Video hậu kỳ chưa được xuất. Bạn có muốn tiến hành xuất video hậu kỳ để xem thử đầy đủ hiệu ứng (khung mờ, phụ đề, logo) không?\n\nChọn 'Yes' để xuất video ngay.\nChọn 'No' để phát thử video lồng tiếng gốc."
            )
            if reply is True:  # Yes
                self.on_start_post_process()
            elif reply is False:  # No
                self.play_dubbed_video()

    def on_download_video(self):
        out_path = self.out_path_var.get()
        if not out_path or not Path(out_path).is_file():
            messagebox.showwarning("AI Dubbing", "Vui lòng xuất video hậu kỳ trước khi tải!")
            return
            
        file_path = filedialog.asksaveasfilename(
            title="Tải video về máy",
            initialfile="video_hau_ky.mp4",
            filetypes=[("Video Files", "*.mp4 *.mkv *.avi"), ("All Files", "*.*")]
        )
        if file_path:
            try:
                import shutil
                shutil.copy2(out_path, file_path)
                messagebox.showinfo("Thành công", f"Đã lưu video tại: {file_path}")
            except Exception as e:
                messagebox.showerror("Lỗi", f"Không thể lưu file: {e}")

    def load_preview_and_resolution(self):
        video_path = self.gui.input_video.get()
        if not video_path or not Path(video_path).is_file():
            video_path = str(self.gui.last_result.output_video)
            
        try:
            cmd = [
                "ffprobe", "-v", "error", "-select_streams", "v:0",
                "-show_entries", "stream=width,height", "-of", "csv=s=x:p=0",
                str(video_path)
            ]
            res = subprocess.run(cmd, check=True, capture_output=True, text=True)
            parts = res.stdout.strip().split("x")
            if len(parts) == 2:
                self.video_width = int(parts[0])
                self.video_height = int(parts[1])
        except Exception as e:
            self.gui._append_log(f"Lỗi khi đọc độ phân giải video: {e}")
            
        aspect = self.video_width / self.video_height if self.video_height > 0 else 16/9
        cw = 640
        ch = int(640 / aspect)
        if ch > 360:
            ch = 360
            cw = int(360 * aspect)
            
        self.canvas.config(width=cw, height=ch)
        self.canvas.width = cw
        self.canvas.height = ch
        
        self.canvas.mask_rect = [int(cw*0.08), int(ch*0.78), int(cw*0.92), int(ch*0.92)]
        self.canvas.logo_rect = [int(cw*0.03), int(ch*0.03), int(cw*0.15), int(ch*0.15)]
        
        temp_img = self.gui.last_result.job_dir / "preview_frame.jpg"
        try:
            cmd = [
                "ffmpeg", "-y", "-ss", "00:00:01", "-i", str(video_path),
                "-vframes", "1", "-f", "image2", str(temp_img)
            ]
            subprocess.run(cmd, check=True, capture_output=True)
        except Exception:
            try:
                cmd = [
                    "ffmpeg", "-y", "-ss", "00:00:00", "-i", str(video_path),
                    "-vframes", "1", "-f", "image2", str(temp_img)
                ]
                subprocess.run(cmd, check=True, capture_output=True)
            except Exception as ex:
                self.gui._append_log(f"Lỗi khi trích xuất preview frame: {ex}")
                
        if temp_img.is_file():
            self.canvas.set_background(str(temp_img))

    def on_start_post_process(self):
        out_path = self.out_path_var.get()
        if not out_path:
            messagebox.showwarning(APP_TITLE, "Vui lòng chọn đường dẫn lưu video đầu ra.")
            return
            
        self.export_btn.configure(state="disabled")
        self.close_btn.configure(state="disabled")
        self.progress_bar.grid(row=4, column=0, sticky="ew", padx=12, pady=4)
        self.progress_bar.start(10)
        self.status_lbl.configure(text="Đang xử lý hậu kỳ video...")
        
        threading.Thread(target=self.post_process_worker, daemon=True).start()

    def post_process_worker(self):
        import shutil
        try:
            srt_path = self.gui.last_result.job_dir / "subtitles_vi.srt"
            if self.sub_var.get():
                self.write_srt(self.gui.segments, srt_path)
                
            ffmpeg_bin = shutil.which("ffmpeg")
            if not ffmpeg_bin:
                raise FileNotFoundError("Không tìm thấy ffmpeg trên hệ thống.")
                
            original_video = self.gui.input_video.get()
            dubbed_audio = self.gui.last_result.job_dir / "final_audio_vi.wav"
            if not dubbed_audio.is_file():
                dubbed_audio = self.gui.last_result.job_dir / "final_audio_tts.wav"
                
            if not Path(original_video).is_file():
                raise FileNotFoundError(f"Không tìm thấy video gốc: {original_video}")
            if not Path(dubbed_audio).is_file():
                raise FileNotFoundError(f"Không tìm thấy file âm thanh lồng tiếng: {dubbed_audio}")
                
            cmd = ["ffmpeg", "-y", "-i", str(original_video), "-i", str(dubbed_audio)]
            
            if self.logo_var.get() and self.logo_path and Path(self.logo_path).is_file():
                cmd += ["-i", str(self.logo_path)]
                
            cw = self.canvas.width
            ch = self.canvas.height
            
            video_filters = []
            last_v_stream = "0:v"
            
            if self.mask_var.get():
                mw = self.canvas.mask_rect
                mw_val = max(1, int((mw[2]-mw[0]) * self.video_width / cw))
                mh_val = max(1, int((mw[3]-mw[1]) * self.video_height / ch))
                mx = max(0, min(self.video_width - mw_val, int(mw[0] * self.video_width / cw)))
                my = max(0, min(self.video_height - mh_val, int(mw[1] * self.video_height / ch)))
                radius = max(1, min(20, mw_val // 4, mh_val // 4))
                video_filters.append(
                    f"[{last_v_stream}]split[v_base][v_crop];"
                    f"[v_crop]crop=w={mw_val}:h={mh_val}:x={mx}:y={my},boxblur={radius}:10,drawbox=color=black@0.8:t=fill[v_blurred];"
                    f"[v_base][v_blurred]overlay=x={mx}:y={my}[v_mask]"
                )
                last_v_stream = "v_mask"
                
            if self.logo_var.get() and self.logo_path and Path(self.logo_path).is_file():
                lw = self.canvas.logo_rect
                lw_val = max(1, int((lw[2]-lw[0]) * self.video_width / cw))
                lh_val = max(1, int((lw[3]-lw[1]) * self.video_height / ch))
                lx = max(0, min(self.video_width - lw_val, int(lw[0] * self.video_width / cw)))
                ly = max(0, min(self.video_height - lh_val, int(lw[1] * self.video_height / ch)))
                
                video_filters.append(f"[2:v]scale={lw_val}:{lh_val}[logo_scaled]")
                video_filters.append(f"[{last_v_stream}][logo_scaled]overlay=x={lx}:y={ly}[v_logo]")
                last_v_stream = "v_logo"
                
            if self.sub_var.get() and srt_path.is_file():
                srt_path_str = str(srt_path.as_posix()).replace(":", "\\:")
                fs = int(self.font_size_spin.get())
                video_filters.append(f"[{last_v_stream}]subtitles='{srt_path_str}':force_style='FontSize={fs}'[v_sub]")
                last_v_stream = "v_sub"
                
            has_audio = False
            try:
                probe = [
                    "ffprobe", "-v", "error", "-select_streams", "a",
                    "-show_entries", "stream=codec_name", "-of", "csv=p=0",
                    str(original_video)
                ]
                res = subprocess.run(probe, check=True, capture_output=True, text=True)
                if res.stdout.strip():
                    has_audio = True
            except Exception:
                pass
                
            audio_filters = []
            src_vol = self.src_vol_scale.get() / 100.0
            dub_vol = self.dub_vol_scale.get() / 100.0
            
            if has_audio:
                audio_filters.append(f"[0:a]volume={src_vol}[src_vol]")
                audio_filters.append(f"[1:a]volume={dub_vol}[dub_vol]")
                audio_filters.append("[src_vol][dub_vol]amix=inputs=2:duration=longest[a_out]")
            else:
                audio_filters.append(f"[1:a]volume={dub_vol}[a_out]")
                
            filter_complex = ";".join(video_filters + audio_filters)
            
            cmd += [
                "-filter_complex", filter_complex,
                "-map", f"[{last_v_stream}]",
                "-map", "[a_out]",
                "-c:v", "libx264",
                "-preset", "veryfast",
                "-pix_fmt", "yuv420p",
                "-c:a", "aac",
                "-movflags", "+faststart",
                self.out_path_var.get()
            ]
            
            self.gui._append_log(f"Chạy lệnh hậu kỳ: {' '.join(cmd)}")
            subprocess.run(cmd, check=True, capture_output=True, text=True)
            
            self.after(0, self.on_post_process_success)
        except Exception as e:
            self.after(0, lambda: self.on_post_process_error(str(e)))

    def write_srt(self, segments, srt_path):
        with open(srt_path, "w", encoding="utf-8") as f:
            for i, seg in enumerate(segments, 1):
                start_str = self.format_srt_time(seg.start)
                end_str = self.format_srt_time(seg.end)
                text = seg.translated_text or seg.source_text
                f.write(f"{i}\n{start_str} --> {end_str}\n{text}\n\n")

    def format_srt_time(self, seconds: float) -> str:
        h = int(seconds // 3600)
        m = int((seconds % 3600) // 60)
        s = int(seconds % 60)
        ms = int(round((seconds - int(seconds)) * 1000))
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

    def on_post_process_success(self):
        self.export_btn.configure(state="normal")
        self.close_btn.configure(state="normal")
        self.progress_bar.stop()
        self.progress_bar.grid_remove()
        self.status_lbl.configure(text="Hoàn tất hậu kỳ!")
        self.download_btn.configure(state="normal")
        
        messagebox.showinfo(
            "Thành công",
            f"Đã xuất video hậu kỳ thành công!\nLưu tại: {self.out_path_var.get()}"
        )
        self.play_post_video()
        
    def on_post_process_error(self, err_msg):
        self.export_btn.configure(state="normal")
        self.close_btn.configure(state="normal")
        self.progress_bar.stop()
        self.progress_bar.grid_remove()
        self.status_lbl.configure(text="Gặp lỗi khi xuất video!")
        
        messagebox.showerror(
            "Lỗi",
            f"Gặp lỗi trong quá trình xử lý hậu kỳ:\n{err_msg}"
        )


def resolve_project_root() -> Path:
    return Path(__file__).resolve().parents[3]


def main() -> int:
    app = DubbingGui()
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
