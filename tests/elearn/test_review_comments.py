"""Review comments stay in preview and never ship in LMS packages."""

from __future__ import annotations

import json
import shutil
import zipfile
from pathlib import Path

import pytest

import elearn_support  # noqa: F401
from elearn.export import export_cmi5, export_scorm12, export_scorm2004, export_web
from elearn.review import enable_preview_review, load_review, save_review
from elearn_support import DEMO_COURSE
from one4all.recorder.preview import open_course_preview
from test_player_browser import ARTIFACTS, StaticSite, _unzip

PLAYER = Path(__file__).resolve().parents[2] / "elearn" / "player"


@pytest.fixture(scope="module")
def browser():
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        yield browser
        browser.close()


def _preview(tmp_path: Path) -> Path:
    course = tmp_path / "course"
    shutil.copytree(DEMO_COURSE, course)
    package = _unzip(Path(export_web(course, tmp_path / "web.zip")), tmp_path / "player")
    enable_preview_review(package, course, "acme-orders-demo")
    return package


@pytest.mark.parametrize("exporter", [export_web, export_scorm12, export_scorm2004, export_cmi5])
def test_lms_exports_omit_review_mode(tmp_path, exporter):
    out = tmp_path / "pkg.zip"
    exporter(DEMO_COURSE, out)
    with zipfile.ZipFile(out) as archive:
        names = archive.namelist()
        html = archive.read("index.html").decode("utf-8")
        script = archive.read("player.js").decode("utf-8")
    assert "review.js" not in names
    assert "review-data.js" not in names
    assert "review.json" not in names
    assert "review.js" not in html
    assert "COURSE_REVIEW" not in script
    assert "innerHTML" not in (PLAYER / "review.js").read_text(encoding="utf-8")


def test_review_json_round_trip(tmp_path):
    path = tmp_path / "review.json"
    save_review(path, {
        "comments": [{
            "id": "c1",
            "author": "Sam",
            "text": "Shorten this caption.",
            "created": "2026-12-26T00:00:00Z",
            "resolved": False,
            "lesson_id": "lesson-welcome",
            "block_id": "block-intro",
            "x": 0.2,
            "y": 0.3,
        }]
    }, "acme-orders-demo")
    loaded = load_review(path, "acme-orders-demo")
    assert loaded["comments"][0]["text"] == "Shorten this caption."
    assert loaded["comments"][0]["author"] == "Sam"


def test_preview_opens_when_review_json_is_malformed(tmp_path):
    course = tmp_path / "course"
    shutil.copytree(DEMO_COURSE, course)
    (course / "review.json").write_text("{bad", encoding="utf-8")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("webbrowser.open", lambda *args, **kwargs: True)
        index = open_course_preview(course)
    assert index.is_file()
    data = (index.parent / "review-data.js").read_text(encoding="utf-8")
    assert '"comments": []' in data


def test_preview_build_loads_saved_review(tmp_path):
    course = tmp_path / "course"
    shutil.copytree(DEMO_COURSE, course)
    (course / "review.json").write_text(json.dumps({
        "course_id": "acme-orders-demo",
        "comments": [{"id": "c1", "author": "Sam", "text": "Check the hint.", "block_id": "block-intro"}],
    }), encoding="utf-8")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("webbrowser.open", lambda *args, **kwargs: True)
        index = open_course_preview(course)
    html = index.read_text(encoding="utf-8")
    assert "review.js" in html
    data = (index.parent / "review-data.js").read_text(encoding="utf-8")
    assert "Check the hint." in data


def test_review_mode_pins_escapes_and_resolves(tmp_path, browser):
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    package = _preview(tmp_path)
    site = StaticSite(package).start()
    page = browser.new_page(viewport={"width": 1280, "height": 800})
    payload = '<img src=x onerror="window.__xss_review=1">'
    try:
        page.goto(site.base + "/index.html")
        page.locator("#review-panel").wait_for()
        page.fill("#review-author", "Sam")
        page.locator("#review-mode").click()
        page.once("dialog", lambda dialog: dialog.accept(payload))
        page.locator("[data-block='block-intro']").click(position={"x": 24, "y": 24})
        page.locator(".review-pin").wait_for()
        assert page.evaluate("() => Boolean(window.__xss_review)") is False
        assert page.locator("#review-list").inner_text().find(payload) != -1
        assert page.locator("#review-list img").count() == 0
        page.screenshot(path=str(ARTIFACTS / "preview_review_pin.png"), full_page=True)

        page.locator("#review-mode").click()
        page.get_by_role("button", name="Create an order").click()
        page.locator("#mode-show").click()
        page.locator("[data-step='step-orders']").wait_for()
        page.locator("#review-mode").click()
        page.once("dialog", lambda dialog: dialog.accept("Move the hotspot."))
        page.locator("[data-step='step-orders']").click(position={"x": 30, "y": 30})
        page.locator("[data-step='step-orders'] .review-pin").wait_for()
        page.screenshot(path=str(ARTIFACTS / "preview_review_sim_pin.png"), full_page=True)

        page.locator("#review-mode").click()
        page.get_by_role("button", name="Welcome").click()
        page.locator("#review-mode").click()
        page.get_by_role("button", name="Resolve").first.click()
        page.locator(".review-pin.resolved").wait_for()
        stored = page.evaluate("() => JSON.parse(localStorage.getItem('one4all-review:acme-orders-demo'))")
        assert stored["comments"][0]["resolved"] is True
        assert stored["comments"][0]["text"] == payload
        assert stored["comments"][1]["step_id"] == "step-orders"

        with page.expect_download() as download_info:
            page.locator("#review-download").click()
        download = download_info.value
        saved = tmp_path / "review.json"
        download.save_as(saved)
        data = json.loads(saved.read_text(encoding="utf-8"))
        assert data["course_id"] == "acme-orders-demo"
        assert len(data["comments"]) == 2
    finally:
        page.close()
        site.stop()


def test_review_import_restores_comments_from_file(tmp_path, browser):
    package = _preview(tmp_path)
    review = tmp_path / "returned-review.json"
    review.write_text(json.dumps({
        "version": 1,
        "course_id": "acme-orders-demo",
        "comments": [{
            "id": "imported-1",
            "author": "Lee",
            "text": "Imported note",
            "created": "2026-12-26T01:00:00Z",
            "resolved": False,
            "block_id": "block-intro",
            "x": 0.1,
            "y": 0.1,
        }],
    }), encoding="utf-8")
    site = StaticSite(package).start()
    page = browser.new_page()
    try:
        page.goto(site.base + "/index.html")
        page.locator("#review-import").set_input_files(review)
        page.get_by_text("Lee: Imported note").wait_for()
        page.locator(".review-pin").wait_for()
    finally:
        page.close()
        site.stop()
