"""Horizontal strip of simulation step thumbnails."""

from __future__ import annotations

from pathlib import Path
from time import monotonic

from one4all.course_editor.ops import reorder_steps
from one4all.qt import QApplication, QColor, QIcon, QImage, QImageReader, QPixmap, QSize, Qt, Signal
from one4all.qt import QAbstractItemView, QListWidget, QListWidgetItem, QObject, QThread

THUMB_SIZE = QSize(128, 80)
_SHOT_ROLE = Qt.ItemDataRole.UserRole + 1
_THUMBNAILS: dict[tuple[str, int, int], QIcon] = {}
_PLACEHOLDER: QIcon | None = None


def thumbnail_key(path: Path) -> tuple[str, int, int] | None:
    try:
        stat = path.stat()
    except OSError:
        return None
    return (str(path.resolve()), stat.st_mtime_ns, stat.st_size)


def placeholder_icon() -> QIcon:
    global _PLACEHOLDER
    if _PLACEHOLDER is None:
        pixmap = QPixmap(THUMB_SIZE)
        pixmap.fill(QColor("#d0d7de"))
        _PLACEHOLDER = QIcon(pixmap)
    return _PLACEHOLDER


def decode_thumbnail(path: str) -> QImage:
    """Decode a small image. Safe to call off the GUI thread."""
    reader = QImageReader(path)
    reader.setAutoTransform(True)
    size = reader.size()
    if size.isValid() and size.width() > 0 and size.height() > 0:
        reader.setScaledSize(size.scaled(THUMB_SIZE, Qt.AspectRatioMode.KeepAspectRatio))
    return reader.read()


class _ThumbWorker(QObject):
    ready = Signal(object, object)

    def decode(self, key, path: str) -> None:
        self.ready.emit(key, decode_thumbnail(path))


