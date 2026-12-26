"""Editor wiring for storyboard, the screenshot library, and learning objectives."""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from PIL import Image

from elearn.model import load_course
from one4all.course_editor.library_panel import SuggestionCard, SuggestionsDialog
from one4all.course_editor.workspace import CourseEditor
from one4all.qt import Qt

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "elearn" / "examples" / "demo_course"


def _copy_demo(tmp_path: Path) -> Path:
    dest = tmp_path / "course"
    shutil.copytree(DEMO, dest)
    return dest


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


def _quiz_lesson(editor: CourseEditor):
    return next(lesson for lesson in editor.document.course.lessons if any(block.type == "quiz" for block in lesson.blocks))


def test_storyboard_import_shows_changes_and_conflicts_before_applying(qapp, tmp_path):
    folder = _copy_demo(tmp_path)
    editor = CourseEditor()
    editor.open_course(folder)
    exported = tmp_path / "storyboard.docx"
    assert editor.export_storyboard(exported) == exported

    _set_field(exported, "step:step-orders:caption", "Open Orders from the menu.")
    step = editor.document.course.find_step("step-orders")
    editor.document.edit("Edit caption", lambda: setattr(step, "caption", "Course caption stayed."))
    assert editor.save() is not None

    seen = {}

    def review(report):
        seen["statuses"] = {change.item_id: change.status for change in report.changes}
        seen["caption_before_apply"] = editor.document.course.find_step("step-orders").caption
        return True

    editor.confirm_storyboard_report = review
    assert editor.import_storyboard_edits(exported) is True
    assert seen["statuses"]["step:step-orders:caption"] == "conflict"
    assert seen["caption_before_apply"] == "Course caption stayed."
    assert editor.document.course.find_step("step-orders").caption == "Course caption stayed."
    editor.close()


def test_storyboard_import_applies_a_reported_change(qapp, tmp_path):
    folder = _copy_demo(tmp_path)
    editor = CourseEditor()
    editor.open_course(folder)
    exported = tmp_path / "storyboard.docx"
    editor.export_storyboard(exported)
    _set_field(exported, "question:q-start:prompt", "Where does a new request start?")
    editor.confirm_storyboard_report = lambda report: any(
        change.item_id == "question:q-start:prompt" and change.status == "apply" for change in report.changes
    )
    assert editor.import_storyboard_edits(exported) is True
    question = next(
        question
        for lesson in editor.document.course.lessons
        for block in lesson.blocks
        if block.type == "quiz"
        for question in block.questions
        if question.id == "q-start"
    )
    assert question.prompt == "Where does a new request start?"
    editor.close()


def test_opening_a_v1_course_offers_to_adopt_screenshots(qapp, tmp_path):
    folder = _copy_demo(tmp_path)
    assert json.loads((folder / "course.json").read_text(encoding="utf-8"))["schema_version"] == 1
    editor = CourseEditor()
    offered = []
    editor.ask_adopt_library = lambda: offered.append(True) or True
    editor.open_course(folder)
    assert offered == [True]
    assert editor.document.course.assets
    assert all(step.asset for step in editor.document.block.steps)
    assert editor.assets.list.count() == len(editor.document.course.assets)
    first = editor.assets.list.item(0).text()
    assert "use" in first
    editor.close()


def test_replace_asset_reports_changed_hotspots(qapp, tmp_path):
    folder = _copy_demo(tmp_path)
    editor = CourseEditor()
    editor.ask_adopt_library = lambda: True
    editor.show_replace_report = False
    editor.open_course(folder)
    step = editor.document.step
    asset_id = step.asset
    for row in range(editor.assets.list.count()):
        if editor.assets.list.item(row).data(Qt.ItemDataRole.UserRole) == asset_id:
            editor.assets.list.setCurrentRow(row)
            break
    replacement = tmp_path / "replacement.png"
    with Image.open(folder / step.screenshot) as original:
        changed = original.convert("RGB")
    box = step.hotspot
    for x in range(int(box.x), int(box.x + box.w)):
        for y in range(int(box.y), int(box.y + box.h)):
            changed.putpixel((x, y), (255, 0, 0))
    changed.save(replacement)
    report = editor.replace_library_asset_file(replacement)
    assert report is not None
    assert any(flag.step_id == step.id for flag in report.hotspot_flags)
    editor.close()


