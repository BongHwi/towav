from __future__ import annotations

import subprocess
import sys
import tempfile
import shutil
from time import perf_counter
from pathlib import Path

try:
    from PySide6.QtCore import QPointF, QRectF, QSettings, Qt, QThread, QTimer, Signal
    from PySide6.QtGui import QAction, QColor, QKeySequence, QPainter, QPen
    from PySide6.QtWidgets import (
        QApplication,
        QCheckBox,
        QComboBox,
        QFileDialog,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QMainWindow,
        QMessageBox,
        QPushButton,
        QSizePolicy,
        QStatusBar,
        QToolButton,
        QVBoxLayout,
        QWidget,
    )
except ImportError as exc:  # pragma: no cover - exercised by users without PySide6
    raise SystemExit(
        "PySide6 is required for the GUI. Install it with: python3 -m pip install -r requirements.txt"
    ) from exc

from .converter import default_output_path, export_segment
from .edit_state import EditState
from .media import MediaToolError, make_preview_file, probe_duration, read_waveform, require_tool


ASSET_DIR = Path(__file__).resolve().parent / "assets"


APP_STYLESHEET = """
QMainWindow {
    background: #14171c;
}
QWidget#root {
    background: #14171c;
    color: #e7ebf2;
}
QWidget#header, QWidget#transportBar, QWidget#exportPanel {
    background: #1c2028;
    border: 1px solid #303642;
    border-radius: 8px;
}
QLabel#titleLabel {
    color: #f5f7fb;
    font-size: 15px;
    font-weight: 700;
}
QLabel#fileLabel, QLabel#rangeLabel, QLabel#currentLabel {
    color: #aab2c0;
    font-size: 12px;
}
QLabel#fileLabel {
    color: #9fa8b7;
    font-size: 12px;
    font-weight: 400;
}
QLabel#sectionLabel {
    color: #d9dee8;
    font-weight: 600;
}
QLabel#fieldLabel {
    color: #b8c0cc;
    font-size: 12px;
}
QLabel {
    color: #dfe4ee;
}
QPushButton, QToolButton {
    background: #252b35;
    border: 1px solid #3a4250;
    border-radius: 6px;
    color: #eef2f8;
    min-height: 24px;
    padding: 4px 9px;
}
QPushButton:hover, QToolButton:hover {
    background: #303744;
    border-color: #4b5667;
}
QPushButton:pressed, QToolButton:pressed {
    background: #1f2530;
}
QPushButton:disabled, QToolButton:disabled {
    color: #697281;
    background: #1b1f27;
    border-color: #2a303a;
}
QToolButton#transportButton {
    min-width: 32px;
    max-width: 32px;
    min-height: 28px;
    padding: 0;
    font-size: 14px;
    font-weight: 700;
}
QPushButton#primaryButton {
    background: #1f6f9f;
    border-color: #2b8ec8;
}
QPushButton#primaryButton:hover {
    background: #257fb5;
}
QLineEdit, QComboBox {
    background: #101319;
    border: 1px solid #343b48;
    border-radius: 6px;
    color: #eef2f8;
    min-height: 26px;
    padding: 3px 8px;
}
QComboBox {
    padding-right: 24px;
}
QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 22px;
    border-left: 1px solid #343b48;
    border-top-right-radius: 6px;
    border-bottom-right-radius: 6px;
}
QComboBox::down-arrow {
    image: url(__CHEVRON_DOWN__);
    width: 12px;
    height: 12px;
}
QCheckBox {
    color: #cbd2dd;
    font-size: 12px;
}
QCheckBox::indicator {
    width: 14px;
    height: 14px;
    border-radius: 4px;
    border: 1px solid #3a4250;
    background: #101319;
}
QCheckBox::indicator:checked {
    background: #59c3ff;
    border-color: #59c3ff;
}
QStatusBar {
    background: #14171c;
    color: #9fa8b7;
}
"""


def format_time(seconds: float) -> str:
    total_millis = int(round(max(0.0, seconds) * 1000))
    total_seconds, millis = divmod(total_millis, 1000)
    minutes, sec = divmod(total_seconds, 60)
    hours, minute = divmod(minutes, 60)
    if hours:
        return f"{hours:d}:{minute:02d}:{sec:02d}.{millis:03d}"
    return f"{minute:02d}:{sec:02d}.{millis:03d}"