class ThumbnailLoader(QObject):
    """Decode one filmstrip thumbnail at a time on a worker thread."""

    ready = Signal(object, object)
    _decode = Signal(object, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._thread = QThread(self)
        self._worker = _ThumbWorker()
        self._worker.moveToThread(self._thread)
        self._decode.connect(self._worker.decode, Qt.ConnectionType.QueuedConnection)
        self._worker.ready.connect(self._received, Qt.ConnectionType.QueuedConnection)
        self._queue: list[tuple[tuple[str, int, int], str]] = []
        self._pending: set[tuple[str, int, int]] = set()
        self._busy = False
        self._stopped = False

    def pending(self) -> int:
        return len(self._pending)

    def running(self) -> bool:
        return self._thread.isRunning()

    def request(self, key: tuple[str, int, int], path: Path) -> None:
        if self._stopped or key in _THUMBNAILS or key in self._pending:
            return
        if not self._thread.isRunning():
            self._thread.start()
        self._pending.add(key)
        self._queue.append((key, str(path)))
        self._pump()

    def stop(self) -> None:
        self._stopped = True
        self._queue.clear()
        self._pending.clear()
        self._busy = False
        if self._thread.isRunning():
            self._thread.quit()
            self._thread.wait(5000)

    def _pump(self) -> None:
        if self._stopped or self._busy or not self._queue:
            return
        self._busy = True
        key, path = self._queue.pop(0)
        self._decode.emit(key, path)

    def _received(self, key, image) -> None:
        if self._stopped:
            return
        self._busy = False
        self._pending.discard(key)
        self.ready.emit(key, image)
        self._pump()


class StepFilmstrip(QListWidget):
    """Click a thumbnail to open that step. Drag thumbnails to reorder."""

    def __init__(self, holder, parent=None):
        super().__init__(parent)
        self.setObjectName("StepFilmstrip")
        self._holder = holder
        self._loading = False
        self._loader = ThumbnailLoader(self)
        self._loader.ready.connect(self._thumbnail_ready)
        self.destroyed.connect(self.shutdown)
        self.setViewMode(QListWidget.ViewMode.IconMode)
        self.setFlow(QListWidget.Flow.LeftToRight)
        self.setWrapping(False)
        self.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.setMovement(QListWidget.Movement.Snap)
        self.setIconSize(THUMB_SIZE)
        self.setFixedHeight(118)
        self.setSpacing(8)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet("QListWidget#StepFilmstrip { background: #eef1f5; border: 1px solid #d0d7de; }")
        self.currentRowChanged.connect(self._row_changed)
        self.model().rowsMoved.connect(self._reordered)

    @property
    def document(self):
        return self._holder.document

    def pending_thumbnails(self) -> int:
        return self._loader.pending()

    def wait_for_thumbnails(self, timeout_ms: int = 30_000) -> bool:
        deadline = monotonic() + timeout_ms / 1000
        app = QApplication.instance()
        while self._loader.pending() and monotonic() < deadline:
            if app is not None:
                app.processEvents()
        return self._loader.pending() == 0

    def shutdown(self) -> None:
        self._loader.stop()

    def thumbnails_running(self) -> bool:
        return self._loader.running()

    def refresh(self) -> None:
        document = self.document
        sim = document.block if document and document.block and document.block.type == "sim" else None
        if sim is None:
            self._loading = True
            self.clear()
            self._loading = False
            return
        ids = [step.id for step in sim.steps]
        if ids == self._step_ids():
            self._sync_existing(sim, document)
            return
        self._rebuild(sim, document)

    def select_relative(self, delta: int) -> None:
        row = self.currentRow() + delta
        if 0 <= row < self.count():
            self.setCurrentRow(row)

    def _icon_for(self, path: Path) -> QIcon:
        key = thumbnail_key(path)
        if key is not None and key in _THUMBNAILS:
            return _THUMBNAILS[key]
        if key is not None:
            self._loader.request(key, path)
        return placeholder_icon()

    def _thumbnail_ready(self, key, image) -> None:
        if isinstance(image, QImage) and not image.isNull():
            _THUMBNAILS[key] = QIcon(QPixmap.fromImage(image))
        else:
            _THUMBNAILS[key] = placeholder_icon()
        icon = _THUMBNAILS[key]
        document = self.document
        if document is None:
            return
        for row in range(self.count()):
            item = self.item(row)
            shot = item.data(_SHOT_ROLE)
            if shot and thumbnail_key(document.folder / shot) == key:
                item.setIcon(icon)

    def _step_ids(self) -> list[str]:
        return [self.item(row).data(Qt.ItemDataRole.UserRole) for row in range(self.count())]

    def _sync_existing(self, sim, document) -> None:
        """Update selection and changed screenshots without rebuilding the strip."""
        self._loading = True
        current = document.selection.step
        for row, step in enumerate(sim.steps):
            item = self.item(row)
            item.setText(str(row + 1))
            item.setToolTip(step.caption or f"Step {row + 1}")
            if item.data(_SHOT_ROLE) != step.screenshot:
                item.setIcon(self._icon_for(document.folder / step.screenshot))
                item.setData(_SHOT_ROLE, step.screenshot)
            if step.id == current and self.currentRow() != row:
                self.setCurrentRow(row)
        self._loading = False

    def _rebuild(self, sim, document) -> None:
        self._loading = True
        self.clear()
        current = document.selection.step
        for index, step in enumerate(sim.steps, start=1):
            item = QListWidgetItem(f"{index}")
            item.setData(Qt.ItemDataRole.UserRole, step.id)
            item.setData(_SHOT_ROLE, step.screenshot)
            item.setToolTip(step.caption or f"Step {index}")
            item.setIcon(self._icon_for(document.folder / step.screenshot))
            self.addItem(item)
            if step.id == current:
                self.setCurrentItem(item)
        if self.currentRow() < 0 and self.count():
            self.setCurrentRow(0)
        self._loading = False

    def _row_changed(self, row: int) -> None:
        if self._loading or row < 0 or self.document is None:
            return
        step_id = self.item(row).data(Qt.ItemDataRole.UserRole)
        self.document.select_step(step_id)

    def _reordered(self, *_args) -> None:
        if self._loading or self.document is None or self.document.block is None:
            return
        ids = self._step_ids()
        sim = self.document.block
        self.document.edit("Reorder steps", lambda: reorder_steps(sim, ids))
