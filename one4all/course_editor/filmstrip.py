"""Horizontal strip of simulation step thumbnails."""

from __future__ import annotations

from one4all.course_editor.ops import reorder_steps
from one4all.qt import QIcon, QPixmap, QSize, Qt
from one4all.qt import QAbstractItemView, QListWidget, QListWidgetItem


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
        self.setIconSize(QSize(128, 80))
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
        self._loading = True
        self.clear()
        if sim is None:
            self._loading = False
            return
        current = document.selection.step
        for index, step in enumerate(sim.steps, start=1):
            item = QListWidgetItem(f"{index}")
            item.setData(Qt.ItemDataRole.UserRole, step.id)
            item.setToolTip(step.caption or f"Step {index}")
            path = document.folder / step.screenshot
            pixmap = QPixmap(str(path)) if path.is_file() else QPixmap()
            if not pixmap.isNull():
                item.setIcon(QIcon(pixmap.scaled(self.iconSize(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)))
            self.addItem(item)
            if step.id == current:
                self.setCurrentItem(item)
        if self.currentRow() < 0 and self.count():
            self.setCurrentRow(0)
        self._loading = False

    def select_relative(self, delta: int) -> None:
        row = self.currentRow() + delta
        if 0 <= row < self.count():
            self.setCurrentRow(row)

    def _row_changed(self, row: int) -> None:
        if self._loading or row < 0 or self.document is None:
            return
        step_id = self.item(row).data(Qt.ItemDataRole.UserRole)
        self.document.select_step(step_id)

    def _reordered(self, *_args) -> None:
        if self._loading or self.document is None or self.document.block is None:
            return
        ids = [self.item(row).data(Qt.ItemDataRole.UserRole) for row in range(self.count())]
        sim = self.document.block
        self.document.edit("Reorder steps", lambda: reorder_steps(sim, ids))
