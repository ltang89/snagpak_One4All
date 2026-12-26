"""Rise-style scrolling lesson page."""

from __future__ import annotations

from pathlib import Path

from one4all.course_editor.document import Selection
from one4all.course_editor.objectives import ObjectiveTagPicker, course_objectives
from one4all.course_editor.ops import (
    import_media,
    new_block,
    new_option,
    new_question,
    remove_option,
    reorder,
    set_correct,
    set_question_kind,
)
from one4all.course_editor.richtext import document_html
from one4all.qt import Qt, Signal
from one4all.qt import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

ADD_KINDS = (
    ("text", "Text"),
    ("image", "Image"),
    ("video", "Video"),
    ("quiz", "Quiz"),
    ("sim", "Software Sim"),
)


class LessonPage(QScrollArea):
    """One lesson as a single scrolling page of blocks."""

    sim_add_requested = Signal(int)

    def __init__(self, holder, parent=None):
        super().__init__(parent)
        self.setObjectName("LessonPage")
        self.setWidgetResizable(True)
        self._holder = holder
        self._body = QWidget()
        self._layout = QVBoxLayout(self._body)
        self._layout.setContentsMargins(24, 16, 24, 32)
        self._layout.setSpacing(8)
        self.setWidget(self._body)
        self._drag_id = ""

    @property
    def document(self):
        return self._holder.document

    def refresh(self) -> None:
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        document = self.document
        if document is None:
            empty = QLabel("Open a course, or create a new one, to start building lessons.")
            empty.setObjectName("EmptyState")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._layout.addStretch()
            self._layout.addWidget(empty)
            self._layout.addStretch()
            return
        if not document.lesson.blocks:
            heading = QLabel(document.lesson.title)
            heading.setObjectName("LessonTitle")
            self._layout.addWidget(heading)
            empty = QLabel("This lesson is empty. Add a text, image, video, quiz, or software simulation block.")
            empty.setObjectName("EmptyState")
            empty.setWordWrap(True)
            self._layout.addWidget(empty)
            self._layout.addWidget(self._add_bar(0))
            self._layout.addStretch()
            return
        heading = QLabel(document.lesson.title)
        heading.setObjectName("LessonTitle")
        self._layout.addWidget(heading)
        self._layout.addWidget(self._add_bar(0))
        for index, block in enumerate(document.lesson.blocks):
            self._layout.addWidget(BlockCard(self, block))
            self._layout.addWidget(self._add_bar(index + 1))
        self._layout.addStretch()

    def _add_bar(self, index: int) -> QWidget:
        bar = QWidget()
        row = QHBoxLayout(bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.addStretch()
        button = QPushButton("+ Add block")
        button.setObjectName(f"AddBlock{index}")
        menu = QMenu(button)
        for kind, label in ADD_KINDS:
            action = menu.addAction(label)
            action.triggered.connect(lambda _checked=False, k=kind, i=index: self.add_block(k, i))
        button.setMenu(menu)
        row.addWidget(button)
        row.addStretch()
        return bar

    def add_block(self, kind: str, index: int) -> None:
        document = self.document
        if document is None:
            return
        if kind == "sim":
            self.sim_add_requested.emit(index)
            return
        values = {}
        if kind in ("image", "video"):
            path = self._pick_media(kind)
            if not path:
                return
            values["src"] = import_media(document.media_dir, path)
            if kind == "image":
                values["alt"] = Path(path).stem
        block = new_block(kind, **values)
        lesson = document.lesson
        document.edit(
            f"Add {kind}",
            lambda: lesson.blocks.insert(index, block),
            select=Selection(lesson.id, block.id),
        )

    def _pick_media(self, kind: str) -> str:
        filters = "Images (*.png *.jpg *.jpeg *.webp *.gif)" if kind == "image" else "Video (*.mp4 *.webm *.mov)"
        path, _ = QFileDialog.getOpenFileName(self, f"Choose {kind}", "", filters)
        return path

    def move_block(self, block_id: str, target_id: str) -> None:
        document = self.document
        lesson = document.lesson
        ids = [block.id for block in lesson.blocks]
        if block_id not in ids or target_id not in ids or block_id == target_id:
            return
        ids.remove(block_id)
        ids.insert(ids.index(target_id), block_id)
        document.edit("Reorder blocks", lambda: reorder(lesson.blocks, ids), select=Selection(lesson.id, block_id))


class BlockCard(QFrame):
    def __init__(self, page: LessonPage, block):
        super().__init__(page)
        self.page = page
        self.block_id = block.id
        self.setObjectName(f"Block-{block.id}")
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setAcceptDrops(True)
        selected = page.document.selection.block == block.id
        self.setStyleSheet(
            "QFrame { background: white; border: 1px solid %s; border-radius: 8px; }"
            % ("#1a73e8" if selected else "#d0d7de")
        )
        layout = QVBoxLayout(self)
        header = QHBoxLayout()
        handle = QLabel("⋮⋮")
        handle.setToolTip("Drag to reorder")
        handle.setCursor(Qt.CursorShape.OpenHandCursor)
        header.addWidget(handle)
        header.addWidget(QLabel(block.type.replace("_", " ").title() if block.type != "sim" else "Software Sim"))
        header.addStretch()
        delete = QPushButton("Delete")
        delete.clicked.connect(self._delete)
        header.addWidget(delete)
        layout.addLayout(header)
        layout.addWidget(self._body(block))

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.page._drag_id = self.block_id
            document = self.page.document
            block = document.find_block(self.block_id)
            step = block.steps[0].id if block and block.steps else ""
            document.select(Selection(document.lesson.id, self.block_id, step))
        super().mousePressEvent(event)

    def dragEnterEvent(self, event) -> None:
        if self.page._drag_id:
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        source = self.page._drag_id
        self.page._drag_id = ""
        if source:
            self.page.move_block(source, self.block_id)
            event.acceptProposedAction()

    def mouseMoveEvent(self, event) -> None:
        if self.page._drag_id == self.block_id and event.buttons() & Qt.MouseButton.LeftButton:
            from one4all.qt import QDrag, QMimeData

            drag = QDrag(self)
            mime = QMimeData()
            mime.setText(self.block_id)
            drag.setMimeData(mime)
            drag.exec(Qt.DropAction.MoveAction)

    def _delete(self) -> None:
        document = self.page.document
        lesson = document.lesson
        block_id = self.block_id
        document.edit(
            "Delete block",
            lambda: setattr(lesson, "blocks", [block for block in lesson.blocks if block.id != block_id]),
            select=Selection(lesson.id),
        )

    def _body(self, block) -> QWidget:
        if block.type == "text":
            return TextBlockEditor(self.page, block)
        if block.type == "image":
            return ImageBlockEditor(self.page, block)
        if block.type == "video":
            return VideoBlockEditor(self.page, block)
        if block.type == "quiz":
            return QuizBlockEditor(self.page, block)
        return SimBlockSummary(self.page, block)


class TextBlockEditor(QTextEdit):
    def __init__(self, page: LessonPage, block):
        super().__init__()
        self.page = page
        self.block = block
        self.setObjectName(f"Text-{block.id}")
        self.setAcceptRichText(True)
        self.setUndoRedoEnabled(False)
        self.setHtml(block.html or "<p></p>")
        self.setMinimumHeight(90)
        self.textChanged.connect(self._changed)

    def _changed(self) -> None:
        html = document_html(self.document())
        block = self.block
        self.page.document.edit("Edit text", lambda: setattr(block, "html", html), merge=f"html:{block.id}")


class ImageBlockEditor(QWidget):
    def __init__(self, page: LessonPage, block):
        super().__init__()
        self.page = page
        self.block = block
        layout = QVBoxLayout(self)
        preview = QLabel()
        path = page.document.folder / block.src
        if path.is_file():
            from one4all.qt import QPixmap

            preview.setPixmap(QPixmap(str(path)).scaledToWidth(480, Qt.TransformationMode.SmoothTransformation))
        layout.addWidget(preview)
        self.alt = QLineEdit(block.alt)
        self.alt.setPlaceholderText("Alt text")
        self.caption = QLineEdit(block.caption)
        self.caption.setPlaceholderText("Caption")
        self.alt.textEdited.connect(lambda text: self._set("alt", text, "Edit alt text"))
        self.caption.textEdited.connect(lambda text: self._set("caption", text, "Edit image caption"))
        layout.addWidget(self.alt)
        layout.addWidget(self.caption)

    def _set(self, field: str, text: str, label: str) -> None:
        block = self.block
        self.page.document.edit(label, lambda: setattr(block, field, text), merge=f"{field}:{block.id}")


class VideoBlockEditor(QWidget):
    def __init__(self, page: LessonPage, block):
        super().__init__()
        self.page = page
        self.block = block
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(block.src or "No video chosen"))
        choose = QPushButton("Choose video")
        choose.clicked.connect(self._choose)
        captions = QPushButton("Choose captions")
        captions.clicked.connect(self._captions)
        layout.addWidget(choose)
        layout.addWidget(captions)

    def _choose(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choose video", "", "Video (*.mp4 *.webm *.mov)")
        if path:
            src = import_media(self.page.document.media_dir, path)
            block = self.block
            self.page.document.edit("Choose video", lambda: setattr(block, "src", src))

    def _captions(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choose captions", "", "Captions (*.vtt)")
        if path:
            src = import_media(self.page.document.media_dir, path)
            block = self.block
            self.page.document.edit("Choose captions", lambda: setattr(block, "captions", src))


class QuizBlockEditor(QWidget):
    def __init__(self, page: LessonPage, block):
        super().__init__()
        self.page = page
        self.block = block
        layout = QVBoxLayout(self)
        title = QLineEdit(block.title)
        title.setPlaceholderText("Quiz title")
        title.textEdited.connect(self._title)
        layout.addWidget(title)
        for question in block.questions:
            layout.addWidget(self._question(question))
        add = QPushButton("Add question")
        add.clicked.connect(self._add_question)
        layout.addWidget(add)

    def _title(self, text: str) -> None:
        block = self.block
        self.page.document.edit("Edit quiz title", lambda: setattr(block, "title", text), merge=f"quiz-title:{block.id}")

    def _question(self, question) -> QWidget:
        box = QFrame()
        layout = QVBoxLayout(box)
        prompt = QLineEdit(question.prompt)
        prompt.setPlaceholderText("Question")
        prompt.textEdited.connect(lambda text, q=question: self._prompt(q, text))
        kind = QComboBox()
        kind.addItem("Single answer", "single")
        kind.addItem("Multiple answers", "multi")
        kind.setCurrentIndex(max(0, kind.findData(question.kind)))
        kind.currentIndexChanged.connect(lambda _i, q=question, c=kind: self._kind(q, c.currentData()))
        layout.addWidget(prompt)
        layout.addWidget(kind)
        for option in question.options:
            row = QHBoxLayout()
            correct = QCheckBox()
            correct.setChecked(option.correct)
            correct.toggled.connect(lambda checked, q=question, o=option: self._correct(q, o.id, checked))
            text = QLineEdit(option.text)
            text.textEdited.connect(lambda value, o=option, q=question: self._option_text(q, o, value))
            row.addWidget(correct)
            row.addWidget(text, 1)
            if len(question.options) > 2:
                remove = QPushButton("Remove")
                remove.clicked.connect(lambda _c=False, q=question, o=option: self._remove_option(q, o.id))
                row.addWidget(remove)
            layout.addLayout(row)
        add = QPushButton("Add answer")
        add.clicked.connect(lambda _c=False, q=question: self._add_option(q))
        picker = ObjectiveTagPicker()
        picker.setObjectName(f"QuestionObjectives-{question.id}")
        picker.set_objectives(course_objectives(self.page.document.course), question.objectives)
        picker.changed.connect(lambda ids, q=question: self._objectives(q, ids))
        layout.addWidget(picker)
        layout.addWidget(add)
        return box

    def _prompt(self, question, text: str) -> None:
        self.page.document.edit("Edit question", lambda: setattr(question, "prompt", text), merge=f"prompt:{question.id}")

    def _kind(self, question, kind: str) -> None:
        self.page.document.edit("Change question type", lambda: set_question_kind(question, kind))

    def _correct(self, question, option_id: str, checked: bool) -> None:
        self.page.document.edit("Mark answer", lambda: set_correct(question, option_id, checked))

    def _option_text(self, question, option, text: str) -> None:
        self.page.document.edit("Edit answer", lambda: setattr(option, "text", text), merge=f"option:{option.id}")

    def _add_option(self, question) -> None:
        self.page.document.edit("Add answer", lambda: question.options.append(new_option()))

    def _remove_option(self, question, option_id: str) -> None:
        self.page.document.edit("Remove answer", lambda: remove_option(question, option_id))

    def _objectives(self, question, ids: list[str]) -> None:
        self.page.document.edit("Tag question objectives", lambda: setattr(question, "objectives", list(ids)))

    def _add_question(self) -> None:
        block = self.block
        self.page.document.edit("Add question", lambda: block.questions.append(new_question()))


class SimBlockSummary(QWidget):
    def __init__(self, page: LessonPage, block):
        super().__init__()
        layout = QVBoxLayout(self)
        title = QLineEdit(block.title)
        title.setPlaceholderText("Simulation title")
        title.textEdited.connect(
            lambda text: page.document.edit(
                "Edit simulation title", lambda: setattr(block, "title", text), merge=f"sim-title:{block.id}"
            )
        )
        layout.addWidget(title)
        layout.addWidget(QLabel(f"{len(block.steps)} steps. Select a step to edit its hotspot, caption, and masks."))
