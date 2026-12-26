"""Build self-contained course packages."""

from __future__ import annotations

import json
import shutil
import tempfile
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

from elearn.language import normalize_language
from elearn.masks import apply_masks
from elearn.library import resolve_asset_paths
from elearn.model import Course, course_dir_from, effective_masks, load_course
from elearn.paths import UnsafeMediaPath, confined_dest, confined_resolve
from elearn.sanitize import sanitize_course_html

PLAYER_DIR = Path(__file__).resolve().parent.parent / "player"
PLAYER_FILES = ("index.html", "player.css", "player.js", "tracker.js")


def _as_course(course: Course | str | Path) -> tuple[Course, Path]:
    if isinstance(course, Course):
        raise TypeError("pass the course directory when exporting so media files can be copied")
    path = Path(course)
    loaded = load_course(path)
    return loaded, course_dir_from(path)


def _safe_step_name(step_id: str) -> str:
    cleaned = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in step_id)
    return cleaned or "step"


def _copy_file(src_dir: Path, dest_dir: Path, ref: str) -> str:
    src = confined_resolve(src_dir, ref)
    dest = confined_dest(dest_dir, ref)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not src.is_file():
        raise FileNotFoundError(f"missing media file: {ref}")
    shutil.copy2(src, dest)
    return ref.replace("\\", "/")


def _copy_media(course: Course, src_dir: Path, dest_dir: Path) -> list[str]:
    copied: list[str] = []
    sim_originals: set[str] = set()
    other_refs: set[str] = set()
    for lesson in course.lessons:
        for block in lesson.blocks:
            if block.type == "sim":
                for step in block.steps:
                    if step.screenshot:
                        sim_originals.add(step.screenshot)
            else:
                if block.src:
                    other_refs.add(block.src)
                if block.captions:
                    other_refs.add(block.captions)
                if block.poster:
                    other_refs.add(block.poster)
    for lesson in course.lessons:
        for block in lesson.blocks:
            if block.type != "sim":
                continue
            for index, step in enumerate(block.steps):
                src = confined_resolve(src_dir, step.screenshot)
                if not src.is_file():
                    raise FileNotFoundError(f"missing media file: {step.screenshot}")
                masks = [mask.to_dict() for mask in effective_masks(block, step)]
                out_ref = f"media/masked/{_safe_step_name(step.id)}.png"
                dest = confined_dest(dest_dir, out_ref)
                dest.parent.mkdir(parents=True, exist_ok=True)
                from PIL import Image

                with Image.open(src) as image:
                    apply_masks(image, masks).save(dest)
                step.screenshot = out_ref
                copied.append(out_ref)
    # Never ship unmasked sim originals. Other media is copied as-is.
    for ref in sorted(other_refs):
        copied.append(_copy_file(src_dir, dest_dir, ref))
    unused_originals = sim_originals - other_refs
    for ref in unused_originals:
        leaked = dest_dir / ref
        if leaked.is_file():
            leaked.unlink()
    course_dict = course.to_dict()
    course_dict["masks_burned"] = True
    return copied


def _export_schema_version(course: Course) -> int:
    """Keep version 1 on the wire when the course uses none of the version 2 fields."""
    if course.assets or course.rejected_matches:
        return 2
    for lesson in course.lessons:
        if lesson.objectives:
            return 2
        for block in lesson.blocks:
            if block.asset:
                return 2
            for question in block.questions:
                if question.objectives:
                    return 2
            for step in block.steps:
                if step.asset or step.objectives:
                    return 2
    return 1


def _learner_course(course: Course) -> dict:
    """Drop library records so window titles and process names stay out of packages."""
    data = course.to_dict()
    data.pop("assets", None)
    data.pop("rejected_matches", None)
    for lesson in data.get("lessons") or []:
        for block in lesson.get("blocks") or []:
            block.pop("asset", None)
            for step in block.get("steps") or []:
                step.pop("asset", None)
    return data


