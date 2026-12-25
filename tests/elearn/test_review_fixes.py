"""Regression tests for the 2026-12-24 adversarial review of PR #1."""

from __future__ import annotations

import json
import os
import zipfile
from pathlib import Path

import pytest

import elearn_support  # noqa: F401
from elearn.export import export_cmi5, export_scorm12, export_web
from elearn.language import normalize_language
from elearn.model import validate_course_data
from elearn.sanitize import sanitize_html
from elearn_support import DEMO_COURSE


def _write_course(folder: Path, data: dict) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "course.json").write_text(json.dumps(data), encoding="utf-8")
    return folder


def test_exported_sim_screenshots_are_masked_and_originals_are_absent(tmp_path):
    out = tmp_path / "web.zip"
    export_web(DEMO_COURSE, out)
    with zipfile.ZipFile(out) as zf:
        names = set(zf.namelist())
        assert "media/step1.png" not in names
        assert "media/step5.png" not in names
        masked = zf.read("media/masked/step-orders.png")
        original = (DEMO_COURSE / "media" / "step1.png").read_bytes()
        assert masked != original
        data = json.loads(zf.read("course.json"))
        assert data["masks_burned"] is True
        shots = [
            step["screenshot"]
            for lesson in data["lessons"]
            for block in lesson["blocks"]
            if block["type"] == "sim"
            for step in block["steps"]
        ]
        assert all(path.startswith("media/masked/") for path in shots)
        assert len(set(shots)) == len(shots)


def test_shared_screenshot_with_different_masks_gets_distinct_assets(tmp_path):
    course = tmp_path / "course"
    media = course / "media"
    media.mkdir(parents=True)
    (media / "shared.png").write_bytes((DEMO_COURSE / "media" / "step1.png").read_bytes())
    data = {
        "schema_version": 1,
        "id": "share-mask",
        "title": "Share Mask",
        "lessons": [{
            "id": "l1",
            "title": "L1",
            "blocks": [{
                "id": "sim1",
                "type": "sim",
                "steps": [
                    {
                        "id": "s1",
                        "screenshot": "media/shared.png",
                        "hotspot": {"x": 1, "y": 1, "w": 10, "h": 10},
                        "action": "click",
                        "masks": [{"x": 10, "y": 10, "w": 40, "h": 20, "style": "blur"}],
                    },
                    {
                        "id": "s2",
                        "screenshot": "media/shared.png",
                        "hotspot": {"x": 1, "y": 1, "w": 10, "h": 10},
                        "action": "click",
                        "masks": [{"x": 80, "y": 10, "w": 40, "h": 20, "style": "pixelate"}],
                    },
                ],
            }],
        }],
    }
    _write_course(course, data)
    export_web(course, tmp_path / "out.zip")
    with zipfile.ZipFile(tmp_path / "out.zip") as zf:
        a = zf.read("media/masked/s1.png")
        b = zf.read("media/masked/s2.png")
        assert a != b
        assert "media/shared.png" not in zf.namelist()


