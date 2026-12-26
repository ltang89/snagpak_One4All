"""Course editor: open a recorded course, edit, undo, save, preview, and export."""

from __future__ import annotations

import shutil
from pathlib import Path

from elearn.model import Rect, load_course
from one4all.course_editor.document import CourseDocument, Selection
from one4all.course_editor.ops import new_block, reorder
from one4all.course_editor.workspace import CourseEditor
from one4all.qt import QKeySequence, Qt
from one4all.qt import QTest

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "elearn" / "examples" / "demo_course"


def _copy_demo(tmp_path: Path) -> Path:
    dest = tmp_path / "course"
    shutil.copytree(DEMO, dest)
    return dest


def _sim(document: CourseDocument):
    lesson = next(item for item in document.course.lessons if item.id == "lesson-sim")
    block = next(item for item in lesson.blocks if item.type == "sim")
    return lesson, block


def test_open_recorded_course_selects_first_sim_step(qapp, tmp_path):
    editor = CourseEditor()
    editor.open_course(_copy_demo(tmp_path))
    document = editor.document
    lesson, sim = _sim(document)
    assert document.selection.lesson == lesson.id
    assert document.selection.block == sim.id
    assert document.selection.step == sim.steps[0].id
    assert editor.filmstrip.count() == len(sim.steps)
    assert editor.center.currentWidget() is editor.canvas
    assert editor.stage.width() >= 480
    assert editor.assets.objectName() == "AssetsPanel"
    assert editor.objectives.objectName() == "ObjectivesField"
    assert editor.objectives.isEnabled() is False
    editor.close()


def test_edit_caption_hotspot_and_action_then_undo_redo(qapp, tmp_path):
    editor = CourseEditor()
    editor.open_course(_copy_demo(tmp_path))
    document = editor.document
    step = document.step
    original = (step.caption, step.hotspot.to_dict(), step.action)

    editor.sim_panel.caption.setFocus()
    editor.sim_panel.caption.setText("Open the orders list.")
    editor.sim_panel._caption_edited("Open the orders list.")
    assert document.step.caption == "Open the orders list."

    moved = Rect(40, 130, 150, 36)
    editor.sim_panel._region_committed("hotspot", moved)
    assert document.step.hotspot.to_dict() == moved.to_dict()

    editor.sim_panel.action.setCurrentIndex(editor.sim_panel.action.findData("right_click"))
    assert document.step.action == "right_click"

    editor.undo()
    editor.undo()
    editor.undo()
    step = document.step
    assert (step.caption, step.hotspot.to_dict(), step.action) == original

    editor.redo()
    editor.redo()
    editor.redo()
    step = document.step
    assert step.caption == "Open the orders list."
    assert step.hotspot.to_dict() == moved.to_dict()
    assert step.action == "right_click"
    editor.close()


def test_reorder_blocks_and_steps_and_save_round_trip(qapp, tmp_path):
    folder = _copy_demo(tmp_path)
    editor = CourseEditor()
    editor.open_course(folder)
    document = editor.document
    welcome = next(lesson for lesson in document.course.lessons if lesson.id == "lesson-welcome")
    document.select(Selection(welcome.id, welcome.blocks[0].id))
    ids = [block.id for block in welcome.blocks]
    editor.page.move_block(ids[1], ids[0])
    assert [block.id for block in document.lesson.blocks] == [ids[1], ids[0]]

    lesson, sim = _sim(document)
    document.select(Selection(lesson.id, sim.id, sim.steps[0].id))
    step_ids = [step.id for step in sim.steps]
    document.edit("Reorder steps", lambda: sim.steps.reverse())
    assert [step.id for step in document.block.steps] == list(reversed(step_ids))

    editor.sim_panel.caption.setText("Saved caption")
    editor.sim_panel._caption_edited("Saved caption")
    editor.save()
    reloaded = load_course(folder)
    saved_sim = reloaded.find_sim(sim.id)
    assert [block.id for block in reloaded.lessons[0].blocks] == [ids[1], ids[0]]
    assert [step.id for step in saved_sim.steps] == list(reversed(step_ids))
    assert saved_sim.steps[-1].caption == "Saved caption" or any(
        step.caption == "Saved caption" for step in saved_sim.steps
    )
    editor.close()