def _similar_course(folder: Path) -> Path:
    media = folder / "media"
    media.mkdir(parents=True)
    Image.new("RGB", (320, 200), (30, 90, 160)).save(media / "one.png")
    Image.new("RGB", (320, 200), (30, 90, 160)).save(media / "two.png")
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
        "id": "course-similar",
        "title": "Similar screens",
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


def test_similar_screens_are_found_off_the_ui_thread(qapp, tmp_path, monkeypatch):
    folder = _similar_course(tmp_path / "similar")
    editor = CourseEditor()
    editor.ask_adopt_library = lambda: True
    editor.show_suggestions = False
    editor.open_course(folder)

    import one4all.course_editor.workspace as workspace

    real = workspace.suggest_matches

    def slow(course, course_dir, cancel=None):
        time.sleep(0.35)
        return real(course, course_dir, cancel=cancel)

    monkeypatch.setattr(workspace, "suggest_matches", slow)
    started = time.perf_counter()
    editor.find_similar_screens()
    assert time.perf_counter() - started < 0.2
    responsive = time.perf_counter()
    qapp.processEvents()
    assert time.perf_counter() - responsive < 0.2
    editor.wait_for_similar()
    assert editor.last_suggestions
    suggestion = editor.last_suggestions[0]
    assets = {asset.id: asset for asset in editor.document.course.assets}
    dialog = SuggestionsDialog(editor.last_suggestions, editor.document.course, folder)
    assert dialog.cards
    assert isinstance(dialog.cards[0], SuggestionCard)
    dialog.on_link = editor.link_similar
    dialog.cards[0].linked.emit(suggestion.asset_id, suggestion.match_id)
    linked = load_course(folder) if not editor.document.dirty else editor.document.course
    steps = linked.lessons[0].blocks[0].steps
    assert steps[0].asset == steps[1].asset
    assert assets[suggestion.asset_id].file != ""
    dialog.close()
    editor.close()


def test_objectives_can_be_edited_tagged_and_warned(qapp, tmp_path):
    folder = _copy_demo(tmp_path)
    editor = CourseEditor()
    editor.open_course(folder)
    lesson = _quiz_lesson(editor)
    editor.document.select(type(editor.document.selection)(lesson.id))
    editor.objectives.text.setText("Start a new request")
    editor.objectives.add_objective()
    assert editor.document.lesson.objectives[0].text == "Start a new request"
    assert editor.warnings.list.count() >= 1
    assert "no quiz item or sim step" in editor.warnings.list.item(0).text()

    editor.document.select(type(editor.document.selection)(lesson.id, "block-quiz"))
    editor.page.refresh()
    picker = editor.page.findChild(type(editor.sim_panel.objectives), "QuestionObjectives-q-start")
    assert picker is not None
    picker.list.item(0).setCheckState(Qt.CheckState.Checked)
    question = next(question for question in editor.document.block.questions if question.id == "q-start")
    assert question.objectives == [editor.document.lesson.objectives[0].id]

    sim_lesson = next(item for item in editor.document.course.lessons if item.id == "lesson-sim")
    sim = next(block for block in sim_lesson.blocks if block.type == "sim")
    editor.document.select(type(editor.document.selection)(sim_lesson.id, sim.id, sim.steps[0].id))
    # The objective belongs to the quiz lesson, and the picker lists every lesson objective.
    assert editor.sim_panel.objectives.list.count() == 1
    editor.sim_panel.objectives.list.item(0).setCheckState(Qt.CheckState.Checked)
    assert editor.document.step.objectives

    warned = []
    editor.confirm_objective_warnings = lambda: warned.append(editor.warnings.list.count()) or False
    editor.objectives.list.setCurrentRow(0)
    # Leave one declared objective untagged by adding a second one.
    editor.document.select(type(editor.document.selection)(lesson.id))
    editor.objectives.text.setText("Save the order")
    editor.objectives.add_objective()
    dest = tmp_path / "course.zip"
    editor.export_course("web", dest)
    assert warned and warned[0] >= 1
    assert not dest.exists()
    editor.close()
