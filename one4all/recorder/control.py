"""Always-on-top recording indicator: red Recording label, step count, Pause, Stop."""

from __future__ import annotations

import threading

from one4all.qt import Qt, QTimer
from one4all.qt import QApplication, QHBoxLayout, QLabel, QPushButton, QThread, QWidget


class RecordingControl(QWidget):
    """Small floating control excluded from captures by hiding during the grab."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("RecordingControl")
        self.setWindowTitle("Recording")
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.visible = False
        self._on_pause = None
        self._on_stop = None
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        self.badge = QLabel("Recording")
        self.badge.setObjectName("RecordingBadge")
        self.badge.setStyleSheet(
            "QLabel#RecordingBadge { background: #c62828; color: white; font-weight: bold; "
            "padding: 4px 8px; border-radius: 4px; }"
        )
        self.count_label = QLabel("0 steps")
        self.count_label.setObjectName("RecordingStepCount")
        self.pause_btn = QPushButton("Pause")
        self.stop_btn = QPushButton("Stop")
        self.pause_btn.clicked.connect(self._pause_clicked)
        self.stop_btn.clicked.connect(self._stop_clicked)
        layout.addWidget(self.badge)
        layout.addWidget(self.count_label)
        layout.addWidget(self.pause_btn)
        layout.addWidget(self.stop_btn)
        self.setStyleSheet("QWidget#RecordingControl { background: #1b1b1b; color: white; }")

    def bind(self, *, on_pause, on_stop) -> None:
        self._on_pause = on_pause
        self._on_stop = on_stop

    def show_recording(self) -> None:
        self.visible = True
        self.show()
        self.raise_()

    def hide_for_capture(self) -> None:
        self.visible = False
        self.hide()
        QTimer.singleShot(0, lambda: None)

    def restore_after_capture(self) -> None:
        self.visible = True
        self.show()
        self.raise_()

    def set_step_count(self, count: int) -> None:
        noun = "step" if count == 1 else "steps"
        self.count_label.setText(f"{count} {noun}")

    def set_paused(self, paused: bool) -> None:
        self.badge.setText("Paused" if paused else "Recording")
        self.pause_btn.setText("Resume" if paused else "Pause")
        if paused:
            self.badge.setStyleSheet(
                "QLabel#RecordingBadge { background: #ef6c00; color: white; font-weight: bold; "
                "padding: 4px 8px; border-radius: 4px; }"
            )
        else:
            self.badge.setStyleSheet(
                "QLabel#RecordingBadge { background: #c62828; color: white; font-weight: bold; "
                "padding: 4px 8px; border-radius: 4px; }"
            )

    def close_control(self) -> None:
        self.visible = False
        self.hide()

    def _pause_clicked(self) -> None:
        if self._on_pause:
            self._on_pause()

    def _stop_clicked(self) -> None:
        if self._on_stop:
            self._on_stop()


class ThreadSafeOverlay:
    """Hide/show the floating control on the Qt thread before a screenshot grab."""

    def __init__(self, control: RecordingControl):
        self.control = control

    @property
    def visible(self) -> bool:
        return bool(self.control.visible)

    def hide_for_capture(self) -> None:
        self._call(self.control.hide_for_capture)

    def restore_after_capture(self) -> None:
        self._call(self.control.restore_after_capture)

    def set_step_count(self, count: int) -> None:
        self._call(lambda: self.control.set_step_count(count))

    def _call(self, fn) -> None:
        app = QApplication.instance()
        if app is None or QThread.currentThread() == app.thread():
            fn()
            if app is not None:
                app.processEvents()
            return
        done = threading.Event()

        def _run():
            try:
                fn()
                app.processEvents()
            finally:
                done.set()

        QTimer.singleShot(0, _run)
        done.wait(1.5)