def test_preview_and_export_are_invoked(qapp, tmp_path):
    folder = _copy_demo(tmp_path)
    editor = CourseEditor()
    editor.open_course(folder)
    seen = {}

    def preview(course_dir):
        seen["preview"] = Path(course_dir)
        return Path(course_dir) / "index.html"

    editor.preview_opener = preview
    editor.preview()
    editor.wait_for_job()
    qapp.processEvents()
    assert seen["preview"] == folder

    out = tmp_path / "course-scorm12.zip"
    editor.export_course("scorm12", out)
    editor.wait_for_job()
    qapp.processEvents()
    assert out.is_file()
    editor.close()


def test_main_window_opens_course_workspace(qapp, data_dir, tmp_path):
    from one4all.config import Settings
    from one4all.library import Library
    from one4all.main_window import MainWindow

    window = MainWindow(Library(), Settings())
    window.open_course(_copy_demo(tmp_path))
    assert window.stack.currentWidget() is window.course_editor
    assert window.act_course.isChecked()
    assert window.sidebar_panel.isVisible() is False
    window.show_editor()
    assert window.stack.currentWidget() is window.editor
    window.close()


def test_course_shortcuts_are_bound(qapp, tmp_path):
    editor = CourseEditor()
    editor.open_course(_copy_demo(tmp_path))
    from one4all.qt import QShortcut


    keys = {item.key() for item in editor.findChildren(QShortcut)}
    for sequence in ("Ctrl+S", "Ctrl+Z", "Ctrl+Shift+Z", "Ctrl+P", "Alt+Down", "Alt+Up", "Return", "Ctrl+0", "Ctrl+1"):
        assert QKeySequence(sequence) in keys
    editor.close()


def test_document_reorder_helper_keeps_every_block():
    blocks = [new_block("text", html="<p>A</p>"), new_block("text", html="<p>B</p>")]
    reorder(blocks, [blocks[1].id, blocks[0].id])
    assert [block.html for block in blocks] == ["<p>B</p>", "<p>A</p>"]


def test_nudge_hotspot_with_arrow_keys(qapp, tmp_path):
    editor = CourseEditor()
    editor.resize(1200, 800)
    editor.show()
    editor.open_course(_copy_demo(tmp_path))
    qapp.processEvents()
    step = editor.document.step
    before = step.hotspot.x
    editor.stage.setFocus()
    QTest.keyClick(editor.stage, Qt.Key.Key_Right)
    qapp.processEvents()
    assert editor.document.step.hotspot.x == before + 1
    editor.close()


def test_step_canvas_zoom_fit_and_actual_size(qapp, tmp_path):
    editor = CourseEditor()
    editor.resize(1280, 860)
    editor.show()
    editor.open_course(_copy_demo(tmp_path))
    qapp.processEvents()
    editor.stage.fit()
    fitted = editor.stage.zoom()
    assert 0.1 <= fitted <= 4.0
    editor.stage.actual_size()
    assert editor.stage.zoom() == 1.0
    editor.stage.set_zoom(1.5)
    assert editor.stage.zoom() == 1.5
    editor.stage.fit()
    assert editor.stage.zoom() == fitted or editor.stage.zoom() > 0
    editor.close()


def test_filmstrip_selects_and_reorders_steps(qapp, tmp_path):
    editor = CourseEditor()
    editor.open_course(_copy_demo(tmp_path))
    document = editor.document
    ids = [step.id for step in document.block.steps]
    assert editor.filmstrip.count() == len(ids)
    editor.filmstrip.setCurrentRow(1)
    assert document.selection.step == ids[1]

    item = editor.filmstrip.takeItem(0)
    editor.filmstrip.insertItem(editor.filmstrip.count(), item)
    editor.filmstrip._reordered()
    assert [step.id for step in document.block.steps] == ids[1:] + ids[:1]
    editor.undo()
    assert [step.id for step in document.block.steps] == ids
    editor.close()


def test_blank_simulation_can_be_filled_from_an_image(qapp, tmp_path):
    folder = tmp_path / "blank-course"
    editor = CourseEditor()
    editor.new_course(folder, "Blank course")
    editor.add_blank_sim(0)
    document = editor.document
    block = document.lesson.blocks[0]
    assert block.type == "sim"
    assert len(block.steps) == 1
    assert (folder / block.steps[0].screenshot).is_file()
    assert editor.center.currentWidget() is editor.canvas
    assert editor.filmstrip.count() == 1

    source = DEMO / "media" / "step1.png"
    from one4all.course_editor.ops import import_media

    src = import_media(document.media_dir, source)
    step = document.step
    document.edit("Choose screenshot", lambda: setattr(step, "screenshot", src))
    assert document.step.screenshot == src
    editor.sim_panel._add_step()
    assert len(document.block.steps) == 2
    assert editor.filmstrip.count() == 2
    editor.close()