class WaveformWorker(QThread):
    loaded = Signal(int, list)
    failed = Signal(int, str)

    def __init__(self, job_id: int, source_path: Path, start: float, duration: float, points: int) -> None:
        super().__init__()
        self.job_id = job_id
        self.source_path = source_path
        self.start_seconds = start
        self.duration = duration
        self.points = points

    def run(self) -> None:
        try:
            self.loaded.emit(self.job_id, read_waveform(self.source_path, self.start_seconds, self.duration, self.points))
        except Exception as exc:  # pragma: no cover - thread boundary
            self.failed.emit(self.job_id, str(exc))


class PreviewWorker(QThread):
    ready = Signal(int, str)
    failed = Signal(int, str)

    def __init__(self, job_id: int, source_path: Path, preview_path: Path, start: float, duration: float) -> None:
        super().__init__()
        self.job_id = job_id
        self.source_path = source_path
        self.preview_path = preview_path
        self.start_seconds = start
        self.duration = duration

    def run(self) -> None:
        try:
            make_preview_file(self.source_path, self.preview_path, self.start_seconds, self.duration)
            self.ready.emit(self.job_id, str(self.preview_path))
        except Exception as exc:  # pragma: no cover - thread boundary
            self.failed.emit(self.job_id, str(exc))


class WaveformWidget(QWidget):
    selectionChanged = Signal(float, float)
    playheadSeeked = Signal(float)
    openRequested = Signal()
    HANDLE_HIT_WIDTH = 18.0

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(220)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.waveform: list[float] = []
        self.duration = 0.0
        self.selection_start = 0.0
        self.selection_end = 0.0
        self.view_start = 0.0
        self.view_end = 0.0
        self.playhead_position: float | None = None
        self._dragging: str | None = None
        self.setMouseTracking(True)

    def set_audio(self, waveform: list[float], duration: float) -> None:
        self.waveform = waveform
        self.duration = max(0.0, duration)
        self.selection_start = 0.0
        self.selection_end = self.duration
        self.view_start = 0.0
        self.view_end = self.duration
        self.playhead_position = None
        self.update()
        self.selectionChanged.emit(self.selection_start, self.selection_end)

    def clear(self) -> None:
        self.waveform = []
        self.duration = 0.0
        self.selection_start = 0.0
        self.selection_end = 0.0
        self.view_start = 0.0
        self.view_end = 0.0
        self.playhead_position = None
        self.update()
        self.selectionChanged.emit(0.0, 0.0)

    def selected_duration(self) -> float:
        return max(0.0, self.selection_end - self.selection_start)

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt API
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = self._waveform_rect()
        painter.fillRect(self.rect(), QColor("#101114"))
        painter.fillRect(rect, QColor("#1d2026"))

        mid_y = rect.center().y()
        painter.setPen(QPen(QColor("#343945"), 1))
        painter.drawLine(rect.left(), mid_y, rect.right(), mid_y)

        if not self.waveform or self.duration <= 0:
            painter.setPen(QColor("#a8adb8"))
            painter.drawText(rect, Qt.AlignCenter, "Click to open an audio or MOV file")
            return

        visible_start_ratio = self.view_start / self.duration if self.duration > 0 else 0.0
        visible_end_ratio = self.view_end / self.duration if self.duration > 0 else 1.0
        first_index = int(visible_start_ratio * max(0, len(self.waveform) - 1))
        last_index = int(visible_end_ratio * max(0, len(self.waveform) - 1))
        visible_waveform = self.waveform[first_index : max(first_index + 1, last_index + 1)]
        step = rect.width() / max(1, len(visible_waveform) - 1)
        painter.setPen(QPen(QColor("#59c3ff"), 1.4))
        for index, peak in enumerate(visible_waveform):
            x = rect.left() + index * step
            amp = peak * rect.height() * 0.48
            painter.drawLine(QPointF(x, mid_y - amp), QPointF(x, mid_y + amp))

        start_x = self._time_to_x(self.selection_start, rect)
        end_x = self._time_to_x(self.selection_end, rect)
        clipped_start_x = max(float(rect.left()), min(float(rect.right()), start_x))
        clipped_end_x = max(float(rect.left()), min(float(rect.right()), end_x))
        selected_rect = QRectF(clipped_start_x, rect.top(), max(1.0, clipped_end_x - clipped_start_x), rect.height())
        painter.fillRect(selected_rect, QColor(85, 195, 255, 38))
        painter.fillRect(QRectF(rect.left(), rect.top(), clipped_start_x - rect.left(), rect.height()), QColor(0, 0, 0, 110))
        painter.fillRect(QRectF(clipped_end_x, rect.top(), rect.right() - clipped_end_x, rect.height()), QColor(0, 0, 0, 110))

        painter.setPen(QPen(QColor("#ffd166"), 3))
        if rect.left() <= start_x <= rect.right():
            painter.drawLine(QPointF(start_x, rect.top()), QPointF(start_x, rect.bottom()))
        if rect.left() <= end_x <= rect.right():
            painter.drawLine(QPointF(end_x, rect.top()), QPointF(end_x, rect.bottom()))

        if self.playhead_position is not None and self.view_start <= self.playhead_position <= self.view_end:
            playhead_x = self._time_to_x(self.playhead_position, rect)
            painter.setPen(QPen(QColor("#ffffff"), 2))
            painter.drawLine(QPointF(playhead_x, rect.top()), QPointF(playhead_x, rect.bottom()))
            label = format_time(self.playhead_position)
            label_rect = QRectF(playhead_x + 6, rect.top() + 6, 78, 18)
            if label_rect.right() > rect.right():
                label_rect.moveRight(rect.right() - 6)
            painter.fillRect(label_rect, QColor(10, 11, 14, 185))
            painter.setPen(QColor("#ffffff"))
            painter.drawText(label_rect, Qt.AlignCenter, label)

        painter.setPen(QColor("#d8dde8"))
        painter.drawText(
            16,
            self.height() - 8,
            f"{format_time(self.selection_start)} - {format_time(self.selection_end)} "
            f"({format_time(self.selected_duration())})",
        )
        painter.drawText(self.width() - 185, self.height() - 8, f"View {format_time(self.view_start)} - {format_time(self.view_end)}")

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt API
        if self.duration <= 0:
            self.openRequested.emit()
            return
        x = event.position().x()
        y = event.position().y()
        rect = self._waveform_rect()
        if not self._point_in_waveform_or_handle(x, y, rect):
            return
        start_x = self._time_to_x(self.selection_start, rect)
        end_x = self._time_to_x(self.selection_end, rect)
        if abs(x - start_x) <= self.HANDLE_HIT_WIDTH:
            self._dragging = "start"
        elif abs(x - end_x) <= self.HANDLE_HIT_WIDTH:
            self._dragging = "end"
        else:
            self._dragging = "playhead"
        self._update_drag(x)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 - Qt API
        if self._dragging:
            self._update_drag(event.position().x())
        else:
            self._update_cursor(event.position().x())

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - Qt API
        was_dragging_playhead = self._dragging == "playhead"
        self._dragging = None
        self.unsetCursor()
        if was_dragging_playhead and self.playhead_position is not None:
            self.playheadSeeked.emit(self.playhead_position)

    def leaveEvent(self, event) -> None:  # noqa: N802 - Qt API
        del event
        if not self._dragging:
            self.unsetCursor()

    def wheelEvent(self, event) -> None:  # noqa: N802 - Qt API
        if self.duration <= 0:
            return
        rect = self._waveform_rect()
        center_time = self._x_to_time(event.position().x(), rect)
        selection_span = self.selected_duration()
        if selection_span <= 0:
            return
        current_span = max(0.05, self.view_end - self.view_start)
        zoom_factor = 0.82 if event.angleDelta().y() > 0 else 1.22
        next_span = max(selection_span, min(self.duration, current_span * zoom_factor))
        if next_span >= self.duration:
            self.view_start = 0.0
            self.view_end = self.duration
        else:
            ratio = (center_time - self.view_start) / current_span if current_span > 0 else 0.5
            next_start = center_time - next_span * ratio
            next_start = self._clamp_view_start_to_include_selection(next_start, next_span)
            self.view_start = next_start
            self.view_end = next_start + next_span
        self.update()
        event.accept()

    def _update_drag(self, x: float) -> None:
        rect = self._waveform_rect()
        time_value = self._x_to_time(x, rect)
        minimum_gap = min(0.05, self.duration)
        if self._dragging == "start":
            self.selection_start = max(0.0, min(time_value, self.selection_end - minimum_gap))
            if self.playhead_position is not None:
                self.playhead_position = max(self.selection_start, min(self.selection_end, self.playhead_position))
        elif self._dragging == "end":
            self.selection_end = min(self.duration, max(time_value, self.selection_start + minimum_gap))
            if self.playhead_position is not None:
                self.playhead_position = max(self.selection_start, min(self.selection_end, self.playhead_position))
        elif self._dragging == "playhead":
            self.playhead_position = max(self.selection_start, min(self.selection_end, time_value))
            self.update()
            return
        self._ensure_selection_visible()
        self.update()
        self.selectionChanged.emit(self.selection_start, self.selection_end)

    def _point_in_waveform(self, x: float, y: float, rect) -> bool:
        return rect.left() <= x <= rect.right() and rect.top() <= y <= rect.bottom()

    def _point_in_waveform_or_handle(self, x: float, y: float, rect) -> bool:
        if self._point_in_waveform(x, y, rect):
            return True
        if not rect.top() <= y <= rect.bottom():
            return False
        start_x = self._time_to_x(self.selection_start, rect)
        end_x = self._time_to_x(self.selection_end, rect)
        return abs(x - start_x) <= self.HANDLE_HIT_WIDTH or abs(x - end_x) <= self.HANDLE_HIT_WIDTH

    def _waveform_rect(self) -> QRectF:
        return QRectF(self.rect()).adjusted(16, 16, -16, -28)

    def _time_to_x(self, value: float, rect) -> float:
        visible_duration = self.view_end - self.view_start
        if self.duration <= 0 or visible_duration <= 0:
            return float(rect.left())
        return rect.left() + ((value - self.view_start) / visible_duration) * rect.width()

    def _x_to_time(self, value: float, rect) -> float:
        if rect.width() <= 0:
            return 0.0
        ratio = max(0.0, min(1.0, (value - rect.left()) / rect.width()))
        return self.view_start + ratio * max(0.0, self.view_end - self.view_start)

    def _update_cursor(self, x: float) -> None:
        if self.duration <= 0:
            self.unsetCursor()
            return
        rect = self._waveform_rect()
        start_x = self._time_to_x(self.selection_start, rect)
        end_x = self._time_to_x(self.selection_end, rect)
        playhead_x = self._time_to_x(self.playhead_position, rect) if self.playhead_position is not None else None
        if (
            abs(x - start_x) <= self.HANDLE_HIT_WIDTH
            or abs(x - end_x) <= self.HANDLE_HIT_WIDTH
            or (playhead_x is not None and abs(x - playhead_x) <= self.HANDLE_HIT_WIDTH)
        ):
            self.setCursor(Qt.SizeHorCursor)
        else:
            self.unsetCursor()

    def _clamp_view_to_selection(self) -> None:
        self._ensure_selection_visible()

    def _ensure_selection_visible(self) -> None:
        if self.duration <= 0:
            self.view_start = 0.0
            self.view_end = 0.0
            return
        current_span = max(self.selected_duration(), min(self.duration, self.view_end - self.view_start))
        next_start = self._clamp_view_start_to_include_selection(self.view_start, current_span)
        self.view_start = next_start
        self.view_end = next_start + current_span

    def _clamp_view_start_to_include_selection(self, view_start: float, view_span: float) -> float:
        view_span = max(self.selected_duration(), min(self.duration, view_span))
        min_start = max(0.0, self.selection_end - view_span)
        max_start = min(self.selection_start, self.duration - view_span)
        if min_start > max_start:
            return max(0.0, min(self.duration - view_span, self.selection_start))
        return max(min_start, min(max_start, view_start))

    def set_playhead(self, position: float | None) -> None:
        self.playhead_position = position
        self.update()


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("ToWav")
        self.resize(920, 560)
        self.setStyleSheet(self.app_stylesheet())
        self.state: EditState | None = None
        self.waveform_worker: WaveformWorker | None = None
        self.preview_worker: PreviewWorker | None = None
        self.preview_process: subprocess.Popen | None = None
        self.tempdir = tempfile.TemporaryDirectory(prefix="towav-preview-")
        self._waveform_job_id = 0
        self._preview_job_id = 0
        self._waveform_loading = False
        self._preview_loading = False
        self._workers: list[QThread] = []
        self._playback_start_position = 0.0
        self._playback_end_position = 0.0
        self._playback_started_at = 0.0
        self.settings = QSettings("ToWav", "ToWav")

        self.waveform = WaveformWidget()
        self.waveform.selectionChanged.connect(self.on_selection_changed)
        self.waveform.playheadSeeked.connect(self.on_playhead_seeked)
        self.waveform.openRequested.connect(self.open_audio)

        self.title_label = QLabel("ToWav")
        self.title_label.setObjectName("titleLabel")
        self.file_label = QLabel("No file selected")
        self.file_label.setObjectName("fileLabel")
        self.range_label = QLabel("Selection: --")
        self.range_label.setObjectName("rangeLabel")
        self.current_label = QLabel("Current result: --")
        self.current_label.setObjectName("currentLabel")

        self.open_button = QPushButton("Open Audio")
        self.open_button.clicked.connect(self.open_audio)
        self.play_button = QToolButton()
        self.play_button.setObjectName("transportButton")
        self.play_button.setText("▶")
        self.play_button.setToolTip("Play selection")
        self.play_button.clicked.connect(self.toggle_playback)
        self.stop_button = QToolButton()
        self.stop_button.setObjectName("transportButton")
        self.stop_button.setText("■")
        self.stop_button.setToolTip("Stop playback")
        self.stop_button.clicked.connect(lambda: self.stop_playback())
        self.trim_button = QPushButton("Apply Trim")
        self.trim_button.clicked.connect(self.apply_trim)
        self.undo_button = QToolButton()
        self.undo_button.setObjectName("transportButton")
        self.undo_button.setText("↶")
        self.undo_button.setToolTip("Undo trim")
        self.undo_button.clicked.connect(self.undo_trim)
        self.save_button = QPushButton("Save As")
        self.save_button.setObjectName("primaryButton")
        self.save_button.clicked.connect(self.save_audio)
        self.exit_button = QPushButton("Quit")
        self.exit_button.setToolTip("Quit")
        self.exit_button.clicked.connect(self.close)

        self.format_combo = QComboBox()
        self.format_combo.addItems(["wav", "m4a"])
        self.format_combo.setFixedWidth(112)
        self.name_input = QLineEdit()
        self.name_input.setMinimumWidth(220)
        self.overwrite_check = QCheckBox("Overwrite")

        export_label = QLabel("Export")
        export_label.setObjectName("sectionLabel")
        format_field_label = QLabel("Format")
        format_field_label.setObjectName("fieldLabel")
        name_field_label = QLabel("Name")
        name_field_label.setObjectName("fieldLabel")

        header = QWidget()
        header.setObjectName("header")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(12, 7, 12, 7)
        header_layout.setSpacing(10)
        header_text = QVBoxLayout()
        header_text.setContentsMargins(0, 0, 0, 0)
        header_text.setSpacing(2)
        header_text.addWidget(self.title_label)
        header_text.addWidget(self.file_label)
        header_layout.addLayout(header_text, 1)
        header_layout.addWidget(self.open_button)

        transport = QWidget()
        transport.setObjectName("transportBar")
        transport_layout = QHBoxLayout(transport)
        transport_layout.setContentsMargins(10, 7, 10, 7)
        transport_layout.setSpacing(8)
        for button in [
            self.play_button,
            self.stop_button,
            self.undo_button,
            self.trim_button,
        ]:
            transport_layout.addWidget(button)
        transport_layout.addStretch()
        transport_layout.addWidget(self.range_label)

        export_panel = QWidget()
        export_panel.setObjectName("exportPanel")
        export_layout = QHBoxLayout(export_panel)
        export_layout.setContentsMargins(12, 7, 12, 7)
        export_layout.setSpacing(10)
        export_layout.addWidget(export_label)
        export_layout.addSpacing(4)
        export_layout.addWidget(format_field_label)
        export_layout.addWidget(self.format_combo)
        export_layout.addWidget(name_field_label)
        export_layout.addWidget(self.name_input, 1)
        export_layout.addWidget(self.overwrite_check)
        export_layout.addSpacing(4)
        export_layout.addWidget(self.save_button)
        export_layout.addWidget(self.exit_button)

        root = QVBoxLayout()
        root.setContentsMargins(14, 14, 14, 10)
        root.setSpacing(10)
        root.addWidget(header)
        root.addWidget(self.waveform, 1)
        root.addWidget(transport)
        root.addWidget(self.current_label)
        root.addWidget(export_panel)
        container = QWidget()
        container.setObjectName("root")
        container.setLayout(root)
        self.setCentralWidget(container)
        self.setStatusBar(QStatusBar())
        self.playback_timer = QTimer(self)
        self.playback_timer.setInterval(50)
        self.playback_timer.timeout.connect(self.update_playhead)

        self._install_shortcuts()

        self._set_enabled(False)

    def app_stylesheet(self) -> str:
        chevron = (ASSET_DIR / "chevron-down.svg").as_posix()
        return APP_STYLESHEET.replace("__CHEVRON_DOWN__", chevron)

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt API
        self.stop_playback()
        self._wait_for_workers()
        self.tempdir.cleanup()
        super().closeEvent(event)

    def open_audio(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Open audio",
            self.last_folder(),
            "Audio and video files (*.aac *.aif *.aiff *.flac *.m4a *.mov *.mp3 *.ogg *.wav);;All files (*)",
        )
        if not path:
            return
        try:
            duration = probe_duration(path)
        except MediaToolError as exc:
            self.show_error("Could not open audio", str(exc))
            return

        self.stop_playback()
        self._cancel_preview_generation()
        self.state = EditState.from_source(path, duration)
        self.set_last_folder(Path(path).parent)
        self.title_label.setText(Path(path).name)
        self.file_label.setText(str(Path(path).parent))
        self.name_input.setText(Path(path).stem)
        self._set_enabled(True)
        self.load_waveform()

    def load_waveform(self) -> None:
        if not self.state:
            return
        self._waveform_job_id += 1
        job_id = self._waveform_job_id
        self._set_waveform_loading(True)
        self.statusBar().showMessage("Loading waveform...")
        points = max(400, self.waveform.width())
        self.waveform_worker = WaveformWorker(
            job_id,
            self.state.source_path,
            self.state.segment.start,
            self.state.current_duration,
            points,
        )
        self.waveform_worker.loaded.connect(self.on_waveform_loaded)
        self.waveform_worker.failed.connect(self.on_waveform_failed)
        self.waveform_worker.finished.connect(lambda worker=self.waveform_worker: self._on_waveform_finished(worker))
        self._track_worker(self.waveform_worker)
        self.waveform_worker.start()

    def on_waveform_loaded(self, job_id: int, waveform: list[float]) -> None:
        if job_id != self._waveform_job_id or not self.state:
            return
        self.waveform.set_audio(waveform, self.state.current_duration)
        self.update_labels()

    def on_waveform_failed(self, job_id: int, message: str) -> None:
        if job_id == self._waveform_job_id:
            self.show_error("Waveform failed", message)

    def on_selection_changed(self, start: float, end: float) -> None:
        self.range_label.setText(f"Length: {format_time(end - start)}")

    def on_playhead_seeked(self, position: float) -> None:
        del position
        if self.is_playing():
            self.stop_playback(reset_playhead=False)
            self.play_selection()

    def update_labels(self) -> None:
        if not self.state:
            self.current_label.setText("Current result: --")
            return
        segment = self.state.segment
        self.current_label.setText(
            f"Current result: source {format_time(segment.start)} - {format_time(segment.end)} "
            f"({format_time(segment.duration)})"
        )
        self.undo_button.setEnabled(self.state.can_undo())

    def apply_trim(self) -> None:
        if not self.state:
            return
        try:
            self.state.apply_trim(self.waveform.selection_start, self.waveform.selection_end)
        except ValueError as exc:
            self.show_error("Trim failed", str(exc))
            return
        self.stop_playback()
        self._cancel_preview_generation()
        self.load_waveform()
        self.update_labels()

    def undo_trim(self) -> None:
        if not self.state or not self.state.can_undo():
            return
        self.stop_playback()
        self._cancel_preview_generation()
        self.state.undo()
        self.load_waveform()
        self.update_labels()

    def toggle_playback(self) -> None:
        if self.is_playing():
            self.pause_playback()
        else:
            self.play_selection()

    def play_selection(self) -> None:
        if not self.state or self._waveform_loading:
            return
        if self.waveform.playhead_position is None:
            start_position = self.waveform.selection_start
        else:
            start_position = max(self.waveform.selection_start, min(self.waveform.selection_end, self.waveform.playhead_position))
            if start_position >= self.waveform.selection_end:
                start_position = self.waveform.selection_start
        self.stop_playback(reset_playhead=False)
        self._cancel_preview_generation()
        start = self.state.segment.start + start_position
        duration = max(0.001, self.waveform.selection_end - start_position)
        self._playback_start_position = start_position
        self._playback_end_position = self.waveform.selection_end
        self._playback_started_at = perf_counter()
        self.waveform.set_playhead(start_position)
        try:
            self.preview_process = subprocess.Popen(self._direct_preview_command(self.state.source_path, start, duration))
            self._set_playing_ui(True)
            return
        except MediaToolError:
            pass
        except OSError as exc:
            self.waveform.set_playhead(None)
            self.show_error("Playback failed", str(exc))
            return

        self._preview_job_id += 1
        job_id = self._preview_job_id
        self._set_preview_loading(True)
        self.statusBar().showMessage("Preparing preview...")
        preview_path = Path(self.tempdir.name) / f"preview-{job_id}.wav"
        self.preview_worker = PreviewWorker(job_id, self.state.source_path, preview_path, start, duration)
        self.preview_worker.ready.connect(self.on_preview_ready)
        self.preview_worker.failed.connect(self.on_preview_failed)
        self.preview_worker.finished.connect(lambda worker=self.preview_worker: self._on_preview_finished(worker))
        self._track_worker(self.preview_worker)
        self.preview_worker.start()

    def on_preview_ready(self, job_id: int, preview_path: str) -> None:
        if job_id != self._preview_job_id:
            return
        try:
            self.preview_process = subprocess.Popen(self._preview_command(Path(preview_path)))
            self._set_playing_ui(True)
        except (OSError, MediaToolError) as exc:
            self.waveform.set_playhead(None)
            self.show_error("Playback failed", str(exc))

    def on_preview_failed(self, job_id: int, message: str) -> None:
        if job_id == self._preview_job_id:
            self.show_error("Playback failed", message)

    def pause_playback(self) -> None:
        self.update_playhead()
        self.stop_playback(reset_playhead=False)

    def stop_playback(self, reset_playhead: bool = True) -> None:
        if self.preview_process and self.preview_process.poll() is None:
            self.preview_process.terminate()
            try:
                self.preview_process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.preview_process.kill()
                self.preview_process.wait(timeout=2)
        self.preview_process = None
        self._set_playing_ui(False)
        if reset_playhead:
            self.waveform.set_playhead(None)

    def is_playing(self) -> bool:
        return self.preview_process is not None and self.preview_process.poll() is None

    def update_playhead(self) -> None:
        if not self.preview_process:
            self._set_playing_ui(False)
            return
        elapsed = perf_counter() - self._playback_started_at
        position = min(self._playback_end_position, self._playback_start_position + elapsed)
        self.waveform.set_playhead(position)
        if self.preview_process.poll() is not None or position >= self._playback_end_position:
            self.preview_process = None
            self.waveform.set_playhead(None)
            self._set_playing_ui(False)

    def save_audio(self) -> None:
        if not self.state:
            return
        output_format = self.format_combo.currentText()
        try:
            default_path = default_output_path(self.state.source_path, output_format, self.name_input.text())
        except ValueError as exc:
            self.show_error("Save failed", str(exc))
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save audio",
            str(self.default_save_path(default_path)),
            "WAV audio (*.wav);;M4A audio (*.m4a);;All files (*)",
        )
        if not path:
            return
        try:
            output_path = Path(path)
            if output_path.suffix.lower().lstrip(".") not in {"wav", "m4a"}:
                output_path = output_path.with_suffix(f".{output_format}")
            output_format = output_path.suffix.lower().lstrip(".")
            written = export_segment(
                self.state.source_path,
                output_path,
                self.state.segment,
                output_format,
                overwrite=self.overwrite_check.isChecked(),
            )
        except (OSError, ValueError, MediaToolError) as exc:
            self.show_error("Save failed", str(exc))
            return
        self.set_last_folder(written.parent)
        self.statusBar().showMessage(f"Saved {written}", 6000)

    def _set_enabled(self, enabled: bool) -> None:
        for widget in [
            self.play_button,
            self.stop_button,
            self.trim_button,
            self.undo_button,
            self.save_button,
            self.format_combo,
            self.name_input,
            self.overwrite_check,
        ]:
            widget.setEnabled(enabled)
        if enabled:
            self.update_labels()

    def last_folder(self) -> str:
        value = self.settings.value("last_folder", str(Path.home()))
        folder = Path(str(value)).expanduser()
        if not folder.exists() or not folder.is_dir():
            return str(Path.home())
        return str(folder)

    def set_last_folder(self, folder: str | Path) -> None:
        path = Path(folder).expanduser()
        if path.exists() and path.is_dir():
            self.settings.setValue("last_folder", str(path))

    def default_save_path(self, default_path: Path) -> Path:
        folder = Path(self.last_folder())
        return folder / default_path.name

    def _set_waveform_loading(self, loading: bool) -> None:
        self._waveform_loading = loading
        enabled = self.state is not None and not loading and not self._preview_loading
        for widget in [
            self.play_button,
            self.trim_button,
            self.undo_button,
            self.save_button,
            self.format_combo,
            self.name_input,
            self.overwrite_check,
        ]:
            widget.setEnabled(enabled)
        self.stop_button.setEnabled(self.state is not None)
        self.open_button.setEnabled(not loading)
        if enabled:
            self.update_labels()

    def _set_preview_loading(self, loading: bool) -> None:
        self._preview_loading = loading
        enabled = self.state is not None and not self._waveform_loading and not loading
        self.play_button.setEnabled(enabled)
        self.trim_button.setEnabled(enabled)
        self.undo_button.setEnabled(enabled and bool(self.state and self.state.can_undo()))
        self.save_button.setEnabled(enabled)

    def _install_shortcuts(self) -> None:
        open_action = QAction("Open", self)
        open_action.setShortcut(QKeySequence.StandardKey.Open)
        open_action.triggered.connect(self.open_audio)
        self.addAction(open_action)

        save_action = QAction("Save", self)
        save_action.setShortcut(QKeySequence.StandardKey.Save)
        save_action.triggered.connect(self.save_audio)
        self.addAction(save_action)

        undo_action = QAction("Undo", self)
        undo_action.setShortcut(QKeySequence.StandardKey.Undo)
        undo_action.triggered.connect(self.undo_trim)
        self.addAction(undo_action)

        quit_action = QAction("Quit", self)
        quit_action.setShortcut(QKeySequence.StandardKey.Quit)
        quit_action.triggered.connect(self.close)
        self.addAction(quit_action)

        play_pause_action = QAction("Play/Pause", self)
        play_pause_action.setShortcut(Qt.Key_Space)
        play_pause_action.triggered.connect(self.toggle_playback)
        self.addAction(play_pause_action)

    def _cancel_preview_generation(self) -> None:
        self._preview_job_id += 1
        self._set_preview_loading(False)

    def _set_playing_ui(self, playing: bool) -> None:
        if playing:
            self.play_button.setText("Ⅱ")
            self.play_button.setToolTip("Pause playback")
            self.play_button.setEnabled(True)
            if not self.playback_timer.isActive():
                self.playback_timer.start()
        else:
            self.play_button.setText("▶")
            self.play_button.setToolTip("Play selection")
            self.playback_timer.stop()

    def _on_waveform_finished(self, worker: WaveformWorker) -> None:
        self._untrack_worker(worker)
        if worker is self.waveform_worker:
            self.waveform_worker = None
            self._set_waveform_loading(False)
            self.statusBar().clearMessage()

    def _on_preview_finished(self, worker: PreviewWorker) -> None:
        self._untrack_worker(worker)
        if worker is self.preview_worker:
            self.preview_worker = None
            self._set_preview_loading(False)
            self.statusBar().clearMessage()

    def _track_worker(self, worker: QThread) -> None:
        self._workers.append(worker)

    def _untrack_worker(self, worker: QThread) -> None:
        if worker in self._workers:
            self._workers.remove(worker)

    def _wait_for_workers(self) -> None:
        for worker in list(self._workers):
            if not worker.isRunning():
                continue
            worker.requestInterruption()
            worker.wait()
            self._untrack_worker(worker)

    def _preview_command(self, path: Path) -> list[str]:
        try:
            ffplay = require_tool("ffplay")
            return [ffplay, "-nodisp", "-autoexit", "-loglevel", "quiet", str(path)]
        except MediaToolError:
            if sys.platform == "darwin":
                afplay = shutil.which("afplay")
                if afplay:
                    return [afplay, str(path)]
            raise

    def _direct_preview_command(self, path: Path, start: float, duration: float) -> list[str]:
        ffplay = require_tool("ffplay")
        return [
            ffplay,
            "-nodisp",
            "-autoexit",
            "-loglevel",
            "quiet",
            "-ss",
            f"{max(0.0, start):.6f}",
            "-t",
            f"{max(0.001, duration):.6f}",
            "-i",
            str(path),
        ]

    def show_error(self, title: str, message: str) -> None:
        QMessageBox.critical(self, title, message)


def main() -> int:
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
