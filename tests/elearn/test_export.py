"""Exporters write packages with valid manifests."""

from __future__ import annotations

import zipfile
from pathlib import Path

from lxml import etree

from elearn.export import export_cmi5, export_scorm12, export_scorm2004, export_web

SCHEMA_DIR = Path(__file__).resolve().parent / "schemas"


def _unzip(zip_path: Path, dest: Path) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(dest)
    return dest


def _validate(xml_path: Path, schema_path: Path) -> None:
    schema_doc = etree.parse(str(schema_path))
    schema = etree.XMLSchema(schema_doc)
    doc = etree.parse(str(xml_path))
    schema.assertValid(doc)


def test_web_export_contains_player_and_course(tmp_path, demo_course_dir):
    out = tmp_path / "web.zip"
    export_web(demo_course_dir, out)
    extracted = _unzip(out, tmp_path / "web")
    assert (extracted / "index.html").is_file()
    assert (extracted / "player.js").is_file()
    assert (extracted / "course-data.js").is_file()
    assert (extracted / "media" / "step1.png").is_file()
    html = (extracted / "index.html").read_text(encoding="utf-8")
    assert "cdn." not in html
    assert "http://" not in html


def test_scorm12_manifest_validates(tmp_path, demo_course_dir):
    out = tmp_path / "scorm12.zip"
    export_scorm12(demo_course_dir, out)
    extracted = _unzip(out, tmp_path / "scorm12")
    manifest = extracted / "imsmanifest.xml"
    assert manifest.is_file()
    for xsd in (SCHEMA_DIR / "scorm12").glob("*.xsd"):
        (extracted / xsd.name).write_bytes(xsd.read_bytes())
    driver = extracted / "driver_12.xsd"
    driver.write_text(
        """<?xml version="1.0"?>
<xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema">
  <xsd:import namespace="http://www.imsproject.org/xsd/imscp_rootv1p1p2" schemaLocation="imscp_rootv1p1p2.xsd"/>
  <xsd:import namespace="http://www.adlnet.org/xsd/adlcp_rootv1p2" schemaLocation="adlcp_rootv1p2.xsd"/>
</xsd:schema>
""",
        encoding="utf-8",
    )
    _validate(manifest, driver)
    text = manifest.read_text(encoding="utf-8")
    assert "<schemaversion>1.2</schemaversion>" in text
    assert 'adlcp:scormtype="sco"' in text


def test_scorm2004_manifest_validates(tmp_path, demo_course_dir):
    out = tmp_path / "scorm2004.zip"
    export_scorm2004(demo_course_dir, out)
    extracted = _unzip(out, tmp_path / "scorm2004")
    manifest = extracted / "imsmanifest.xml"
    for xsd in (SCHEMA_DIR / "scorm2004").glob("*.xsd"):
        (extracted / xsd.name).write_bytes(xsd.read_bytes())
    driver = extracted / "driver_2004.xsd"
    driver.write_text(
        """<?xml version="1.0"?>
<xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema">
  <xsd:import namespace="http://www.imsglobal.org/xsd/imscp_v1p1" schemaLocation="imscp_v1p1.xsd"/>
  <xsd:import namespace="http://www.adlnet.org/xsd/adlcp_v1p3" schemaLocation="adlcp_v1p3.xsd"/>
  <xsd:import namespace="http://www.adlnet.org/xsd/adlseq_v1p3" schemaLocation="adlseq_v1p3.xsd"/>
  <xsd:import namespace="http://www.adlnet.org/xsd/adlnav_v1p3" schemaLocation="adlnav_v1p3.xsd"/>
  <xsd:import namespace="http://www.imsglobal.org/xsd/imsss" schemaLocation="imsss_v1p0.xsd"/>
</xsd:schema>
""",
        encoding="utf-8",
    )
    _validate(manifest, driver)
    text = manifest.read_text(encoding="utf-8")
    assert "2004 4th Edition" in text
    assert 'adlcp:scormType="sco"' in text


def test_cmi5_xml_validates(tmp_path, demo_course_dir):
    out = tmp_path / "cmi5.zip"
    export_cmi5(demo_course_dir, out)
    extracted = _unzip(out, tmp_path / "cmi5")
    xml_path = extracted / "cmi5.xml"
    assert xml_path.is_file()
    _validate(xml_path, SCHEMA_DIR / "cmi5" / "CourseStructure.xsd")
    text = xml_path.read_text(encoding="utf-8")
    assert "moveOn=\"CompletedAndPassed\"" in text
    assert "<url>index.html</url>" in text