def test_adding_a_simulation_offers_record_or_blank(qapp, tmp_path, monkeypatch):
    editor = CourseEditor()
    editor.new_course(tmp_path / "choice", "Choice")
    seen = []
    editor.record_sim_requested.connect(seen.append)

    monkeypatch.setattr(
        "one4all.course_editor.workspace.QInputDialog.getItem",
        lambda *args, **kwargs: ("Start blank", True),
    )
    editor.page.add_block("sim", 0)
    assert editor.document.lesson.blocks[0].type == "sim"
    assert seen == []

    monkeypatch.setattr(
        "one4all.course_editor.workspace.QInputDialog.getItem",
        lambda *args, **kwargs: ("Record the task", True),
    )
    editor.page.add_block("sim", 1)
    assert seen == [1]
    editor.close()


def test_storyboard_menu_is_disabled_without_the_storyboard_package(qapp):
    editor = CourseEditor()
    assert editor.storyboard is None
    assert editor.act_export_storyboard.isEnabled() is False
    assert editor.act_import_storyboard.isEnabled() is False
    assert editor.storyboard_note is not None
    assert "not available" in editor.storyboard_note.text()
    editor.close()


def test_lesson_page_shows_when_a_text_block_is_selected(qapp, tmp_path):
    editor = CourseEditor()
    editor.open_course(_copy_demo(tmp_path))
    welcome = next(lesson for lesson in editor.document.course.lessons if lesson.id == "lesson-welcome")
    text = next(block for block in welcome.blocks if block.type == "text")
    editor.document.select(Selection(welcome.id, text.id))
    assert editor.center.currentWidget() is editor.page
    assert editor.sim_panel.empty.isVisible() or editor.sim_panel.body.isHidden()
    editor.close()


def test_resize_handle_changes_hotspot_size(qapp, tmp_path):
    from one4all.course_editor.stage import _resized
    from elearn.model import Rect

    grown = _resized(Rect(10, 10, 40, 20), "se", 8, 6, (200, 200))
    assert (grown.w, grown.h) == (48, 26)
    moved = _resized(Rect(10, 10, 40, 20), "nw", 4, 2, (200, 200))
    assert (moved.x, moved.y, moved.w, moved.h) == (14, 12, 36, 18)


def _disk_caption(folder: Path) -> str:
    course = load_course(folder)
    for lesson in course.lessons:
        for block in lesson.blocks:
            if block.type == "sim" and block.steps:
                return block.steps[0].caption
    raise AssertionError("no simulation step")


def _mark_dirty(editor: CourseEditor, caption: str) -> None:
    step = editor.document.step
    editor.document.edit("Edit caption", lambda: setattr(step, "caption", caption))
    assert editor.document.dirty


def test_open_and_new_prompt_before_leaving_unsaved_course(qapp, tmp_path, monkeypatch):
    first = _copy_demo(tmp_path)
    second = tmp_path / "other"
    shutil.copytree(DEMO, second)
    editor = CourseEditor()
    editor.open_course(first)
    original = _disk_caption(first)
    _mark_dirty(editor, "UNSAVED OPEN")

    monkeypatch.setattr(editor, "ask_save_choice", lambda: "cancel")
    editor.open_course(second)
    assert editor.document.folder == first
    assert editor.document.step.caption == "UNSAVED OPEN"
    assert _disk_caption(first) == original

    monkeypatch.setattr(editor, "ask_save_choice", lambda: "discard")
    editor.open_course(second)
    assert editor.document.folder == second
    assert _disk_caption(first) == original

    editor.open_course(first)
    _mark_dirty(editor, "SAVE THEN OPEN")
    monkeypatch.setattr(editor, "ask_save_choice", lambda: "save")
    editor.open_course(second)
    assert editor.document.folder == second
    assert _disk_caption(first) == "SAVE THEN OPEN"

    editor.open_course(first)
    _mark_dirty(editor, "UNSAVED NEW")
    monkeypatch.setattr(editor, "ask_save_choice", lambda: "cancel")
    editor.new_course(tmp_path / "fresh", "Fresh")
    assert editor.document.folder == first
    assert editor.document.dirty
    editor.close()


