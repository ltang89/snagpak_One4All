"""Lesson outline sidebar."""

from __future__ import annotations

from one4all.course_editor.document import Selection
from one4all.course_editor.ops import new_lesson
from one4all.qt import Qt, Signal
from one4all.qt import QHBoxLayout, QInputDialog, QLabel, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout, QWidget

BLOCK_LABELS = {
    "text": "Text",
    "image": "Image",
    "video": "Video",
    "quiz": "Quiz",
    "sim": "Software Sim",
}


class LessonOutline(QWidget):
    """Lessons on top, blocks of the current lesson below."""

    def __init__(self, holder, parent=None):
        super().__init__(parent)
        self.setObjectName("LessonOutline")
        self._holder = holder
        self._loading = False
        self.lessons = QListWidget()
        self.lessons.setObjectName("LessonList")
        self.blocks = QListWidget()
        self.blocks.setObjectName("BlockOutline")
        self.lessons.currentRowChanged.connect(self._lesson_changed)
        self.blocks.currentRowChanged.connect(self._block_changed)
        add_lesson = QPushButton("Add lesson")
        add_lesson.clicked.connect(self._add_lesson)
        rename = QPushButton("Rename")
        rename.clicked.connect(self._rename_lesson)
        row = QHBoxLayout()
        row.addWidget(add_lesson)
        row.addWidget(rename)
        layout = QVBoxLayout(self)
        lessons_label = QLabel("Lessons")
        lessons_label.setObjectName("SectionLabel")
        blocks_label = QLabel("Blocks")
        blocks_label.setObjectName("SectionLabel")
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(lessons_label)
        layout.addWidget(self.lessons, 1)
        layout.addLayout(row)
        layout.addWidget(blocks_label)
        layout.addWidget(self.blocks, 2)

    @property
    def document(self):
        return self._holder.document

    def refresh(self) -> None:
        document = self.document
        self._loading = True
        self.lessons.clear()
        self.blocks.clear()
        if document is None:
            self.lessons.addItem("No course open")
            self._loading = False
            return
        for lesson in document.course.lessons:
            item = QListWidgetItem(lesson.title)
            item.setData(Qt.ItemDataRole.UserRole, lesson.id)
            self.lessons.addItem(item)
            if lesson.id == document.lesson.id:
                self.lessons.setCurrentItem(item)
        for block in document.lesson.blocks:
            title = block.title or BLOCK_LABELS.get(block.type, block.type)
            if block.type == "text":
                title = "Text"
            item = QListWidgetItem(title)
            item.setData(Qt.ItemDataRole.UserRole, block.id)
            self.blocks.addItem(item)
            if block.id == document.selection.block:
                self.blocks.setCurrentItem(item)
        self._loading = False

    def _lesson_changed(self, row: int) -> None:
        if self._loading or row < 0 or self.document is None:
            return
        lesson_id = self.lessons.item(row).data(Qt.ItemDataRole.UserRole)
        self.document.select(Selection(lesson=lesson_id))

    def _block_changed(self, row: int) -> None:
        if self._loading or row < 0 or self.document is None:
            return
        block_id = self.blocks.item(row).data(Qt.ItemDataRole.UserRole)
        block = self.document.find_block(block_id)
        step = block.steps[0].id if block and block.steps else ""
        self.document.select(Selection(self.document.lesson.id, block_id, step))

    def _add_lesson(self) -> None:
        document = self.document
        if document is None:
            return
        lesson = new_lesson(f"Lesson {len(document.course.lessons) + 1}")
        document.edit("Add lesson", lambda: document.course.lessons.append(lesson), select=Selection(lesson.id))

    def _rename_lesson(self) -> None:
        document = self.document
        if document is None:
            return
        title, ok = QInputDialog.getText(self, "Rename lesson", "Title:", text=document.lesson.title)
        if ok and title.strip():
            lesson = document.lesson
            document.edit("Rename lesson", lambda: setattr(lesson, "title", title.strip()))
