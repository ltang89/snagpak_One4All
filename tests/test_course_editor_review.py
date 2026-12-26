"""Regression tests for the integration review of storyboard import and similar screens."""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from PIL import Image

from one4all.course_editor.workspace import CourseEditor
from one4all.qt import Qt

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "elearn" / "examples" / "demo_course"


def _copy_demo(tmp_path: Path) -> Path:
    dest = tmp_path / "course"
    shutil.copytree(DEMO, dest)
    return dest


def _similar_course(folder: Path, color: tuple[int, int, int]) -> Path:
    media = folder / "media"
    media.mkdir(parents=True)
    Image.new("RGB", (160, 100), color).save(media / "one.png")
    Image.new("RGB", (160, 100), color).save(media / "two.png")
    steps = []
    for index, name in enumerate(("one.png", "two.png"), start=1):
        steps.append(
            {
                "id": f"step-{index}",
                "screenshot": f"media/{name}",
                "hotspot": {"x": 10, "y": 10, "w": 40, "h": 20},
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
        "id": folder.name,
        "title": folder.name,
        "language": "en",
        "lessons": [
            {
                "id": "lesson-1",
                "title": "Lesson",
                "blocks": [{"id": "sim-1", "type": "sim", "title": "Sim", "steps": steps, "masks": []}],
            }
        ],
    }
    (folder / "course.json").write_text(json.dumps(course), encoding="utf-8")
    return folder


def _set_field(docx_path: Path, item_id: str, text: str) -> None:
    document = Document(docx_path)
    for sdt in document.element.body.iter(qn("w:sdt")):
        tag = sdt.find(qn("w:sdtPr") + "/" + qn("w:tag"))
        if tag is None or tag.get(qn("w:val")) != item_id:
            continue
        nodes = list(sdt.iter(qn("w:t")))
        nodes[0].text = text
        for node in nodes[1:]:
            node.text = ""
        document.save(docx_path)
        return
    raise AssertionError(f"missing field {item_id}")


def _wait_match(editor: CourseEditor, qapp, timeout: float = 5.0) -> None:
    deadline = time.perf_counter() + timeout
    while time.perf_counter() < deadline:
        qapp.processEvents()
        job = editor._match_job
        if job is None or not job._thread.isRunning():
            qapp.processEvents()
            return
        time.sleep(0.02)
    raise AssertionError("similar-screen match did not finish")


def _select_orders(editor: CourseEditor) -> None:
    lesson = next(item for item in editor.document.course.lessons if item.id == "lesson-sim")
    sim = next(block for block in lesson.blocks if block.type == "sim")
    editor.document.select(type(editor.document.selection)(lesson.id, sim.id, "step-orders"))


def test_close_cancels_similar_match_without_destroying_a_running_thread(qapp, tmp_path, monkeypatch):
    folder = _similar_course(tmp_path / "close-match", (20, 80, 160))
    editor = CourseEditor()
    editor.ask_adopt_library = lambda: True
    editor.ask_save_choice = lambda: "discard"
    editor.show_suggestions = False
    editor.open_course(folder)

    import one4all.course_editor.workspace as workspace

    def slow(course, course_dir, cancel=None):
        deadline = time.monotonic() + 6
        while time.monotonic() < deadline:
            if cancel is not None and cancel():
                return []
            time.sleep(0.05)
        return []

    monkeypatch.setattr(workspace, "suggest_matches", slow)
    editor.find_similar_screens()
    qapp.processEvents()
    started = time.perf_counter()
    editor.close()
    elapsed = time.perf_counter() - started
    job = editor._match_job
    running = job is not None and job._thread.isRunning()
    assert elapsed < 2.0, f"close waited {elapsed:.1f}s"
    assert not running


def test_match_started_on_one_course_is_dropped_when_another_opens(qapp, tmp_path, monkeypatch):
    first = _similar_course(tmp_path / "course-a", (20, 80, 160))
    second = _similar_course(tmp_path / "course-b", (180, 40, 40))
    editor = CourseEditor()
    editor.ask_adopt_library = lambda: True
    editor.ask_save_choice = lambda: "discard"
    editor.show_suggestions = False
    editor.open_course(first)

    import one4all.course_editor.workspace as workspace

    real = workspace.suggest_matches

    def slow(course, course_dir, cancel=None):
        time.sleep(0.35)
        if cancel is not None and cancel():
            return []
        return real(course, course_dir)

    monkeypatch.setattr(workspace, "suggest_matches", slow)
    editor.find_similar_screens()
    editor.open_course(second)
    _wait_match(editor, qapp)
    ids = {asset.id for asset in editor.document.course.assets}
    assert editor.document.course.id == "course-b"
    assert all(item.asset_id in ids and item.match_id in ids for item in editor.last_suggestions)
    if editor.last_suggestions:
        editor.link_similar(editor.last_suggestions[0].asset_id, editor.last_suggestions[0].match_id)
    editor.close()


def test_storyboard_import_cancel_does_not_save_unsaved_edits(qapp, tmp_path):
    folder = _copy_demo(tmp_path)
    editor = CourseEditor()
    editor.open_course(folder)
    exported = tmp_path / "storyboard.docx"
    editor.export_storyboard(exported)
    step = editor.document.course.find_step("step-orders")
    editor.document.edit("Edit caption", lambda: setattr(step, "caption", "UNSAVED CAPTION"))
    before = (folder / "course.json").read_bytes()
    editor.confirm_storyboard_report = lambda report: False
    assert editor.import_storyboard_edits(exported) is False
    assert (folder / "course.json").read_bytes() == before
    assert editor.document.course.find_step("step-orders").caption == "UNSAVED CAPTION"
    assert editor.document.dirty
    editor.close()


def test_storyboard_import_is_one_undoable_edit_and_does_not_save(qapp, tmp_path):
    folder = _copy_demo(tmp_path)
    editor = CourseEditor()
    editor.open_course(folder)
    exported = tmp_path / "storyboard.docx"
    editor.export_storyboard(exported)
    original = editor.document.course.find_step("step-orders").caption
    before = (folder / "course.json").read_bytes()
    _set_field(exported, "step:step-orders:caption", "Imported caption")
    editor.confirm_storyboard_report = lambda report: True
    assert editor.import_storyboard_edits(exported) is True
    assert editor.document.course.find_step("step-orders").caption == "Imported caption"
    assert editor.document.dirty
    assert editor.document.undo_label == "Import storyboard"
    assert (folder / "course.json").read_bytes() == before
    editor.undo()
    assert editor.document.course.find_step("step-orders").caption == original
    editor.close()


def test_undo_during_match_drops_stale_suggestions_and_link_is_friendly(qapp, tmp_path, monkeypatch):
    folder = _similar_course(tmp_path / "undo-match", (10, 120, 90))
    editor = CourseEditor()
    editor.ask_adopt_library = lambda: True
    editor.ask_save_choice = lambda: "discard"
    editor.show_suggestions = False
    editor.open_course(folder)
    assert editor.document.course.assets

    import one4all.course_editor.workspace as workspace

    real = workspace.suggest_matches

    def slow(course, course_dir, cancel=None):
        time.sleep(0.35)
        if cancel is not None and cancel():
            return []
        return real(course, course_dir)

    monkeypatch.setattr(workspace, "suggest_matches", slow)
    editor.find_similar_screens()
    editor.undo()
    assert editor.document.course.assets == []
    _wait_match(editor, qapp)
    assert editor.last_suggestions == []

    shown = []
    monkeypatch.setattr(
        "one4all.course_editor.workspace.QMessageBox.information",
        lambda *args, **kwargs: shown.append(args[2] if len(args) > 2 else kwargs.get("text", "")),
    )
    editor.link_similar("missing-a", "missing-b")
    assert shown
    assert "no longer" in shown[0].lower()
    editor.close()


def test_storyboard_import_refreshes_a_focused_caption(qapp, tmp_path):
    folder = _copy_demo(tmp_path)
    editor = CourseEditor()
    editor.resize(1200, 800)
    editor.show()
    editor.open_course(folder)
    _select_orders(editor)
    exported = tmp_path / "storyboard.docx"
    editor.export_storyboard(exported)
    _set_field(exported, "step:step-orders:caption", "Imported while focused")
    editor.sim_panel.caption.setFocus()
    qapp.processEvents()
    assert editor.sim_panel.caption.hasFocus()
    editor.confirm_storyboard_report = lambda report: True
    assert editor.import_storyboard_edits(exported) is True
    qapp.processEvents()
    assert editor.document.course.find_step("step-orders").caption == "Imported while focused"
    assert editor.sim_panel.caption.text() == "Imported while focused"
    tip = ""
    for row in range(editor.filmstrip.count()):
        item = editor.filmstrip.item(row)
        if item.data(Qt.ItemDataRole.UserRole) == "step-orders":
            tip = item.toolTip()
    assert tip == "Imported while focused"
    editor.close()


def test_export_storyboard_leaves_a_declined_v1_course_on_disk(qapp, tmp_path):
    folder = _copy_demo(tmp_path)
    before = (folder / "course.json").read_bytes()
    assert json.loads(before)["schema_version"] == 1
    editor = CourseEditor()
    editor.open_course(folder)
    assert editor.document.course.schema_version == 2
    exported = tmp_path / "storyboard.docx"
    assert editor.export_storyboard(exported) == exported
    assert exported.is_file()
    assert (folder / "course.json").read_bytes() == before
    editor.close()