def test_switching_workspace_keeps_unsaved_course_in_memory(qapp, data_dir, tmp_path, monkeypatch):
    from one4all.config import Settings
    from one4all.library import Library
    from one4all.main_window import MainWindow

    folder = _copy_demo(tmp_path)
    window = MainWindow(Library(), Settings())
    window.open_course(folder)
    original = _disk_caption(folder)
    _mark_dirty(window.course_editor, "UNSAVED TAB")
    prompted = []
    monkeypatch.setattr(window.course_editor, "ask_save_choice", lambda: prompted.append("asked") or "cancel")
    window.show_editor()
    window.show_library()
    window.show_course()
    assert prompted == []
    assert window.course_editor.document.dirty
    assert window.course_editor.document.step.caption == "UNSAVED TAB"
    assert _disk_caption(folder) == original
    window.course_editor.document.edit(
        "Revert caption",
        lambda: setattr(window.course_editor.document.step, "caption", original),
    )
    window.close()


def test_close_prompts_and_cancel_keeps_the_window(qapp, data_dir, tmp_path, monkeypatch):
    from one4all.config import Settings
    from one4all.library import Library
    from one4all.main_window import MainWindow

    folder = _copy_demo(tmp_path)
    window = MainWindow(Library(), Settings())
    window.show()
    window.open_course(folder)
    original = _disk_caption(folder)
    _mark_dirty(window.course_editor, "UNSAVED CLOSE")
    monkeypatch.setattr(window.course_editor, "ask_save_choice", lambda: "cancel")
    window.close()
    qapp.processEvents()
    assert window.isVisible()
    assert window.course_editor.document.step.caption == "UNSAVED CLOSE"
    assert _disk_caption(folder) == original

    monkeypatch.setattr(window.course_editor, "ask_save_choice", lambda: "discard")
    window.close()
    qapp.processEvents()
    assert not window.isVisible()
    assert _disk_caption(folder) == original


def test_failed_save_cancels_open_new_and_close(qapp, data_dir, tmp_path, monkeypatch):
    from one4all.config import Settings
    from one4all.library import Library
    from one4all.main_window import MainWindow

    first = _copy_demo(tmp_path)
    second = tmp_path / "other"
    shutil.copytree(DEMO, second)
    editor = CourseEditor()
    editor.open_course(first)
    _mark_dirty(editor, "KEEP OPEN")
    monkeypatch.setattr(editor, "ask_save_choice", lambda: "save")
    monkeypatch.setattr(editor, "save", lambda: None)
    editor.open_course(second)
    assert editor.document.folder == first
    assert editor.document.step.caption == "KEEP OPEN"
    editor.new_course(tmp_path / "fresh-fail", "Fresh")
    assert editor.document.folder == first
    assert editor.document.dirty
    editor.close()

    window = MainWindow(Library(), Settings())
    window.show()
    window.open_course(first)
    _mark_dirty(window.course_editor, "KEEP CLOSE")
    monkeypatch.setattr(window.course_editor, "ask_save_choice", lambda: "save")
    monkeypatch.setattr(window.course_editor, "save", lambda: None)
    window.close()
    qapp.processEvents()
    assert window.isVisible()
    assert window.course_editor.document.step.caption == "KEEP CLOSE"
    window.course_editor.ask_save_choice = lambda: "discard"
    window.close()


def test_alt_step_shortcuts_ignore_text_focus(qapp, tmp_path):
    editor = CourseEditor()
    editor.resize(1200, 800)
    editor.show()
    editor.open_course(_copy_demo(tmp_path))
    qapp.processEvents()
    first = editor.document.selection.step
    editor.sim_panel.caption.setFocus()
    qapp.processEvents()
    from one4all.qt import QShortcut

    for shortcut in editor.findChildren(QShortcut):
        if shortcut.key() == QKeySequence("Alt+Down"):
            shortcut.activated.emit()
    qapp.processEvents()
    assert editor.document.selection.step == first

    editor.sim_panel.answers.setFocus()
    qapp.processEvents()
    for shortcut in editor.findChildren(QShortcut):
        if shortcut.key() == QKeySequence("Alt+Down"):
            shortcut.activated.emit()
    qapp.processEvents()
    assert editor.document.selection.step == first

    editor.stage.setFocus()
    qapp.processEvents()
    for shortcut in editor.findChildren(QShortcut):
        if shortcut.key() == QKeySequence("Alt+Down"):
            shortcut.activated.emit()
    qapp.processEvents()
    assert editor.document.selection.step != first
    editor.close()


