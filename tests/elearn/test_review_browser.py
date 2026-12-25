"""Browser regression tests for the 2026-12-24 adversarial review."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

import elearn_support  # noqa: F401
from cmi5_lms import Cmi5Lms
from elearn.export import export_web
from elearn_support import DEMO_COURSE
from test_player_browser import StaticSite, _finish_course, _unzip

HARNESS = Path(__file__).resolve().parent / "harness_scorm.html"
VENDOR = Path(__file__).resolve().parent / "vendor"


@pytest.fixture(scope="module")
def browser():
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        yield browser
        browser.close()


def _write_course(folder: Path, data: dict) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "course.json").write_text(json.dumps(data), encoding="utf-8")
    return folder


def _serve_web(tmp_path, course_dir):
    package = _unzip(Path(export_web(course_dir, tmp_path / "web.zip")), tmp_path / "web")
    return StaticSite(package).start()


def test_xss_does_not_run_on_render_or_search(tmp_path, browser):
    course = _write_course(tmp_path / "xss", {
        "schema_version": 1, "id": "xss-demo", "title": "XSS Demo",
        "lessons": [
            {"id": "l1", "title": "Lesson 1", "blocks": [
                {"id": "b1", "type": "text", "html": '<p>Welcome</p><img src=x onerror="window.__xss_render=1">'}
            ]},
            {"id": "l2", "title": "Lesson 2", "blocks": [
                {"id": "b2", "type": "text", "html": '<p>Secret needle</p><img src=x onerror="window.__xss_search=1">'}
            ]},
        ],
    })
    site = _serve_web(tmp_path, course)
    page = browser.new_page()
    try:
        page.goto(site.base + "/index.html")
        page.wait_for_timeout(300)
        assert page.evaluate("() => Boolean(window.__xss_render)") is False
        page.fill("#search-input", "needle")
        page.wait_for_timeout(300)
        assert page.evaluate("() => Boolean(window.__xss_search)") is False
    finally:
        page.close()
        site.stop()


def test_content_only_course_completes_after_visiting_all_lessons(tmp_path, browser):
    course = _write_course(tmp_path / "text", {
        "schema_version": 1, "id": "text-only", "title": "Text Only",
        "lessons": [
            {"id": "intro", "title": "Intro", "blocks": [{"id": "b1", "type": "text", "html": "<p>Hello</p>"}]},
            {"id": "finish", "title": "Finish", "blocks": [{"id": "b2", "type": "text", "html": "<p>Done</p>"}]},
        ],
    })
    site = _serve_web(tmp_path, course)
    page = browser.new_page()
    try:
        page.goto(site.base + "/index.html")
        page.get_by_role("button", name="Finish").click()
        page.locator("#status-pill").wait_for()
        assert "Completed" in page.locator("#status-pill").inner_text()
    finally:
        page.close()
        site.stop()


def test_quiz_then_ungraded_last_lesson_reports_scorm_completion(tmp_path, browser):
    course = _write_course(tmp_path / "quizwrap", {
        "schema_version": 1, "id": "quiz-wrap", "title": "Quiz Wrap", "pass_score": 80,
        "lessons": [
            {"id": "quiz-lesson", "title": "Quiz Lesson", "blocks": [{
                "id": "q1", "type": "quiz",
                "questions": [{
                    "id": "qq", "prompt": "Pick A", "kind": "single",
                    "options": [
                        {"id": "a", "text": "A", "correct": True},
                        {"id": "b", "text": "B", "correct": False},
                    ],
                }],
            }]},
            {"id": "wrap", "title": "Wrap Up", "blocks": [{"id": "t1", "type": "text", "html": "<p>Bye</p>"}]},
        ],
    })
    from elearn.export import export_scorm12
    package = _unzip(Path(export_scorm12(course, tmp_path / "scorm.zip")), tmp_path / "scorm")
    vendor = package / "vendor"
    vendor.mkdir()
    shutil.copy2(VENDOR / "scorm12.min.js", vendor / "scorm12.js")
    shutil.copy2(VENDOR / "scorm2004.min.js", vendor / "scorm2004.js")
    shutil.copy2(HARNESS, package / "harness.html")
    site = StaticSite(package).start()
    page = browser.new_page()
    try:
        page.goto(site.base + "/harness.html?v=12")
        sco = next(frame for frame in page.frames if frame.url.endswith("index.html"))
        sco.locator("input[value='a']").check()
        sco.locator("#quiz-submit").click()
        sco.get_by_role("button", name="Wrap Up").click()
        sco.locator("#status-pill").wait_for()
        status = page.evaluate("() => window.API.cmi.core.lesson_status")
        assert status in ("passed", "completed")
    finally:
        page.close()
        site.stop()


def test_test_me_click_outside_hotspot_is_a_miss(tmp_path, browser):
    package = _unzip(Path(export_web(DEMO_COURSE, tmp_path / "web.zip")), tmp_path / "web")
    site = StaticSite(package).start()
    page = browser.new_page(viewport={"width": 1280, "height": 800})
    try:
        page.get_by_role("button", name="Create an order")
        page.goto(site.base + "/index.html")
        page.get_by_role("button", name="Create an order").click()
        page.locator("#mode-test").click()
        page.locator(".sim-stage img").wait_for()
        box = page.locator(".sim-stage img").bounding_box()
        page.mouse.click(box["x"] + 5, box["y"] + 5)
        page.locator("#sim-caption").wait_for()
        page.wait_for_function("() => (document.getElementById('sim-caption') || {}).textContent.includes('Start a new order')")
        assert "Start a new order" in page.locator("#sim-caption").inner_text()
    finally:
        page.close()
        site.stop()


def test_suspend_data_never_emits_truncated_json(tmp_path, browser):
    package = _unzip(Path(export_web(DEMO_COURSE, tmp_path / "web.zip")), tmp_path / "web")
    site = StaticSite(package).start()
    page = browser.new_page()
    try:
        page.goto(site.base + "/index.html")
        result = page.evaluate(
            """() => {
              const quiz = {};
              for (let i = 0; i < 60; i++) {
                quiz['quiz-' + i] = {submitted: true, percent: 100, answers: {q: ['a','b','c','d']}};
              }
              const state = {lessonId: 'lesson-welcome', quiz, simResults: {sim: {finished: true, percent: 80}}, visited: ['a'], completed: true, passed: true, score: 90};
              const a = window.ElearnTracker.compactEncode(state, 4096);
              const visited = [];
              for (let i = 0; i < 250; i++) visited.push('lesson-module-chapter-' + String(i).padStart(4, '0'));
              const b = window.ElearnTracker.compactEncode({...state, visited, quiz: {}, simResults: {}}, 4096);
              const c = window.ElearnTracker.compactEncode(state, 64000);
              return {
                aLen: a.length, aOk: !!window.ElearnTracker.compactDecode(a),
                bLen: b.length, bOk: !!window.ElearnTracker.compactDecode(b),
                cLen: c.length, cOk: !!window.ElearnTracker.compactDecode(c)
              };
            }"""
        )
        assert result["aOk"] and result["aLen"] <= 4096
        assert result["bOk"] and result["bLen"] <= 4096
        assert result["cOk"]
    finally:
        page.close()
        site.stop()


def test_pass_score_zero_and_no_round_up(tmp_path, browser):
    course = _write_course(tmp_path / "pass0", {
        "schema_version": 1, "id": "pass0", "title": "Pass Zero", "pass_score": 0,
        "lessons": [{"id": "l1", "title": "L1", "blocks": [{
            "id": "q1", "type": "quiz",
            "questions": [
                {"id": "qqa", "prompt": "A", "kind": "single", "options": [
                    {"id": "a1", "text": "yes", "correct": True}, {"id": "a2", "text": "no"}
                ]},
                {"id": "qqb", "prompt": "B", "kind": "single", "options": [
                    {"id": "b1", "text": "yes", "correct": True}, {"id": "b2", "text": "no"}
                ]},
            ],
        }]}],
    })
    site = _serve_web(tmp_path, course)
    page = browser.new_page()
    try:
        page.goto(site.base + "/index.html")
        page.locator("input[name='qqa'][value='a1']").check()
        page.locator("input[name='qqb'][value='b2']").check()
        page.locator("#quiz-submit").click()
        page.locator("#quiz-score").wait_for()
        assert "passed" in page.locator("#quiz-score").inner_text()
        page.locator("#status-pill").wait_for()
        assert "Passed" in page.locator("#status-pill").inner_text()
    finally:
        page.close()
        site.stop()


def test_scorm12_score_is_not_rounded_up_to_mastery(tmp_path, browser):
    questions = []
    for i in range(49):
        questions.append({
            "id": f"q{i}",
            "prompt": f"Q{i}",
            "kind": "single",
            "options": [
                {"id": f"q{i}a", "text": "yes", "correct": True},
                {"id": f"q{i}b", "text": "no", "correct": False},
            ],
        })
    course = _write_course(tmp_path / "round", {
        "schema_version": 1, "id": "round-score", "title": "Round Score", "pass_score": 80,
        "lessons": [{"id": "l1", "title": "L1", "blocks": [{"id": "quiz", "type": "quiz", "questions": questions}]}],
    })
    from elearn.export import export_scorm12
    package = _unzip(Path(export_scorm12(course, tmp_path / "scorm.zip")), tmp_path / "scorm")
    vendor = package / "vendor"
    vendor.mkdir()
    shutil.copy2(VENDOR / "scorm12.min.js", vendor / "scorm12.js")
    shutil.copy2(VENDOR / "scorm2004.min.js", vendor / "scorm2004.js")
    shutil.copy2(HARNESS, package / "harness.html")
    site = StaticSite(package).start()
    page = browser.new_page()
    try:
        page.goto(site.base + "/harness.html?v=12")
        sco = next(frame for frame in page.frames if frame.url.endswith("index.html"))
        for i in range(49):
            value = f"q{i}a" if i < 39 else f"q{i}b"
            sco.locator(f"input[name='q{i}'][value='{value}']").check()
        sco.locator("#quiz-submit").click()
        sco.locator("#status-pill").wait_for()
        raw = page.evaluate("() => window.API.cmi.core.score.raw")
        status = page.evaluate("() => window.API.cmi.core.lesson_status")
        assert float(raw) < 80
        assert status == "failed"
    finally:
        page.close()
        site.stop()


def test_cmi5_move_on_completed_omits_passed(tmp_path, browser):
    package = _unzip(Path(export_web(DEMO_COURSE, tmp_path / "cmi5.zip")), tmp_path / "cmi5")
    # export_web is enough for the player; cmi5 launch params still work.
    lms = Cmi5Lms(package).start()
    lms.store.move_on = "Completed"
    lms.store.mastery_score = None
    page = browser.new_page()
    try:
        page.goto(lms.launch_url())
        page.get_by_role("heading", name="Acme Orders Basics").wait_for()
        _finish_course(page)
        verbs = []
        for _ in range(30):
            verbs = [stmt["verb"]["id"].rsplit("/", 1)[-1] for stmt in lms.store.statements]
            if "completed" in verbs:
                break
            page.wait_for_timeout(100)
        assert "completed" in verbs
        assert "passed" not in verbs
        assert "failed" not in verbs
    finally:
        page.close()
        lms.stop()


def test_cmi5_fetch_error_aborts_without_initialized(tmp_path, browser):
    package = _unzip(Path(export_web(DEMO_COURSE, tmp_path / "cmi5b.zip")), tmp_path / "cmi5b")
    lms = Cmi5Lms(package).start()
    lms.store.fetch_used = True
    page = browser.new_page()
    try:
        page.goto(lms.launch_url())
        page.wait_for_timeout(500)
        verbs = [stmt["verb"]["id"].rsplit("/", 1)[-1] for stmt in lms.store.statements]
        assert "initialized" not in verbs
        assert all(header != "Basic undefined" for _m, _p, header in lms.store.auth_headers)
    finally:
        page.close()
        lms.stop()
