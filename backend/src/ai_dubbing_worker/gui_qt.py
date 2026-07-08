from __future__ import annotations

import os
import platform
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl, QSize, QRect, QPoint, Signal, QEvent
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPen, QPixmap, QImage, QFont, QLinearGradient
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput, QVideoSink
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (
    QApplication,
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSlider,
    QStackedWidget,
    QStyle,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ai_dubbing_worker.config import AppConfig
from ai_dubbing_worker.gui_state import (
    DEVICES,
    RVC_OPTIONS,
    SOURCE_LANGUAGE_OPTIONS,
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
from ai_dubbing_worker.models import JobResult, Segment, VideoChunk
from ai_dubbing_worker.pipeline import AnalysisResult, PipelineProgress, render_reviewed_segments, run_analysis
from ai_dubbing_worker.post_design import (
    DesignRect,
    PostDesign,
    PostText,
    build_extra_blur_filters,
    build_text_filters,
)


APP_TITLE = "AI Dubbing Local"
BG = "#080d1a"
SURFACE = "#101624"
SURFACE_2 = "#141a2a"
BORDER = "#2c2454"
TEXT = "#eef2ff"
MUTED = "#9aa4bb"
ACCENT = "#a100ff"
ACCENT_2 = "#6f38ff"
ERROR = "#ff5578"
SUCCESS = "#58d68d"


def draw_soft_mask_overlay(
    painter: QPainter,
    rect: QRect,
    source_image,
    source_rect: QRect | None = None,
    draw_edit_handles: bool = False,
    style: str = "blur",
    color: QColor = QColor(0, 0, 0),
    alpha: int = 150,
) -> None:
    if rect.width() <= 2 or rect.height() <= 2:
        return

    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)

    if style in ("blur", "mosaic") and source_image is not None and not source_image.isNull():
        sample_rect = rect if source_rect is None else source_rect
        if isinstance(source_image, QPixmap):
            crop = source_image.copy(sample_rect)
            if not crop.isNull():
                if style == "mosaic":
                    small_w = max(4, crop.width() // 16)
                    small_h = max(4, crop.height() // 16)
                    pixelated = crop.scaled(small_w, small_h, Qt.IgnoreAspectRatio, Qt.FastTransformation)
                    pixelated = pixelated.scaled(rect.size(), Qt.IgnoreAspectRatio, Qt.FastTransformation)
                    painter.drawPixmap(rect, pixelated)
                else: # blur
                    small_w = max(8, crop.width() // 18)
                    small_h = max(8, crop.height() // 18)
                    blurred = crop.scaled(small_w, small_h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
                    blurred = blurred.scaled(rect.size(), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
                    painter.drawPixmap(rect, blurred)
        elif isinstance(source_image, QImage):
            crop = source_image.copy(sample_rect)
            if not crop.isNull():
                if style == "mosaic":
                    small_w = max(4, crop.width() // 16)
                    small_h = max(4, crop.height() // 16)
                    pixelated = crop.scaled(small_w, small_h, Qt.IgnoreAspectRatio, Qt.FastTransformation)
                    pixelated = pixelated.scaled(rect.size(), Qt.IgnoreAspectRatio, Qt.FastTransformation)
                    painter.drawImage(rect, pixelated)
                else: # blur
                    small_w = max(8, crop.width() // 18)
                    small_h = max(8, crop.height() // 18)
                    blurred = crop.scaled(small_w, small_h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
                    blurred = blurred.scaled(rect.size(), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
                    painter.drawImage(rect, blurred)

    painter.fillRect(rect, QColor(color.red(), color.green(), color.blue(), alpha))

    fade = max(18, min(56, rect.height() // 3))
    top = QLinearGradient(rect.left(), rect.top(), rect.left(), rect.top() + fade)
    top.setColorAt(0.0, QColor(color.red(), color.green(), color.blue(), min(255, int(alpha * 0.25))))
    top.setColorAt(1.0, QColor(color.red(), color.green(), color.blue(), min(255, int(alpha * 1.15))))
    painter.fillRect(QRect(rect.left(), rect.top(), rect.width(), fade), top)

    bottom = QLinearGradient(rect.left(), rect.bottom() - fade, rect.left(), rect.bottom())
    bottom.setColorAt(0.0, QColor(color.red(), color.green(), color.blue(), min(255, int(alpha * 1.15))))
    bottom.setColorAt(1.0, QColor(color.red(), color.green(), color.blue(), min(255, int(alpha * 0.25))))
    painter.fillRect(QRect(rect.left(), rect.bottom() - fade, rect.width(), fade), bottom)

    side = max(20, min(70, rect.width() // 8))
    left = QLinearGradient(rect.left(), rect.top(), rect.left() + side, rect.top())
    left.setColorAt(0.0, QColor(color.red(), color.green(), color.blue(), min(255, int(alpha * 0.3))))
    left.setColorAt(1.0, QColor(color.red(), color.green(), color.blue(), 0))
    painter.fillRect(QRect(rect.left(), rect.top(), side, rect.height()), left)

    right = QLinearGradient(rect.right() - side, rect.top(), rect.right(), rect.top())
    right.setColorAt(0.0, QColor(color.red(), color.green(), color.blue(), 0))
    right.setColorAt(1.0, QColor(color.red(), color.green(), color.blue(), min(255, int(alpha * 0.3))))
    painter.fillRect(QRect(rect.right() - side, rect.top(), side, rect.height()), right)

    if draw_edit_handles:
        painter.setPen(QPen(QColor(88, 214, 141), 2, Qt.DashLine))
        painter.drawRect(rect)
        painter.fillRect(QRect(rect.right() - 6, rect.bottom() - 6, 6, 6), QColor(88, 214, 141))

    painter.restore()



class RingLoader(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.angle = 0
        self.setFixedSize(74, 74)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._advance)
        self.timer.start(28)

    def _advance(self) -> None:
        self.angle = (self.angle + 6) % 360
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = self.rect().adjusted(7, 7, -7, -7)
        painter.setPen(QPen(QColor("#211b4a"), 4))
        painter.drawEllipse(rect)
        painter.setPen(QPen(QColor(ACCENT), 4, Qt.SolidLine, Qt.RoundCap))
        painter.drawArc(rect, (90 - self.angle) * 16, -115 * 16)


class VideoOverlay(QWidget):
    def __init__(self, parent=None, dialog=None):
        super().__init__(parent)
        self.dialog = dialog
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet("background: transparent;")

    def _content_rect(self) -> QRect:
        if not self.dialog or self.dialog.video_width <= 0 or self.dialog.video_height <= 0:
            return self.rect()

        widget_w = max(1, self.width())
        widget_h = max(1, self.height())
        video_aspect = self.dialog.video_width / self.dialog.video_height
        widget_aspect = widget_w / widget_h

        if widget_aspect > video_aspect:
            content_h = widget_h
            content_w = int(content_h * video_aspect)
            content_x = (widget_w - content_w) // 2
            content_y = 0
        else:
            content_w = widget_w
            content_h = int(content_w / video_aspect)
            content_x = 0
            content_y = (widget_h - content_h) // 2

        return QRect(content_x, content_y, content_w, content_h)

    def _canvas_rect_to_video(self, rect: QRect, content_rect: QRect) -> QRect:
        cw = max(1, self.dialog.canvas.width())
        ch = max(1, self.dialog.canvas.height())
        rx = content_rect.width() / cw
        ry = content_rect.height() / ch
        return QRect(
            content_rect.x() + int(rect.x() * rx),
            content_rect.y() + int(rect.y() * ry),
            max(1, int(rect.width() * rx)),
            max(1, int(rect.height() * ry)),
        )
        
    def paintEvent(self, event):
        if not self.dialog or not hasattr(self.dialog, 'canvas') or not getattr(self.dialog.player_widget, 'use_overlay', True):
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        
        cw = self.dialog.canvas.width()
        ch = self.dialog.canvas.height()
        if cw <= 0 or ch <= 0:
            return
        content_rect = self._content_rect()
        
        # 1. Draw Mask
        if self.dialog.mask_check.isChecked():
            mask_scaled = self._canvas_rect_to_video(self.dialog.canvas.mask_rect, content_rect)
            draw_soft_mask_overlay(
                painter,
                mask_scaled,
                None,
                style=getattr(self.dialog.canvas, "mask_style", "blur"),
                color=getattr(self.dialog.canvas, "mask_color", QColor(0, 0, 0)),
                alpha=getattr(self.dialog.canvas, "mask_alpha", 150),
            )
            
        # 2. Draw Logo
        if self.dialog.logo_check.isChecked() and self.dialog.logo_path:
            logo_scaled = self._canvas_rect_to_video(self.dialog.canvas.logo_rect, content_rect)
            
            if self.dialog.canvas.logo_pixmap and not self.dialog.canvas.logo_pixmap.isNull():
                painter.drawPixmap(logo_scaled, self.dialog.canvas.logo_pixmap)
            else:
                painter.fillRect(logo_scaled, QColor(52, 152, 219, 100))
                
        # 3. Draw Subtitles
        if self.dialog.sub_check.isChecked() and self.dialog.segments:
            pos_ms = self.dialog.player_widget.player.position()
            pos_sec = pos_ms / 1000.0
            
            current_text = ""
            for seg in self.dialog.segments:
                if seg.start <= pos_sec <= seg.end:
                    current_text = seg.translated_text or seg.source_text
                    break
                    
            if current_text:
                font = painter.font()
                fs = int(self.dialog.font_size_spin.value())
                scaled_fs = max(10, int(fs * content_rect.height() / self.dialog.video_height))
                font.setPointSize(scaled_fs)
                font.setBold(True)
                painter.setFont(font)
                
                if self.dialog.mask_check.isChecked():
                    sub_rect = self._canvas_rect_to_video(self.dialog.canvas.mask_rect, content_rect)
                else:
                    sub_rect = QRect(
                        content_rect.x(),
                        content_rect.y() + int(content_rect.height() * 0.8),
                        content_rect.width(),
                        int(content_rect.height() * 0.15),
                    )
                    
                painter.setPen(QColor(0, 0, 0))
                for dx, dy in [(-1, -1), (-1, 1), (1, -1), (1, 1)]:
                    r_offset = sub_rect.translated(dx, dy)
                    painter.drawText(r_offset, Qt.AlignCenter | Qt.TextWordWrap, current_text)
                    
                painter.setPen(QColor(255, 255, 255))
                painter.drawText(sub_rect, Qt.AlignCenter | Qt.TextWordWrap, current_text)


class PostPreviewVideoSurface(QWidget):
    def __init__(self, dialog) -> None:
        super().__init__()
        self.dialog = dialog
        self.video_sink = QVideoSink(self)
        self.video_sink.videoFrameChanged.connect(self._on_video_frame)
        self.current_image = QImage()
        self.setMinimumSize(320, 180)
        self.setStyleSheet("background: #000;")

    def _on_video_frame(self, frame) -> None:
        image = frame.toImage()
        if not image.isNull():
            self.current_image = image.copy()
            self.update()

    def _video_rect(self) -> QRect:
        if self.current_image.isNull():
            return self.rect()

        img_w = max(1, self.current_image.width())
        img_h = max(1, self.current_image.height())
        widget_w = max(1, self.width())
        widget_h = max(1, self.height())
        img_aspect = img_w / img_h
        widget_aspect = widget_w / widget_h

        if widget_aspect > img_aspect:
            draw_h = widget_h
            draw_w = int(draw_h * img_aspect)
            draw_x = (widget_w - draw_w) // 2
            draw_y = 0
        else:
            draw_w = widget_w
            draw_h = int(draw_w / img_aspect)
            draw_x = 0
            draw_y = (widget_h - draw_h) // 2

        return QRect(draw_x, draw_y, draw_w, draw_h)

    def _canvas_rect_to_video(self, rect: QRect, video_rect: QRect) -> QRect:
        cw = max(1, self.dialog.canvas.width())
        ch = max(1, self.dialog.canvas.height())
        rx = video_rect.width() / cw
        ry = video_rect.height() / ch
        return QRect(
            video_rect.x() + int(rect.x() * rx),
            video_rect.y() + int(rect.y() * ry),
            max(1, int(rect.width() * rx)),
            max(1, int(rect.height() * ry)),
        )

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(0, 0, 0))
        painter.setRenderHint(QPainter.Antialiasing)

        video_rect = self._video_rect()
        if not self.current_image.isNull():
            painter.drawImage(video_rect, self.current_image)

        if not getattr(self.dialog.player_widget, "use_overlay", True):
            return

        if self.dialog.mask_check.isChecked():
            mask_rect = self._canvas_rect_to_video(self.dialog.canvas.mask_rect, video_rect)
            source_rect = QRect(
                int((mask_rect.x() - video_rect.x()) * self.current_image.width() / max(1, video_rect.width())),
                int((mask_rect.y() - video_rect.y()) * self.current_image.height() / max(1, video_rect.height())),
                int(mask_rect.width() * self.current_image.width() / max(1, video_rect.width())),
                int(mask_rect.height() * self.current_image.height() / max(1, video_rect.height())),
            )
            draw_soft_mask_overlay(
                painter,
                mask_rect,
                self.current_image,
                source_rect,
                style=getattr(self.dialog.canvas, "mask_style", "blur"),
                color=getattr(self.dialog.canvas, "mask_color", QColor(0, 0, 0)),
                alpha=getattr(self.dialog.canvas, "mask_alpha", 150),
            )

        if self.dialog.logo_check.isChecked() and self.dialog.logo_path:
            logo_rect = self._canvas_rect_to_video(self.dialog.canvas.logo_rect, video_rect)
            if self.dialog.canvas.logo_pixmap and not self.dialog.canvas.logo_pixmap.isNull():
                painter.drawPixmap(logo_rect, self.dialog.canvas.logo_pixmap)
            else:
                painter.fillRect(logo_rect, QColor(52, 152, 219, 140))

        for rect in self.dialog.canvas.extra_blur_rects:
            blur_rect = self._canvas_rect_to_video(rect, video_rect)
            source_rect = QRect(
                int((blur_rect.x() - video_rect.x()) * self.current_image.width() / max(1, video_rect.width())),
                int((blur_rect.y() - video_rect.y()) * self.current_image.height() / max(1, video_rect.height())),
                int(blur_rect.width() * self.current_image.width() / max(1, video_rect.width())),
                int(blur_rect.height() * self.current_image.height() / max(1, video_rect.height())),
            )
            draw_soft_mask_overlay(
                painter,
                blur_rect,
                self.current_image,
                source_rect,
                style=getattr(self.dialog.canvas, "blur_style", "blur"),
                color=getattr(self.dialog.canvas, "blur_color", QColor(0, 0, 0)),
                alpha=getattr(self.dialog.canvas, "blur_alpha", 140),
            )

        for item in self.dialog.canvas.text_items:
            item_rect = self._canvas_rect_to_video(
                QRect(item.rect.x, item.rect.y, item.rect.width, item.rect.height),
                video_rect,
            )
            font = painter.font()
            font.setPointSize(max(10, int(item.font_size * video_rect.height() / max(1, self.dialog.video_height))))
            font.setBold(True)
            painter.setFont(font)
            painter.setPen(QColor(0, 0, 0))
            for dx, dy in [(-2, -2), (-2, 2), (2, -2), (2, 2)]:
                painter.drawText(item_rect.translated(dx, dy), Qt.AlignCenter | Qt.TextWordWrap, item.text)
            painter.setPen(QColor(255, 255, 255))
            painter.drawText(item_rect, Qt.AlignCenter | Qt.TextWordWrap, item.text)

        if not self.dialog.sub_check.isChecked() or not self.dialog.segments:
            return

        pos_sec = self.dialog.player_widget.player.position() / 1000.0
        current_text = ""
        for seg in self.dialog.segments:
            if seg.start <= pos_sec <= seg.end:
                current_text = seg.translated_text or seg.source_text
                break

        if not current_text:
            return

        font = painter.font()
        fs = int(self.dialog.font_size_spin.value())
        scaled_fs = max(12, int(fs * video_rect.height() / max(1, self.dialog.video_height)))
        font.setPointSize(scaled_fs)
        font.setBold(True)
        painter.setFont(font)

        if self.dialog.mask_check.isChecked():
            sub_rect = self._canvas_rect_to_video(self.dialog.canvas.mask_rect, video_rect)
        else:
            sub_rect = QRect(
                video_rect.x(),
                video_rect.y() + int(video_rect.height() * 0.8),
                video_rect.width(),
                int(video_rect.height() * 0.15),
            )

        painter.setPen(QColor(0, 0, 0))
        for dx, dy in [(-2, -2), (-2, 2), (2, -2), (2, 2)]:
            painter.drawText(sub_rect.translated(dx, dy), Qt.AlignCenter | Qt.TextWordWrap, current_text)
        painter.setPen(QColor(255, 255, 255))
        painter.drawText(sub_rect, Qt.AlignCenter | Qt.TextWordWrap, current_text)


class VideoPlayerWidget(QFrame):
    def __init__(self, parent: QWidget | None = None, open_external_callback = None) -> None:
        super().__init__(parent)
        self.open_external_callback = open_external_callback
        self.setObjectName("preview")
        self.current_video_path = ""
        
        self.use_overlay = True

        # Player setup
        self.player = QMediaPlayer()
        self.audio_output = QAudioOutput()
        self.audio_output.setVolume(1.0)
        self.player.setAudioOutput(self.audio_output)

        # Layout
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        self.uses_sink_surface = parent is not None and hasattr(parent, "canvas")
        self.video_widget = PostPreviewVideoSurface(parent) if self.uses_sink_surface else QVideoWidget()
        layout.addWidget(self.video_widget, 1)
        self.overlay = None if self.uses_sink_surface else (
            VideoOverlay(self.video_widget, parent) if parent is not None and hasattr(parent, "canvas") else None
        )
        if self.overlay:
            self.overlay.setGeometry(self.video_widget.rect())
            self.overlay.raise_()

        # Controls Row
        self.controls = QWidget()
        self.controls.setFixedHeight(34)
        self.controls.setStyleSheet("background: #0d1320; border-radius: 4px;")
        controls_layout = QHBoxLayout(self.controls)
        controls_layout.setContentsMargins(6, 0, 6, 0)
        controls_layout.setSpacing(6)

        self.play_button = QPushButton()
        self.play_button.setFixedWidth(28)
        self.play_button.setFixedHeight(24)
        self.play_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_MediaPlay))
        self.play_button.setStyleSheet("background: #a100ff; border: none; border-radius: 4px; padding: 2px;")
        self.play_button.clicked.connect(self.toggle_play)
        controls_layout.addWidget(self.play_button)

        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, 0)
        self.slider.sliderMoved.connect(self.set_position)
        controls_layout.addWidget(self.slider)

        self.time_label = QLabel("00:00 / 00:00")
        self.time_label.setStyleSheet("color: #9aa4bb; font-size: 11px;")
        controls_layout.addWidget(self.time_label)

        if self.open_external_callback:
            self.open_button = QPushButton()
            self.open_button.setFixedWidth(28)
            self.open_button.setFixedHeight(24)
            self.open_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_TitleBarMaxButton))
            self.open_button.setStyleSheet("background: #201b4a; border: none; border-radius: 4px; padding: 2px;")
            self.open_button.setToolTip("Mở bằng trình phát ngoài")
            self.open_button.clicked.connect(self.open_external_callback)
            controls_layout.addWidget(self.open_button)

        layout.addWidget(self.controls)

        # Connect player signals
        if self.uses_sink_surface:
            self.player.setVideoSink(self.video_widget.video_sink)
        else:
            self.player.setVideoOutput(self.video_widget)
        self.player.positionChanged.connect(self.position_changed)
        self.player.durationChanged.connect(self.duration_changed)
        self.player.playbackStateChanged.connect(self.state_changed)
        self.player.errorOccurred.connect(self._on_player_error)

        # Initially hide controls until video is loaded
        self.controls.hide()

        # Placeholder label
        self.placeholder = QLabel("Chưa có video")
        self.placeholder.setAlignment(Qt.AlignCenter)
        self.placeholder.setStyleSheet("color: #9aa4bb; font-size: 14px; font-weight: 800;")
        layout.addWidget(self.placeholder, 1)
        self.video_widget.hide()

    def set_video(self, file_path: str) -> None:
        if not file_path or not os.path.exists(file_path):
            self.current_video_path = ""
            self.placeholder.show()
            self.video_widget.hide()
            self.controls.hide()
            self.player.setSource(QUrl())
            if self.uses_sink_surface:
                self.video_widget.current_image = QImage()
                self.video_widget.update()
            return

        self.current_video_path = file_path
        self.placeholder.hide()
        self.video_widget.show()
        self.controls.show()
        self.player.stop()
        self.player.setSource(QUrl.fromLocalFile(file_path))
        if self.overlay:
            self._sync_overlay_geometry()
            QTimer.singleShot(0, self._sync_overlay_geometry)

    def play(self) -> None:
        self._ensure_source_loaded()
        self._rewind_if_at_end()
        self.player.play()

    def pause(self) -> None:
        self.player.pause()

    def toggle_play(self) -> None:
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self._ensure_source_loaded()
            self._rewind_if_at_end()
            self.player.play()

    def _ensure_source_loaded(self) -> None:
        if self.current_video_path and self.player.source().isEmpty():
            self.player.setSource(QUrl.fromLocalFile(self.current_video_path))

    def _rewind_if_at_end(self) -> None:
        duration = self.player.duration()
        if duration > 0 and self.player.position() >= duration - 250:
            self.player.setPosition(0)

    def _on_player_error(self, _error, error_string: str) -> None:
        if error_string and self.open_external_callback:
            self.setToolTip(f"Không phát được trong app: {error_string}")

    def state_changed(self, state: QMediaPlayer.PlaybackState) -> None:
        if state == QMediaPlayer.PlaybackState.PlayingState:
            self.play_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_MediaPause))
        else:
            self.play_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_MediaPlay))

    def position_changed(self, position: int) -> None:
        self.slider.setValue(position)
        self.update_time_label(position, self.player.duration())
        if hasattr(self, 'overlay') and self.overlay:
            self.overlay.update()
        if self.uses_sink_surface:
            self.video_widget.update()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._sync_overlay_geometry()

    def _sync_overlay_geometry(self) -> None:
        if hasattr(self, 'overlay') and self.overlay:
            self.overlay.setGeometry(self.video_widget.rect())
            self.overlay.raise_()
            self.overlay.update()

    def duration_changed(self, duration: int) -> None:
        self.slider.setRange(0, duration)
        self.update_time_label(self.player.position(), duration)

    def set_position(self, position: int) -> None:
        self.player.setPosition(position)

    def update_time_label(self, position: int, duration: int) -> None:
        pos_sec = position // 1000
        dur_sec = duration // 1000
        pos_min = pos_sec // 60
        pos_sec = pos_sec % 60
        dur_min = dur_sec // 60
        dur_sec = dur_sec % 60
        self.time_label.setText(f"{pos_min:02d}:{pos_sec:02d} / {dur_min:02d}:{dur_sec:02d}")


class DubbingQtWindow(QMainWindow):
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

        self.setWindowTitle(APP_TITLE)
        self.resize(1280, 780)
        self.setMinimumSize(1040, 680)
        self._build_ui()
        self._apply_theme()
        self._append_log("Sẵn sàng. Hãy chọn video gốc để bắt đầu.")

        self.event_timer = QTimer(self)
        self.event_timer.timeout.connect(self._poll_events)
        self.event_timer.start(120)
        self.tick_timer = QTimer(self)
        self.tick_timer.timeout.connect(self._tick)
        self.tick_timer.start(250)

    def _build_ui(self) -> None:
        # Central widget with tabs
        central = QWidget()
        central.setObjectName("rootWidget")
        central.setStyleSheet("QWidget#rootWidget { background: #080d1a; }")
        self.setCentralWidget(central)

        central_layout = QVBoxLayout(central)
        central_layout.setContentsMargins(0, 0, 0, 0)
        central_layout.setSpacing(0)

        self.tab_widget = QTabWidget()
        self.tab_widget.setDocumentMode(True)
        central_layout.addWidget(self.tab_widget)

        # ── Tab 1: Dịch video ──
        tab1_scroll = QScrollArea()
        tab1_scroll.setWidgetResizable(True)
        tab1_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        tab1_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        tab1_scroll.setStyleSheet("QScrollArea { border: none; background: #080d1a; }")

        tab1_root = QWidget()
        tab1_root.setStyleSheet("background: #080d1a;")
        tab1_scroll.setWidget(tab1_root)

        outer = QVBoxLayout(tab1_root)
        outer.setContentsMargins(18, 16, 18, 16)
        outer.setSpacing(12)

        outer.addLayout(self._topbar())
        content = QHBoxLayout()
        content.setSpacing(12)
        outer.addLayout(content, 1)

        main = QVBoxLayout()
        main.setSpacing(12)
        content.addLayout(main, 1)
        self.input_path = QLineEdit()
        self.input_path.setReadOnly(True)
        self.output_path = QLineEdit("Chưa có video đầu ra")
        self.output_path.setReadOnly(True)

        self.input_player_widget = VideoPlayerWidget(open_external_callback=self._open_input)
        self.output_player_widget = VideoPlayerWidget(open_external_callback=self._open_output)

        videos = QHBoxLayout()
        videos.setSpacing(12)
        main.addLayout(videos)
        videos.addWidget(
            self._video_pane("Đầu vào", "Video gốc", self.input_path, "Chọn video", self._choose_input, self.input_player_widget),
            1,
        )
        videos.addWidget(
            self._video_pane(
                "Đầu ra",
                "Video đã dịch",
                self.output_path,
                "Chọn thư mục xuất",
                self._choose_output,
                self.output_player_widget,
                download_command=self._download_output,
            ),
            1,
        )
        main.addWidget(self._status_panel())
        self.chunk_queue_panel = self._chunk_queue_panel()
        main.addWidget(self.chunk_queue_panel)
        self.chunk_queue_panel.hide()
        self.timeline_panel = self._timeline_panel()
        main.addWidget(self.timeline_panel)
        self.timeline_panel.hide()

        controls = QVBoxLayout()
        controls.setSpacing(12)
        controls.addWidget(self._voice_panel())
        controls.addWidget(self._timing_panel())
        controls.addStretch(1)
        content.addLayout(controls, 0)

        self.tab_widget.addTab(tab1_scroll, "Dịch video")

        # ── Tab 2: Hậu kỳ ──
        self.post_prod_widget = PostProductionWidget(self)
        self.tab_widget.addTab(self.post_prod_widget, "Hậu kỳ")
        self.tab_widget.setTabEnabled(1, False)

    def _topbar(self) -> QHBoxLayout:
        top = QHBoxLayout()
        title_box = QVBoxLayout()
        title = QLabel(APP_TITLE)
        title.setObjectName("title")
        subtitle = QLabel("Lồng tiếng video Trung sang tiếng Việt chạy trên máy local")
        subtitle.setObjectName("muted")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        top.addLayout(title_box, 1)

        self.status_label = QLabel("Sẵn sàng")
        self.status_label.setObjectName("statusPill")
        self.status_label.setAlignment(Qt.AlignCenter)
        self.status_label.setMinimumWidth(118)
        self.run_button = QPushButton("Phân tích")
        self.run_button.setObjectName("primaryActionButton")
        self.run_button.clicked.connect(self._start_job)
        top.addWidget(self.status_label)
        top.addWidget(self.run_button)
        return top

    def _video_pane(
        self,
        eyebrow: str,
        title: str,
        path_input: QLineEdit,
        button_text: str,
        choose_command,
        player_widget: VideoPlayerWidget,
        download_command=None,
    ) -> QFrame:
        pane = self._card("videoCard")
        layout = QVBoxLayout(pane)
        layout.setSpacing(10)
        head = QHBoxLayout()
        text = QVBoxLayout()
        eye = QLabel(eyebrow)
        eye.setObjectName("videoMuted")
        label = QLabel(title)
        label.setObjectName("videoTitlePill")
        text.addWidget(eye)
        text.addWidget(label)
        head.addLayout(text, 1)
        choose = QPushButton(button_text)
        choose.setObjectName("videoActionButton")
        choose.clicked.connect(choose_command)
        head.addWidget(choose)
        if download_command:
            download = QPushButton("Tải về")
            download.setObjectName("videoActionButton")
            download.clicked.connect(download_command)
            head.addWidget(download)
        layout.addLayout(head)

        layout.addWidget(player_widget, 1)
        layout.addWidget(path_input)
        return pane

    def _status_panel(self) -> QFrame:
        panel = self._card()
        layout = QVBoxLayout(panel)
        layout.addWidget(self._section_label("Trạng thái"))
        self.progress = QProgressBar()
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        layout.addWidget(self.progress)

        metrics = QGridLayout()
        self.elapsed_label = QLabel("0:00")
        self.device_label = QLabel("CUDA")
        for column, (label, value) in enumerate(
            [
                ("Đầu vào", QLabel("Trung")),
                ("Đầu ra", QLabel("Việt")),
                ("Thiết bị", self.device_label),
                ("Thời gian", self.elapsed_label),
            ]
        ):
            metrics.addWidget(self._metric(label, value), 0, column)
        layout.addLayout(metrics)

        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setFixedHeight(112)
        layout.addWidget(self.log_text)
        return panel

    def _timeline_panel(self) -> QFrame:
        panel = self._card()
        layout = QVBoxLayout(panel)
        layout.addWidget(self._section_label("Dòng thời gian (Timeline)"))
        body = QHBoxLayout()
        layout.addLayout(body, 1)

        self.timeline = QTableWidget(0, 4)
        self.timeline.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.timeline.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.timeline.setHorizontalHeaderLabels(["Bắt đầu", "Kết thúc", "Gốc", "Dịch"])
        self.timeline.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.timeline.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.timeline.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.timeline.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.timeline.setSelectionBehavior(QTableWidget.SelectRows)
        self.timeline.setSelectionMode(QTableWidget.SingleSelection)
        self.timeline.itemSelectionChanged.connect(self._load_selected_segment)
        body.addWidget(self.timeline, 3)

        editor = QVBoxLayout()
        editor.setContentsMargins(0, 0, 0, 0)
        editor.setSpacing(6)

        time_row = QHBoxLayout()
        time_row.setSpacing(6)
        time_row.addWidget(QLabel("Bắt đầu:"))
        self.start_input = QDoubleSpinBox()
        self.start_input.setDecimals(1)
        self.start_input.setRange(0.0, 36000.0)
        self.start_input.setSingleStep(0.1)
        self.start_input.setFixedWidth(80)
        time_row.addWidget(self.start_input)

        time_row.addWidget(QLabel("Kết thúc:"))
        self.end_input = QDoubleSpinBox()
        self.end_input.setDecimals(1)
        self.end_input.setRange(0.0, 36000.0)
        self.end_input.setSingleStep(0.1)
        self.end_input.setFixedWidth(80)
        time_row.addWidget(self.end_input)

        time_row.addWidget(QLabel("Nối thêm:"))
        self.extra_input = QDoubleSpinBox()
        self.extra_input.setDecimals(1)
        self.extra_input.setRange(0.0, 100.0)
        self.extra_input.setSingleStep(0.1)
        self.extra_input.setFixedWidth(80)
        time_row.addWidget(self.extra_input)
        time_row.addStretch()
        editor.addLayout(time_row)

        proper_row = QHBoxLayout()
        proper_row.setSpacing(6)
        proper_row.addWidget(QLabel("Tên riêng:"))
        self.proper_input = QLineEdit()
        proper_row.addWidget(self.proper_input)
        editor.addLayout(proper_row)

        editor.addWidget(QLabel("Gốc"))
        self.source_text = QTextEdit()
        self.source_text.setFixedHeight(80)
        editor.addWidget(self.source_text)

        editor.addWidget(QLabel("Dịch"))
        self.translated_text = QTextEdit()
        self.translated_text.setFixedHeight(80)
        editor.addWidget(self.translated_text)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        for label, command in (
            ("Lưu câu", self._save_selected_segment),
            ("Tách", self._split_selected_segment),
            ("Gộp dưới", self._merge_selected_segment),
        ):
            button = QPushButton(label)
            button.clicked.connect(command)
            buttons.addWidget(button)
        editor.addLayout(buttons)
        editor.addStretch(1)

        body.addLayout(editor, 2)
        return panel

    def _chunk_queue_panel(self) -> QFrame:
        panel = self._card()
        layout = QVBoxLayout(panel)
        head = QHBoxLayout()
        head.addWidget(self._section_label("Danh sách chờ các đoạn video"))
        self.chunk_summary_label = QLabel("Chưa có đoạn")
        self.chunk_summary_label.setObjectName("muted")
        head.addWidget(self.chunk_summary_label, 1, Qt.AlignRight)
        layout.addLayout(head)

        self.chunk_table = QTableWidget(0, 4)
        self.chunk_table.setHorizontalHeaderLabels(["Đoạn", "Thời gian", "Bước", "Trạng thái"])
        self.chunk_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.chunk_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.chunk_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.chunk_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.chunk_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.chunk_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.chunk_table.setFixedHeight(180)
        layout.addWidget(self.chunk_table)
        return panel

    def _voice_panel(self) -> QFrame:
        panel = self._card()
        panel.setFixedWidth(330)
        layout = QVBoxLayout(panel)
        layout.addWidget(self._section_label("Giọng đọc"))
        self.voice_combo = self._combo(layout, "Giọng Kokoro tiếng Việt", [(item.value, item.label) for item in VOICE_OPTIONS], "diem_trinh")
        self.rvc_combo = self._combo(layout, "Phong cách", [(item.value, item.label) for item in RVC_OPTIONS], "none")
        self.source_language_combo = self._combo(
            layout,
            "Ngôn ngữ đầu vào",
            [(item.value, item.label) for item in SOURCE_LANGUAGE_OPTIONS],
            "zh",
        )
        self.whisper_combo = self._combo(layout, "Mô hình nhận diện (ASR)", [(item, item) for item in WHISPER_MODELS], "small")
        layout.addWidget(QLabel("Thiết bị xử lý"))
        device_row = QHBoxLayout()
        self.cpu_radio = QRadioButton("CPU")
        self.cuda_radio = QRadioButton("GPU")
        self.cuda_radio.setChecked(True)
        for radio in (self.cpu_radio, self.cuda_radio):
            radio.toggled.connect(self._sync_device_label)
            device_row.addWidget(radio)
        layout.addLayout(device_row)
        return panel

    def _timing_panel(self) -> QFrame:
        panel = self._card()
        panel.setFixedWidth(330)
        layout = QVBoxLayout(panel)
        layout.addWidget(self._section_label("Căn chỉnh thời gian"))
        self.speed_slider, self.speed_value = self._slider(layout, "Tốc độ đọc", 75, 135, 100, lambda value: f"{value / 100:.2f}x")
        self.crossfade_slider, self.crossfade_value = self._slider(layout, "Giao thoa âm (Crossfade)", 0, 200, 50, lambda value: f"{value} ms")
        self.long_video_check = QCheckBox("Đây là video dài, tự chia thành nhiều đoạn")
        self.long_video_check.toggled.connect(self._on_long_video_toggled)
        self.ocr_check = QCheckBox("Quét phụ đề cứng bằng OCR")
        self.source_audio_check = QCheckBox("Giữ âm nền video gốc")
        self.auto_silence_check = QCheckBox("Tự nhận diện khoảng lặng để cắt/tăng tốc")
        self.auto_ducking_check = QCheckBox("Auto Ducking nhạc nền khi giọng Việt nói")
        self.auto_ducking_check.toggled.connect(lambda checked: self.source_audio_check.setChecked(True) if checked else None)
        layout.addWidget(self.long_video_check)
        layout.addWidget(self.ocr_check)
        layout.addWidget(self.source_audio_check)
        layout.addWidget(self.auto_silence_check)
        layout.addWidget(self.auto_ducking_check)
        self.duck_bg_slider, self.duck_bg_value = self._slider(
            layout,
            "Nhạc nền khi voice nói",
            0,
            100,
            20,
            lambda value: f"{value}%",
        )
        self.duck_voice_slider, self.duck_voice_value = self._slider(
            layout,
            "Âm lượng giọng Việt",
            0,
            200,
            100,
            lambda value: f"{value}%",
        )
        return panel

    def _card(self, object_name: str = "card") -> QFrame:
        card = QFrame()
        card.setObjectName(object_name)
        return card

    def _section_label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("sectionTitle")
        return label

    def _metric(self, label: str, value: QLabel) -> QFrame:
        box = QFrame()
        box.setObjectName("metric")
        layout = QVBoxLayout(box)
        caption = QLabel(label)
        caption.setObjectName("muted")
        value.setObjectName("metricValue")
        layout.addWidget(caption)
        layout.addWidget(value)
        return box

    def _combo(self, layout: QVBoxLayout, label: str, values: list[tuple[str, str]], selected: str) -> QComboBox:
        layout.addWidget(QLabel(label))
        combo = QComboBox()
        for value, display in values:
            combo.addItem(display, value)
        index = max(0, combo.findData(selected))
        combo.setCurrentIndex(index)
        layout.addWidget(combo)
        return combo

    def _slider(self, layout: QVBoxLayout, label: str, minimum: int, maximum: int, value: int, formatter):
        row = QHBoxLayout()
        row.addWidget(QLabel(label), 1)
        value_label = QLabel(formatter(value))
        value_label.setObjectName("accentText")
        row.addWidget(value_label)
        layout.addLayout(row)
        slider = QSlider(Qt.Horizontal)
        slider.setRange(minimum, maximum)
        slider.setValue(value)
        slider.valueChanged.connect(lambda new_value: value_label.setText(formatter(new_value)))
        layout.addWidget(slider)
        return slider, value_label

    def _apply_theme(self) -> None:
        self.setStyleSheet(
            f"""
            QMainWindow, QWidget {{ background: {BG}; color: {TEXT}; font-family: Segoe UI, Arial; font-size: 13px; }}
            QTabWidget::pane {{
                border: 1px solid {BORDER};
                border-left: none;
                border-right: none;
                border-bottom: none;
                background: {BG};
            }}
            QTabBar::tab {{
                background: #0d1320;
                color: {TEXT};
                border: 1px solid {BORDER};
                border-bottom: none;
                padding: 9px 16px;
                min-width: 82px;
                font-weight: 800;
            }}
            QTabBar::tab:selected {{
                background: {ACCENT};
                color: white;
                border-color: {ACCENT};
            }}
            QTabBar::tab:hover:!selected {{
                background: #201b4a;
                color: white;
            }}
            QTabBar::tab:disabled {{
                background: #0a0f1d;
                color: #50596d;
                border-color: #182038;
            }}
            QLabel#title {{ font-size: 26px; font-weight: 800; color: {TEXT}; }}
            QLabel#muted, QLabel#videoMuted {{ color: {MUTED}; }}
            QLabel#sectionTitle {{ font-size: 15px; font-weight: 800; color: {TEXT}; }}
            QLabel#videoTitlePill {{
                background: {ACCENT};
                color: white;
                border-radius: 7px;
                padding: 7px 12px;
                font-size: 15px;
                font-weight: 800;
            }}
            QLabel#statusPill {{
                background: {ACCENT};
                color: white;
                border: 1px solid {ACCENT};
                border-radius: 7px;
                padding: 9px 16px;
                font-weight: 800;
            }}
            QFrame#card, QFrame#videoCard {{
                background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 8px;
            }}
            QFrame#videoCard {{ background: {SURFACE_2}; }}
            QFrame#preview {{
                background: #050915; border: 1px solid #31235f; border-radius: 8px; min-height: 250px;
            }}
            QLabel#previewText {{ color: #cbd5e1; font-size: 16px; font-weight: 800; }}
            QFrame#metric {{ background: #0d1320; border: 1px solid #1c2540; border-radius: 7px; }}
            QLabel#metricValue {{ color: {TEXT}; font-size: 15px; font-weight: 800; }}
            QLabel#accentText {{ color: {ACCENT}; font-weight: 800; }}
            QPushButton {{
                background: {ACCENT}; color: white; border: none; border-radius: 7px;
                padding: 9px 14px; font-weight: 800;
            }}
            QPushButton:hover {{ background: {ACCENT_2}; color: white; }}
            QPushButton:pressed {{ background: #7f00d6; color: white; }}
            QPushButton:disabled {{ background: #201b4a; color: #8f96aa; }}
            QPushButton#videoActionButton {{
                background: {ACCENT};
                color: white;
                border: 1px solid {ACCENT};
                border-radius: 7px;
                padding: 8px 13px;
                font-weight: 800;
            }}
            QPushButton#videoActionButton:hover {{
                background: {ACCENT_2};
                border-color: {ACCENT_2};
            }}
            QPushButton#videoActionButton:pressed {{
                background: #7f00d6;
                border-color: #7f00d6;
            }}
            QPushButton#primaryActionButton {{
                background: {ACCENT};
                color: white;
                border: 1px solid {ACCENT};
                border-radius: 7px;
                padding: 9px 16px;
                font-weight: 800;
            }}
            QPushButton#primaryActionButton:hover {{
                background: {ACCENT_2};
                border-color: {ACCENT_2};
            }}
            QPushButton#primaryActionButton:pressed {{
                background: #7f00d6;
                border-color: #7f00d6;
            }}
            QPushButton#primaryActionButton:disabled {{
                background: #201b4a;
                border-color: #31235f;
                color: #8f96aa;
            }}
            QLineEdit, QTextEdit, QComboBox, QTableWidget {{
                background: #0d1320; color: {TEXT}; border: 1px solid #202944; border-radius: 6px;
                padding: 7px;
            }}
            QDoubleSpinBox {{
                background: #0d1320; color: {TEXT}; border: 1px solid #202944; border-radius: 6px;
                padding: 2px 4px;
                min-height: 28px;
            }}
            QDoubleSpinBox::up-button {{
                subcontrol-origin: border;
                subcontrol-position: top right;
                width: 18px;
                border-left: 1px solid #202944;
                border-bottom: 1px solid #202944;
                border-top-right-radius: 6px;
                background: #101624;
            }}
            QDoubleSpinBox::up-button:hover {{
                background: #202944;
            }}
            QDoubleSpinBox::down-button {{
                subcontrol-origin: border;
                subcontrol-position: bottom right;
                width: 18px;
                border-left: 1px solid #202944;
                border-bottom-right-radius: 6px;
                background: #101624;
            }}
            QDoubleSpinBox::down-button:hover {{
                background: #202944;
            }}
            QHeaderView::section {{ background: {SURFACE}; color: {TEXT}; border: none; padding: 7px; }}
            QTableWidget::item:selected {{ background: #2a1e4f; color: {TEXT}; }}
            QProgressBar {{
                background: #1b1632; border: none; border-radius: 3px; min-height: 7px;
            }}
            QProgressBar::chunk {{ background: {ACCENT}; border-radius: 3px; }}
            QProgressBar#miniProgress {{ max-height: 7px; }}
            QSlider::groove:horizontal {{ background: #1b1632; height: 6px; border-radius: 3px; }}
            QSlider::handle:horizontal {{ background: {ACCENT}; width: 16px; margin: -5px 0; border-radius: 8px; }}
            QCheckBox, QRadioButton {{ color: {TEXT}; spacing: 8px; }}
            QRadioButton::indicator {{
                width: 10px;
                height: 10px;
                border-radius: 7px;
                border: 2px solid {BORDER};
                background: #0d1320;
            }}
            QRadioButton::indicator:checked {{
                background: {SUCCESS};
                border: 2px solid {SUCCESS};
            }}
            """
        )

    def _choose_input(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self,
            "Chọn video gốc",
            "",
            "Video (*.mp4 *.mkv *.mov *.avi *.webm);;Tất cả (*.*)",
        )
        if selected:
            self.input_path.setText(selected)
            self.analysis = None
            self.last_result = None
            self.segments = []
            self.output_path.setText("Chưa có video đầu ra")
            self._refresh_timeline()
            self.timeline_panel.hide()
            self._reset_chunk_queue()
            self.input_player_widget.set_video(selected)
            self.output_player_widget.set_video("")
            self._set_progress(0, "Sẵn sàng")
            self._append_log(f"Đã chọn video: {selected}")
            self.run_button.setText("Phân tích")
            self.tab_widget.setCurrentIndex(0)
            self.tab_widget.setTabEnabled(1, False)
            self.post_prod_widget.clear()

    def _open_post_production(self) -> None:
        """Switch to the post-production tab."""
        if not self.last_result or not self.last_result.output_video.is_file():
            QMessageBox.warning(self, APP_TITLE, "Không tìm thấy video đã dịch. Vui lòng xuất video trước.")
            return
        self.input_player_widget.pause()
        self.output_player_widget.pause()
        self.post_prod_widget.reload_data()
        self.tab_widget.setCurrentIndex(1)

    def _choose_output(self) -> None:
        selected = QFileDialog.getExistingDirectory(self, "Chọn thư mục xuất")
        if selected:
            self.config_data.paths.output_dir.mkdir(parents=True, exist_ok=True)
            self._append_log(f"Thư mục xuất: {selected}")
            self.output_folder_override = Path(selected)

    def _download_output(self) -> None:
        video_path = self.output_path.text()
        if not video_path or not Path(video_path).is_file():
            QMessageBox.warning(self, APP_TITLE, "Không tìm thấy video đã dịch. Vui lòng xuất video trước.")
            return

        suggested_name = Path(video_path).name
        selected, _ = QFileDialog.getSaveFileName(
            self, "Tải video đã dịch", suggested_name, "Video Files (*.mp4 *.mkv *.avi);;All Files (*)"
        )
        if selected:
            import shutil
            try:
                shutil.copy2(video_path, selected)
                self._append_log(f"Đã lưu video đã dịch vào: {selected}")
                QMessageBox.information(self, APP_TITLE, f"Đã lưu video thành công!\nĐường dẫn: {selected}")
            except Exception as e:
                self._append_log(f"Lỗi khi lưu video: {e}")
                QMessageBox.critical(self, APP_TITLE, f"Lỗi khi lưu video: {e}")

    def _open_input(self) -> None:
        self._open_path(self.input_path.text())

    def _open_output(self) -> None:
        if self.last_result:
            self._open_path(str(self.last_result.output_video))
        else:
            self._open_path(str(self._output_folder()))

    def _open_path(self, raw_path: str) -> None:
        if not raw_path:
            return
        path = Path(raw_path)
        if not path.exists():
            QMessageBox.warning(self, APP_TITLE, f"Không tìm thấy: {path}")
            return
        if platform.system() == "Windows":
            os.startfile(path)  # type: ignore[attr-defined]
        elif platform.system() == "Darwin":
            subprocess.Popen(["open", str(path)])
        else:
            QDesktopServices.openUrl(path.as_uri())

    def _start_job(self) -> None:
        if self.worker_running:
            return
        input_path = Path(self.input_path.text())
        if not input_path.exists():
            QMessageBox.warning(self, APP_TITLE, "Hãy chọn video gốc trước.")
            return
        options = GuiOptions(
            input_video=input_path,
            output_folder=self._output_folder(),
            whisper_model=str(self.whisper_combo.currentData()),
            source_language=str(self.source_language_combo.currentData()),
            rvc_voice=str(self.rvc_combo.currentData()),
            tts_voice=str(self.voice_combo.currentData()),
            device="cuda" if self.cuda_radio.isChecked() else "cpu",
            enable_ocr=self.ocr_check.isChecked(),
            force_long_video=self.long_video_check.isChecked(),
            keep_source_audio=self.source_audio_check.isChecked(),
            auto_silence=self.auto_silence_check.isChecked(),
            auto_ducking=self.auto_ducking_check.isChecked(),
            duck_background_volume=self.duck_bg_slider.value() / 100.0,
            duck_voice_volume=self.duck_voice_slider.value() / 100.0,
        )
        self.worker_running = True
        self.run_button.setEnabled(False)
        self.started_at = time.time()
        if options.force_long_video:
            self.chunk_queue_panel.show()
            if self.chunk_table.rowCount() == 0:
                self.chunk_summary_label.setText("Đang chuẩn bị danh sách đoạn")
        if self.analysis and self.segments:
            self._set_progress(72, "Đang xuất video")
            target = self._render_worker
        else:
            self.timeline_panel.hide()
            self._set_progress(12, "Đang phân tích")
            target = self._analysis_worker
        threading.Thread(target=target, args=(options,), daemon=True).start()

    def _analysis_worker(self, options: GuiOptions) -> None:
        try:
            request = build_dubbing_request(options, self.project_root)
            if request.force_long_video:
                self.events.put(("log", "Đã bật chế độ video dài: hệ thống sẽ ưu tiên chia đoạn khi xử lý."))
            self.events.put(("log", "Đang phân tích video và dịch nháp..."))
            result = run_analysis(
                request,
                config=self.config_data,
                progress_callback=lambda progress: self.events.put(("progress", progress)),
            )
            self.events.put(("analysis_done", result))
        except Exception as exc:
            self.events.put(("error", str(exc)))

    def _render_worker(self, options: GuiOptions) -> None:
        try:
            if self.analysis is None:
                raise RuntimeError("Chưa có timeline phân tích.")
            request = build_dubbing_request(options, self.project_root)
            if request.force_long_video:
                self.events.put(("log", "Đã bật chế độ video dài cho bước xuất video."))
            self.events.put(("log", "Đang xuất video từ timeline đã chỉnh..."))
            result = render_reviewed_segments(
                request=request,
                config=self.config_data,
                job_id=self.analysis.job_id,
                segments=self.segments,
                progress_callback=lambda progress: self.events.put(("progress", progress)),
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
            elif event == "progress":
                self._on_pipeline_progress(payload)
            elif event == "error":
                self._on_error(str(payload))

    def _on_analysis_done(self, result: AnalysisResult) -> None:
        self.analysis = result
        self.segments = list(result.segments)
        self._refresh_timeline()
        self.timeline_panel.show()
        self._append_log(f"Tiến trình {result.job_id} đã phân tích xong")
        self._append_log(f"Số câu: {len(result.segments)}")
        if result.chunks:
            self._set_chunk_rows(result.chunks, active_step="analyze")
        self._set_progress(64, "Hoàn tất")
        self._finish_worker("Xuất video")

    def _on_render_done(self, result: JobResult) -> None:
        self.last_result = result
        self.output_path.setText(str(result.output_video))
        self.output_player_widget.set_video(str(result.output_video))
        self._append_log(f"Tiến trình {result.job_id} đã xuất video xong")
        self._append_log(f"Video đầu ra: {result.output_video}")
        if result.chunks:
            self._set_chunk_rows(result.chunks, active_step="render")
        self._set_progress(100, "Hoàn tất")
        self._finish_worker("Xuất lại video")
        self.tab_widget.setTabEnabled(1, True)
        self.post_prod_widget.reload_data()

    def _on_error(self, message: str) -> None:
        self._append_log(message)
        self._set_progress(100, "Lỗi")
        self.status_label.setStyleSheet(f"color: {ERROR};")
        self._finish_worker("Thử lại")

    def _finish_worker(self, text: str) -> None:
        self.worker_running = False
        self.run_button.setText(text)
        self.run_button.setEnabled(True)

    def _tick(self) -> None:
        if self.worker_running and self.started_at is not None:
            elapsed = int(time.time() - self.started_at)
            self.elapsed_label.setText(f"{elapsed // 60}:{elapsed % 60:02d}")
            if self.progress.value() < 92:
                self.progress.setValue(self.progress.value() + 1)

    def _set_progress(self, value: int, status: str) -> None:
        self.progress.setValue(value)
        self.status_label.setText(status)
        self.status_label.setStyleSheet(f"color: {SUCCESS if status == 'Hoàn tất' else TEXT};")

    def _on_long_video_toggled(self, checked: bool) -> None:
        if checked:
            self.chunk_queue_panel.show()
            if self.chunk_table.rowCount() == 0:
                self.chunk_summary_label.setText("Sẽ hiển thị sau khi bấm Phân tích")
        elif not self.worker_running and self.chunk_table.rowCount() == 0:
            self.chunk_queue_panel.hide()

    def _on_pipeline_progress(self, progress: PipelineProgress) -> None:
        self._append_log(progress.message)
        if progress.total_chunks:
            base = 12 if progress.step in {"split", "analyze"} else 72
            span = 50 if progress.step in {"split", "analyze"} else 25
            self.progress.setValue(min(98, base + int(span * progress.progress)))
        if progress.chunks:
            self._set_chunk_rows(progress.chunks, active_step=progress.step, active_index=progress.chunk_index)
        elif progress.total_chunks:
            self._ensure_chunk_rows(progress.total_chunks)
            self.chunk_summary_label.setText(f"Tổng đoạn: {progress.total_chunks}")
            self.chunk_queue_panel.show()
        self.status_label.setText(progress.message)

    def _reset_chunk_queue(self) -> None:
        self.chunk_table.setRowCount(0)
        self.chunk_summary_label.setText("Chưa có đoạn")
        if not self.long_video_check.isChecked():
            self.chunk_queue_panel.hide()

    def _ensure_chunk_rows(self, total_chunks: int) -> None:
        if total_chunks <= 0:
            return
        self.chunk_queue_panel.show()
        self.chunk_table.setRowCount(total_chunks)
        for row in range(total_chunks):
            if self.chunk_table.item(row, 0) is None:
                self.chunk_table.setItem(row, 0, QTableWidgetItem(str(row + 1)))
                self.chunk_table.setItem(row, 1, QTableWidgetItem("Đang tính"))
                self.chunk_table.setItem(row, 2, QTableWidgetItem("Chờ xử lý"))
                self.chunk_table.setItem(row, 3, QTableWidgetItem("Đang chờ"))

    def _set_chunk_rows(
        self,
        chunks: list[VideoChunk],
        *,
        active_step: str,
        active_index: int = 0,
    ) -> None:
        if not chunks:
            return
        self.chunk_queue_panel.show()
        self.chunk_table.setRowCount(len(chunks))
        done = 0
        waiting = 0
        failed = 0
        for row, chunk in enumerate(chunks):
            status = chunk.status
            if active_index and chunk.index == active_index and status == "pending":
                status = "processing"
            if status == "completed":
                done += 1
            elif status == "failed":
                failed += 1
            elif status == "pending":
                waiting += 1
            self.chunk_table.setItem(row, 0, QTableWidgetItem(str(chunk.index)))
            self.chunk_table.setItem(row, 1, QTableWidgetItem(self._format_chunk_range(chunk)))
            self.chunk_table.setItem(row, 2, QTableWidgetItem(self._chunk_step_label(active_step, chunk, status)))
            self.chunk_table.setItem(row, 3, QTableWidgetItem(self._chunk_status_label(status)))
        self.chunk_summary_label.setText(
            f"Tổng đoạn: {len(chunks)} | Xong: {done} | Chờ: {waiting} | Lỗi: {failed}"
        )

    def _format_chunk_range(self, chunk: VideoChunk) -> str:
        return f"{self._format_seconds(chunk.start)} - {self._format_seconds(chunk.end)}"

    def _format_seconds(self, value: float) -> str:
        total = max(0, int(value))
        hours = total // 3600
        minutes = (total % 3600) // 60
        seconds = total % 60
        if hours:
            return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
        return f"{minutes:02d}:{seconds:02d}"

    def _chunk_step_label(self, active_step: str, chunk: VideoChunk, status: str) -> str:
        if status == "completed":
            return {
                "analyzed": "Đã phân tích",
                "rendered": "Đã lồng tiếng",
            }.get(chunk.step, "Hoàn thành")
        if status == "failed":
            return "Lỗi"
        return {
            "split": "Tách video",
            "analyze": "Nhận diện / dịch",
            "render": "Lồng tiếng / render",
            "merge": "Ghép video",
        }.get(active_step, "Chờ xử lý")

    def _chunk_status_label(self, status: str) -> str:
        return {
            "pending": "Đang chờ",
            "processing": "Đang xử lý",
            "completed": "Hoàn thành",
            "failed": "Lỗi",
        }.get(status, status)

    def _append_log(self, line: str) -> None:
        self.log_text.append(line)

    def _refresh_timeline(self) -> None:
        self.timeline.setRowCount(len(self.segments))
        for row, segment in enumerate(self.segments):
            self.timeline.setItem(row, 0, QTableWidgetItem(str(round_time(segment.start))))
            self.timeline.setItem(row, 1, QTableWidgetItem(str(round_time(segment.end))))
            self.timeline.setItem(row, 2, QTableWidgetItem(segment.source_text))
            self.timeline.setItem(row, 3, QTableWidgetItem(segment.translated_text))
            for column in range(4):
                self.timeline.item(row, column).setData(Qt.UserRole, segment.id)

        self.timeline.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.timeline.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        # Calculate exact height of the table based on the rows and header
        rows_height = 0
        for i in range(self.timeline.rowCount()):
            h = self.timeline.rowHeight(i)
            rows_height += h if h > 0 else 30

        header_height = self.timeline.horizontalHeader().height()
        if header_height <= 0:
            header_height = 30

        total_table_height = rows_height + header_height + self.timeline.frameWidth() * 2 + 10
        total_table_height = max(total_table_height, 300)
        self.timeline.setFixedHeight(total_table_height)

    def _load_selected_segment(self) -> None:
        row = self.timeline.currentRow()
        if row < 0 or not self.timeline.item(row, 0):
            return
        segment_id = int(self.timeline.item(row, 0).data(Qt.UserRole))
        self.selected_segment_id = segment_id
        segment = self._selected_segment()
        if not segment:
            return
        self.start_input.setValue(round_time(segment.start))
        self.end_input.setValue(round_time(segment.end))
        self.extra_input.setValue(segment.extra_duration)
        self.proper_input.setText(segment.proper_names)
        self.source_text.setPlainText(segment.source_text)
        self.translated_text.setPlainText(segment.translated_text)

    def _save_selected_segment(self) -> None:
        segment = self._selected_segment()
        if not segment:
            return
        start = self.start_input.value()
        end = self.end_input.value()
        extra = self.extra_input.value()
        updated = update_segment_time(self.segments, segment.id, "start", start)
        updated = update_segment_time(updated, segment.id, "end", end)
        self.segments = [
            Segment(
                id=item.id,
                start=item.start,
                end=item.end,
                source_text=self.source_text.toPlainText().strip() if item.id == segment.id else item.source_text,
                translated_text=self.translated_text.toPlainText().strip()
                if item.id == segment.id
                else item.translated_text,
                extra_duration=extra if item.id == segment.id else item.extra_duration,
                proper_names=self.proper_input.text().strip() if item.id == segment.id else item.proper_names,
            )
            for item in updated
        ]
        self._refresh_timeline()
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
            Segment(segment.id, segment.start, midpoint, source_a, translated_a, proper_names=segment.proper_names),
            Segment(next_id, midpoint, segment.end, source_b, translated_b, proper_names=segment.proper_names),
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
        self._append_log(f"Đã gộp câu #{segment.id} với câu dưới")

    def _replace_segment(self, segment_id: int, replacement: list[Segment]) -> None:
        index = next((position for position, item in enumerate(self.segments) if item.id == segment_id), -1)
        if index < 0:
            return
        self.segments = self.segments[:index] + replacement + self.segments[index + 1 :]
        self._refresh_timeline()

    def _selected_segment(self) -> Segment | None:
        if self.selected_segment_id is None:
            return None
        return next((item for item in self.segments if item.id == self.selected_segment_id), None)

    def _output_folder(self) -> Path:
        return getattr(self, "output_folder_override", self.config_data.paths.output_dir)

    def _sync_device_label(self) -> None:
        self.device_label.setText("CUDA" if self.cuda_radio.isChecked() else "CPU")


class InteractiveCanvas(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.background_image = None
        self.mask_rect = QRect(50, 280, 540, 50)
        self.logo_rect = QRect(520, 20, 70, 70)
        self.extra_blur_rects: list[QRect] = []
        self.text_items: list[PostText] = []
        self.enable_mask = True
        self.enable_logo = False
        self.logo_pixmap = None
        self.mask_style = "blur"
        self.mask_color = QColor(0, 0, 0)
        self.mask_alpha = 150
        self.blur_style = "blur"
        self.blur_color = QColor(0, 0, 0)
        self.blur_alpha = 140
        
        self.drag_start = None
        self.active_rect = None  # 'mask' or 'logo'
        self.active_handle = None  # 'move' or 'resize'
        
        self.setMouseTracking(True)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        old_size = event.oldSize()
        new_size = event.size()
        if old_size.width() > 0 and old_size.height() > 0:
            rx = new_size.width() / old_size.width()
            ry = new_size.height() / old_size.height()
            
            # Scale mask_rect
            mx1 = int(self.mask_rect.left() * rx)
            my1 = int(self.mask_rect.top() * ry)
            mw = int(self.mask_rect.width() * rx)
            mh = int(self.mask_rect.height() * ry)
            self.mask_rect = QRect(mx1, my1, max(20, mw), max(20, mh))
            
            # Scale logo_rect
            lx1 = int(self.logo_rect.left() * rx)
            ly1 = int(self.logo_rect.top() * ry)
            lw = int(self.logo_rect.width() * rx)
            lh = int(self.logo_rect.height() * ry)
            self.logo_rect = QRect(lx1, ly1, max(20, lw), max(20, lh))
            self.extra_blur_rects = [
                QRect(
                    int(rect.left() * rx),
                    int(rect.top() * ry),
                    max(20, int(rect.width() * rx)),
                    max(20, int(rect.height() * ry)),
                )
                for rect in self.extra_blur_rects
            ]
            self.text_items = [
                PostText(
                    text=item.text,
                    rect=DesignRect(
                        x=int(item.rect.x * rx),
                        y=int(item.rect.y * ry),
                        width=max(30, int(item.rect.width * rx)),
                        height=max(24, int(item.rect.height * ry)),
                    ),
                    font_size=item.font_size,
                    color=item.color,
                )
                for item in self.text_items
            ]

    def set_background(self, pixmap: QPixmap):
        self.background_image = pixmap
        self.update()

    def set_logo_pixmap(self, pixmap: QPixmap):
        self.logo_pixmap = pixmap
        self.update()

    def add_blur_rect(self):
        w = max(120, int(self.width() * 0.36))
        h = max(60, int(self.height() * 0.16))
        x = max(0, (self.width() - w) // 2)
        y = max(0, int(self.height() * 0.58))
        self.extra_blur_rects.append(QRect(x, y, w, h))
        self.active_rect = ("blur", len(self.extra_blur_rects) - 1)
        self.update()

    def remove_active_extra(self):
        if not isinstance(self.active_rect, tuple):
            return
        kind, index = self.active_rect
        if kind == "blur" and 0 <= index < len(self.extra_blur_rects):
            self.extra_blur_rects.pop(index)
        elif kind == "text" and 0 <= index < len(self.text_items):
            self.text_items.pop(index)
        self.active_rect = None
        self.active_handle = None
        self.update()

    def add_text_item(self, text: str, font_size: int):
        text = text.strip()
        if not text:
            return
        w = max(180, int(self.width() * 0.42))
        h = max(46, int(self.height() * 0.14))
        x = max(0, (self.width() - w) // 2)
        y = max(0, int(self.height() * 0.18))
        self.text_items.append(PostText(text=text, rect=DesignRect(x, y, w, h), font_size=font_size))
        self.active_rect = ("text", len(self.text_items) - 1)
        self.update()

    def _text_qrect(self, index: int) -> QRect:
        item = self.text_items[index]
        return QRect(item.rect.x, item.rect.y, item.rect.width, item.rect.height)

    def _set_text_qrect(self, index: int, rect: QRect):
        item = self.text_items[index]
        self.text_items[index] = PostText(
            text=item.text,
            rect=DesignRect(rect.x(), rect.y(), rect.width(), rect.height()),
            font_size=item.font_size,
            color=item.color,
        )

    def _rect_for_active(self):
        if self.active_rect == "mask":
            return QRect(self.mask_rect)
        if self.active_rect == "logo":
            return QRect(self.logo_rect)
        if isinstance(self.active_rect, tuple):
            kind, index = self.active_rect
            if kind == "blur" and 0 <= index < len(self.extra_blur_rects):
                return QRect(self.extra_blur_rects[index])
            if kind == "text" and 0 <= index < len(self.text_items):
                return self._text_qrect(index)
        return None

    def _set_rect_for_active(self, rect: QRect):
        if self.active_rect == "mask":
            self.mask_rect = rect
        elif self.active_rect == "logo":
            self.logo_rect = rect
        elif isinstance(self.active_rect, tuple):
            kind, index = self.active_rect
            if kind == "blur" and 0 <= index < len(self.extra_blur_rects):
                self.extra_blur_rects[index] = rect
            elif kind == "text" and 0 <= index < len(self.text_items):
                self._set_text_qrect(index, rect)

    def mousePressEvent(self, event):
        pos = event.position().toPoint() if hasattr(event, 'position') else event.pos()

        for index in reversed(range(len(self.text_items))):
            rect = self._text_qrect(index)
            br = rect.bottomRight()
            if (pos - br).manhattanLength() < 12:
                self.active_rect = ("text", index)
                self.active_handle = 'resize'
                return
            if rect.contains(pos):
                self.active_rect = ("text", index)
                self.active_handle = 'move'
                self.drag_start = pos - rect.topLeft()
                return

        for index in reversed(range(len(self.extra_blur_rects))):
            rect = self.extra_blur_rects[index]
            br = rect.bottomRight()
            if (pos - br).manhattanLength() < 12:
                self.active_rect = ("blur", index)
                self.active_handle = 'resize'
                return
            if rect.contains(pos):
                self.active_rect = ("blur", index)
                self.active_handle = 'move'
                self.drag_start = pos - rect.topLeft()
                return
        
        # Check logo first if enabled
        if self.enable_logo:
            br = self.logo_rect.bottomRight()
            # 12px margin for resize handle
            if (pos - br).manhattanLength() < 12:
                self.active_rect = 'logo'
                self.active_handle = 'resize'
                return
            elif self.logo_rect.contains(pos):
                self.active_rect = 'logo'
                self.active_handle = 'move'
                self.drag_start = pos - self.logo_rect.topLeft()
                return

        # Check mask if enabled
        if self.enable_mask:
            br = self.mask_rect.bottomRight()
            if (pos - br).manhattanLength() < 12:
                self.active_rect = 'mask'
                self.active_handle = 'resize'
                return
            elif self.mask_rect.contains(pos):
                self.active_rect = 'mask'
                self.active_handle = 'move'
                self.drag_start = pos - self.mask_rect.topLeft()
                return

        self.active_rect = None
        self.active_handle = None

    def mouseMoveEvent(self, event):
        pos = event.position().toPoint() if hasattr(event, 'position') else event.pos()
        
        # Cursor change on hover
        near_mask_br = (pos - self.mask_rect.bottomRight()).manhattanLength() < 12 if self.enable_mask else False
        near_logo_br = (pos - self.logo_rect.bottomRight()).manhattanLength() < 12 if self.enable_logo else False
        near_extra_br = any((pos - rect.bottomRight()).manhattanLength() < 12 for rect in self.extra_blur_rects)
        near_text_br = any((pos - self._text_qrect(i).bottomRight()).manhattanLength() < 12 for i in range(len(self.text_items)))
        
        if near_mask_br or near_logo_br or near_extra_br or near_text_br:
            self.setCursor(Qt.SizeBDiagCursor)
        elif (
            (self.enable_mask and self.mask_rect.contains(pos))
            or (self.enable_logo and self.logo_rect.contains(pos))
            or any(rect.contains(pos) for rect in self.extra_blur_rects)
            or any(self._text_qrect(i).contains(pos) for i in range(len(self.text_items)))
        ):
            self.setCursor(Qt.SizeAllCursor)
        else:
            self.setCursor(Qt.ArrowCursor)

        if not self.active_rect:
            return

        rect = self._rect_for_active()
        if rect is None:
            return
        if self.active_handle == 'move':
            new_top_left = pos - self.drag_start
            new_top_left.setX(max(0, min(new_top_left.x(), self.width() - rect.width())))
            new_top_left.setY(max(0, min(new_top_left.y(), self.height() - rect.height())))
            rect.moveTo(new_top_left)
        elif self.active_handle == 'resize':
            w = max(20, min(pos.x() - rect.left(), self.width() - rect.left()))
            h = max(20, min(pos.y() - rect.top(), self.height() - rect.top()))
            rect.setSize(QSize(w, h))
        self._set_rect_for_active(rect)

        self.update()
        p = self.parent()
        while p:
            if hasattr(p, "on_canvas_rect_changed"):
                p.on_canvas_rect_changed()
                break
            p = p.parent()

    def mouseReleaseEvent(self, event):
        self.active_handle = None
        self.drag_start = None
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        # Background
        if self.background_image and not self.background_image.isNull():
            scaled_bg = self.background_image.scaled(self.size(), Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
            painter.drawPixmap(self.rect(), scaled_bg)
            
        else:
            painter.fillRect(self.rect(), QColor(8, 13, 26))
            painter.setPen(QPen(QColor(44, 36, 84), 1))
            painter.drawText(self.rect(), Qt.AlignCenter, "Không có hình ảnh preview")

        # Mask box border & overlay
        if self.enable_mask:
            source = scaled_bg if self.background_image and not self.background_image.isNull() else None
            draw_soft_mask_overlay(
                painter,
                self.mask_rect,
                source,
                self.mask_rect,
                draw_edit_handles=True,
                style=self.mask_style,
                color=self.mask_color,
                alpha=self.mask_alpha,
            )

        # Logo
        if self.enable_logo:
            if self.logo_pixmap and not self.logo_pixmap.isNull():
                painter.drawPixmap(self.logo_rect, self.logo_pixmap)
            else:
                painter.fillRect(self.logo_rect, QColor(52, 152, 219, 100))
                painter.setPen(QPen(QColor(52, 152, 219), 2, Qt.DashLine))
                painter.drawRect(self.logo_rect)
                painter.setPen(QColor(255, 255, 255))
                painter.drawText(self.logo_rect, Qt.AlignCenter, "LOGO")
            painter.fillRect(QRect(self.logo_rect.right() - 6, self.logo_rect.bottom() - 6, 6, 6), QColor(52, 152, 219))

        for index, rect in enumerate(self.extra_blur_rects):
            source = scaled_bg if self.background_image and not self.background_image.isNull() else None
            draw_soft_mask_overlay(
                painter,
                rect,
                source,
                rect,
                draw_edit_handles=False,
                style=self.blur_style,
                color=self.blur_color,
                alpha=self.blur_alpha,
            )
            pen_color = QColor("#f59e0b") if self.active_rect == ("blur", index) else QColor("#fbbf24")
            painter.setPen(QPen(pen_color, 2, Qt.DashLine))
            painter.drawRect(rect)
            painter.fillRect(QRect(rect.right() - 6, rect.bottom() - 6, 6, 6), pen_color)

        for index, item in enumerate(self.text_items):
            rect = self._text_qrect(index)
            font = painter.font()
            font.setPointSize(max(8, int(item.font_size * self.height() / 360)))
            font.setBold(True)
            painter.setFont(font)
            painter.setPen(QColor(0, 0, 0))
            for dx, dy in [(-1, -1), (-1, 1), (1, -1), (1, 1)]:
                painter.drawText(rect.translated(dx, dy), Qt.AlignCenter | Qt.TextWordWrap, item.text)
            painter.setPen(QColor(255, 255, 255))
            painter.drawText(rect, Qt.AlignCenter | Qt.TextWordWrap, item.text)
            pen_color = QColor("#38bdf8") if self.active_rect == ("text", index) else QColor("#7dd3fc")
            painter.setPen(QPen(pen_color, 2, Qt.DashLine))
            painter.drawRect(rect)
            painter.fillRect(QRect(rect.right() - 6, rect.bottom() - 6, 6, 6), pen_color)


class PostProductionWidget(QWidget):
    post_process_finished = Signal(bool, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.main_win = parent
        
        self.config_data = parent.config_data if parent else None
        self.last_result = None
        self.segments: list[Segment] = []
        self.video_width = 1280
        self.video_height = 720
        self.logo_path = ""
        self._post_process_autoplay = False
        self._download_after_render = False
        self._post_output_ready = False
        self.post_process_finished.connect(self._handle_post_process_finished)

        self.root_layout = QVBoxLayout(self)
        self.root_layout.setContentsMargins(0, 0, 0, 0)
        self.clear()

    def clear(self):
        self._clear_layout(self.root_layout)
        placeholder = QLabel("Xuất video xong thì tab Hậu kỳ sẽ sẵn sàng.")
        placeholder.setAlignment(Qt.AlignCenter)
        placeholder.setStyleSheet(f"color: {MUTED}; font-size: 14px; font-weight: 700; background: {BG};")
        self.root_layout.addWidget(placeholder)

    def reload_data(self):
        if not self.main_win or not self.main_win.last_result or not self.main_win.last_result.output_video.is_file():
            self.clear()
            return
        if hasattr(self, "player_widget"):
            self.player_widget.pause()
        self._clear_layout(self.root_layout)
        self.config_data = self.main_win.config_data
        self.last_result = self.main_win.last_result
        self.segments = self.main_win.segments
        self.video_width = 1280
        self.video_height = 720
        self.logo_path = ""
        self._post_process_autoplay = False
        self._download_after_render = False
        self._post_output_ready = False
        self.setup_ui()
        self.load_preview_and_resolution()

    def _clear_layout(self, layout):
        while layout.count():
            item = layout.takeAt(0)
            child_layout = item.layout()
            widget = item.widget()
            if child_layout is not None:
                self._clear_layout(child_layout)
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        
    def setup_ui(self):
        main_layout = QHBoxLayout()
        main_layout.setSpacing(15)
        main_layout.setContentsMargins(15, 15, 15, 15)
        self.root_layout.addLayout(main_layout)
        
        # Left side: Canvas panel
        self.canvas_panel = QFrame()
        self.canvas_panel.setObjectName("videoCard")
        self.canvas_panel.setStyleSheet(f"QFrame#videoCard {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 8px; }}")
        canvas_layout = QVBoxLayout(self.canvas_panel)
        canvas_layout.setContentsMargins(10, 10, 10, 10)
        
        self.left_stack = QStackedWidget()
        canvas_layout.addWidget(self.left_stack)
        
        # Stack page 0: Edit Canvas Configuration
        config_widget = QWidget()
        config_layout = QVBoxLayout(config_widget)
        config_layout.setContentsMargins(0, 0, 0, 0)
        config_layout.setSpacing(10)
        
        self.canvas_area = QWidget(config_widget)
        self.canvas_area.setObjectName("canvasArea")
        self.canvas_area.setStyleSheet(f"QWidget#canvasArea {{ background: #080d1a; border-radius: 6px; }}")
        self.canvas_area.installEventFilter(self)
        config_layout.addWidget(self.canvas_area, 1)

        self.canvas = InteractiveCanvas(self.canvas_area)
        
        self.coord_label = QLabel("Kéo thả các khung trên màn hình để di chuyển và thay đổi kích thước")
        self.coord_label.setFixedHeight(18)
        self.coord_label.setStyleSheet(f"color: {MUTED}; font-size: 11px;")
        config_layout.addWidget(self.coord_label, 0, Qt.AlignCenter)
        
        self.left_stack.addWidget(config_widget)
        
        # Stack page 1: Embedded Video Player
        player_container = QWidget()
        player_container_layout = QVBoxLayout(player_container)
        player_container_layout.setContentsMargins(0, 0, 0, 0)
        player_container_layout.setSpacing(10)
        
        self.player_widget = VideoPlayerWidget(self)
        player_container_layout.addWidget(self.player_widget)
        
        self.back_to_edit_btn = QPushButton("Quay lại chỉnh sửa cấu hình")
        self.back_to_edit_btn.setStyleSheet(f"background-color: {SURFACE_2}; color: {TEXT}; border: 1px solid {BORDER}; padding: 6px 12px; border-radius: 4px; font-weight: bold;")
        self.back_to_edit_btn.clicked.connect(self.show_canvas_page)
        player_container_layout.addWidget(self.back_to_edit_btn)
        
        self.left_stack.addWidget(player_container)

        # Play button layout (always visible at bottom of left panel)
        play_layout = QHBoxLayout()
        play_layout.addStretch()
        
        self.play_btn = QPushButton(" ▶ Phát thử ")
        self.play_btn.setFixedSize(140, 46)
        self.play_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: #a100ff;
                color: #58d68d;
                border: 1px solid {BORDER};
                border-radius: 8px;
                font-size: 16px;
                font-weight: bold;
                padding-bottom: 2px;
                padding-left: 2px;
            }}
            QPushButton:hover {{
                background-color: #b22cff;
            }}
            QPushButton:pressed {{
                background-color: #8c00dd;
            }}
            QPushButton:disabled {{
                background-color: {SURFACE_2};
                color: {MUTED};
            }}
        """)
        self.play_btn.clicked.connect(self.play_video_action)
        play_layout.addWidget(self.play_btn)
        
        play_layout.addStretch()
        canvas_layout.addLayout(play_layout)
        
        main_layout.addWidget(self.canvas_panel, 3)
        
        # Right side: Control panel (wrapped in a ScrollArea to prevent overlapping)
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setObjectName("controlScroll")
        scroll_area.setStyleSheet(f"""
            QScrollArea#controlScroll {{
                background: {SURFACE};
                border: 1px solid {BORDER};
                border-radius: 8px;
            }}
            QScrollArea#controlScroll > QWidget {{
                background: {SURFACE};
            }}
        """)
        
        control_panel = QWidget()
        control_layout = QVBoxLayout(control_panel)
        control_layout.setSpacing(12)
        control_layout.setContentsMargins(12, 12, 12, 12)
        
        # Audio Section
        audio_group = QGroupBox("Âm thanh")
        audio_layout = QVBoxLayout(audio_group)
        audio_layout.setSpacing(8)
        
        # Source volume slider
        src_label_layout = QHBoxLayout()
        src_label_layout.addWidget(QLabel("Âm lượng âm thanh gốc:"))
        self.src_vol_val = QLabel("50%")
        src_label_layout.addWidget(self.src_vol_val, 0, Qt.AlignRight)
        audio_layout.addLayout(src_label_layout)
        
        self.src_vol_slider = QSlider(Qt.Horizontal)
        self.src_vol_slider.setRange(0, 200)
        self.src_vol_slider.setValue(50)
        self.src_vol_slider.valueChanged.connect(self.on_volume_changed)
        audio_layout.addWidget(self.src_vol_slider)
        
        # Dubbed volume slider
        dub_label_layout = QHBoxLayout()
        dub_label_layout.addWidget(QLabel("Âm lượng giọng lồng:"))
        self.dub_vol_val = QLabel("100%")
        dub_label_layout.addWidget(self.dub_vol_val, 0, Qt.AlignRight)
        audio_layout.addLayout(dub_label_layout)
        
        self.dub_vol_slider = QSlider(Qt.Horizontal)
        self.dub_vol_slider.setRange(0, 200)
        self.dub_vol_slider.setValue(100)
        self.dub_vol_slider.valueChanged.connect(self.on_volume_changed)
        audio_layout.addWidget(self.dub_vol_slider)
        
        control_layout.addWidget(audio_group)
        
        # Subtitles & Mask Section
        sub_group = QGroupBox("Che chữ gốc & Phụ đề")
        sub_layout = QVBoxLayout(sub_group)
        sub_layout.setSpacing(8)
        
        self.mask_check = QCheckBox("Bật khung che chữ gốc (Màn đen mờ)")
        self.mask_check.setChecked(True)
        self.mask_check.toggled.connect(self.on_mask_toggled)
        sub_layout.addWidget(self.mask_check)
        
        self.sub_check = QCheckBox("Chèn phụ đề tiếng Việt")
        self.sub_check.setChecked(True)
        self.sub_check.toggled.connect(self.mark_post_output_dirty)
        sub_layout.addWidget(self.sub_check)
        
        # Subtitle mask styling
        self.sub_mask_style_combo = QComboBox()
        self.sub_mask_style_combo.addItems(["Mờ (Blur)", "Đơn sắc (Solid)", "Mảnh ghép (Mosaic)"])
        self.sub_mask_style_combo.currentIndexChanged.connect(self.on_sub_mask_settings_changed)
        
        style_layout = QHBoxLayout()
        style_layout.addWidget(QLabel("Kiểu che:"))
        style_layout.addWidget(self.sub_mask_style_combo, 1)
        sub_layout.addLayout(style_layout)
        
        # Color palette
        color_layout = QHBoxLayout()
        color_layout.addWidget(QLabel("Bảng màu:"))
        self.sub_mask_color_picker_layout = self.create_color_palette(self.on_sub_mask_color_selected)
        color_layout.addLayout(self.sub_mask_color_picker_layout)
        sub_layout.addLayout(color_layout)
        
        # Transparency slider
        alpha_layout = QHBoxLayout()
        alpha_layout.addWidget(QLabel("Độ mờ đục:"))
        self.sub_mask_alpha_slider = QSlider(Qt.Horizontal)
        self.sub_mask_alpha_slider.setRange(0, 255)
        self.sub_mask_alpha_slider.setValue(150)
        self.sub_mask_alpha_slider.valueChanged.connect(self.on_sub_mask_settings_changed)
        alpha_layout.addWidget(self.sub_mask_alpha_slider, 1)
        sub_layout.addLayout(alpha_layout)
        
        font_layout = QHBoxLayout()
        font_layout.addWidget(QLabel("Kích thước chữ:"))
        self.font_size_spin = QDoubleSpinBox()
        self.font_size_spin.setRange(8, 48)
        self.font_size_spin.setValue(16)
        self.font_size_spin.setDecimals(0)
        self.font_size_spin.setSingleStep(1)
        self.font_size_spin.valueChanged.connect(self.mark_post_output_dirty)
        font_layout.addWidget(self.font_size_spin)
        sub_layout.addLayout(font_layout)
        
        control_layout.addWidget(sub_group)
        
        # Logo Section
        logo_group = QGroupBox("Chèn Logo")
        logo_layout = QVBoxLayout(logo_group)
        logo_layout.setSpacing(8)
        
        self.logo_check = QCheckBox("Bật chèn Logo")
        self.logo_check.setChecked(False)
        self.logo_check.toggled.connect(self.on_logo_toggled)
        logo_layout.addWidget(self.logo_check)
        
        logo_btn_layout = QHBoxLayout()
        self.logo_file_btn = QPushButton("Chọn ảnh Logo...")
        self.logo_file_btn.clicked.connect(self.on_choose_logo)
        logo_btn_layout.addWidget(self.logo_file_btn)
        self.logo_status = QLabel("Chưa chọn ảnh")
        self.logo_status.setStyleSheet(f"color: {MUTED};")
        logo_btn_layout.addWidget(self.logo_status, 1)
        logo_layout.addLayout(logo_btn_layout)
        
        control_layout.addWidget(logo_group)

        # Extra blur regions
        blur_group = QGroupBox("Vùng Blur tùy ý")
        blur_layout = QVBoxLayout(blur_group)
        blur_layout.setSpacing(8)
        
        btn_row = QHBoxLayout()
        self.add_blur_btn = QPushButton("Thêm vùng Blur")
        self.add_blur_btn.clicked.connect(self.on_add_blur_rect)
        btn_row.addWidget(self.add_blur_btn, 1)
        self.remove_extra_btn = QPushButton("Xóa vùng đang chọn")
        self.remove_extra_btn.clicked.connect(self.on_remove_active_extra)
        btn_row.addWidget(self.remove_extra_btn, 1)
        blur_layout.addLayout(btn_row)
        
        # Style selection
        self.custom_blur_style_combo = QComboBox()
        self.custom_blur_style_combo.addItems(["Mờ (Blur)", "Đơn sắc (Solid)", "Mảnh ghép (Mosaic)"])
        self.custom_blur_style_combo.currentIndexChanged.connect(self.on_custom_blur_settings_changed)
        
        style_layout2 = QHBoxLayout()
        style_layout2.addWidget(QLabel("Phong cách:"))
        style_layout2.addWidget(self.custom_blur_style_combo, 1)
        blur_layout.addLayout(style_layout2)
        
        # Color palette
        color_layout2 = QHBoxLayout()
        color_layout2.addWidget(QLabel("Màu nền:"))
        self.custom_blur_color_picker_layout = self.create_color_palette(self.on_custom_blur_color_selected)
        color_layout2.addLayout(self.custom_blur_color_picker_layout)
        blur_layout.addLayout(color_layout2)
        
        # Transparency slider
        alpha_layout2 = QHBoxLayout()
        alpha_layout2.addWidget(QLabel("Độ mờ đục:"))
        self.custom_blur_alpha_slider = QSlider(Qt.Horizontal)
        self.custom_blur_alpha_slider.setRange(0, 255)
        self.custom_blur_alpha_slider.setValue(140)
        self.custom_blur_alpha_slider.valueChanged.connect(self.on_custom_blur_settings_changed)
        alpha_layout2.addWidget(self.custom_blur_alpha_slider, 1)
        blur_layout.addLayout(alpha_layout2)
        
        control_layout.addWidget(blur_group)

        # Custom text
        text_group = QGroupBox("Thêm Text")
        text_layout = QVBoxLayout(text_group)
        text_layout.setSpacing(8)
        self.custom_text_input = QLineEdit()
        self.custom_text_input.setPlaceholderText("Nhập text muốn chèn lên video")
        self.custom_text_input.returnPressed.connect(self.on_add_custom_text)
        text_layout.addWidget(self.custom_text_input)
        text_row = QHBoxLayout()
        text_row.addWidget(QLabel("Cỡ chữ:"))
        self.custom_text_size = QDoubleSpinBox()
        self.custom_text_size.setRange(10, 72)
        self.custom_text_size.setDecimals(0)
        self.custom_text_size.setValue(28)
        text_row.addWidget(self.custom_text_size)
        self.add_text_btn = QPushButton("Thêm text")
        self.add_text_btn.clicked.connect(self.on_add_custom_text)
        text_row.addWidget(self.add_text_btn, 1)
        text_layout.addLayout(text_row)
        control_layout.addWidget(text_group)
        
        # Output directory selection
        out_layout = QHBoxLayout()
        out_layout.addWidget(QLabel("Lưu tại:"))
        self.out_path_input = QLineEdit()
        suggested_out = self.last_result.output_video.parent / f"{self.last_result.job_id}_post_processed.mp4"
        self.out_path_input.setText(str(suggested_out))
        self.out_path_input.textChanged.connect(self.mark_post_output_dirty)
        out_layout.addWidget(self.out_path_input, 1)
        out_btn = QPushButton("...")
        out_btn.setFixedWidth(30)
        out_btn.clicked.connect(self.on_choose_output_path)
        out_layout.addWidget(out_btn)
        control_layout.addLayout(out_layout)
        
        # Progress and final actions
        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        control_layout.addWidget(self.progress_bar)
        
        self.status_lbl = QLabel("")
        self.status_lbl.setStyleSheet(f"color: {SUCCESS};")
        control_layout.addWidget(self.status_lbl)
        
        btn_row = QHBoxLayout()
        self.download_btn = QPushButton("Tải về")
        self.download_btn.setStyleSheet(f"background: {ACCENT}; color: {TEXT}; font-weight: bold; padding: 6px;")
        self.download_btn.clicked.connect(self.on_download_video)
        btn_row.addWidget(self.download_btn, 1)
        
        self.close_btn = QPushButton("Thoát")
        self.close_btn.clicked.connect(self._return_to_main_tab)
        btn_row.addWidget(self.close_btn, 1)
        
        control_layout.addLayout(btn_row)
        scroll_area.setWidget(control_panel)
        main_layout.addWidget(scroll_area, 2)

    def _return_to_main_tab(self):
        if hasattr(self, "player_widget"):
            self.player_widget.pause()
        self.main_win.tab_widget.setCurrentIndex(0)

    def eventFilter(self, watched, event):
        if hasattr(self, "canvas_area") and watched is self.canvas_area and event.type() == QEvent.Resize:
            QTimer.singleShot(0, self.adjust_canvas_size)
        return super().eventFilter(watched, event)

    def on_volume_changed(self):
        self.src_vol_val.setText(f"{self.src_vol_slider.value()}%")
        self.dub_vol_val.setText(f"{self.dub_vol_slider.value()}%")
        self.mark_post_output_dirty()
        
    def on_mask_toggled(self, checked):
        self.canvas.enable_mask = checked
        self.canvas.update()
        self.mark_post_output_dirty()
        
    def on_logo_toggled(self, checked):
        self.canvas.enable_logo = checked
        self.canvas.update()
        self.mark_post_output_dirty()

    def mark_post_output_ready(self):
        self._post_output_ready = True

    def mark_post_output_dirty(self, *_args):
        self._post_output_ready = False

    def create_color_palette(self, on_color_selected_callback) -> QHBoxLayout:
        palette_layout = QHBoxLayout()
        palette_layout.setSpacing(6)
        
        colors = [
            ("#000000", "Đen"),
            ("#0d1320", "Xanh đen"),
            ("#222222", "Xám tối"),
            ("#ffffff", "Trắng"),
            ("#1e3a8a", "Xanh lam"),
            ("#065f46", "Xanh lục"),
            ("#991b1b", "Đỏ"),
        ]
        
        for hex_code, name in colors:
            btn = QPushButton()
            btn.setFixedSize(22, 22)
            btn.setToolTip(name)
            btn.setStyleSheet(f"""
                QPushButton {{
                    background-color: {hex_code};
                    border: 2px solid #202944;
                    border-radius: 11px;
                }}
                QPushButton:hover {{
                    border-color: #a100ff;
                }}
            """)
            btn.clicked.connect(lambda checked=False, h=hex_code: on_color_selected_callback(QColor(h)))
            palette_layout.addWidget(btn)
            
        custom_btn = QPushButton("...")
        custom_btn.setFixedSize(26, 22)
        custom_btn.setToolTip("Màu khác...")
        custom_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: #201b4a;
                color: {TEXT};
                border: 1px solid #31235f;
                border-radius: 4px;
                font-size: 11px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: #a100ff;
            }}
        """)
        def choose_custom():
            from PySide6.QtWidgets import QColorDialog
            color = QColorDialog.getColor(QColor(0,0,0,150), self, "Chọn màu")
            if color.isValid():
                on_color_selected_callback(color)
                
        custom_btn.clicked.connect(choose_custom)
        palette_layout.addWidget(custom_btn)
        palette_layout.addStretch()
        
        return palette_layout

    def on_sub_mask_color_selected(self, color: QColor):
        self.canvas.mask_color = color
        self.canvas.update()
        self.mark_post_output_dirty()
        if hasattr(self, 'player_widget') and self.player_widget.overlay:
            self.player_widget.overlay.update()

    def on_sub_mask_settings_changed(self):
        style_map = {0: "blur", 1: "solid", 2: "mosaic"}
        self.canvas.mask_style = style_map.get(self.sub_mask_style_combo.currentIndex(), "blur")
        self.canvas.mask_alpha = self.sub_mask_alpha_slider.value()
        self.canvas.update()
        self.mark_post_output_dirty()
        if hasattr(self, 'player_widget') and self.player_widget.overlay:
            self.player_widget.overlay.update()

    def on_custom_blur_color_selected(self, color: QColor):
        self.canvas.blur_color = color
        self.canvas.update()
        self.mark_post_output_dirty()
        if hasattr(self, 'player_widget') and self.player_widget.overlay:
            self.player_widget.overlay.update()

    def on_custom_blur_settings_changed(self):
        style_map = {0: "blur", 1: "solid", 2: "mosaic"}
        self.canvas.blur_style = style_map.get(self.custom_blur_style_combo.currentIndex(), "blur")
        self.canvas.blur_alpha = self.custom_blur_alpha_slider.value()
        self.canvas.update()
        self.mark_post_output_dirty()
        if hasattr(self, 'player_widget') and self.player_widget.overlay:
            self.player_widget.overlay.update()

    def current_post_design(self) -> PostDesign:
        def qcolor_to_hex(c):
            return f"0x{c.red():02x}{c.green():02x}{c.blue():02x}"
            
        return PostDesign(
            blur_rects=[
                DesignRect(rect.x(), rect.y(), rect.width(), rect.height())
                for rect in self.canvas.extra_blur_rects
            ],
            texts=list(self.canvas.text_items),
            mask_style=getattr(self.canvas, "mask_style", "blur"),
            mask_color=qcolor_to_hex(getattr(self.canvas, "mask_color", QColor(0, 0, 0))),
            mask_alpha=float(getattr(self.canvas, "mask_alpha", 150) / 255.0),
            blur_style=getattr(self.canvas, "blur_style", "blur"),
            blur_color=qcolor_to_hex(getattr(self.canvas, "blur_color", QColor(0, 0, 0))),
            blur_alpha=float(getattr(self.canvas, "blur_alpha", 140) / 255.0),
        )
        
    def on_choose_logo(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Chọn ảnh logo", "", "Hình ảnh (*.png *.jpg *.jpeg *.bmp *.svg)"
        )
        if file_path:
            self.logo_path = file_path
            self.logo_status.setText(Path(file_path).name)
            pix = QPixmap(file_path)
            if not pix.isNull():
                self.canvas.set_logo_pixmap(pix)
                self.logo_check.setChecked(True)
            self.mark_post_output_dirty()
                
    def on_choose_output_path(self):
        file_path, _ = QFileDialog.getSaveFileName(
            self, "Chọn file lưu video", self.out_path_input.text(), "Video Files (*.mp4 *.mkv *.avi);;All Files (*)"
        )
        if file_path:
            self.out_path_input.setText(file_path)
            self.mark_post_output_dirty()

    def on_add_blur_rect(self):
        self.canvas.add_blur_rect()
        self.on_canvas_rect_changed()

    def on_remove_active_extra(self):
        self.canvas.remove_active_extra()
        self.on_canvas_rect_changed()

    def on_add_custom_text(self):
        text = self.custom_text_input.text().strip()
        if not text:
            QMessageBox.warning(self, APP_TITLE, "Vui lòng nhập nội dung text trước.")
            return
        self.canvas.add_text_item(text, int(self.custom_text_size.value()))
        self.custom_text_input.clear()
        self.on_canvas_rect_changed()

    def on_canvas_rect_changed(self):
        mw = self.canvas.mask_rect
        lw = self.canvas.logo_rect
        msg = f"Khung che: X={mw.x()}, Y={mw.y()}, W={mw.width()}, H={mw.height()}"
        if self.canvas.enable_logo:
            msg += f" | Logo: X={lw.x()}, Y={lw.y()}"
        if self.canvas.extra_blur_rects:
            msg += f" | Blur: {len(self.canvas.extra_blur_rects)}"
        if self.canvas.text_items:
            msg += f" | Text: {len(self.canvas.text_items)}"
        self.coord_label.setText(msg)
        self.mark_post_output_dirty()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.adjust_canvas_size()
        
    def adjust_canvas_size(self):
        if (
            not hasattr(self, 'canvas')
            or not hasattr(self, 'canvas_area')
            or not hasattr(self, 'video_width')
            or self.video_height == 0
        ):
            return
        aw = self.canvas_area.width()
        ah = self.canvas_area.height()
        if aw <= 0 or ah <= 0:
            return
            
        pad = 8
        pw = max(1, aw - pad * 2)
        ph = max(1, ah - pad * 2)
        aspect = self.video_width / self.video_height
        cw = pw
        ch = int(pw / aspect)
        if ch > ph:
            ch = ph
            cw = int(ph * aspect)
            
        cx = (aw - cw) // 2
        cy = (ah - ch) // 2
        self.canvas.setGeometry(cx, cy, cw, ch)

    def show_canvas_page(self):
        self.player_widget.pause()
        self.left_stack.setCurrentIndex(0)

    def play_dubbed_video(self):
        if self.last_result and self.last_result.output_video.is_file():
            self.player_widget.use_overlay = True
            self.left_stack.setCurrentIndex(1)
            self.player_widget.set_video(str(self.last_result.output_video))
            self.player_widget.play()
            
    def play_post_video(self):
        out_path = self.out_path_input.text()
        if out_path and Path(out_path).is_file():
            self.player_widget.use_overlay = False
            self.left_stack.setCurrentIndex(1)
            self.player_widget.set_video(out_path)
            self.player_widget.play()

    def play_video_action(self):
        self._post_process_autoplay = False
        self._download_after_render = False
        self.progress_bar.setVisible(False)
        self.status_lbl.setText("Preview trực tiếp: thay đổi thiết kế sẽ hiện ngay khi phát.")
        self.play_dubbed_video()

    def on_download_video(self):
        out_path = self.out_path_input.text()
        if not out_path or not Path(out_path).is_file() or not self._post_output_ready:
            self._post_process_autoplay = False
            self._download_after_render = True
            self.on_start_post_process()
            return
        self._save_rendered_video(out_path)
            
    def _save_rendered_video(self, out_path: str):
        file_path, _ = QFileDialog.getSaveFileName(
            self, "Tải video về máy", "video_hau_ky.mp4", "Video Files (*.mp4 *.mkv *.avi);;All Files (*)"
        )
        if file_path:
            try:
                import shutil
                shutil.copy2(out_path, file_path)
                QMessageBox.information(self, "Thành công", f"Đã lưu video tại: {file_path}")
            except Exception as e:
                QMessageBox.critical(self, "Lỗi", f"Không thể lưu file: {e}")

    def load_preview_and_resolution(self):
        video_path = self.main_win.input_path.text()
        if not video_path or not Path(video_path).is_file():
            video_path = str(self.last_result.output_video)
            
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
            self.main_win._append_log(f"Lỗi khi đọc độ phân giải video: {e}")
            
        aspect = self.video_width / self.video_height if self.video_height > 0 else 16/9
        cw = 640
        ch = int(640 / aspect)
        if ch > 360:
            ch = 360
            cw = int(360 * aspect)
        self.canvas.resize(cw, ch)
        
        self.canvas.mask_rect = QRect(int(cw*0.08), int(ch*0.78), int(cw*0.84), int(ch*0.14))
        logo_size = int(cw * 0.10)
        self.canvas.logo_rect = QRect(int(cw*0.87), int(ch*0.04), logo_size, logo_size)
        self.canvas.extra_blur_rects = []
        self.canvas.text_items = []
        
        temp_img = self.last_result.job_dir / "preview_frame.jpg"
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
                self.main_win._append_log(f"Lỗi khi trích xuất preview frame: {ex}")
                
        if temp_img.is_file():
            pix = QPixmap(str(temp_img))
            if not pix.isNull():
                self.canvas.set_background(pix)
        QTimer.singleShot(0, self.adjust_canvas_size)

    def on_start_post_process(self):
        out_path = self.out_path_input.text()
        if not out_path:
            QMessageBox.warning(self, APP_TITLE, "Vui lòng chọn đường dẫn lưu video đầu ra.")
            return
            
        self.play_btn.setEnabled(False)
        self.download_btn.setEnabled(False)
        self.close_btn.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 0)
        self.status_lbl.setText("Đang xuất video hậu kỳ để tải về...")
        
        threading.Thread(target=self.post_process_worker, daemon=True).start()

    def post_process_worker(self):
        import shutil
        try:
            srt_path = self.last_result.job_dir / "subtitles_vi.srt"
            if self.sub_check.isChecked():
                self.write_srt(self.segments, srt_path)
                
            ffmpeg_bin = shutil.which("ffmpeg")
            if not ffmpeg_bin:
                raise FileNotFoundError("Không tìm thấy ffmpeg trên hệ thống.")
                
            original_video = self.main_win.input_path.text()
            dubbed_audio = self.last_result.job_dir / "final_audio_vi.wav"
            if not dubbed_audio.is_file():
                dubbed_audio = self.last_result.job_dir / "final_audio_tts.wav"
                
            if not Path(original_video).is_file():
                raise FileNotFoundError(f"Không tìm thấy video gốc: {original_video}")
            if not Path(dubbed_audio).is_file():
                raise FileNotFoundError(f"Không tìm thấy file âm thanh lồng tiếng: {dubbed_audio}")
                
            out_path = Path(self.out_path_input.text())
            out_path.parent.mkdir(parents=True, exist_ok=True)
            
            cmd = ["ffmpeg", "-y", "-i", str(original_video), "-i", str(dubbed_audio)]
            
            if self.logo_check.isChecked() and self.logo_path and Path(self.logo_path).is_file():
                cmd += ["-i", str(self.logo_path)]
                
            cw = self.canvas.width()
            ch = self.canvas.height()
            
            video_filters = []
            last_v_stream = "0:v"
            has_video_filters = False
            
            design = self.current_post_design()
            
            if self.mask_check.isChecked():
                mw = self.canvas.mask_rect
                mw_val = max(1, int(mw.width() * self.video_width / cw))
                mh_val = max(1, int(mw.height() * self.video_height / ch))
                mx = max(0, min(self.video_width - mw_val, int(mw.x() * self.video_width / cw)))
                my = max(0, min(self.video_height - mh_val, int(mw.y() * self.video_height / ch)))
                
                style = design.mask_style
                color = design.mask_color
                alpha = design.mask_alpha
                
                if style == "solid":
                    mask_chain = f"[v_crop]crop=w={mw_val}:h={mh_val}:x={mx}:y={my},drawbox=color={color}@{alpha}:t=fill[v_blurred]"
                elif style == "mosaic":
                    mask_chain = (
                        f"[v_crop]crop=w={mw_val}:h={mh_val}:x={mx}:y={my},"
                        f"scale=w='max(4,iw/16)':h='max(4,ih/16)',scale=w={mw_val}:h={mh_val}:flags=neighbor,"
                        f"drawbox=color={color}@{alpha}:t=fill[v_blurred]"
                    )
                else: # "blur"
                    radius = max(8, min(32, mw_val // 5, mh_val // 3))
                    mask_chain = f"[v_crop]crop=w={mw_val}:h={mh_val}:x={mx}:y={my},boxblur={radius}:12,drawbox=color={color}@{alpha}:t=fill[v_blurred]"

                video_filters.append(
                    f"[{last_v_stream}]split[v_base][v_crop];"
                    f"{mask_chain};"
                    f"[v_base][v_blurred]overlay=x={mx}:y={my}[v_mask]"
                )
                last_v_stream = "v_mask"
                has_video_filters = True
            blur_filters, last_v_stream = build_extra_blur_filters(
                design=design,
                input_stream=last_v_stream,
                canvas_size=(cw, ch),
                video_size=(self.video_width, self.video_height),
            )
            if blur_filters:
                video_filters.extend(blur_filters)
                has_video_filters = True
                
            if self.logo_check.isChecked() and self.logo_path and Path(self.logo_path).is_file():
                lw = self.canvas.logo_rect
                lw_val = max(1, int(lw.width() * self.video_width / cw))
                lh_val = max(1, int(lw.height() * self.video_height / ch))
                lx = max(0, min(self.video_width - lw_val, int(lw.x() * self.video_width / cw)))
                ly = max(0, min(self.video_height - lh_val, int(lw.y() * self.video_height / ch)))
                
                video_filters.append(f"[2:v]scale={lw_val}:{lh_val}[logo_scaled]")
                video_filters.append(f"[{last_v_stream}][logo_scaled]overlay=x={lx}:y={ly}[v_logo]")
                last_v_stream = "v_logo"
                has_video_filters = True
                
            if self.sub_check.isChecked() and srt_path.is_file():
                srt_path_str = str(srt_path.as_posix()).replace(":", "\\:")
                fs = int(self.font_size_spin.value())
                video_filters.append(f"[{last_v_stream}]subtitles='{srt_path_str}':force_style='FontSize={fs}'[v_sub]")
                last_v_stream = "v_sub"
                has_video_filters = True

            text_filters, last_v_stream = build_text_filters(
                design=design,
                input_stream=last_v_stream,
                canvas_size=(cw, ch),
                video_size=(self.video_width, self.video_height),
            )
            if text_filters:
                video_filters.extend(text_filters)
                has_video_filters = True
                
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
            src_vol = self.src_vol_slider.value() / 100.0
            dub_vol = self.dub_vol_slider.value() / 100.0
            
            if has_audio:
                audio_filters.append(f"[0:a]volume={src_vol}[src_vol]")
                audio_filters.append(f"[1:a]volume={dub_vol}[dub_vol]")
                audio_filters.append("[src_vol][dub_vol]amix=inputs=2:duration=longest[a_out]")
            else:
                audio_filters.append(f"[1:a]volume={dub_vol}[a_out]")
                
            filter_complex = ";".join(video_filters + audio_filters)
            
            video_map = f"[{last_v_stream}]" if has_video_filters else "0:v"
            cmd += [
                "-filter_complex", filter_complex,
                "-map", video_map,
                "-map", "[a_out]",
                "-c:v", "libx264",
                "-preset", "ultrafast",
                "-crf", "24",
                "-pix_fmt", "yuv420p",
                "-c:a", "aac",
                "-movflags", "+faststart",
                str(out_path)
            ]
            
            self.main_win._append_log(f"Chạy lệnh hậu kỳ: {' '.join(cmd)}")
            subprocess.run(cmd, check=True, capture_output=True, text=True)
            
            self.post_process_finished.emit(True, "")
        except Exception as e:
            self.post_process_finished.emit(False, str(e))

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

    def _handle_post_process_finished(self, ok: bool, message: str):
        if ok:
            self.on_post_process_success()
        else:
            self.on_post_process_error(message)

    def on_post_process_success(self):
        self.play_btn.setEnabled(True)
        self.download_btn.setEnabled(True)
        self.close_btn.setEnabled(True)
        self.progress_bar.setVisible(False)
        self.status_lbl.setText("Video hậu kỳ đã sẵn sàng để tải.")
        self._post_output_ready = True
        out_path = self.out_path_input.text()
        should_play = self._post_process_autoplay
        should_download = self._download_after_render
        self._post_process_autoplay = False
        self._download_after_render = False
        
        if should_play:
            self.play_post_video()
        if should_download and out_path and Path(out_path).is_file():
            self._save_rendered_video(out_path)
        
    def on_post_process_error(self, err_msg):
        self.play_btn.setEnabled(True)
        self.download_btn.setEnabled(True)
        self.close_btn.setEnabled(True)
        self.progress_bar.setVisible(False)
        self.status_lbl.setText("Gặp lỗi khi xuất video!")
        self._post_process_autoplay = False
        self._download_after_render = False
        self._post_output_ready = False
        
        QMessageBox.critical(
            self, "Lỗi",
            f"Gặp lỗi trong quá trình xử lý hậu kỳ:\n{err_msg}"
        )

def resolve_project_root() -> Path:
    return Path(__file__).resolve().parents[3]


def main() -> int:
    app = QApplication(sys.argv)
    window = DubbingQtWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