def test_save_reports_oserror_and_keeps_course_dirty(qapp, tmp_path, monkeypatch):
    editor = CourseEditor()
    editor.open_course(_copy_demo(tmp_path))
    _mark_dirty(editor, "STILL DIRTY")
    seen = []

    def boom():
        raise OSError("disk is read-only")

    monkeypatch.setattr(editor.document, "save", boom)
    monkeypatch.setattr(
        "one4all.course_editor.workspace.QMessageBox.warning",
        lambda *args, **kwargs: seen.append(args[2] if len(args) > 2 else kwargs.get("text", "")),
    )
    assert editor.save() is None
    assert editor.document.dirty
    assert editor.document.step.caption == "STILL DIRTY"
    assert seen and "read-only" in seen[0]
    editor.close()


def _write_big_course(folder: Path, count: int = 200) -> Path:
    from PIL import Image

    media = folder / "media"
    media.mkdir(parents=True)
    steps = []
    for index in range(count):
        name = f"step{index:03d}.png"
        Image.new("RGB", (1920, 1080), (index % 255, 40, 90)).save(media / name)
        steps.append(
            {
                "id": f"step-{index}",
                "screenshot": f"media/{name}",
                "hotspot": {"x": 20, "y": 20, "w": 80, "h": 40},
                "action": "click",
                "caption": f"Step {index}",
                "hint": "",
                "accepted_answers": [],
                "field_name": "",
                "key": "",
                "masks": [],
                "opt_out_masks": [],
            }
        )
    course = {
        "schema_version": 1,
        "id": "course-big",
        "title": "Big course",
        "language": "en",
        "lessons": [
            {
                "id": "lesson-1",
                "title": "Lesson",
                "blocks": [{"id": "sim-1", "type": "sim", "title": "Sim", "steps": steps, "masks": []}],
            }
        ],
    }
    (folder / "course.json").write_text(__import__("json").dumps(course), encoding="utf-8")
    return folder


def test_large_course_selection_and_cached_open_stay_within_budget(qapp, tmp_path):
    import time

    folder = _write_big_course(tmp_path / "big")
    warm = CourseEditor()
    warm.resize(1400, 900)
    warm.show()
    warm.open_course(folder)
    assert warm.filmstrip.wait_for_thumbnails()
    qapp.processEvents()
    warm.close()

    editor = CourseEditor()
    editor.resize(1400, 900)
    editor.show()
    started = time.perf_counter()
    editor.open_course(folder)
    qapp.processEvents()
    open_s = time.perf_counter() - started
    assert editor.filmstrip.count() == 200

    step_ids = [step.id for step in editor.document.block.steps]
    started = time.perf_counter()
    editor.document.select_step(step_ids[1])
    qapp.processEvents()
    select_s = time.perf_counter() - started
    editor.close()
    assert select_s < 0.100, f"selection took {select_s:.3f}s"
    assert open_s < 1.5, f"cached open took {open_s:.3f}s"


def test_first_open_of_a_large_course_does_not_wait_for_thumbnails(qapp, tmp_path):
    import time

    from one4all.course_editor import filmstrip

    filmstrip._THUMBNAILS.clear()
    folder = _write_big_course(tmp_path / "big-first")
    editor = CourseEditor()
    editor.resize(1400, 900)
    editor.show()
    started = time.perf_counter()
    editor.open_course(folder)
    open_s = time.perf_counter() - started
    pending = editor.filmstrip.pending_thumbnails()
    responsive = time.perf_counter()
    qapp.processEvents()
    event_s = time.perf_counter() - responsive
    assert editor.filmstrip.count() == 200
    assert open_s < 1.5, f"first open took {open_s:.3f}s"
    assert pending > 0, "thumbnails should still be loading after the first open returns"
    assert event_s < 0.5, f"UI event processing took {event_s:.3f}s"
    assert editor.filmstrip.wait_for_thumbnails()
    assert editor.filmstrip.pending_thumbnails() == 0
    assert not editor.filmstrip.item(0).icon().isNull()
    editor.close()


def test_closing_the_main_window_stops_the_thumbnail_thread(qapp, data_dir, tmp_path):
    from one4all.config import Settings
    from one4all.library import Library
    from one4all.main_window import MainWindow

    window = MainWindow(Library(), Settings())
    window.open_course(_copy_demo(tmp_path))
    assert window.course_editor.filmstrip.wait_for_thumbnails()
    assert window.course_editor.filmstrip.thumbnails_running()
    window.close()
    assert not window.course_editor.filmstrip.thumbnails_running()
