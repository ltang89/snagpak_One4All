"""Course editor workspace."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from elearn.export import export_cmi5, export_scorm12, export_scorm2004, export_web
from elearn.model import CourseValidationError, replace_step_range
from elearn.library import adopt_screenshot_paths, replace_asset
from elearn.model import course_json_path
from elearn.objectives import objective_warnings
from elearn.similar import accept_match, reject_match, suggest_matches
from one4all.course_editor.document import CourseDocument, Selection
from one4all.course_editor.filmstrip import StepFilmstrip
from one4all.course_editor.jobs import BackgroundJob
from one4all.course_editor.lesson import LessonPage
from one4all.course_editor.library_panel import LibraryPanel, ReplaceReportDialog, SuggestionsDialog
from one4all.course_editor.objectives import ObjectivesPanel, WarningsPanel
from one4all.course_editor.ops import adopt_recorded_media, blank_step, import_media, new_block, unfinished
from one4all.course_editor.outline import LessonOutline
from one4all.course_editor.sim_panel import SimPanel
from one4all.course_editor.stage import StepStage
from one4all.course_editor.storyboard_dialog import StoryboardReportDialog
from one4all.qt import QKeySequence, Qt, Signal
from one4all.qt import (
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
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

# Match jobs that outlived their editor. Kept alive until the thread stops so a
# running QThread is never destroyed with the window.
_ORPHAN_MATCHES: list[BackgroundJob] = []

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


def _file_schema_version(folder: Path) -> int:
    path = course_json_path(folder)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return 0
    return int(data.get("schema_version") or 0)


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
        self._match_job: BackgroundJob | None = None
        self._match_token = 0
        self._match_cancel: threading.Event | None = None
        self._refreshing = False
        self.last_replace_report = None
        self.last_storyboard_report = None
        self.last_suggestions = []
        self.show_replace_report = True
        self.show_suggestions = True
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
        self.objectives = ObjectivesPanel(self._holder)
        self.warnings = WarningsPanel(self._holder)
        self.assets = LibraryPanel(self._holder)
        self.assets.replace_requested.connect(self.replace_library_asset)
        self.assets.similar_requested.connect(self.find_similar_screens)
        self.assets.adopt_requested.connect(self.adopt_library)

        side = QWidget()
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(0, 0, 8, 0)
        side_layout.setSpacing(8)
        side_layout.addWidget(self.outline, 2)
        objectives_label = QLabel("Learning objectives")
        objectives_label.setObjectName("SectionLabel")
        side_layout.addWidget(objectives_label)
        side_layout.addWidget(self.objectives)
        warnings_label = QLabel("Objective warnings")
        warnings_label.setObjectName("SectionLabel")
        side_layout.addWidget(warnings_label)
        side_layout.addWidget(self.warnings)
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
        split.setSizes([280, 800, 320])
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
        self._stop_match()
        opened = Path(folder)
        legacy = _file_schema_version(opened) == 1
        self._holder.document = CourseDocument.open(folder, self)
        self._holder.document.changed.connect(self.refresh)
        self._select_first_sim()
        self.refresh()
        if legacy and self.ask_adopt_library():
            self.adopt_library()
        self.status.emit(f"Opened {opened.name}")

    def new_course(self, folder: str | Path, title: str = "Untitled course") -> None:
        if not self.confirm_leave():
            return
        self._stop_match()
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

    def ask_adopt_library(self) -> bool:
        """Offer to turn a version 1 course's screenshot paths into library assets."""
        answer = QMessageBox.question(
            self,
            "Screenshot library",
            "This course still stores a file path on each screenshot. Add those screenshots to the library?",
        )
        return answer == QMessageBox.StandardButton.Yes

    def adopt_library(self) -> None:
        document = self.document
        if document is None:
            return
        document.edit(
            "Add screenshots to library",
            lambda: adopt_screenshot_paths(document.course, document.folder),
        )

    def confirm_storyboard_report(self, report) -> bool:
        dialog = StoryboardReportDialog(report, self)
        return dialog.exec() == dialog.DialogCode.Accepted

    def confirm_objective_warnings(self) -> bool:
        if self.document is None:
            return True
        warnings = objective_warnings(self.document.course)
        if not warnings:
            return True
        answer = QMessageBox.question(
            self,
            "Objective warnings",
            "This course has objective warnings:\n\n" + "\n".join(warnings) + "\n\nExport anyway?",
        )
        return answer == QMessageBox.StandardButton.Yes

    def replace_library_asset(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Replace screenshot", "", "Images (*.png *.jpg *.jpeg *.webp)")
        if path:
            self.replace_library_asset_file(path)

    def replace_library_asset_file(self, path: str | Path):
        document = self.document
        asset_id = self.assets.selected_asset_id()
        if document is None or not asset_id:
            return None
        stored = import_media(document.media_dir, path)
        report_box = {}

        def apply() -> None:
            report_box["report"] = replace_asset(document.course, document.folder, asset_id, stored)

        document.edit("Replace library screenshot", apply)
        report = report_box.get("report")
        self.last_replace_report = report
        if report is not None and self.show_replace_report:
            ReplaceReportDialog(report, self).exec()
        return report

    def find_similar_screens(self) -> None:
        document = self.document
        if document is None:
            return
        if self._match_job is not None and self._match_job._thread.isRunning():
            self.status.emit("Still looking for similar screens.")
            return
        snapshot = type(document.course).from_dict(document.course.to_dict())
        folder = document.folder
        self._match_cancel = threading.Event()
        token = self._match_token
        cancel = self._match_cancel.is_set
        self.status.emit("Looking for similar screens…")
        job = BackgroundJob(lambda: suggest_matches(snapshot, folder, cancel=cancel), self)
        job.match_token = token
        self._match_job = job
        job.finished.connect(self._similar_ready)
        job.failed.connect(lambda message: QMessageBox.warning(self, "Similar screens", message))
        job.start()

    def wait_for_similar(self) -> None:
        job = self._match_job
        if job is None:
            return
        from one4all.qt import QApplication

        app = QApplication.instance()
        deadline = time.monotonic() + 30
        while job._thread.isRunning() and time.monotonic() < deadline:
            job.wait(50)
            if app is not None:
                app.processEvents()
        if app is not None:
            app.processEvents()

    def _similar_ready(self, suggestions) -> None:
        job = self.sender()
        if job is not self._match_job or getattr(job, "match_token", None) != self._match_token:
            return
        self.last_suggestions = list(suggestions or [])
        self.status.emit(f"{len(self.last_suggestions)} similar screen(s)")
        if not self.show_suggestions or self.document is None:
            return
        dialog = SuggestionsDialog(self.last_suggestions, self.document.course, self.document.folder, self)
        dialog.on_link = self.link_similar
        dialog.on_reject = self.reject_similar
        dialog.exec()

    def link_similar(self, asset_id: str, match_id: str) -> None:
        document = self.document
        if document is None:
            return
        ids = {asset.id for asset in document.course.assets}
        if asset_id not in ids or match_id not in ids:
            QMessageBox.information(
                self,
                "Similar screens",
                "Those screens are no longer in this course. Look for similar screens again.",
            )
            return
        document.edit(
            "Link similar screens",
            lambda: accept_match(document.course, document.folder, asset_id, match_id),
        )

    def _stop_match(self) -> None:
        """Cancel a running match, wait briefly, and never destroy a live thread."""
        if self._match_cancel is not None:
            self._match_cancel.set()
        self._match_token += 1
        self.last_suggestions = []
        job = self._match_job
        self._match_job = None
        if job is None:
            return
        job.wait(2000)
        if job._thread.isRunning():
            job.setParent(None)
            _ORPHAN_MATCHES.append(job)

            def release(*_args, held=job) -> None:
                if held._thread.isRunning():
                    return
                if held in _ORPHAN_MATCHES:
                    _ORPHAN_MATCHES.remove(held)

            job._thread.finished.connect(release)

    def reject_similar(self, asset_id: str, match_id: str) -> None:
        document = self.document
        if document is None:
            return
        document.edit("Reject similar screens", lambda: reject_match(document.course, asset_id, match_id))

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
            self._stop_match()
            self._force_refresh = True
            self.document.undo()

    def redo(self) -> None:
        if self.document is not None:
            self._stop_match()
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
        if not self.confirm_objective_warnings():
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
            if self.title.text() != document.course.title:
                blocked = self.title.blockSignals(True)
                self.title.setText(document.course.title)
                self.title.blockSignals(blocked)
            key = self._structure_key()
            # Rebuilding the lesson page destroys the field being typed in.
            # Other views still refresh so an import or undo is visible.
            keep_page = (
                key == self._view_key
                and not self._force_refresh
                and self._focus_inside(self.page)
            )
            self._view_key = key
            self._force_refresh = False
            self.outline.refresh()
            if not keep_page:
                self.page.refresh()
            self.filmstrip.refresh()
            self.sim_panel.refresh()
            self.objectives.refresh()
            self.warnings.refresh()
            self.assets.refresh()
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
        dest, _ = QFileDialog.getSaveFileName(self, "Export storyboard", f"{self.document.course.id}-storyboard.docx", "Word (*.docx)")
        if dest:
            self.export_storyboard(dest)

    def export_storyboard(self, dest: str | Path) -> Path | None:
        if self.storyboard is None or self.document is None:
            return None
        try:
            path = self.storyboard[0](self.document.folder, dest, course=self.document.course)
        except Exception as exc:
            QMessageBox.warning(self, "Export storyboard", str(exc))
            return None
        self.status.emit(f"Exported {Path(dest).name}")
        return Path(path)

    def _import_storyboard(self) -> None:
        if self.storyboard is None or self.document is None:
            return
        path, _ = QFileDialog.getOpenFileName(self, "Import storyboard edits", "", "Word (*.docx)")
        if path:
            self.import_storyboard_edits(path)

    def import_storyboard_edits(self, path: str | Path) -> bool:
        """Show the storyboard report, then apply only if the author confirms."""
        if self.storyboard is None or self.document is None:
            return False
        document = self.document
        report = self.storyboard[1](document.folder, path, apply=False, course=document.course)
        self.last_storyboard_report = report
        if not self.confirm_storyboard_report(report):
            self.status.emit("Storyboard edits were not applied.")
            return False

        def apply() -> None:
            self.storyboard[1](document.folder, path, apply=True, course=document.course)

        document.edit("Import storyboard", apply)
        self._force_refresh = True
        self.refresh()
        self.status.emit("Applied storyboard edits.")
        return True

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
        self._stop_match()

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

    def _focus_inside(self, widget) -> bool:
        from one4all.qt import QApplication

        focus = QApplication.focusWidget()
        return focus is not None and (focus is widget or widget.isAncestorOf(focus))

    def _show_empty(self) -> None:
        self.title.clear()
        self.outline.refresh()
        self.page.refresh()
        self.filmstrip.refresh()
        self.sim_panel.refresh()
        self.objectives.refresh()
        self.warnings.refresh()
        self.assets.refresh()
        self.center.setCurrentWidget(self.page)
