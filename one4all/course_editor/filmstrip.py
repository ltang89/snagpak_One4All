"""Horizontal strip of simulation step thumbnails."""

from __future__ import annotations

from pathlib import Path

from one4all.course_editor.ops import reorder_steps
from one4all.qt import QIcon, QImageReader, QPixmap, QSize, Qt
from one4all.qt import QAbstractItemView, QListWidget, QListWidgetItem

THUMB_SIZE = QSize(128, 80)
_SHOT_ROLE = Qt.ItemDataRole.UserRole + 1
_THUMBNAILS: dict[tuple[str, int, int], QIcon] = {}


def thumbnail_icon(path: Path) -> QIcon:
    """Return a small icon for *path*, decoding the screenshot only once per file version."""
    try:
        stat = path.stat()
    except OSError:
        return QIcon()
    key = (str(path.resolve()), stat.st_mtime_ns, stat.st_size)
    cached = _THUMBNAILS.get(key)
    if cached is not None:
        return cached
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    size = reader.size()
    if size.isValid() and size.width() > 0 and size.height() > 0:
        reader.setScaledSize(size.scaled(THUMB_SIZE, Qt.AspectRatioMode.KeepAspectRatio))
    image = reader.read()
    icon = QIcon() if image.isNull() else QIcon(QPixmap.fromImage(image))
    _THUMBNAILS[key] = icon
    return icon


class StepFilmstrip(QListWidget):
    """Click a thumbnail to open that step. Drag thumbnails to reorder."""

    def __init__(self, holder, parent=None):
        super().__init__(parent)
        self.setObjectName("StepFilmstrip")
        self._holder = holder
        self._loading = False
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
                item.setIcon(thumbnail_icon(document.folder / step.screenshot))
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
            item.setIcon(thumbnail_icon(document.folder / step.screenshot))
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