def test_unsafe_media_paths_are_rejected_and_cannot_escape(tmp_path):
    secret = tmp_path / "outside_secret.txt"
    secret.write_text("TOP_SECRET_DATA_12345", encoding="utf-8")

    rel = {
        "schema_version": 1, "id": "rel-test", "title": "Rel Test",
        "lessons": [{"id": "l1", "title": "L1", "blocks": [
            {"id": "b1", "type": "image", "src": "../../outside_secret.txt", "alt": "x"}
        ]}],
    }
    assert validate_course_data(rel)

    abs_course = {
        "schema_version": 1, "id": "abs-test", "title": "Abs Test",
        "lessons": [{"id": "l1", "title": "L1", "blocks": [
            {"id": "b1", "type": "image", "src": str(secret), "alt": "x"}
        ]}],
    }
    assert validate_course_data(abs_course)

    drive = {
        "schema_version": 1, "id": "drive-test", "title": "Drive Test",
        "lessons": [{"id": "l1", "title": "L1", "blocks": [
            {"id": "b1", "type": "image", "src": "C:/Windows/notepad.exe", "alt": "x"}
        ]}],
    }
    assert validate_course_data(drive)

    slash = {
        "schema_version": 1, "id": "slash-test", "title": "Slash Test",
        "lessons": [{"id": "l1", "title": "L1", "blocks": [
            {"id": "b1", "type": "image", "src": "media\\banner.png", "alt": "x"}
        ]}],
    }
    assert validate_course_data(slash)

    course = tmp_path / "course_sym"
    (course / "media").mkdir(parents=True)
    os.symlink(secret, course / "media" / "banner.png")
    data = {
        "schema_version": 1, "id": "sym-test", "title": "Sym Test",
        "lessons": [{"id": "l1", "title": "L1", "blocks": [
            {"id": "b1", "type": "image", "src": "media/banner.png", "alt": "x"}
        ]}],
    }
    _write_course(course, data)
    with pytest.raises(Exception):
        export_web(course, tmp_path / "sym.zip")
    if (tmp_path / "sym.zip").exists():
        with zipfile.ZipFile(tmp_path / "sym.zip") as zf:
            assert b"TOP_SECRET_DATA_12345" not in zf.read("media/banner.png")


def test_sanitize_html_strips_script_handlers_and_js_urls():
    dirty = '<p>Welcome</p><img src=x onerror="alert(1)"><a href="javascript:alert(1)">x</a><script>alert(1)</script>'
    clean = sanitize_html(dirty)
    assert "onerror" not in clean
    assert "javascript:" not in clean
    assert "<script" not in clean
    assert "<img" not in clean
    assert "Welcome" in clean


def test_unknown_from_step_returns_errors_instead_of_crashing():
    bad = {
        "schema_version": 1, "id": "bad-mask", "title": "Bad Mask",
        "lessons": [{"id": "l1", "title": "L1", "blocks": [{
            "id": "sim1", "type": "sim",
            "masks": [{"id": "m1", "x": 0, "y": 0, "w": 10, "h": 10, "style": "blur",
                       "from_step": "nonexistent", "to_step": "s1"}],
            "steps": [{"id": "s1", "screenshot": "media/s1.png",
                       "hotspot": {"x": 0, "y": 0, "w": 10, "h": 10}, "action": "click"}],
        }]}],
    }
    errors = validate_course_data(bad)
    assert errors
    assert any("nonexistent" in item for item in errors)


def test_language_underscore_is_normalized_for_cmi5(tmp_path):
    course = tmp_path / "course"
    (course / "media").mkdir(parents=True)
    (course / "media" / "banner.png").write_bytes((DEMO_COURSE / "media" / "banner.png").read_bytes())
    data = {
        "schema_version": 1, "id": "lang-test", "title": "Lang Test", "language": "en_US",
        "lessons": [{"id": "l1", "title": "L1", "blocks": [
            {"id": "b1", "type": "image", "src": "media/banner.png", "alt": "x"}
        ]}],
    }
    assert validate_course_data(data) == []
    assert normalize_language("en_US") == "en-US"
    _write_course(course, data)
    export_cmi5(course, tmp_path / "cmi5.zip")
    with zipfile.ZipFile(tmp_path / "cmi5.zip") as zf:
        xml = zf.read("cmi5.xml").decode("utf-8")
    assert 'lang="en-US"' in xml
    assert "en_US" not in xml
    etree = pytest.importorskip("lxml.etree")
    schema = etree.XMLSchema(etree.parse(str(Path(__file__).resolve().parent / "schemas" / "cmi5" / "CourseStructure.xsd")))
    schema.assertValid(etree.fromstring(xml.encode("utf-8")))


def test_empty_quiz_is_rejected_without_jsonschema(monkeypatch):
    import elearn.model as model

    monkeypatch.setattr(model, "_schema_errors", model._fallback_validate)
    data = {
        "schema_version": 1, "id": "empty-quiz", "title": "Empty Quiz",
        "lessons": [{"id": "l1", "title": "L1", "blocks": [
            {"id": "q1", "type": "quiz", "questions": []}
        ]}],
    }
    errors = model.validate_course_data(data)
    assert errors
