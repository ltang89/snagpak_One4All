"""Word storyboard export, masked thumbnails, and reimport reports."""

from __future__ import annotations

import io
import json
import shutil
import zipfile
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from PIL import Image

import elearn_support  # noqa: F401
from elearn.masks import apply_masks
from elearn.model import effective_masks, load_course, save_course
from elearn.storyboard import SNAPSHOT_PART, export_storyboard, import_storyboard, render_step_thumbnail
from elearn_support import DEMO_COURSE


def _copy_demo(tmp_path: Path) -> Path:
    dest = tmp_path / "course"
    shutil.copytree(DEMO_COURSE, dest)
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


def test_storyboard_contains_lesson_content_and_hidden_ids(tmp_path):
    out = tmp_path / "storyboard.docx"
    export_storyboard(DEMO_COURSE, out)
    document = Document(out)
    text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    assert "Welcome" in text
    from elearn.storyboard import _read_fields
    fields = _read_fields(out)
    assert "Meet Acme Orders" in fields["block:block-intro:text"]
    assert fields["question:q-start:prompt"] == "Where do you start a new request?"
    assert fields["option:q-start-a:text"] == "Orders, then New Order"
    assert "Correct" in text
    with zipfile.ZipFile(out) as archive:
        xml = archive.read("word/document.xml").decode("utf-8")
        snapshot = json.loads(archive.read(SNAPSHOT_PART))
    assert 'w:val="step:step-orders:caption"' in xml
    assert 'w:val="block:block-intro:text"' in xml
    assert snapshot["course_id"] == "acme-orders-demo"
    assert snapshot["fields"]["step:step-customer:answers"] == "Jordan Hale\nJ. Hale"
    assert fields["step:step-orders:caption"] == "Open Orders from the side menu."
    assert "Jordan Hale" in fields["step:step-customer:answers"]
    assert document.inline_shapes


def test_storyboard_thumbnail_burns_masks_and_draws_hotspot():
    course = load_course(DEMO_COURSE)
    sim = course.find_sim("sim-create-order")
    step = course.find_step("step-save")
    png = render_step_thumbnail(DEMO_COURSE, sim, step)
    thumb = Image.open(io.BytesIO(png)).convert("RGB")
    with Image.open(DEMO_COURSE / "media" / "step5.png") as original:
        masked = apply_masks(original, [mask.to_dict() for mask in effective_masks(sim, step)]).convert("RGB")
    scale = thumb.width / masked.width
    # A pixel inside the pixelate mask must match the masked image, not the original.
    sample = (int(80 * scale), int(340 * scale))
    masked_small = masked.resize(thumb.size, Image.Resampling.LANCZOS)
    original_small = original.convert("RGB").resize(thumb.size, Image.Resampling.LANCZOS)
    assert thumb.getpixel(sample) == masked_small.getpixel(sample)
    assert thumb.getpixel(sample) != original_small.getpixel(sample)
    # The hotspot outline is the review orange, not the screenshot.
    hotspot = step.hotspot
    edge = (int((hotspot.x + 1) * scale), int((hotspot.y + hotspot.h / 2) * scale))
    pixel = thumb.getpixel(edge)
    assert pixel[0] > 140 and pixel[1] < 120


def test_objectives_are_read_when_a_lesson_has_them():
    from elearn.storyboard import _objectives

    assert _objectives(object(), {"objectives": ["Open a practice order", " "]}) == [
        "Open a practice order"
    ]
    lesson = type("Lesson", (), {"objectives": ["Save the order"]})()
    assert _objectives(lesson, {}) == ["Save the order"]


def test_reimport_reports_without_writing_until_apply(tmp_path):
    course_dir = _copy_demo(tmp_path)
    out = tmp_path / "storyboard.docx"
    export_storyboard(course_dir, out)
    _set_field(out, "step:step-orders:caption", "Open the Orders menu.")
    _set_field(out, "block:block-intro:text", "Meet Acme Orders\nAcme Orders is a fictional desk app.")
    before = (course_dir / "course.json").read_text(encoding="utf-8")
    report = import_storyboard(course_dir, out, apply=False)
    assert (course_dir / "course.json").read_text(encoding="utf-8") == before
    assert report.applied is False
    statuses = {change.item_id: change.status for change in report.changes}
    assert statuses["step:step-orders:caption"] == "apply"
    assert statuses["block:block-intro:text"] == "apply"
    assert "Open the Orders menu." in report.text() or "step step-orders caption" in report.text()

    applied = import_storyboard(course_dir, out, apply=True)
    assert applied.applied is True
    course = load_course(course_dir)
    assert course.find_step("step-orders").caption == "Open the Orders menu."
    intro = next(block for block in course.lessons[0].blocks if block.id == "block-intro")
    assert "fictional desk app" in intro.html
    assert "Meet Acme Orders" in intro.html


def test_reimport_reports_conflict_and_does_not_overwrite(tmp_path):
    course_dir = _copy_demo(tmp_path)
    out = tmp_path / "storyboard.docx"
    export_storyboard(course_dir, out)
    course = load_course(course_dir)
    course.find_step("step-orders").caption = "Author changed this caption."
    save_course(course, course_dir)
    _set_field(out, "step:step-orders:caption", "SME changed this caption.")
    report = import_storyboard(course_dir, out, apply=True)
    change = next(item for item in report.changes if item.item_id == "step:step-orders:caption")
    assert change.status == "conflict"
    assert load_course(course_dir).find_step("step-orders").caption == "Author changed this caption."


def test_unchanged_storyboard_reports_no_edits(tmp_path):
    out = tmp_path / "storyboard.docx"
    export_storyboard(DEMO_COURSE, out)
    report = import_storyboard(DEMO_COURSE, out)
    assert report.text() == "No storyboard edits."
    assert all(change.status == "unchanged" for change in report.changes)
