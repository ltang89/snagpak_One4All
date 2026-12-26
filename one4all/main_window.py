"""Main window: capture bar, default-open Library sidebar, Editor / Library / Course switcher."""
from __future__ import annotations

import sys

from .qt import qt_exec, QSize, Qt, QTimer
from .qt import QAction, QActionGroup, QImage, QKeySequence
from pathlib import Path

from .qt import (QApplication, QComboBox, QFileDialog, QInputDialog, QLabel,
                             QMainWindow, QMenu, QMessageBox, QSizePolicy, QSplitter,
                             QStackedWidget, QStatusBar, QSystemTrayIcon, QToolBar, QWidget)

from . import APP_NAME, __version__
from .canvas import copy_image_to_clipboard
from .capture import (CaptureCancelled, CaptureEngine, CaptureError, _looks_blank,
                             grab_fullscreen_silent, is_flatpak, is_snap, session_info)
from .region_overlay import RegionCaptureOverlay, virtual_desktop_geometry
from .config import Settings
from .course_editor import CourseEditor
from .editor import EditorWidget
from .icons import app_icon, icon
from .library import Library
from .library_view import LibrarySidebarPanel, LibraryView
from .settings_dialog import SettingsDialog


def _rmtree_if_empty_course(course_dir) -> None:
    from pathlib import Path
    import shutil

    path = Path(course_dir)
    if not path.exists():
        return
    leftover = [p for p in path.rglob("*") if p.is_file()]
    if leftover:
        return
    shutil.rmtree(path, ignore_errors=True)
    parent = path.parent
    if parent.is_dir() and not any(parent.iterdir()):
        parent.rmdir()

STYLE = """
QMainWindow, QWidget { font-size: 10pt; }
QToolBar#CaptureBar { background: #1f3b57; border: 0; padding: 4px 6px; spacing: 4px; }
QToolBar#CaptureBar QToolButton { color: white; padding: 4px 8px; border-radius: 4px; }
QToolBar#CaptureBar QToolButton:hover { background: #2d5277; }
QToolBar#CaptureBar QToolButton:checked { background: #f5f7fa; color: #1f3b57; font-weight: bold; }
QToolBar#CaptureBar QLabel { color: #dbe6f1; padding: 0 4px; }
QToolBar#CaptureBar QComboBox { min-width: 70px; }
QToolBar#Ribbon { background: #f5f7fa; border-bottom: 1px solid #d0d7de; padding: 2px 6px; spacing: 2px; }
QToolBar#Ribbon QToolButton { min-width: 48px; padding: 3px 4px; border-radius: 4px; }
QToolBar#Ribbon QToolButton:checked { background: #d2e3fc; border: 1px solid #8ab4f8; }
QToolBar#PropsBar { background: #eef1f5; border-bottom: 1px solid #d0d7de; padding: 2px 6px; spacing: 3px; }
QToolBar#ContextBar { background: #f7f9fb; border-bottom: 1px solid #d0d7de; padding: 2px 6px; spacing: 4px; }
QToolBar#ContextBar QToolButton:checked { background: #d2e3fc; border: 1px solid #8ab4f8; border-radius: 3px; }
QListWidget#CaptureTray { background: #2b2f33; color: #e8eaed; border: 0; border-top: 1px solid #444; }
QListWidget#CaptureTray::item:selected { background: #1a73e8; color: white; border-radius: 4px; }
QListWidget#LibraryGrid { background: #fafbfc; border: 1px solid #d0d7de; }
QListWidget#LibraryGrid::item:selected { background: #d2e3fc; color: #202124; border-radius: 6px; }
QTreeWidget#LibrarySidebar { background: #f5f7fa; border: 1px solid #d0d7de; }
QLabel#LibraryHeading { font-size: 12pt; }
QLabel#SidebarTitle { font-size: 10.5pt; color: #1f3b57; padding: 2px 2px; }
QLabel#InspectorPreview { background: #2b2f33; border-radius: 6px; color: #bbb; }
"""