def _write_course_data(course: Course, dest_dir: Path) -> None:
    data = _learner_course(course)
    data["masks_burned"] = True
    data["language"] = normalize_language(course.language)
    data["schema_version"] = _export_schema_version(course)
    payload = json.dumps(data, ensure_ascii=False)
    (dest_dir / "course-data.js").write_text(
        "window.COURSE_DATA = " + payload + ";\n",
        encoding="utf-8",
    )
    (dest_dir / "course.json").write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def _stage_player(course: Course, src_dir: Path, dest_dir: Path) -> list[str]:
    dest_dir.mkdir(parents=True, exist_ok=True)
    course.language = normalize_language(course.language)
    resolve_asset_paths(course)
    sanitize_course_html(course)
    files = []
    for name in PLAYER_FILES:
        shutil.copy2(PLAYER_DIR / name, dest_dir / name)
        files.append(name)
    files.extend(_copy_media(course, src_dir, dest_dir))
    _write_course_data(course, dest_dir)
    files.extend(["course-data.js", "course.json"])
    return files


def _zip_dir(src_dir: Path, out_zip: Path) -> Path:
    out_zip = Path(out_zip)
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    if out_zip.exists():
        out_zip.unlink()
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(src_dir.rglob("*")):
            if path.is_file():
                zf.write(path, path.relative_to(src_dir).as_posix())
    return out_zip


def _xml(text: str) -> str:
    return escape(text, {'"': "&quot;", "'": "&apos;"})


def _file_tags(files: list[str]) -> str:
    return "\n".join(f'      <file href="{_xml(name)}"/>' for name in files)


def scorm12_manifest(course: Course, files: list[str]) -> str:
    mastery = int(course.pass_score)
    ident = "".join(ch if ch.isalnum() else "_" for ch in course.id)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<manifest identifier="ONE4ALL_{_xml(ident)}" version="1.0"
  xmlns="http://www.imsproject.org/xsd/imscp_rootv1p1p2"
  xmlns:adlcp="http://www.adlnet.org/xsd/adlcp_rootv1p2"
  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
  xsi:schemaLocation="http://www.imsproject.org/xsd/imscp_rootv1p1p2 imscp_rootv1p1p2.xsd
                      http://www.adlnet.org/xsd/adlcp_rootv1p2 adlcp_rootv1p2.xsd">
  <metadata>
    <schema>ADL SCORM</schema>
    <schemaversion>1.2</schemaversion>
  </metadata>
  <organizations default="ORG1">
    <organization identifier="ORG1">
      <title>{_xml(course.title)}</title>
      <item identifier="ITEM1" identifierref="RES1" isvisible="true">
        <title>{_xml(course.title)}</title>
        <adlcp:masteryscore>{mastery}</adlcp:masteryscore>
      </item>
    </organization>
  </organizations>
  <resources>
    <resource identifier="RES1" type="webcontent" adlcp:scormtype="sco" href="index.html">
{_file_tags(files)}
    </resource>
  </resources>
