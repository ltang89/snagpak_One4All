"""Word storyboard export and reimport for subject-matter-expert review.

Each editable field is a Word content control whose tag is a stable id
(``block:<id>:text``, ``step:<id>:caption``, and so on). The exported text is
stored in the document, so a reimport can tell an SME edit from a later course
edit and report a conflict instead of overwriting.
"""

from __future__ import annotations

import io
import json
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from PIL import Image, ImageDraw

from elearn.masks import apply_masks
from elearn.model import Course, course_dir_from, effective_masks, load_course, save_course
from elearn.paths import confined_resolve
from elearn.richtext import clean_text, edit_html, squash, to_text

SNAPSHOT_PART = "customXml/one4all-storyboard.json"
THUMB_WIDTH = 320
_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


@dataclass
class Change:
    item_id: str
    label: str
    before: str
    after: str
    status: str  # apply, conflict, missing, unchanged

    def line(self) -> str:
        return f"{self.status}: {self.label} ({self.item_id})"


@dataclass
class ImportReport:
    changes: list[Change] = field(default_factory=list)
    applied: bool = False

    def text(self) -> str:
        lines = [change.line() for change in self.changes if change.status != "unchanged"]
        if not lines:
            return "No storyboard edits."
        head = "Applied storyboard edits." if self.applied else "Storyboard edits (not applied)."
        return head + "\n" + "\n".join(lines)


def export_storyboard(course_path: str | Path, out_docx: str | Path) -> Path:
    """Write one .docx storyboard for *course_path*."""
    course_dir = course_dir_from(course_path)
    course = load_course(course_dir)
    raw = json.loads((course_dir / "course.json").read_text(encoding="utf-8"))
    document = Document()
    document.core_properties.title = f"{course.title} storyboard"
    document.core_properties.comments = f"course:{course.id}"
    document.add_heading(course.title, level=0)
    if course.description:
        document.add_paragraph(course.description)
    document.add_paragraph(
        "Edit the shaded fields. Leave the hidden ids in place so the edits can be imported."
    )
    snapshot: dict[str, str] = {}
    raw_lessons = {item.get("id"): item for item in raw.get("lessons") or []}
    for lesson in course.lessons:
        document.add_heading(lesson.title, level=1)
        _plain(document, f"lesson:{lesson.id}", "Lesson id")
        objectives = _objectives(lesson, raw_lessons.get(lesson.id) or {})
        if objectives:
            document.add_heading("Objectives", level=2)
            for objective in objectives:
                document.add_paragraph(objective, style="List Bullet")
        for block in lesson.blocks:
            _write_block(document, course_dir, block, snapshot)
    payload = {"course_id": course.id, "fields": snapshot}
    snapshot_paragraph = document.add_paragraph()
    _hidden_snapshot(snapshot_paragraph, json.dumps(payload, ensure_ascii=False))
    out = Path(out_docx)
    out.parent.mkdir(parents=True, exist_ok=True)
    document.save(out)
    _store_snapshot(out, payload)
    return out


def import_storyboard(
    course_path: str | Path,
    docx_path: str | Path,
    *,
    apply: bool = False,
) -> ImportReport:
    """Read SME edits from *docx_path* and report them.

    Nothing is written unless *apply* is true. A field the course changed after
    the storyboard was exported is reported as a conflict and left alone.
    """
    course_dir = course_dir_from(course_path)
    course = load_course(course_dir)
    returned = _read_fields(Path(docx_path))
    snapshot = _read_snapshot(Path(docx_path), returned)
    returned.pop("snapshot", None)
    if snapshot.get("course_id") and snapshot["course_id"] != course.id:
        raise ValueError("this storyboard belongs to a different course")
    baseline = snapshot.get("fields") or {}
    current = _current_fields(course)
    report = ImportReport()
    pending: list[tuple[str, str]] = []
    for item_id, after in returned.items():
        if item_id not in current:
            report.changes.append(Change(item_id, item_id, "", after, "missing"))
            continue
        before = current[item_id]
        exported = baseline.get(item_id, before)
        if _same(item_id, after, exported) or _same(item_id, after, before):
            report.changes.append(Change(item_id, _label(item_id), before, after, "unchanged"))
            continue
        if not _same(item_id, before, exported):
            report.changes.append(Change(item_id, _label(item_id), before, after, "conflict"))
            continue
        report.changes.append(Change(item_id, _label(item_id), before, after, "apply"))
        pending.append((item_id, after))
    if apply and pending:
        for item_id, after in pending:
            _assign(course, item_id, after)
        save_course(course, course_dir)
        report.applied = True
    return report


