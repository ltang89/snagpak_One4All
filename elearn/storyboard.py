"""Word storyboard export and reimport for subject-matter-expert review.

Each editable field is a Word content control whose tag is a stable id
(``block:<id>:text``, ``step:<id>:caption``, and so on). The baseline used on
reimport is a ledger written beside the course at export time. Values stored
inside the returned document are not trusted.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import uuid
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from lxml import etree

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

LEDGER_DIR = "storyboard-exports"
EXPORT_ID_TAG = "export-id"
THUMB_WIDTH = 320
MAX_DOCX_BYTES = 20 * 1024 * 1024
MAX_PART_BYTES = 8 * 1024 * 1024
MAX_TOTAL_BYTES = 32 * 1024 * 1024
MAX_PARTS = 256
_EXPORT_ID = re.compile(r"^[a-f0-9]{32}$")
_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_XML_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, dtd_validation=False)


class StoryboardError(ValueError):
    """Raised when a storyboard cannot be imported safely."""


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


def export_storyboard(course_path: str | Path, out_docx: str | Path, course: Course | None = None) -> Path:
    """Write one .docx storyboard for *course_path*.

    Pass *course* to export the in-memory document. The course file is not written.
    """
    course_dir = course_dir_from(course_path)
    if course is None:
        course = load_course(course_dir)
        raw = json.loads((course_dir / "course.json").read_text(encoding="utf-8"))
    else:
        raw = course.to_dict()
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
    export_id = uuid.uuid4().hex
    id_paragraph = document.add_paragraph()
    _hidden_snapshot(id_paragraph, export_id, EXPORT_ID_TAG)
    out = Path(out_docx)
    out.parent.mkdir(parents=True, exist_ok=True)
    document.save(out)
    _write_ledger(course_dir, export_id, course.id, snapshot)
    return out


def import_storyboard(
    course_path: str | Path,
    docx_path: str | Path,
    *,
    apply: bool = False,
    course: Course | None = None,
) -> ImportReport:
    """Read SME edits from *docx_path* and report them.

    Nothing is written unless *apply* is true. A field the course changed after
    the storyboard was exported is reported as a conflict and left alone.
    Pass *course* to compare and apply against the in-memory document. In that
    case the course file is left unchanged even when *apply* is true.
    """
    course_dir = course_dir_from(course_path)
    persist = course is None
    if course is None:
        course = load_course(course_dir)
    returned, export_id = _read_fields(Path(docx_path))
    ledger = _load_ledger(course_dir, export_id, course.id)
    if ledger is not None:
        _check_controls(returned, ledger)
    baseline = None if ledger is None else {item["id"]: item["value"] for item in ledger["fields"]}
    current = _current_fields(course)
    report = ImportReport()
    pending: list[tuple[str, str]] = []
    for item in returned:
        item_id = item["id"]
        after = item["value"]
        if item_id not in current:
            report.changes.append(Change(item_id, item_id, "", after, "missing"))
            continue
        before = current[item_id]
        if baseline is None:
            status = "unchanged" if _same(item_id, after, before) else "conflict"
            report.changes.append(Change(item_id, _label(item_id), before, after, status))
            continue
        exported = baseline[item_id]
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
        if persist:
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


def _hidden_snapshot(paragraph, text: str, item_id: str = "snapshot") -> None:
    _fill(paragraph, item_id, text)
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


def _write_ledger(course_dir: Path, export_id: str, course_id: str, snapshot: dict[str, str]) -> Path:
    fields = [
        {"id": item_id, "kind": item_id.split(":", 1)[0], "position": index, "value": value}
        for index, (item_id, value) in enumerate(snapshot.items())
    ]
    ledger = {"export_id": export_id, "course_id": course_id, "fields": fields}
    ledger["sha256"] = _ledger_hash(ledger)
    folder = course_dir / LEDGER_DIR
    path = folder / f"{export_id}.json"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(ledger, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except OSError as exc:
        raise StoryboardError(f"cannot write the storyboard export record: {exc}") from exc
    return path


def _ledger_hash(ledger: dict) -> str:
    body = {key: ledger[key] for key in ("export_id", "course_id", "fields")}
    payload = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _load_ledger(course_dir: Path, export_id: str, course_id: str) -> dict | None:
    if not export_id or not _EXPORT_ID.match(export_id):
        return None
    path = course_dir / LEDGER_DIR / f"{export_id}.json"
    if not path.is_file():
        return None
    try:
        ledger = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise StoryboardError("the storyboard export record is unreadable") from exc
    if not isinstance(ledger, dict) or ledger.get("sha256") != _ledger_hash(ledger):
        raise StoryboardError("the storyboard export record was changed")
    if ledger.get("course_id") != course_id or ledger.get("export_id") != export_id:
        raise StoryboardError("this storyboard belongs to a different course")
    return ledger


def _check_controls(returned: list[dict], ledger: dict) -> None:
    expected = ledger["fields"]
    if len(returned) != len(expected):
        raise StoryboardError("the storyboard fields do not match the export record")
    seen: set[str] = set()
    for index, (item, field) in enumerate(zip(returned, expected)):
        if item["id"] in seen:
            raise StoryboardError(f"duplicate storyboard id {item['id']}")
        seen.add(item["id"])
        if item["id"] != field["id"] or item["position"] != field["position"] or index != field["position"]:
            raise StoryboardError("a storyboard field id does not match its export position")
        if item["kind"] != field["kind"]:
            raise StoryboardError("a storyboard field does not match its export type")


def _read_fields(path: Path) -> tuple[list[dict], str]:
    xml = _read_document_xml(path)
    if b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
        raise StoryboardError("the storyboard contains an XML entity declaration")
    try:
        root = etree.fromstring(xml, _XML_PARSER)
    except etree.XMLSyntaxError as exc:
        raise StoryboardError("the storyboard document XML is not valid") from exc
    found: list[dict] = []
    export_id = ""
    seen: set[str] = set()
    for sdt in root.iter(f"{{{_W}}}sdt"):
        tag = sdt.find(f"./{{{_W}}}sdtPr/{{{_W}}}tag")
        if tag is None:
            continue
        item_id = tag.get(f"{{{_W}}}val") or ""
        if item_id == EXPORT_ID_TAG:
            export_id = _sdt_text(sdt)
            continue
        if not item_id or item_id == "snapshot":
            continue
        if item_id in seen:
            raise StoryboardError(f"duplicate storyboard id {item_id}")
        seen.add(item_id)
        if _has_unresolved_entity(sdt):
            raise StoryboardError(f"storyboard field {item_id} contains an unresolved XML entity")
        found.append({
            "id": item_id,
            "kind": item_id.split(":", 1)[0],
            "position": len(found),
            "value": _sdt_text(sdt),
        })
    return found, export_id


def _read_document_xml(path: Path) -> bytes:
    if not path.is_file():
        raise StoryboardError("storyboard file is missing")
    if path.stat().st_size > MAX_DOCX_BYTES:
        raise StoryboardError("storyboard file is too large")
    try:
        archive = zipfile.ZipFile(path)
    except zipfile.BadZipFile as exc:
        raise StoryboardError("storyboard is not a Word document") from exc
    with archive:
        infos = archive.infolist()
        if len(infos) > MAX_PARTS:
            raise StoryboardError("storyboard has too many parts")
        total = 0
        for info in infos:
            if info.file_size > MAX_PART_BYTES or info.compress_size > MAX_DOCX_BYTES:
                raise StoryboardError("storyboard part is too large")
            total += info.file_size
            if total > MAX_TOTAL_BYTES:
                raise StoryboardError("storyboard is too large when unpacked")
        try:
            xml = archive.read("word/document.xml")
        except KeyError as exc:
            raise StoryboardError("storyboard is not a Word document") from exc
    if len(xml) > MAX_PART_BYTES:
        raise StoryboardError("storyboard part is too large")
    return xml


def _has_unresolved_entity(sdt) -> bool:
    return any(isinstance(node, etree._Entity) for node in sdt.iter())


def _sdt_text(sdt) -> str:
    parts: list[str] = []
    for node in sdt.iter():
        if node.tag == f"{{{_W}}}t" and node.text:
            parts.append(node.text)
        elif node.tag == f"{{{_W}}}br":
            parts.append("\n")
        elif node.tag == f"{{{_W}}}tab":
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