</manifest>
"""


def scorm2004_manifest(course: Course, files: list[str]) -> str:
    scaled = max(0.0, min(1.0, float(course.pass_score) / 100.0))
    ident = "".join(ch if ch.isalnum() else "_" for ch in course.id)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<manifest identifier="ONE4ALL_{_xml(ident)}" version="1.0"
  xmlns="http://www.imsglobal.org/xsd/imscp_v1p1"
  xmlns:adlcp="http://www.adlnet.org/xsd/adlcp_v1p3"
  xmlns:adlseq="http://www.adlnet.org/xsd/adlseq_v1p3"
  xmlns:adlnav="http://www.adlnet.org/xsd/adlnav_v1p3"
  xmlns:imsss="http://www.imsglobal.org/xsd/imsss"
  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
  xsi:schemaLocation="http://www.imsglobal.org/xsd/imscp_v1p1 imscp_v1p1.xsd
                      http://www.adlnet.org/xsd/adlcp_v1p3 adlcp_v1p3.xsd
                      http://www.adlnet.org/xsd/adlseq_v1p3 adlseq_v1p3.xsd
                      http://www.adlnet.org/xsd/adlnav_v1p3 adlnav_v1p3.xsd
                      http://www.imsglobal.org/xsd/imsss imsss_v1p0.xsd">
  <metadata>
    <schema>ADL SCORM</schema>
    <schemaversion>2004 4th Edition</schemaversion>
  </metadata>
  <organizations default="ORG1">
    <organization identifier="ORG1">
      <title>{_xml(course.title)}</title>
      <item identifier="ITEM1" identifierref="RES1">
        <title>{_xml(course.title)}</title>
        <imsss:sequencing>
          <imsss:objectives>
            <imsss:primaryObjective objectiveID="PRIMARYOBJ" satisfiedByMeasure="true">
              <imsss:minNormalizedMeasure>{scaled:.2f}</imsss:minNormalizedMeasure>
            </imsss:primaryObjective>
          </imsss:objectives>
          <imsss:deliveryControls completionSetByContent="true" objectiveSetByContent="true"/>
        </imsss:sequencing>
      </item>
    </organization>
  </organizations>
  <resources>
    <resource identifier="RES1" type="webcontent" adlcp:scormType="sco" href="index.html">
{_file_tags(files)}
    </resource>
  </resources>
</manifest>
"""


def cmi5_course_xml(course: Course) -> str:
    course_iri = f"https://one4all.local/courses/{course.id}"
    au_iri = f"https://one4all.local/courses/{course.id}/au/main"
    mastery = max(0.0, min(1.0, float(course.pass_score) / 100.0))
    description = course.description or course.title
    lang = normalize_language(course.language)
    return f"""<?xml version="1.0" encoding="utf-8"?>
<courseStructure xmlns="https://w3id.org/xapi/profiles/cmi5/v1/CourseStructure.xsd">
  <course id="{_xml(course_iri)}">
    <title>
      <langstring lang="{_xml(lang)}">{_xml(course.title)}</langstring>
    </title>
    <description>
      <langstring lang="{_xml(lang)}">{_xml(description)}</langstring>
    </description>
  </course>
  <au id="{_xml(au_iri)}" moveOn="CompletedAndPassed" masteryScore="{mastery:.2f}" launchMethod="AnyWindow">
    <title>
      <langstring lang="{_xml(lang)}">{_xml(course.title)}</langstring>
    </title>
    <description>
      <langstring lang="{_xml(lang)}">{_xml(description)}</langstring>
    </description>
    <url>index.html</url>
  </au>
</courseStructure>
"""


def _export(course_path: Course | str | Path, out_zip: str | Path, kind: str) -> Path:
    course, src_dir = _as_course(course_path)
    course.language = normalize_language(course.language)
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / "pkg"
        files = _stage_player(course, src_dir, stage)
        if kind == "scorm12":
            (stage / "imsmanifest.xml").write_text(scorm12_manifest(course, files), encoding="utf-8")
        elif kind == "scorm2004":
            (stage / "imsmanifest.xml").write_text(scorm2004_manifest(course, files), encoding="utf-8")
        elif kind == "cmi5":
            (stage / "cmi5.xml").write_text(cmi5_course_xml(course), encoding="utf-8")
        return _zip_dir(stage, Path(out_zip))


def export_web(course: Course | str | Path, out_zip: str | Path) -> Path:
    return _export(course, out_zip, "web")


def export_scorm12(course: Course | str | Path, out_zip: str | Path) -> Path:
    return _export(course, out_zip, "scorm12")


def export_scorm2004(course: Course | str | Path, out_zip: str | Path) -> Path:
    return _export(course, out_zip, "scorm2004")


def export_cmi5(course: Course | str | Path, out_zip: str | Path) -> Path:
    return _export(course, out_zip, "cmi5")
