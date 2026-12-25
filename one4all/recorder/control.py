"""Always-on-top recording indicator: red Recording label, step count, Pause, Stop."""

from __future__ import annotations

from one4all.qt import Qt, Slot
from one4all.qt import QApplication, QHBoxLayout, QLabel, QMetaObject, QObject, QPushButton, QThread, QWidget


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
        self.close()

    def contains_global(self, x: float, y: float) -> bool:
        if not self.visible:
            return False
        geo = self.frameGeometry()
        return geo.contains(int(x), int(y))

    def _pause_clicked(self) -> None:
        if self._on_pause:
            self._on_pause()

    def _stop_clicked(self) -> None:
        if self._on_stop:
            self._on_stop()


class _OverlayBridge(QObject):
    """Lives on the GUI thread so hook threads can hide the control promptly."""

    def __init__(self, control: RecordingControl):
        super().__init__()
        self.control = control
        app = QApplication.instance()
        if app is not None:
            self.moveToThread(app.thread())

    @Slot()
    def hide_slot(self) -> None:
        self.control.hide_for_capture()
        app = QApplication.instance()
        if app is not None:
            app.processEvents()

    @Slot()
    def restore_slot(self) -> None:
        self.control.restore_after_capture()
        app = QApplication.instance()
        if app is not None:
            app.processEvents()

    @Slot(int)
    def count_slot(self, count: int) -> None:
        self.control.set_step_count(count)


class ThreadSafeOverlay:
    """Hide/show the floating control on the Qt thread before a screenshot grab."""

    def __init__(self, control: RecordingControl):
        self.control = control
        self._bridge = _OverlayBridge(control)

    @property
    def visible(self) -> bool:
        return bool(self.control.visible)

    def hide_for_capture(self) -> None:
        self._invoke("hide_slot")

    def restore_after_capture(self) -> None:
        self._invoke("restore_slot")

    def set_step_count(self, count: int) -> None:
        self._invoke("count_slot", count)

    def contains_point(self, x: float, y: float) -> bool:
        return self.control.contains_global(x, y)

    def _invoke(self, method: str, *args) -> None:
        app = QApplication.instance()
        if app is None or QThread.currentThread() == app.thread():
            getattr(self._bridge, method)(*args)
            return
        conn = Qt.ConnectionType.BlockingQueuedConnection
        if args:
            QMetaObject.invokeMethod(self._bridge, method, conn, *args)
        else:
            QMetaObject.invokeMethod(self._bridge, method, conn)