def render_step_thumbnail(course_dir: Path, sim, step) -> bytes:
    """Return a PNG thumbnail with masks burned in and the hotspot drawn."""
    src = confined_resolve(course_dir, step.screenshot)
    masks = [mask.to_dict() for mask in effective_masks(sim, step)]
    with Image.open(src) as image:
        masked = apply_masks(image, masks).convert("RGB")
    draw = ImageDraw.Draw(masked)
    box = step.hotspot
    draw.rectangle(
        [box.x, box.y, box.x + box.w, box.y + box.h],
        outline=(194, 65, 12),
        width=max(2, masked.width // 200),
    )
    if masked.width > THUMB_WIDTH:
        height = max(1, round(masked.height * THUMB_WIDTH / masked.width))
        masked = masked.resize((THUMB_WIDTH, height), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    masked.save(buffer, format="PNG")
    return buffer.getvalue()


def _objectives(lesson, raw_lesson: dict) -> list[str]:
    values = getattr(lesson, "objectives", None)
    if values is None:
        values = raw_lesson.get("objectives")
    if isinstance(values, str):
        values = [values]
    return [str(item).strip() for item in values or [] if str(item).strip()]


def _write_block(document: Document, course_dir: Path, block, snapshot: dict[str, str]) -> None:
    if block.type == "text":
        document.add_heading("Text", level=2)
        text = to_text(block.html)
        _field(document, f"block:{block.id}:text", text, snapshot)
        return
    if block.type == "image":
        document.add_heading("Image", level=2)
        document.add_paragraph(block.alt or block.src)
        _field(document, f"block:{block.id}:caption", block.caption, snapshot, label="Caption")
        return
    if block.type == "video":
        document.add_heading("Video", level=2)
        document.add_paragraph(block.src)
        _plain(document, f"block:{block.id}", "Video id")
        return
    if block.type == "quiz":
        document.add_heading(block.title or "Quiz", level=2)
        _plain(document, f"block:{block.id}", "Quiz id")
        for question in block.questions:
            _field(document, f"question:{question.id}:prompt", question.prompt, snapshot, label="Question")
            for option in question.options:
                mark = "Correct" if option.correct else "Choice"
                _field(
                    document,
                    f"option:{option.id}:text",
                    option.text,
                    snapshot,
                    label=mark,
                )
                if option.feedback:
                    _field(
                        document,
                        f"option:{option.id}:feedback",
                        option.feedback,
                        snapshot,
                        label="Feedback",
                    )
        return
    if block.type == "sim":
        document.add_heading(block.title or "Simulation", level=2)
        _plain(document, f"block:{block.id}", "Simulation id")
        table = document.add_table(rows=1, cols=6)
        table.style = "Table Grid"
        for cell, title in zip(table.rows[0].cells, ("Step", "Screen", "Action", "Caption", "Hint", "Answers")):
            cell.text = title
        for index, step in enumerate(block.steps, start=1):
            row = table.add_row().cells
            row[0].text = str(index)
            _picture(row[1], render_step_thumbnail(course_dir, block, step))
            row[2].text = _action_label(step)
            _cell_field(row[3], f"step:{step.id}:caption", step.caption, snapshot)
            _cell_field(row[4], f"step:{step.id}:hint", step.hint, snapshot)
            answers = "\n".join(step.accepted_answers)
            _cell_field(row[5], f"step:{step.id}:answers", answers, snapshot)
        return
    document.add_paragraph(f"Unsupported block {block.id}.")


def _action_label(step) -> str:
    if step.action == "type":
        return "Type"
    if step.action == "key":
        return f"Key {step.key or 'Enter'}"
    return step.action.replace("_", " ")


def _field(document: Document, item_id: str, text: str, snapshot: dict[str, str], label: str = "") -> None:
    if label:
        document.add_paragraph(label)
    paragraph = document.add_paragraph()
    _fill(paragraph, item_id, text)
    snapshot[item_id] = text


def _cell_field(cell, item_id: str, text: str, snapshot: dict[str, str]) -> None:
    cell.text = ""
    _fill(cell.paragraphs[0], item_id, text)
    snapshot[item_id] = text


def _plain(document: Document, item_id: str, label: str) -> None:
    paragraph = document.add_paragraph()
    run = paragraph.add_run(f"{label}: {item_id}")
    run.font.size = Pt(8)
    run.font.color.rgb = RGBColor(0x88, 0x88, 0x88)
    run.font.hidden = True


def _fill(paragraph, item_id: str, text: str) -> None:
    paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
    sdt = OxmlElement("w:sdt")
    props = OxmlElement("w:sdtPr")
    tag = OxmlElement("w:tag")
    tag.set(qn("w:val"), item_id)
    alias = OxmlElement("w:alias")
    alias.set(qn("w:val"), item_id)
    props.append(alias)
    props.append(tag)
    content = OxmlElement("w:sdtContent")
    run = OxmlElement("w:r")
    lines = clean_text(text).split("\n") or [""]
    for index, line in enumerate(lines):
        if index:
            run.append(OxmlElement("w:br"))
        node = OxmlElement("w:t")
        node.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        node.text = line
        run.append(node)
    content.append(run)
    sdt.append(props)
    sdt.append(content)
    paragraph._p.append(sdt)
    shade = paragraph._p.get_or_add_pPr()
    shading = OxmlElement("w:shd")
    shading.set(qn("w:fill"), "FFF8E8")
    shade.append(shading)


def _hidden_snapshot(paragraph, text: str) -> None:
    _fill(paragraph, "snapshot", text)
    for node in paragraph._p.iter(qn("w:r")):
        props = node.find(qn("w:rPr"))
        if props is None:
            props = OxmlElement("w:rPr")
            node.insert(0, props)
        props.append(OxmlElement("w:vanish"))


def _picture(cell, png: bytes) -> None:
    cell.text = ""
    run = cell.paragraphs[0].add_run()
    run.add_picture(io.BytesIO(png), width=Inches(2.4))


def _store_snapshot(path: Path, snapshot: dict) -> None:
    payload = json.dumps(snapshot, ensure_ascii=False, indent=2).encode("utf-8")
    temporary = path.with_suffix(".docx.tmp")
    with zipfile.ZipFile(path, "r") as source, zipfile.ZipFile(temporary, "w") as dest:
        for item in source.infolist():
            if item.filename != SNAPSHOT_PART:
                dest.writestr(item, source.read(item.filename))
        dest.writestr(SNAPSHOT_PART, payload)
    temporary.replace(path)


def _read_snapshot(path: Path, fields: dict[str, str] | None = None) -> dict:
    with zipfile.ZipFile(path) as archive:
        if SNAPSHOT_PART in archive.namelist():
            return json.loads(archive.read(SNAPSHOT_PART).decode("utf-8"))
    raw = (fields or {}).get("snapshot") or ""
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _read_fields(path: Path) -> dict[str, str]:
    document = Document(path)
    found: dict[str, str] = {}
    for sdt in document.element.body.iter(qn("w:sdt")):
        tag = sdt.find(f"./{{{_W}}}sdtPr/{{{_W}}}tag")
        if tag is None:
            continue
        item_id = tag.get(qn("w:val")) or ""
        if not item_id or item_id in found or item_id == "snapshot":
            if item_id == "snapshot" and "snapshot" not in found:
                found[item_id] = _sdt_text(sdt)
            continue
        found[item_id] = _sdt_text(sdt)
    return found


def _sdt_text(sdt) -> str:
    parts: list[str] = []
    for node in sdt.iter():
        if node.tag == qn("w:t") and node.text:
            parts.append(node.text)
        elif node.tag == qn("w:br"):
            parts.append("\n")
        elif node.tag == qn("w:tab"):
            parts.append("\t")
    return clean_text("".join(parts)).strip()


def _current_fields(course: Course) -> dict[str, str]:
    fields: dict[str, str] = {}
    for lesson in course.lessons:
        for block in lesson.blocks:
            if block.type == "text":
                fields[f"block:{block.id}:text"] = to_text(block.html)
            elif block.type == "image":
                fields[f"block:{block.id}:caption"] = block.caption
            elif block.type == "quiz":
                for question in block.questions:
                    fields[f"question:{question.id}:prompt"] = question.prompt
                    for option in question.options:
                        fields[f"option:{option.id}:text"] = option.text
                        if option.feedback:
                            fields[f"option:{option.id}:feedback"] = option.feedback
            elif block.type == "sim":
                for step in block.steps:
                    fields[f"step:{step.id}:caption"] = step.caption
                    fields[f"step:{step.id}:hint"] = step.hint
                    fields[f"step:{step.id}:answers"] = "\n".join(step.accepted_answers)
    return fields


def _assign(course: Course, item_id: str, value: str) -> None:
    kind, ident, name = item_id.split(":", 2)
    if kind == "block" and name == "text":
        block = _block(course, ident)
        block.html = edit_html(block.html, value)
        return
    if kind == "block" and name == "caption":
        _block(course, ident).caption = value
        return
    if kind == "question" and name == "prompt":
        _question(course, ident).prompt = value
        return
    if kind == "option":
        option = _option(course, ident)
        if name == "text":
            option.text = value
        elif name == "feedback":
            option.feedback = value
        return
    if kind == "step":
        step = course.find_step(ident)
        if step is None:
            raise KeyError(item_id)
        if name == "caption":
            step.caption = value
        elif name == "hint":
            step.hint = value
        elif name == "answers":
            step.accepted_answers = [line.strip() for line in value.split("\n") if line.strip()]
        return
    raise KeyError(item_id)


def _block(course: Course, block_id: str):
    for lesson in course.lessons:
        for block in lesson.blocks:
            if block.id == block_id:
                return block
    raise KeyError(block_id)


def _question(course: Course, question_id: str):
    for lesson in course.lessons:
        for block in lesson.blocks:
            for question in block.questions:
                if question.id == question_id:
                    return question
    raise KeyError(question_id)


def _option(course: Course, option_id: str):
    for lesson in course.lessons:
        for block in lesson.blocks:
            for question in block.questions:
                for option in question.options:
                    if option.id == option_id:
                        return option
    raise KeyError(option_id)


def _label(item_id: str) -> str:
    return item_id.replace(":", " ")


def _same(item_id: str, left: str, right: str) -> bool:
    if item_id.endswith(":text"):
        return squash(left) == squash(right)
    return left.strip() == right.strip()