class MainWindow(QMainWindow):
    def __init__(self, library: Library | None = None, settings: Settings | None = None,
                 engine: CaptureEngine | None = None):
        super().__init__()
        self.settings = settings or Settings.load()
        self.library = library or Library()
        self.engine = engine or CaptureEngine(self.settings.backend)
        self.setWindowTitle(f"{APP_NAME} {__version__}")
        self.setWindowIcon(app_icon())
        self.resize(1460, 920)
        self.setStyleSheet(STYLE)

        # v3.1: workspace (Editor / Library / Course) on the left, default-open Library sidebar on the RIGHT
        self.splitter = QSplitter()
        self.sidebar_panel = LibrarySidebarPanel(self.library)
        self.stack = QStackedWidget()
        self.editor = EditorWidget(self.library, self.settings)
        self.library_view = LibraryView(self.library, sidebar_panel=self.sidebar_panel)
        self.course_editor = CourseEditor()
        self.stack.addWidget(self.editor)
        self.stack.addWidget(self.library_view)
        self.stack.addWidget(self.course_editor)
        self.splitter.addWidget(self.stack)
        self.splitter.addWidget(self.sidebar_panel)
        self.splitter.setSizes([1230, 230])
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 0)
        self.setCentralWidget(self.splitter)
        self.setStatusBar(QStatusBar())
        self._build_capture_bar()

        self.sidebar_panel.filter_selected.connect(self._on_sidebar_filter)
        self.sidebar_panel.changed.connect(self._library_changed)
        self.sidebar_panel.status.connect(lambda m: self.statusBar().showMessage(m, 4000))
        self.editor.status.connect(lambda m: self.statusBar().showMessage(m, 4000))
        self.editor.document_saved.connect(lambda _c: self.library_view.refresh())
        self.library_view.status.connect(lambda m: self.statusBar().showMessage(m, 4000))
        self.library_view.open_requested.connect(self.open_in_editor)
        self.library_view.changed.connect(self._library_changed)
        self.course_editor.status.connect(lambda m: self.statusBar().showMessage(m, 4000))
        self.course_editor.record_sim_requested.connect(self._record_sim_into_course)
        self.course_editor.rerecord_requested.connect(self._rerecord_course_range)
        self.course_editor.replace_requested.connect(self._replace_course_screen)
        self.editor.tray.action_requested.connect(self._tray_action)
        self.editor.blank_canvas_requested.connect(self.add_blank_canvas)
        self.editor.refresh_tray()
        recent = self.library.recent(1)
        if recent:
            self.editor.open_capture(recent[0]["id"])
        self._region_overlay: RegionCaptureOverlay | None = None
        self._win_hotkey = None
        self._recorder = None
        self._record_control = None
        self._record_mode = "new"
        self._record_insert_at = None
        self._record_range = None
        self._record_poll = QTimer(self)
        self._record_poll.setInterval(200)
        self._record_poll.timeout.connect(self._poll_recorder)
        self._tray_icon()
        self._init_windows_hotkey()
        self.show_editor()

    # ---------------------------------------------------------------- UI
    def _build_capture_bar(self):
        tb = QToolBar("Capture")
        tb.setObjectName("CaptureBar")
        tb.setMovable(False)
        tb.setIconSize(QSize(20, 20))
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, tb)
        self.capture_bar = tb
        brand = QLabel("<b style='color:white;font-size:12pt'>One4All</b>")
        tb.addWidget(brand)
        tb.addSeparator()

        pr_sc = self.settings.capture_shortcut or "Print"
        self.act_region = tb.addAction(icon("region"), "Region", lambda: self.capture("region"))
        self.act_region.setShortcut(QKeySequence(pr_sc))
        self.act_region.setToolTip(f"Capture region ({pr_sc})")
        for mode, label, sc in (("window", "Window", "Ctrl+Shift+W"),
                                ("fullscreen", "Full Screen", "Ctrl+Shift+F")):
            a = tb.addAction(icon(mode), label, lambda m=mode: self.capture(m))
            a.setShortcut(QKeySequence(sc))
            a.setToolTip(f"Capture {label.lower()} ({sc})")
        tb.addAction(icon("open"), "Open Image", self.open_image_file)
        tb.addWidget(QLabel(" Delay"))
        self.delay_combo = QComboBox()
        for d in (0, 3, 5, 10):
            self.delay_combo.addItem(f"{d}s", d)
        tb.addWidget(self.delay_combo)
        tb.addWidget(QLabel(" Profile"))
        self.profile_combo = QComboBox()
        self.profile_combo.setMinimumWidth(185)
        self._fill_profiles()
        tb.addWidget(self.profile_combo)
        tb.addAction(icon("region"), "Capture", self.capture_with_profile).setToolTip("Capture using the selected profile")
        self.act_record_sim = tb.addAction("Record simulation", self.record_simulation)
        self.act_record_sim.setShortcut(QKeySequence("Ctrl+Shift+R"))
        self.act_record_sim.setToolTip(
            "Record a software simulation from real clicks (Ctrl+Shift+R). "
            "Stop with Ctrl+Shift+F9, pause with Ctrl+Shift+F8."
        )

        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        tb.addWidget(spacer)

        grp = QActionGroup(self)
        self.act_editor = tb.addAction(icon("editor"), "Editor", self.show_editor)
        self.act_library = tb.addAction(icon("library"), "Library", self.show_library)
        self.act_course = tb.addAction(icon("course"), "Course", self.show_course)
        self.act_course.setShortcut(QKeySequence("Ctrl+Shift+E"))
        self.act_course.setToolTip("Course editor (Ctrl+Shift+E)")
        for a in (self.act_editor, self.act_library, self.act_course):
            a.setCheckable(True)
            grp.addAction(a)
        tb.addAction("Settings", self.open_settings).setToolTip("Preferences: Print Screen shortcut, profiles, defaults")

    def _fill_profiles(self):
        self.profile_combo.clear()
        for p in self.settings.profiles:
            self.profile_combo.addItem(p.name)
        self.profile_combo.setCurrentIndex(max(0, min(self.settings.active_profile, len(self.settings.profiles) - 1)))

    def _tray_icon(self):
        self.tray_icon = None
        self._tray_menu = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            t = QSystemTrayIcon(app_icon(), self)
            m = QMenu(self)
            m.addAction("Capture Region (Print Screen)", lambda: self.capture("region"))
            m.addAction("Capture Window", lambda: self.capture("window"))
            m.addAction("Capture Full Screen", lambda: self.capture("fullscreen"))
            m.addAction("Record simulation", self.record_simulation)
            m.addSeparator()
            m.addAction("Show One4All", self._restore_window)
            m.addAction("Quit", QApplication.quit)
            t.setContextMenu(m)
            t.activated.connect(self._on_tray_activated)
            t.show()
            self.tray_icon = t
            self._tray_menu = m

    def _init_windows_hotkey(self):
        if sys.platform != "win32":
            return
        from .win_hotkey import WinHotkeyManager
        self._win_hotkey = WinHotkeyManager(self)
        self._win_hotkey.triggered.connect(lambda: self.capture("region"))
        self._register_windows_hotkey()

    def _register_windows_hotkey(self):
        if self._win_hotkey is None:
            return
        sc = self.settings.capture_shortcut or "Print"
        ok, active, msg = self._win_hotkey.register(sc, allow_fallback=True)
        if ok and active:
            self.act_region.setToolTip(f"Capture region ({active})")
        if msg and self._win_hotkey.used_fallback:
            self.statusBar().showMessage(msg, 8000)

    def _restore_window(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _on_tray_activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger,
                      QSystemTrayIcon.ActivationReason.DoubleClick):
            self._restore_window()


    def _on_sidebar_filter(self, key):
        """Clicking a Date/Folder/Tag in the sidebar shows all matching images."""
        self.library_view.set_filter(key)
        rows = self.library_view.query_rows()
        self.editor.refresh_tray(rows)
        self.show_library()

    def _tray_action(self, action: str, cid: int):
        lib = self.library
        if action == "rename":
            t, ok = QInputDialog.getText(self, "Rename", "Title:", text=lib.get(cid)["title"])
            if ok and t.strip():
                lib.rename(cid, t.strip())
        elif action == "tag":
            t, ok = QInputDialog.getText(self, "Add Tag", "Tag(s), comma separated:")
            if ok:
                lib.add_tags([cid], t.split(","))
        elif action == "folder":
            folders = lib.folders()
            names = ["(Unfiled)"] + [f["rel_path"] for f in folders] + ["New folder..."]
            n, ok = QInputDialog.getItem(self, "Move to Folder", "Folder:", names, 0, False)
            if not ok:
                return
            if n == "New folder...":
                n, ok = QInputDialog.getText(self, "New Folder", "Name:")
                if not (ok and n.strip()):
                    return
                fid = lib.create_folder(n)
            else:
                fid = None if n == "(Unfiled)" else next((f["id"] for f in folders if f["rel_path"] == n), None)
            lib.set_folder([cid], fid)
        elif action == "copy":
            if cid == self.editor.current_id:
                self.editor.copy_to_clipboard()
            else:
                copy_image_to_clipboard(lib.load_image(cid))
        elif action == "export":
            if cid != self.editor.current_id:
                self.editor.open_capture(cid)
            self.editor.export_dialog()
        elif action == "delete":
            self.editor.close_capture(cid)
            lib.delete([cid])
            rest = lib.recent(1)
            if rest and self.editor.current_id is None:
                self.editor.open_capture(rest[0]["id"])
        self.library_view.refresh()
        self.editor.refresh_tray()

    def show_editor(self):
        self.sidebar_panel.show()
        self.stack.setCurrentWidget(self.editor)
        self.act_editor.setChecked(True)

    def show_library(self):
        self.editor.save_current()
        self.library_view.refresh()
        self.sidebar_panel.show()
        self.stack.setCurrentWidget(self.library_view)
        self.act_library.setChecked(True)

    def show_course(self):
        self.editor.save_current()
        self.sidebar_panel.hide()
        self.stack.setCurrentWidget(self.course_editor)
        self.act_course.setChecked(True)

    def open_course(self, folder):
        self.course_editor.open_course(folder)
        self.show_course()

    def open_in_editor(self, cid: int):
        self.editor.open_capture(cid)
        self.show_editor()

    def _library_changed(self):
        for cid in list(self.editor.scenes):
            if not self.library.exists(cid):
                self.editor.close_capture(cid)
        self.library_view.refresh()
        self.editor.refresh_tray()

    def record_simulation(self):
        """Start the click recorder, or stop it if a session is already running."""
        if self._recorder is not None and not self._recorder.session.stopped:
            self._finish_recording()
            return
        from .recorder.control import RecordingControl, ThreadSafeOverlay
        from .recorder.engine import RecorderEngine, RecorderUnsupported
        from .recorder.platform import recording_support

        support = recording_support()
        if not support.supported:
            QMessageBox.warning(self, "Record simulation", support.message)
            return
        notice = (
            "One4All will record mouse clicks and typed text into the course project. "
            "Typed text is stored as accepted answers, including anything entered while recording. "
            "Pause with Ctrl+Shift+F8 before typing secrets. Stop with Ctrl+Shift+F9."
        )
        answer = QMessageBox.question(
            self,
            "Record simulation",
            notice,
            QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Ok:
            return
        from .config import data_dir
        stamp = __import__("datetime").datetime.now().strftime("%Y%m%d-%H%M%S")
        course_dir = data_dir() / "courses" / f"recorded-{stamp}"
        media_dir = course_dir / "media"
        control = RecordingControl()
        overlay = ThreadSafeOverlay(control)
        engine = RecorderEngine(
            media_dir=media_dir,
            overlay=overlay,
            start_hooks=True,
        )
        control.bind(on_pause=self._toggle_record_pause, on_stop=self._finish_recording)
        try:
            media_dir.mkdir(parents=True, exist_ok=True)
            engine.start()
        except RecorderUnsupported as exc:
            QMessageBox.warning(self, "Record simulation", str(exc))
            control.close_control()
            _rmtree_if_empty_course(course_dir)
            return
        except Exception as exc:
            QMessageBox.warning(self, "Record simulation", f"Could not start recording: {exc}")
            control.close_control()
            try:
                engine.stop()
            except Exception:
                pass
            _rmtree_if_empty_course(course_dir)
            return
        self._recorder = engine
        self._record_control = control
        self._record_course_dir = course_dir
        self._record_mode = "new"
        self._record_insert_at = None
        self._record_range = None
        control.show_recording()
        self._record_poll.start()
        self.statusBar().showMessage(
            "Recording simulation. Pause Ctrl+Shift+F8, stop Ctrl+Shift+F9.", 8000
        )

    def _toggle_record_pause(self):
        if self._recorder is None:
            return
        self._recorder.session.toggle_pause()
        if self._record_control is not None:
            self._record_control.set_paused(self._recorder.session.paused)

    def _poll_recorder(self):
        if self._recorder is None:
            self._record_poll.stop()
            return
        if self._record_control is not None:
            self._record_control.set_paused(self._recorder.session.paused)
            self._record_control.set_step_count(len(self._recorder.session.steps))
        if self._recorder.session.stopped:
            self._finish_recording()

    def _finish_recording(self):
        engine = self._recorder
        if engine is None:
            return
        self._record_poll.stop()
        result = engine.stop()
        if self._record_control is not None:
            self._record_control.close_control()
        self._recorder = None
        self._record_control = None
        if getattr(engine, "stopped_for_hook_errors", False):
            from .applog import log_file

            QMessageBox.warning(
                self,
                "Record simulation",
                "Recording stopped after repeated capture errors.\n"
                f"Details are in {log_file()}",
            )
        if not result.steps:
            self.statusBar().showMessage("Recording stopped with no steps.", 4000)
            self._record_mode = "new"
            return
        course_dir = getattr(self, "_record_course_dir", None)
        if course_dir is None:
            return
        if self._record_mode == "rerecord" and self.course_editor.document is not None:
            sim_id, from_step, to_step = self._record_range
            self.course_editor.apply_recording(
                engine.session, sim_id=sim_id, from_step=from_step, to_step=to_step
            )
            self.course_editor.save()
            self.show()
            self.show_course()
            self._record_mode = "new"
            return
        if self._record_mode == "append" and self.course_editor.document is not None:
            self.course_editor.apply_recording(engine.session, index=self._record_insert_at)
            self.course_editor.save()
            self.show()
            self.show_course()
            self._record_mode = "new"
            return
        from .recorder.project import write_sim_course

        write_sim_course(
            course_dir,
            engine.session,
            course_id=course_dir.name,
            title="Recorded simulation",
            fill_captions=True,
        )
        self.open_course(course_dir)
        self.statusBar().showMessage(f"Saved simulation to {course_dir}", 8000)
        self._record_mode = "new"

    def _record_sim_into_course(self, index: int):
        document = self.course_editor.document
        if document is None:
            QMessageBox.information(self, "Course", "Open or create a course before adding a simulation.")
            return
        if not self.course_editor.save_if_dirty():
            return
        self._start_course_recording(document.folder, mode="append", insert_at=index)

    def _rerecord_course_range(self, from_step: str, to_step: str):
        document = self.course_editor.document
        block = document.block if document is not None else None
        if document is None or block is None:
            return
        if not self.course_editor.save_if_dirty():
            return
        self._start_course_recording(
            document.folder, mode="rerecord", record_range=(block.id, from_step, to_step)
        )

    def _replace_course_screen(self):
        self.hide()
        try:
            self.course_editor.replace_current_screen()
            self.course_editor.save()
        except Exception as exc:
            QMessageBox.warning(self, "Replace screen", str(exc))
        finally:
            self.show()
            self.raise_()
            self.activateWindow()
            self.show_course()

    def _start_course_recording(self, course_dir, *, mode: str, insert_at=None, record_range=None):
        """Record into an open course. The capture-bar recorder still creates a new course."""
        if self._recorder is not None and not self._recorder.session.stopped:
            self.statusBar().showMessage("Stop the current recording first.", 4000)
            return
        from .recorder.control import RecordingControl, ThreadSafeOverlay
        from .recorder.engine import RecorderEngine, RecorderUnsupported
        from .recorder.platform import recording_support

        support = recording_support()
        if not support.supported:
            QMessageBox.warning(self, "Record simulation", support.message)
            return
        media_dir = Path(course_dir) / "media"
        control = RecordingControl()
        overlay = ThreadSafeOverlay(control)
        engine = RecorderEngine(media_dir=media_dir, overlay=overlay, start_hooks=True)
        control.bind(on_pause=self._toggle_record_pause, on_stop=self._finish_recording)
        try:
            media_dir.mkdir(parents=True, exist_ok=True)
            engine.start()
        except (RecorderUnsupported, Exception) as exc:
            QMessageBox.warning(self, "Record simulation", f"Could not start recording: {exc}")
            control.close_control()
            try:
                engine.stop()
            except Exception:
                pass
            return
        self._recorder = engine
        self._record_control = control
        self._record_course_dir = Path(course_dir)
        self._record_mode = mode
        self._record_insert_at = insert_at
        self._record_range = record_range
        control.show_recording()
        self._record_poll.start()
        self.hide()
        self.statusBar().showMessage(
            "Recording simulation. Pause Ctrl+Shift+F8, stop Ctrl+Shift+F9.", 8000
        )

    def open_settings(self):
        hk_status = self._win_hotkey.status_message if self._win_hotkey is not None else ""
        if qt_exec(SettingsDialog(self.settings, self, hotkey_status=hk_status)):
            self.engine.preferred = self.settings.backend
            self.act_region.setShortcut(QKeySequence(self.settings.capture_shortcut or "Print"))
            self._register_windows_hotkey()
            self._fill_profiles()

    # ---------------------------------------------------------------- capture
    def capture_with_profile(self):
        i = self.profile_combo.currentIndex()
        if 0 <= i < len(self.settings.profiles):
            p = self.settings.profiles[i]
            self.settings.active_profile = i
            if p.mode == "open":
                return self.open_image_file()
            self.capture(p.mode, p.delay, p.action, p.copy_to_clipboard)

    def capture(self, mode: str, delay: int | None = None, action: str | None = None, copy: bool = False):
        delay = self.delay_combo.currentData() if delay is None else delay
        # Remember how the window looked before the capture so a cancel (Esc) can
        # leave it exactly as it was, without stealing focus.
        self._pre_capture_state = {
            "visible": self.isVisible(),
            "minimized": self.isMinimized(),
            "active": self.isActiveWindow(),
        }
        # Wayland: a minimized GNOME window still reports visible / not minimized /
        # exposed, only inactive. Hiding it and showing it again on Esc would map a
        # brand-new, unminimized window, so leave inactive Wayland windows untouched.
        self._pre_capture_state["leave_alone"] = self._wayland_inactive_window()
        if not self._prime_flatpak_portal_permission(mode):
            # The user cancelled/denied GNOME's one-time permission dialog: stop here.
            self.statusBar().showMessage("Capture cancelled", 3000)
            self._restore_after_cancel()
            return
        if not self._pre_capture_state["leave_alone"]:
            self.hide()
        QTimer.singleShot(int(delay) * 1000 + 350, lambda: self._do_capture(mode, action, copy))

    def _prime_flatpak_portal_permission(self, mode: str) -> bool:
        """Flatpak only, first silent capture: ask the portal for a screenshot while
        One4All's window is still visible and focused, so GNOME can show its one-time
        "Allow One4All to take screenshots?" dialog (it refuses to show it for a
        hidden window: "Only the focused app is allowed to show a system access
        dialog", response code 2). The priming frame contains One4All itself and is
        discarded. Returns False when the user cancelled/denied the dialog."""
        if mode not in ("region", "fullscreen"):
            return True
        if not self._is_sandboxed():
            return True
        if getattr(self.settings, "flatpak_portal_granted", False):
            return True
        if not self.isVisible() or self.isMinimized():
            return True
        backends = getattr(self.engine, "backends", None) or {}
        portal = backends.get("portal")
        if portal is None:
            return True
        try:
            if not portal.available():
                return True
        except Exception:
            return True
        import sys
        print("[one4all] Flatpak: requesting screenshot permission while the window is focused",
              file=sys.stderr, flush=True)
        img = None
        try:
            try:
                img = portal.capture("fullscreen", interactive=False, timeout_ms=30_000)
            except TypeError:
                img = portal.capture("fullscreen", interactive=False)
        except CaptureCancelled:
            return False
        except Exception as e:
            print(f"[one4all] Flatpak permission request failed: {type(e).__name__}: {e}",
                  file=sys.stderr, flush=True)
            return True
        if img is not None and not img.isNull() and not _looks_blank(img):
            self._set_flatpak_portal_granted(True)
        del img  # discard the priming frame (One4All's own window is in it)
        return True

    @staticmethod
    def _is_sandboxed() -> bool:
        """Flatpak or snap. Looked up through is_flatpak so tests can monkeypatch it."""
        return is_flatpak() or is_snap()

    def _set_flatpak_portal_granted(self, value: bool) -> None:
        if not self._is_sandboxed():
            return
        if bool(getattr(self.settings, "flatpak_portal_granted", False)) == bool(value):
            return
        self.settings.flatpak_portal_granted = bool(value)
        try:
            self.settings.save()
        except Exception as e:
            import sys
            print(f"[one4all] could not save settings: {e}", file=sys.stderr, flush=True)

    def _silent_portal_refused(self) -> bool:
        errors = getattr(self.engine, "last_silent_portal_errors", None) or []
        return any("portal response code 2" in str(e) for e in errors)

    def _on_wayland(self) -> bool:
        app = QApplication.instance()
        if app is not None and app.platformName() == "wayland":
            return True
        return bool(session_info().get("wayland"))

    def _wayland_inactive_window(self) -> bool:
        """True when One4All's window is shown but not focused on Wayland.

        On GNOME Wayland a window minimized from the titlebar / Super+H keeps
        isVisible() == True, isMinimized() == False and isExposed() == True; the only
        hint is isActiveWindow() == False (identical to a window in the background).
        Such a window is not in the screenshot, or is behind other windows, so it must
        not be hidden for the capture: hide() destroys its Wayland surface and any
        later show() maps a new window on top, unminimized (Mutter ignores
        WA_ShowWithoutActivating and the minimized state of a newly mapped window)."""
        return (self._on_wayland() and self.isVisible() and not self.isMinimized()
                and not self.isActiveWindow())

    def _left_alone_for_capture(self) -> bool:
        st = getattr(self, "_pre_capture_state", None)
        return bool(st and st.get("leave_alone"))

    def _restore_after_cancel(self):
        """Cancel (Esc / right-click): put the window back without changing focus."""
        st = getattr(self, "_pre_capture_state", None) or {"visible": True, "minimized": False, "active": True}
        self._pre_capture_state = None
        if st.get("leave_alone"):
            # Wayland window that was minimized or in the background: it was never
            # hidden, so it is still exactly as the user left it. Do not show it.
            return
        if not st["visible"]:
            # Window was hidden (fresh --capture launch, or closed to background): stay hidden.
            self.hide()
            if getattr(self, "quit_when_capture_cancelled_hidden", False) and not self.isVisible():
                app = QApplication.instance()
                if app is not None:
                    QTimer.singleShot(0, app.quit)
            return
        if st["minimized"]:
            self.showMinimized()
            return
        # Was visible: show it again but do not raise or activate it, so the user's
        # current window keeps focus.
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.show()
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, False)

    def _do_capture(self, mode, action, copy):
        # Works whether the window was visible or already hidden (e.g. launched with --capture).
        if self.isVisible() and not self._left_alone_for_capture():
            self.hide()
        if mode == "region":
            full, backend = grab_fullscreen_silent(self.engine)
            if full is not None and not full.isNull() and backend == "portal":
                self._set_flatpak_portal_granted(True)
            elif self._is_sandboxed() and self._silent_portal_refused():
                # Permission revoked (e.g. in GNOME Settings): re-prompt on the next focused capture.
                self._set_flatpak_portal_granted(False)
            if (full is None or full.isNull()) and self._sandboxed_permission_needed():
                full = self._retry_silent_grab_with_permission_prompt()
                if full is not None and not full.isNull():
                    backend = "portal"
            if full is not None and not full.isNull():
                self._show_region_overlay(full, action, copy, backend)
                return
        img = None
        try:
            # Fallback only: interactive portal (GNOME's own UI) when no silent grab worked.
            img = self.engine.capture(mode)
        except CaptureCancelled:
            self.statusBar().showMessage("Capture cancelled", 3000)
            self._restore_after_cancel()
            return
        except CaptureError as e:
            if self._is_sandboxed() and "portal response code 2" in str(e):
                self._set_flatpak_portal_granted(False)
            QMessageBox.warning(self, "Capture failed", str(e))
        if (img is not None and not img.isNull() and mode == "fullscreen"
                and getattr(self.engine, "last_backend", None) == "portal"):
            self._set_flatpak_portal_granted(True)
        self.show()
        self.raise_()
        self.activateWindow()
        if img is not None and not img.isNull():
            self.add_capture(img, source=mode, action=action, copy=copy)

    def _sandboxed_permission_needed(self) -> bool:
        """True when the silent portal grab was refused (response code 2: the portal
        could not show its permission dialog because One4All's window is hidden) and
        the permission could not be stored directly (e.g. inside a Flatpak sandbox)."""
        eng = self.engine
        if getattr(eng, "last_silent_permission_result", None) is not False:
            return False
        errors = getattr(eng, "last_silent_portal_errors", None) or []
        if not any("portal response code 2" in str(e) for e in errors):
            return False
        portal = getattr(eng, "backends", {}).get("portal") if getattr(eng, "backends", None) else None
        if portal is None:
            return False
        try:
            return bool(portal.available())
        except Exception:
            return False

    def _retry_silent_grab_with_permission_prompt(self, timeout_ms: int = 30_000) -> QImage | None:
        """Sandbox-safe fallback: briefly show and focus the One4All window so GNOME's
        native one-time "Allow One4All to take screenshots?" dialog may appear, retry
        the silent portal grab once with a longer timeout, then hide the window again."""
        import sys
        portal = self.engine.backends.get("portal")
        print("[one4all] portal screenshot permission unavailable (sandboxed?); "
              "showing the window so the permission dialog can appear", file=sys.stderr, flush=True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, False)
        if self.isMinimized():
            self.showNormal()
        else:
            self.show()
        self.raise_()
        self.activateWindow()
        app = QApplication.instance()
        if app is not None:
            app.processEvents()
        img = None
        try:
            try:
                img = portal.capture("fullscreen", interactive=False, timeout_ms=timeout_ms)
            except TypeError:
                img = portal.capture("fullscreen", interactive=False)
        except CaptureCancelled:
            img = None
        except Exception as e:
            print(f"[one4all] sandboxed permission retry failed: {type(e).__name__}: {e}",
                  file=sys.stderr, flush=True)
            img = None
        finally:
            if not self._left_alone_for_capture():
                self.hide()
        if _looks_blank(img):
            img = None
        return img

    def _show_region_overlay(self, full: QImage, action, copy, backend=None):
        ov = RegionCaptureOverlay(full)
        self._region_overlay = ov  # keep a reference while it is shown
        self._region_backend = backend

        def done(img: QImage):
            self._region_overlay = None
            if not img.isNull():
                self.add_capture(img, source="region", action=action, copy=copy)
            self.showNormal()
            self.raise_()
            self.activateWindow()

        def cancel():
            self._region_overlay = None
            self.statusBar().showMessage("Capture cancelled", 3000)
            self._restore_after_cancel()

        ov.region_selected.connect(done)
        ov.cancelled.connect(cancel)
        if session_info().get("wayland"):
            # Wayland compositors map the overlay reliably when shown fullscreen.
            ov.showFullScreen()
        else:
            geo = virtual_desktop_geometry()
            if geo.isValid() and not geo.isEmpty():
                ov.setGeometry(geo)
            ov.show()
            if sys.platform == "win32" and geo.isValid() and not geo.isEmpty():
                ov.setGeometry(geo)
        ov.raise_()
        ov.activateWindow()
        ov.setFocus()

    def add_capture(self, img: QImage, title=None, source="", action=None, copy=False) -> int:
        cid = self.library.add_capture(img, title=title, source=source)
        action = action or ("editor" if self.settings.auto_open_editor else "library")
        if copy or self.settings.auto_copy or action == "clipboard":
            copy_image_to_clipboard(img)
            self.statusBar().showMessage("Capture copied to clipboard", 3000)
        self.library_view.refresh()
        self.editor.refresh_tray()
        if action == "library":
            self.show_library()
        elif action == "editor":
            self.open_in_editor(cid)
        return cid

    def add_blank_canvas(self, img: QImage) -> int:
        """New Blank Canvas: store the fresh canvas exactly like a screenshot (Library +
        ~/Pictures/One4All, Quick Access tray slot 1, sidebar) and open it in the Editor."""
        cid = self.add_capture(img, title="Blank Canvas", source="canvas", action="editor")
        self.statusBar().showMessage(f"Created blank canvas {img.width()} x {img.height()}", 4000)
        return cid

    def open_image_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open Image", "", "Images (*.png *.jpg *.jpeg *.webp *.bmp *.gif)")
        if path:
            img = QImage(path)
            if img.isNull():
                QMessageBox.warning(self, "Open", "Could not read that image.")
                return
            from pathlib import Path
            self.add_capture(img, title=Path(path).stem, source="file", action="editor")

    def closeEvent(self, e):
        if not self.course_editor.confirm_leave():
            e.ignore()
            return
        self._shutdown_recorder()
        if getattr(self, "_win_hotkey", None) is not None:
            self._win_hotkey.unregister()
        self.editor.shutdown()
        self.course_editor.shutdown()
        self.settings.save()
        super().closeEvent(e)

    def _shutdown_recorder(self) -> None:
        poll = getattr(self, "_record_poll", None)
        if poll is not None:
            poll.stop()
        engine = getattr(self, "_recorder", None)
        if engine is not None:
            try:
                engine.stop()
            except Exception:
                pass
            self._recorder = None
        control = getattr(self, "_record_control", None)
        if control is not None:
            control.close_control()
            self._record_control = None
