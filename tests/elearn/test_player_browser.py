"""Headless browser tests for the web player, SCORM harness, cmi5 mock LMS, and axe."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import threading
import zipfile
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

import elearn_support  # noqa: F401
from cmi5_lms import Cmi5Lms
from elearn.export import export_cmi5, export_scorm12, export_scorm2004, export_web
from elearn_support import DEMO_COURSE

VENDOR = Path(__file__).resolve().parent / "vendor"
HARNESS = Path(__file__).resolve().parent / "harness_scorm.html"
ARTIFACTS = Path(os.environ.get("ELEARN_ARTIFACT_DIR") or tempfile.gettempdir()) / "elearn-artifacts"


def _unzip(zip_path: Path, dest: Path) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(dest)
    return dest


class StaticSite:
    def __init__(self, root: Path):
        self.root = Path(root)

        class Handler(SimpleHTTPRequestHandler):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, directory=str(root), **kwargs)

            def log_message(self, format, *args):  # noqa: A003
                return

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    @property
    def base(self) -> str:
        host, port = self.httpd.server_address
        return f"http://{host}:{port}"

    def start(self) -> "StaticSite":
        self.thread.start()
        return self

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture(scope="module")
def browser():
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        yield browser
        browser.close()


def _open_lesson(page, title: str) -> None:
    page.get_by_role("button", name=title).click()
    page.get_by_role("heading", name=title).wait_for()


def _kb(root):
    return root.page.keyboard if hasattr(root, "page") else root.keyboard


def _complete_sim_keyboard(root, mode: str, wrong_first: bool = False) -> None:
    keyboard = _kb(root)
    root.locator(f"#mode-{mode}").focus()
    keyboard.press("Enter")
    steps = 6
    for index in range(steps):
        if mode == "show":
            root.locator("#sim-continue").wait_for()
            root.locator("#sim-continue").focus()
            keyboard.press("Enter")
            continue
        if index == 2:
            root.locator("#sim-type-input").wait_for()
            if wrong_first and mode == "try":
                root.locator("#sim-type-input").fill("Wrong Name")
                keyboard.press("Enter")
                root.locator("#sim-hint").wait_for()
            root.locator("#sim-type-input").fill("Jordan Hale")
            keyboard.press("Enter")
        else:
            root.locator("#sim-hotspot").wait_for()
            root.locator("#sim-hotspot").focus()
            keyboard.press("Enter")
    root.locator("#sim-results").wait_for()


def _complete_quiz(root) -> None:
    keyboard = _kb(root)
    _open_lesson(root, "Knowledge check")
    root.locator("input[name='q-start'][value='q-start-a']").check()
    root.locator("input[name='q-save'][value='q-save-a']").check()
    root.locator("input[name='q-save'][value='q-save-b']").check()
    root.locator("#quiz-submit").focus()
    keyboard.press("Enter")
    root.locator("#quiz-score").wait_for()


def _finish_course(root) -> None:
    _complete_quiz(root)
    _open_lesson(root, "Create an order")
    _complete_sim_keyboard(root, "test")
    root.locator("#status-pill").wait_for()


def _run_axe(page) -> list[dict]:
    page.add_script_tag(path=str(VENDOR / "axe.min.js"))
    results = page.evaluate("async () => await axe.run()")
    return [
        v for v in results["violations"]
        if v.get("impact") in ("serious", "critical")
    ]


def test_web_player_keyboard_sim_and_axe(tmp_path, browser):
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    package = _unzip(Path(export_web(DEMO_COURSE, tmp_path / "web.zip")), tmp_path / "web")
    site = StaticSite(package).start()
    page = browser.new_page(viewport={"width": 1280, "height": 800})
    try:
        page.goto(site.base + "/index.html")
        page.get_by_role("heading", name="Acme Orders Basics").wait_for()
        page.screenshot(path=str(ARTIFACTS / "elearn_lesson_view.png"), full_page=True)

        _open_lesson(page, "Create an order")
        _complete_sim_keyboard(page, "show")
        page.get_by_text("Simulation complete").wait_for()

        page.get_by_role("button", name="Choose another mode").click()
        _complete_sim_keyboard(page, "try", wrong_first=True)
        # Re-run Try Me miss path for the hint screenshot.
        page.get_by_role("button", name="Choose another mode").click()
        page.locator("#mode-try").focus()
        page.keyboard.press("Enter")
        page.locator("#sim-hotspot").wait_for()
        page.locator("#sim-hotspot").focus()
        page.keyboard.press("Enter")
        page.locator("#sim-hotspot").wait_for()
        page.locator("#sim-hotspot").focus()
        page.keyboard.press("Enter")
        page.locator("#sim-type-input").wait_for()
        page.locator("#sim-type-input").fill("Nope")
        page.keyboard.press("Enter")
        page.locator("#sim-hint").wait_for()
        page.screenshot(path=str(ARTIFACTS / "elearn_try_me_hint.png"), full_page=True)
        page.locator("#sim-type-input").fill("J. Hale")
        page.keyboard.press("Enter")
        for _ in range(3):
            page.locator("#sim-hotspot").wait_for()
            page.locator("#sim-hotspot").focus()
            page.keyboard.press("Enter")
        page.locator("#sim-results").wait_for()

        page.get_by_role("button", name="Choose another mode").click()
        _complete_sim_keyboard(page, "test")
        page.get_by_role("heading", name="Test Me results").wait_for()
        page.screenshot(path=str(ARTIFACTS / "elearn_test_me_results.png"), full_page=True)

        _open_lesson(page, "Welcome")
        serious = _run_axe(page)
        assert serious == [], json.dumps(serious, indent=2)
        _open_lesson(page, "Create an order")
        page.locator("#mode-try").focus()
        page.keyboard.press("Enter")
        page.locator("#sim-hotspot").wait_for()
        serious = _run_axe(page)
        assert serious == [], json.dumps(serious, indent=2)
    finally:
        page.close()
        site.stop()


def _serve_scorm(tmp_path, version: str) -> tuple[StaticSite, Path]:
    exporter = export_scorm12 if version == "12" else export_scorm2004
    package = _unzip(Path(exporter(DEMO_COURSE, tmp_path / f"scorm{version}.zip")), tmp_path / f"scorm{version}")
    vendor = package / "vendor"
    vendor.mkdir()
    shutil.copy2(VENDOR / "scorm12.min.js", vendor / "scorm12.js")
    shutil.copy2(VENDOR / "scorm2004.min.js", vendor / "scorm2004.js")
    shutil.copy2(HARNESS, package / "harness.html")
    return StaticSite(package).start(), package


def _assert_scorm_progress(page, version: str) -> None:
    if version == "12":
        status = page.evaluate("() => window.API.cmi.core.lesson_status")
        score = page.evaluate("() => window.API.cmi.core.score.raw")
        suspend = page.evaluate("() => window.API.cmi.suspend_data")
        calls = page.evaluate("() => window.__scormCalls.map(c => c.name)")
        assert "LMSInitialize" in calls
        assert "LMSSetValue" in calls
        assert status in ("passed", "completed", "failed")
        assert str(score) != ""
        assert suspend
        assert len(suspend) <= 4096
    else:
        completion = page.evaluate("() => window.API_1484_11.cmi.completion_status")
        success = page.evaluate("() => window.API_1484_11.cmi.success_status")
        suspend = page.evaluate("() => window.API_1484_11.cmi.suspend_data")
        calls = page.evaluate("() => window.__scormCalls.map(c => c.name)")
        assert "Initialize" in calls
        assert "SetValue" in calls
        assert completion == "completed"
        assert success in ("passed", "failed")
        assert suspend


@pytest.mark.parametrize("version", ["12", "2004"])
def test_scorm_packages_in_scorm_again_harness(tmp_path, browser, version):
    site, _package = _serve_scorm(tmp_path, version)
    page = browser.new_page(viewport={"width": 1280, "height": 800})
    try:
        page.goto(site.base + f"/harness.html?v={version}")
        frame = page.frame_locator("#sco")
        frame.get_by_role("heading", name="Acme Orders Basics").wait_for()
        # Drive the SCO from the parent page through the iframe document.
        sco = next(frame for frame in page.frames if frame.url.endswith("index.html"))
        _complete_quiz(sco)
        _open_lesson(sco, "Create an order")
        _complete_sim_keyboard(sco, "test")
        sco.locator("#status-pill").wait_for()
        _assert_scorm_progress(page, version)
    finally:
        page.close()
        site.stop()


def test_cmi5_launch_and_step_statements(tmp_path, browser):
    package = _unzip(Path(export_cmi5(DEMO_COURSE, tmp_path / "cmi5.zip")), tmp_path / "cmi5")
    lms = Cmi5Lms(package).start()
    page = browser.new_page(viewport={"width": 1280, "height": 800})
    try:
        page.goto(lms.launch_url())
        page.get_by_role("heading", name="Acme Orders Basics").wait_for()
        _finish_course(page)
        verbs = []
        for _ in range(30):
            verbs = [stmt["verb"]["id"].rsplit("/", 1)[-1] for stmt in lms.store.statements]
            if "completed" in verbs and ("passed" in verbs or "failed" in verbs):
                break
            page.wait_for_timeout(100)
        assert verbs[0] == "initialized"
        assert "completed" in verbs
        assert "passed" in verbs or "failed" in verbs
        page.goto("about:blank")
        for _ in range(30):
            verbs = [stmt["verb"]["id"].rsplit("/", 1)[-1] for stmt in lms.store.statements]
            if verbs and verbs[-1] == "terminated":
                break
            page.wait_for_timeout(100)
        assert verbs[-1] == "terminated"
        answered = [stmt for stmt in lms.store.statements if stmt["verb"]["id"].endswith("/answered")]
        assert answered, "expected step-level and quiz interaction statements"
        step_answered = [
            stmt for stmt in answered
            if "/interactions/sim-create-order/" in stmt["object"]["id"]
        ]
        assert len(step_answered) >= 6
        for stmt in step_answered:
            cats = stmt.get("context", {}).get("contextActivities", {}).get("category") or []
            cat_ids = [item.get("id") for item in cats]
            assert "https://w3id.org/xapi/cmi5/context/categories/cmi5" not in cat_ids
            assert "result" in stmt
            assert "success" in stmt["result"]
            assert "response" in stmt["result"]
            assert "duration" in stmt["result"]
        quiz_answered = [
            stmt for stmt in answered
            if "/interactions/block-quiz/" in stmt["object"]["id"]
        ]
        assert quiz_answered
        initialized = lms.store.statements[0]
        cats = initialized["context"]["contextActivities"]["category"]
        assert any(item["id"] == "https://w3id.org/xapi/cmi5/context/categories/cmi5" for item in cats)
    finally:
        page.close()
        lms.stop()
