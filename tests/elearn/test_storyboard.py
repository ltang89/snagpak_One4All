"""Word storyboard export, masked thumbnails, and reimport reports."""

from __future__ import annotations

import io
import json
import shutil
import zipfile
from pathlib import Path

import pytest

from docx import Document
from docx.oxml.ns import qn
from PIL import Image

import elearn_support  # noqa: F401
from elearn.masks import apply_masks
from elearn.model import effective_masks, load_course, save_course
from elearn.storyboard import LEDGER_DIR, StoryboardError, export_storyboard, import_storyboard, render_step_thumbnail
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


def test_export_from_a_read_only_course_folder_reports_the_ledger_error(tmp_path, monkeypatch):
    course_dir = _copy_demo(tmp_path)
    real_mkdir = Path.mkdir

    def deny_ledger(self, *args, **kwargs):
        if self.name == LEDGER_DIR:
            raise PermissionError("read-only course folder")
        return real_mkdir(self, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", deny_ledger)
    with pytest.raises(StoryboardError, match="export record"):
        export_storyboard(course_dir, tmp_path / "storyboard.docx")


def test_storyboard_contains_lesson_content_and_hidden_ids(tmp_path):
    course_dir = _copy_demo(tmp_path)
    out = tmp_path / "storyboard.docx"
    export_storyboard(course_dir, out)
    document = Document(out)
    text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    assert "Welcome" in text
    from elearn.storyboard import _read_fields
    returned, export_id = _read_fields(out)
    fields = {item["id"]: item["value"] for item in returned}
    assert export_id
    assert "Meet Acme Orders" in fields["block:block-intro:text"]
    assert fields["question:q-start:prompt"] == "Where do you start a new request?"
    assert fields["option:q-start-a:text"] == "Orders, then New Order"
    assert "Correct" in text
    with zipfile.ZipFile(out) as archive:
        xml = archive.read("word/document.xml").decode("utf-8")
    ledgers = list((course_dir / LEDGER_DIR).glob("*.json"))
    assert len(ledgers) == 1
    ledger = json.loads(ledgers[0].read_text(encoding="utf-8"))
    assert 'w:val="step:step-orders:caption"' in xml
    assert 'w:val="block:block-intro:text"' in xml
    assert 'w:val="export-id"' in xml
    assert ledger["course_id"] == "acme-orders-demo"
    values = {item["id"]: item["value"] for item in ledger["fields"]}
    assert values["step:step-customer:answers"] == "Jordan Hale\nJ. Hale"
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
    course_dir = _copy_demo(tmp_path)
    out = tmp_path / "storyboard.docx"
    export_storyboard(course_dir, out)
    report = import_storyboard(course_dir, out)
    assert report.text() == "No storyboard edits."
    assert all(change.status == "unchanged" for change in report.changes)


def _rewrite_zip(docx: Path, mutator) -> None:
    temporary = docx.with_suffix(".tmp")
    with zipfile.ZipFile(docx) as source, zipfile.ZipFile(temporary, "w") as dest:
        for item in source.infolist():
            dest.writestr(item, mutator(item.filename, source.read(item.filename)))
    temporary.replace(docx)


def test_rewritten_document_snapshot_cannot_turn_a_conflict_into_an_apply(tmp_path):
    course_dir = _copy_demo(tmp_path)
    out = tmp_path / "storyboard.docx"
    export_storyboard(course_dir, out)
    course = load_course(course_dir)
    course.find_step("step-orders").caption = "Author changed this caption."
    save_course(course, course_dir)

    def mutate(name, data):
        if name == "word/document.xml":
            return data.decode("utf-8").replace(
                "Open Orders from the side menu.", "SME changed this caption.", 1
            ).encode("utf-8")
        if name == "customXml/one4all-storyboard.json":
            snapshot = json.loads(data)
            snapshot["fields"]["step:step-orders:caption"] = "Author changed this caption."
            return json.dumps(snapshot).encode("utf-8")
        return data

    _rewrite_zip(out, mutate)
    # A returned document may still carry the old customXml part. Import must ignore it.
    with zipfile.ZipFile(out, "a") as archive:
        archive.writestr(
            "customXml/one4all-storyboard.json",
            json.dumps({"fields": {"step:step-orders:caption": "Author changed this caption."}}),
        )
    report = import_storyboard(course_dir, out, apply=True)
    change = next(item for item in report.changes if item.item_id == "step:step-orders:caption")
    assert change.status == "conflict"
    assert load_course(course_dir).find_step("step-orders").caption == "Author changed this caption."


def test_retagged_content_control_does_not_overwrite_another_step(tmp_path):
    course_dir = _copy_demo(tmp_path)
    out = tmp_path / "storyboard.docx"
    export_storyboard(course_dir, out)
    before = load_course(course_dir).find_step("step-save").caption

    def mutate(name, data):
        if name != "word/document.xml":
            return data
        text = data.decode("utf-8")
        text = text.replace("Open Orders from the side menu.", "Stolen caption", 1)
        text = text.replace('w:val="step:step-orders:caption"', 'w:val="step:step-save:caption"')
        return text.encode("utf-8")

    _rewrite_zip(out, mutate)
    try:
        import_storyboard(course_dir, out, apply=True)
        raised = False
    except Exception:
        raised = True
    assert raised
    assert load_course(course_dir).find_step("step-save").caption == before


def test_missing_ledger_treats_later_author_edits_as_conflicts(tmp_path):
    course_dir = _copy_demo(tmp_path)
    out = tmp_path / "storyboard.docx"
    export_storyboard(course_dir, out)
    course = load_course(course_dir)
    course.find_step("step-orders").caption = "Author later caption."
    save_course(course, course_dir)
    _set_field(out, "step:step-orders:caption", "SME caption.")
    for ledger in (course_dir / LEDGER_DIR).glob("*.json"):
        ledger.unlink()
    report = import_storyboard(course_dir, out, apply=True)
    change = next(item for item in report.changes if item.item_id == "step:step-orders:caption")
    assert change.status == "conflict"
    assert load_course(course_dir).find_step("step-orders").caption == "Author later caption."


def test_storyboard_import_cli_rejects_bad_files_without_writing(tmp_path):
    from elearn.__main__ import main

    course_dir = _copy_demo(tmp_path)
    before = (course_dir / "course.json").read_text(encoding="utf-8")
    bad = tmp_path / "not.docx"
    bad.write_text("hello", encoding="utf-8")
    assert main(["storyboard-import", str(course_dir), str(bad), "--apply"]) == 1
    out = tmp_path / "storyboard.docx"
    export_storyboard(course_dir, out)
    ledger = next((course_dir / LEDGER_DIR).glob("*.json"))
    ledger.write_text("{not json", encoding="utf-8")
    assert main(["storyboard-import", str(course_dir), str(out), "--apply"]) == 1
    assert (course_dir / "course.json").read_text(encoding="utf-8") == before


def test_storyboard_import_rejects_oversized_parts(tmp_path):
    course_dir = _copy_demo(tmp_path)
    out = tmp_path / "storyboard.docx"
    export_storyboard(course_dir, out)
    with zipfile.ZipFile(out, "a") as archive:
        archive.writestr("customXml/bomb.bin", b"\0" * (9 * 1024 * 1024))
    try:
        import_storyboard(course_dir, out, apply=True)
        raised = False
    except Exception:
        raised = True
    assert raised
    assert load_course(course_dir).find_step("step-orders").caption == "Open Orders from the side menu."


def test_unresolved_entity_does_not_clear_a_caption(tmp_path):
    course_dir = _copy_demo(tmp_path)
    out = tmp_path / "storyboard.docx"
    export_storyboard(course_dir, out)

    def mutate(name, data):
        if name != "word/document.xml":
            return data
        text = data.decode("utf-8").replace("Open Orders from the side menu.", "&xxe;", 1)
        text = text.replace(
            "?>",
            '?><!DOCTYPE document [<!ENTITY xxe SYSTEM "file:///etc/hostname">]>',
            1,
        )
        return text.encode("utf-8")

    _rewrite_zip(out, mutate)
    try:
        import_storyboard(course_dir, out, apply=True)
        raised = False
    except Exception:
        raised = True
    assert raised
    assert load_course(course_dir).find_step("step-orders").caption == "Open Orders from the side menu."
