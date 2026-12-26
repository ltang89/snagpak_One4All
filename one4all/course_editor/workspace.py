"""Course editor workspace."""

from __future__ import annotations

from pathlib import Path

from elearn.export import export_cmi5, export_scorm12, export_scorm2004, export_web
from elearn.model import CourseValidationError, replace_step_range
from one4all.course_editor.document import CourseDocument, Selection
from one4all.course_editor.jobs import BackgroundJob
from one4all.course_editor.lesson import LessonPage
from one4all.course_editor.ops import adopt_recorded_media, new_block, unfinished
from one4all.course_editor.outline import LessonOutline
from one4all.course_editor.sim_panel import SimPanel
from one4all.qt import QKeySequence, Qt, Signal
from one4all.qt import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QShortcut,
    QSplitter,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from one4all.recorder.preview import open_course_preview

EXPORTERS = {
    "scorm12": ("SCORM 1.2", export_scorm12),
    "scorm2004": ("SCORM 2004", export_scorm2004),
    "cmi5": ("cmi5", export_cmi5),
    "web": ("Web zip", export_web),
}


class _Holder:
    def __init__(self):
        self.document: CourseDocument | None = None


class CourseEditor(QWidget):
    """Lesson pages, simulation step settings, preview, and export."""

    status = Signal(str)
    record_sim_requested = Signal(int)
    rerecord_requested = Signal(str, str)
    replace_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("CourseEditor")
        self._holder = _Holder()
        self._job: BackgroundJob | None = None
        self._refreshing = False
        self._force_refresh = False
        self._view_key = None
        self.preview_opener = open_course_preview
        self.export_folder = ""

        self.outline = LessonOutline(self._holder)
        self.page = LessonPage(self._holder)
        self.sim_panel = SimPanel(self._holder)
        self.page.record_sim_requested.connect(self.record_sim_requested.emit)
        self.sim_panel.status.connect(self.status.emit)
        self.sim_panel.replace_requested.connect(self.replace_requested.emit)
        self.sim_panel.rerecord_requested.connect(self.rerecord_requested.emit)

        self.title = QLineEdit()
        self.title.setObjectName("CourseTitle")
        self.title.textEdited.connect(self._title_edited)
        self.objectives = QPlainTextEdit()
        self.objectives.setObjectName("ObjectivesField")
        self.objectives.setPlaceholderText("Learning objectives will be saved here in a later pass.")
        self.objectives.setEnabled(False)
        self.objectives.setMaximumHeight(64)
        self.assets = QLabel("Screenshot library\nThis panel will list shared screenshots once that library is wired in.")
        self.assets.setObjectName("AssetsPanel")
        self.assets.setWordWrap(True)
        self.assets.setAlignment(Qt.AlignmentFlag.AlignTop)

        side = QWidget()
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(0, 0, 0, 0)
        side_layout.addWidget(self.outline, 2)
        side_layout.addWidget(QLabel("Learning objectives"))
        side_layout.addWidget(self.objectives)
        side_layout.addWidget(self.assets, 1)

        split = QSplitter()
        split.addWidget(side)
        split.addWidget(self.page)
        split.addWidget(self.sim_panel)
        split.setStretchFactor(1, 1)
        split.setSizes([200, 560, 520])

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.addLayout(self._toolbar())
        layout.addWidget(self.title)
        layout.addWidget(split, 1)
        self._bind_shortcuts()
        self._show_empty()

    @property
    def document(self) -> CourseDocument | None:
        return self._holder.document

    def open_course(self, folder: str | Path) -> None:
        self.save_if_dirty()
        self._holder.document = CourseDocument.open(folder, self)
        self._holder.document.changed.connect(self.refresh)
        self._select_first_sim()
        self.refresh()
        self.status.emit(f"Opened {Path(folder).name}")

    def new_course(self, folder: str | Path, title: str = "Untitled course") -> None:
        self.save_if_dirty()
        self._holder.document = CourseDocument.create(folder, title, self)
        self._holder.document.changed.connect(self.refresh)
        self.refresh()

    def save(self) -> Path | None:
        if self.document is None:
            return None
        try:
            path = self.document.save()
        except CourseValidationError as exc:
            QMessageBox.warning(self, "Save course", "\n".join(exc.errors))
            return None
        self.status.emit(f"Saved {path}")
        return path

    def save_if_dirty(self) -> None:
        if self.document is not None and self.document.dirty:
            self.save()

    def undo(self) -> None:
        if self.document is not None:
            self._force_refresh = True
            self.document.undo()

    def redo(self) -> None:
        if self.document is not None:
            self._force_refresh = True
            self.document.redo()

    def preview(self) -> None:
        if not self._ready_to_publish():
            return
        folder = self.document.folder
        opener = self.preview_opener
        self._run_job(lambda: opener(folder), "Preview ready")

    def export_course(self, kind: str = "scorm12", dest: str | Path | None = None) -> None:
        if not self._ready_to_publish():
            return
        if dest is None:
            label = EXPORTERS[kind][0]
            dest, _ = QFileDialog.getSaveFileName(self, f"Export {label}", f"{self.document.course.id}-{kind}.zip", "Zip (*.zip)")
            if not dest:
                return
        folder = self.document.folder
        exporter = EXPORTERS[kind][1]
        target = Path(dest)
        self._run_job(lambda: exporter(folder, target), f"Exported {target.name}")

    def apply_recording(self, session, *, sim_id: str = "", from_step: str = "", to_step: str = "", index: int | None = None) -> None:
        document = self.document
        if document is None:
            return
        steps = adopt_recorded_media(session, document.media_dir)
        if not steps:
            self.status.emit("Recording stopped with no steps.")
            return
        if sim_id and from_step and to_step:
            document.edit(
                "Re-record range",
                lambda: replace_step_range(document.course, sim_id, from_step, to_step, steps),
            )
            return
        block = new_block("sim", title="Recorded simulation", steps=steps)
        lesson = document.lesson
        at = len(lesson.blocks) if index is None else index
        document.edit(
            "Add simulation",
            lambda: lesson.blocks.insert(at, block),
            select=Selection(lesson.id, block.id, steps[0].id),
        )

    def replace_current_screen(self, grabber=None) -> None:
        document = self.document
        if document is None or document.step is None or document.block is None:
            return
        from one4all.recorder.engine import replace_screenshot

        step_id = document.step.id
        sim = document.block
        course = document.course
        media = document.media_dir

        def change():
            replace_screenshot(course, sim, step_id, media_dir=media, grabber=grabber)

        document.edit("Replace screen", change)

    def refresh(self) -> None:
        if self._refreshing:
            return
        self._refreshing = True
        try:
            document = self.document
            self.title.setEnabled(document is not None)
            if document is None:
                self._show_empty()
                return
            if self.title.text() != document.course.title and not self.title.hasFocus():
                self.title.setText(document.course.title)
            key = self._structure_key()
            editing = self._field_has_focus()
            if key == self._view_key and editing and not self._force_refresh:
                self.outline.refresh()
                return
            self._view_key = key
            self._force_refresh = False
            self.outline.refresh()
            self.page.refresh()
            self.sim_panel.refresh()
        finally:
            self._refreshing = False

    def _toolbar(self) -> QHBoxLayout:
        row = QHBoxLayout()
        for label, slot, name in (
            ("Open", self._open_dialog, "OpenCourse"),
            ("New", self._new_dialog, "NewCourse"),
            ("Save", self.save, "SaveCourse"),
            ("Undo", self.undo, "UndoCourse"),
            ("Redo", self.redo, "RedoCourse"),
            ("Preview", self.preview, "PreviewCourse"),
        ):
            button = QPushButton(label)
            button.setObjectName(name)
            button.clicked.connect(slot)
            row.addWidget(button)
        export = QToolButton()
        export.setObjectName("ExportCourse")
        export.setText("Export")
        export.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(export)
        for kind, (label, _exporter) in EXPORTERS.items():
            action = menu.addAction(label)
            action.setObjectName(f"Export-{kind}")
            action.triggered.connect(lambda _checked=False, k=kind: self.export_course(k))
        export.setMenu(menu)
        row.addWidget(export)
        row.addStretch()
        return row

    def _bind_shortcuts(self) -> None:
        binds = (
            ("Ctrl+S", self.save),
            ("Ctrl+Z", self.undo),
            ("Ctrl+Shift+Z", self.redo),
            ("Ctrl+Y", self.redo),
            ("Ctrl+P", self.preview),
            ("Alt+Down", lambda: self.sim_panel.select_relative_step(1)),
            ("Alt+Up", lambda: self.sim_panel.select_relative_step(-1)),
            ("Return", self._edit_caption),
            ("Enter", self._edit_caption),
        )
        for sequence, slot in binds:
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(slot)

    def _edit_caption(self) -> None:
        if self.document is not None and self.document.step is not None:
            self.sim_panel.focus_caption()

    def _title_edited(self, text: str) -> None:
        if self.document is None or not text.strip():
            return
        course = self.document.course
        self.document.edit("Rename course", lambda: setattr(course, "title", text.strip()), merge="course-title")

    def _open_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open course", "", "Course (course.json)")
        if path:
            self.open_course(Path(path).parent)

    def _new_dialog(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "New course folder")
        if folder:
            self.new_course(folder)

    def _ready_to_publish(self) -> bool:
        if self.document is None:
            return False
        self.save()
        problems = unfinished(self.document.course)
        if problems:
            message, lesson_id, block_id, step_id = problems[0]
            self.document.select(Selection(lesson_id, block_id, step_id))
            QMessageBox.warning(self, "Course", message)
            return False
        return self.document is not None and not self.document.dirty

    def _run_job(self, work, done: str) -> None:
        if self._job is not None and self._job._thread.isRunning():
            self.status.emit("Wait for the current preview or export to finish.")
            return
        self.status.emit("Working…")
        job = BackgroundJob(work, self)
        self._job = job
        job.finished.connect(lambda _result: self.status.emit(done))
        job.failed.connect(lambda message: QMessageBox.warning(self, "Course", message))
        job.start()

    def wait_for_job(self) -> None:
        if self._job is not None:
            self._job.wait()

    def _select_first_sim(self) -> None:
        document = self.document
        for lesson in document.course.lessons:
            for block in lesson.blocks:
                if block.type == "sim" and block.steps:
                    document.selection = Selection(lesson.id, block.id, block.steps[0].id)
                    return

    def _structure_key(self):
        document = self.document
        return (
            document.selection,
            tuple(lesson.id for lesson in document.course.lessons),
            tuple((block.id, tuple(step.id for step in block.steps)) for block in document.lesson.blocks),
        )

    def _field_has_focus(self) -> bool:
        from one4all.qt import QApplication, QLineEdit, QPlainTextEdit, QTextEdit

        focus = QApplication.focusWidget()
        return isinstance(focus, (QLineEdit, QPlainTextEdit, QTextEdit)) and self.isAncestorOf(focus)

    def _show_empty(self) -> None:
        self.title.clear()
        self.outline.refresh()
        self.page.refresh()
        self.sim_panel.refresh()
