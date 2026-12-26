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
    assert editor.sim_panel.isVisible() or editor.sim_panel.steps.count() == len(sim.steps)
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
    for sequence in ("Ctrl+S", "Ctrl+Z", "Ctrl+Shift+Z", "Ctrl+P", "Alt+Down", "Alt+Up", "Return"):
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
    editor.sim_panel.stage.setFocus()
    QTest.keyClick(editor.sim_panel.stage, Qt.Key.Key_Right)
    qapp.processEvents()
    assert editor.document.step.hotspot.x == before + 1
    editor.close()
