"""Course editor workspace."""

from __future__ import annotations

from pathlib import Path

from elearn.export import export_cmi5, export_scorm12, export_scorm2004, export_web
from elearn.model import CourseValidationError, replace_step_range
from one4all.course_editor.document import CourseDocument, Selection
from one4all.course_editor.filmstrip import StepFilmstrip
from one4all.course_editor.jobs import BackgroundJob
from one4all.course_editor.lesson import LessonPage
from one4all.course_editor.ops import adopt_recorded_media, blank_step, new_block, unfinished
from one4all.course_editor.outline import LessonOutline
from one4all.course_editor.sim_panel import SimPanel
from one4all.course_editor.stage import StepStage
from one4all.qt import QKeySequence, Qt, Signal
from one4all.qt import (
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QShortcut,
    QSplitter,
    QStackedWidget,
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

THEME = """
QWidget#CourseEditor { background: #f5f7fa; color: #202124; font-size: 10.5pt; }
QLabel#LessonTitle { font-size: 18pt; font-weight: bold; color: #1f3b57; padding: 4px 0 8px 0; }
QLabel#PanelHeading, QLabel#SectionLabel { color: #1f3b57; font-weight: bold; }
QLabel#EmptyState { color: #5f6368; font-size: 11pt; padding: 24px; }
QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QListWidget {
    background: white; border: 1px solid #d0d7de; border-radius: 4px; padding: 4px;
}
QPushButton, QToolButton {
    background: white; border: 1px solid #d0d7de; border-radius: 4px; padding: 5px 10px;
}
QPushButton:hover, QToolButton:hover { background: #e8f0fe; }
QListWidget::item:selected { background: #d2e3fc; color: #202124; }
QFrame { background: white; }
"""


def storyboard_api():
    """Return storyboard export/import when that package is on this branch."""
    try:
        from elearn.storyboard import export_storyboard, import_storyboard
    except ImportError:
        return None
    return export_storyboard, import_storyboard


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
        self.setStyleSheet(THEME)
        self._holder = _Holder()
        self._job: BackgroundJob | None = None
        self._refreshing = False
        self._force_refresh = False
        self._view_key = None
        self._fitted_step = ""
        self.preview_opener = open_course_preview
        self.storyboard = storyboard_api()
        self.destroyed.connect(self.shutdown)

        self.outline = LessonOutline(self._holder)
        self.page = LessonPage(self._holder)
        self.stage = StepStage()
        self.filmstrip = StepFilmstrip(self._holder)
        self.sim_panel = SimPanel(self._holder, self.stage, self.filmstrip)
        self.page.sim_add_requested.connect(self._choose_sim_start)
        self.sim_panel.status.connect(self.status.emit)
        self.sim_panel.replace_requested.connect(self.replace_requested.emit)
        self.sim_panel.rerecord_requested.connect(self.rerecord_requested.emit)
        self.stage.zoom_changed.connect(self._show_zoom)

        self.title = QLineEdit()
        self.title.setObjectName("CourseTitle")
        self.title.setPlaceholderText("Course title")
        self.title.textEdited.connect(self._title_edited)
        self.objectives = QPlainTextEdit()
        self.objectives.setObjectName("ObjectivesField")
        self.objectives.setPlaceholderText("Learning objectives are not available in this course yet.")
        self.objectives.setEnabled(False)
        self.objectives.setMaximumHeight(64)
        self.assets = QLabel("Screenshots shared across courses will appear here.")
        self.assets.setObjectName("AssetsPanel")
        self.assets.setWordWrap(True)
        self.assets.setAlignment(Qt.AlignmentFlag.AlignTop)

        side = QWidget()
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(0, 0, 8, 0)
        side_layout.setSpacing(8)
        side_layout.addWidget(self.outline, 2)
        objectives_label = QLabel("Learning objectives")
        objectives_label.setObjectName("SectionLabel")
        side_layout.addWidget(objectives_label)
        side_layout.addWidget(self.objectives)
        assets_label = QLabel("Screenshot library")
        assets_label.setObjectName("SectionLabel")
        side_layout.addWidget(assets_label)
        side_layout.addWidget(self.assets, 1)

        self.canvas = self._build_canvas()
        self.center = QStackedWidget()
        self.center.addWidget(self.page)
        self.center.addWidget(self.canvas)

        split = QSplitter()
        split.addWidget(side)
        split.addWidget(self.center)
        split.addWidget(self.sim_panel)
        split.setStretchFactor(1, 1)
        split.setSizes([210, 860, 320])
        self.split = split

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)
        layout.addLayout(self._toolbar())
        layout.addWidget(self.title)
        layout.addWidget(split, 1)
        self._bind_shortcuts()
        self._show_empty()

    @property
    def document(self) -> CourseDocument | None:
        return self._holder.document

    def open_course(self, folder: str | Path) -> None:
        if not self.confirm_leave():
            return
        self._holder.document = CourseDocument.open(folder, self)
        self._holder.document.changed.connect(self.refresh)
        self._select_first_sim()
        self.refresh()
        self.status.emit(f"Opened {Path(folder).name}")

    def new_course(self, folder: str | Path, title: str = "Untitled course") -> None:
        if not self.confirm_leave():
            return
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
        except OSError as exc:
            QMessageBox.warning(self, "Save course", str(exc))
            return None
        self.status.emit(f"Saved {path}")
        return path

    def ask_save_choice(self) -> str:
        """Ask whether to save the open course. Returns save, discard, or cancel."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Save course")
        box.setText("Save changes to this course?")
        box.setStandardButtons(
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel
        )
        box.setDefaultButton(QMessageBox.StandardButton.Save)
        discard = box.button(QMessageBox.StandardButton.Discard)
        if discard is not None:
            discard.setText("Don't Save")
        answer = box.exec()
        if answer == QMessageBox.StandardButton.Save:
            return "save"
        if answer == QMessageBox.StandardButton.Discard:
            return "discard"
        return "cancel"

    def confirm_leave(self) -> bool:
        """Return True when the current course can be replaced or closed."""
        if self.document is None or not self.document.dirty:
            return True
        choice = self.ask_save_choice()
        if choice == "cancel":
            return False
        if choice == "save":
            return self.save() is not None
        return True

    def save_if_dirty(self) -> bool:
        if self.document is None or not self.document.dirty:
            return True
        return self.save() is not None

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
            dest, _ = QFileDialog.getSaveFileName(
                self, f"Export {label}", f"{self.document.course.id}-{kind}.zip", "Zip (*.zip)"
            )
            if not dest:
                return
        folder = self.document.folder
        exporter = EXPORTERS[kind][1]
        target = Path(dest)
        self._run_job(lambda: exporter(folder, target), f"Exported {target.name}")

    def add_blank_sim(self, index: int | None = None) -> None:
        document = self.document
        if document is None:
            return
        step = blank_step(document.media_dir)
        block = new_block("sim", title="Software simulation", steps=[step])
        lesson = document.lesson
        at = len(lesson.blocks) if index is None else index
        document.edit(
            "Add simulation",
            lambda: lesson.blocks.insert(at, block),
            select=Selection(lesson.id, block.id, step.id),
        )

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
            self.filmstrip.refresh()
            self.sim_panel.refresh()
            self._show_sim_canvas()
        finally:
            self._refreshing = False

    def _build_canvas(self) -> QWidget:
        canvas = QWidget()
        canvas.setObjectName("SimCanvas")
        layout = QVBoxLayout(canvas)
        layout.setContentsMargins(0, 0, 8, 0)
        layout.setSpacing(8)
        tools = QHBoxLayout()
        fit = QPushButton("Fit")
        fit.setObjectName("ZoomFit")
        fit.clicked.connect(self.stage.fit)
        actual = QPushButton("100%")
        actual.setObjectName("ZoomActual")
        actual.clicked.connect(self.stage.actual_size)
        self.zoom_label = QLabel("Fit")
        self.zoom_label.setObjectName("ZoomLabel")
        tools.addWidget(fit)
        tools.addWidget(actual)
        tools.addWidget(self.zoom_label)
        tools.addStretch()
        hint = QLabel("Drag the hotspot. Ctrl+wheel zooms. Arrow keys nudge.")
        hint.setObjectName("EmptyState")
        tools.addWidget(hint)
        scroll = QScrollArea()
        scroll.setObjectName("StageScroll")
        scroll.setWidgetResizable(False)
        scroll.setAlignment(Qt.AlignmentFlag.AlignCenter)
        scroll.setWidget(self.stage)
        layout.addLayout(tools)
        layout.addWidget(scroll, 1)
        layout.addWidget(self.filmstrip)
        return canvas

    def _toolbar(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(6)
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

        course = QToolButton()
        course.setObjectName("CourseMenu")
        course.setText("Course")
        course.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        course_menu = QMenu(course)
        self.act_export_storyboard = course_menu.addAction("Export storyboard…")
        self.act_export_storyboard.setObjectName("ExportStoryboard")
        self.act_import_storyboard = course_menu.addAction("Import storyboard edits…")
        self.act_import_storyboard.setObjectName("ImportStoryboard")
        available = self.storyboard is not None
        reason = "" if available else "Storyboard export is not available in this version."
        for action in (self.act_export_storyboard, self.act_import_storyboard):
            action.setEnabled(available)
            action.setToolTip(reason)
            action.setStatusTip(reason)
        if not available:
            course_menu.addSeparator()
            note = course_menu.addAction(reason)
            note.setEnabled(False)
            note.setObjectName("StoryboardUnavailable")
            self.storyboard_note = note
        else:
            self.storyboard_note = None
        self.act_export_storyboard.triggered.connect(self._export_storyboard)
        self.act_import_storyboard.triggered.connect(self._import_storyboard)
        course.setMenu(course_menu)
        if not available:
            course.setToolTip(reason)
        row.addWidget(course)
        row.addStretch()
        return row

    def _bind_shortcuts(self) -> None:
        binds = (
            ("Ctrl+S", self.save),
            ("Ctrl+Z", self.undo),
            ("Ctrl+Shift+Z", self.redo),
            ("Ctrl+Y", self.redo),
            ("Ctrl+P", self.preview),
            ("Alt+Down", lambda: self._step_shortcut(1)),
            ("Alt+Up", lambda: self._step_shortcut(-1)),
            ("Return", self._edit_caption),
            ("Enter", self._edit_caption),
            ("Ctrl+0", self.stage.fit),
            ("Ctrl+1", self.stage.actual_size),
        )
        for sequence, slot in binds:
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(slot)

    def _choose_sim_start(self, index: int) -> None:
        choice, ok = QInputDialog.getItem(
            self,
            "Add software simulation",
            "How should this simulation start?",
            ["Record the task", "Start blank"],
            0,
            False,
        )
        if not ok:
            return
        if choice == "Start blank":
            self.add_blank_sim(index)
            return
        self.record_sim_requested.emit(index)

    def _show_sim_canvas(self) -> None:
        document = self.document
        sim_selected = bool(document and document.block and document.block.type == "sim" and document.step)
        self.center.setCurrentWidget(self.canvas if sim_selected else self.page)
        step_id = document.step.id if sim_selected else ""
        if sim_selected and step_id != self._fitted_step:
            self.stage.fit()
        self._fitted_step = step_id

    def _show_zoom(self, zoom: float) -> None:
        self.zoom_label.setText(f"{round(zoom * 100)}%")

    def _step_shortcut(self, delta: int) -> None:
        if self._field_has_focus():
            return
        self.sim_panel.select_relative_step(delta)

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

    def _export_storyboard(self) -> None:
        if self.storyboard is None or self.document is None:
            return
        self.save()
        dest, _ = QFileDialog.getSaveFileName(self, "Export storyboard", f"{self.document.course.id}-storyboard.docx", "Word (*.docx)")
        if dest:
            self.storyboard[0](self.document.folder, dest)
            self.status.emit(f"Exported {Path(dest).name}")

    def _import_storyboard(self) -> None:
        if self.storyboard is None or self.document is None:
            return
        path, _ = QFileDialog.getOpenFileName(self, "Import storyboard edits", "", "Word (*.docx)")
        if path:
            report = self.storyboard[1](self.document.folder, path, apply=True)
            folder = self.document.folder
            document = CourseDocument.open(folder, self)
            self._holder.document = document
            document.changed.connect(self.refresh)
            self.refresh()
            self.status.emit(report.text() if hasattr(report, "text") else "Imported storyboard edits")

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

    def shutdown(self) -> None:
        self.filmstrip.shutdown()

    def closeEvent(self, event) -> None:
        self.shutdown()
        super().closeEvent(event)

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
        self.filmstrip.refresh()
        self.sim_panel.refresh()
        self.center.setCurrentWidget(self.page)
