"""Regression tests for PR #4 adversarial review findings.

Each test is the review repro turned into an assertion. Fixtures stay on the
fictional Acme Orders desk; no live hooks run unless a finding needs them.
"""

from __future__ import annotations

import os
import sys
import tempfile
import threading
import time
import types
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from PIL import Image, ImageDraw

from elearn.model import (
    Block,
    Course,
    Lesson,
    Rect,
    SimMask,
    SimStep,
    effective_masks,
    load_course,
    validate_course,
)
from one4all.recorder.coords import GrabGeometry, MonitorRegion, click_to_image_pixels
from one4all.recorder.engine import RecorderEngine, RecorderUnsupported, replace_screenshot
from one4all.recorder.fingerprint import dhash_hex, hamming_distance
from one4all.recorder.hooks import PynputHooks, _normalize_pynput_key
from one4all.recorder.metadata import load_capture_metadata, load_step_metadata
from one4all.recorder.platform import recording_support
from one4all.recorder.preview import open_course_preview
from one4all.recorder.project import write_sim_course
from one4all.recorder.screenshot import MssGrabber
from one4all.recorder.session import RecordingSession, SessionConfig
from test_recorder import FakeGrabber, FakeProbe, FakeShot


def _session(tmp_path: Path, grabber=None, overlay=None, **kwargs) -> RecordingSession:
    media = tmp_path / "media"
    media.mkdir(parents=True, exist_ok=True)
    config = SessionConfig(media_dir=media, hotspot_w=64, hotspot_h=40, **kwargs)
    return RecordingSession(grabber or FakeGrabber(), config, overlay=overlay, probe=FakeProbe())


def test_first_click_from_hook_thread_updates_step_count_and_keeps_recording(qapp, tmp_path):
    """The first live click updates the floating counter on the Qt thread and keeps recording."""
    from one4all.recorder.control import RecordingControl, ThreadSafeOverlay

    ctrl = RecordingControl()
    ctrl.move(400, 400)
    ctrl.show_recording()
    qapp.processEvents()
    overlay = ThreadSafeOverlay(ctrl)
    engine = RecorderEngine(
        grabber=FakeGrabber(),
        media_dir=tmp_path / "media",
        overlay=overlay,
        start_hooks=False,
    )
    engine.start()
    result = {}

    def worker():
        try:
            engine.session.handle_mouse_down(40, 40, button="left")
            engine.session.handle_mouse_down(80, 90, button="right")
            result["error"] = None
        except Exception as exc:
            result["error"] = exc
        from one4all.qt import QTimer
        QTimer.singleShot(0, qapp.quit)

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    from one4all.qt import QTimer
    QTimer.singleShot(3000, qapp.quit)
    qapp.exec()
    thread.join(timeout=2)
    qapp.processEvents()
    assert result.get("error") is None
    assert engine.session.stopped is False
    assert [step.action for step in engine.session.steps] == ["click", "right_click"]
    assert ctrl.count_label.text() == "2 steps"
    engine.stop()
    ctrl.close_control()


def test_overlay_hide_from_hook_thread_is_prompt_and_hides_control(qapp):
    from one4all.qt import QTimer
    from one4all.recorder.control import RecordingControl, ThreadSafeOverlay

    ctrl = RecordingControl()
    ctrl.show_recording()
    qapp.processEvents()
    overlay = ThreadSafeOverlay(ctrl)
    result = {}

    def worker():
        t0 = time.monotonic()
        overlay.hide_for_capture()
        t1 = time.monotonic()
        result["elapsed_s"] = t1 - t0
        result["visible_during_grab"] = overlay.visible
        result["qt_isVisible_during_grab"] = ctrl.isVisible()
        QTimer.singleShot(0, qapp.quit)

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    QTimer.singleShot(3000, qapp.quit)
    qapp.exec()
    thread.join(timeout=2)
    assert result["elapsed_s"] < 1.0
    assert result["visible_during_grab"] is False
    assert result["qt_isVisible_during_grab"] is False
    ctrl.close_control()


def test_main_window_close_stops_recorder_hooks_poll_and_control(qapp, data_dir):
    from one4all.config import Settings
    from one4all.library import Library
    from one4all.main_window import MainWindow
    from one4all.recorder.control import RecordingControl

    hooks = MagicMock()
    window = MainWindow(Library(), Settings())
    ctrl = RecordingControl()
    ctrl.show_recording()
    engine = RecorderEngine(media_dir=data_dir / "media", hooks=hooks, start_hooks=True, grabber=FakeGrabber())
    engine.start()
    window._recorder = engine
    window._record_control = ctrl
    window._record_poll.start()
    window.close()
    qapp.processEvents()
    assert hooks.stop.called
    assert engine.hooks_started is False
    assert engine.session.stopped is True
    assert ctrl.visible is False
    assert ctrl.isVisible() is False
    assert window._record_poll.isActive() is False


def test_stop_while_paused_does_not_grab_and_pause_splits_typing(tmp_path):
    grabber = FakeGrabber()
    session = _session(tmp_path, grabber=grabber)
    session.start()
    session.handle_mouse_down(50, 50, timestamp=1.0)
    for ch in "alice":
        session.handle_key(ch, char=ch)
    session.handle_key("f8", modifiers=("ctrl", "shift"))
    assert session.paused
    grabs_before_stop = grabber.grabs
    session.handle_key("f9", modifiers=("ctrl", "shift"))
    assert grabber.grabs == grabs_before_stop
    assert [step.action for step in session.steps] == ["click", "type"]
    assert session.steps[1].accepted_answers == ["alice"]

    session = _session(tmp_path / "b")
    session.start()
    session.handle_mouse_down(50, 50, timestamp=1.0)
    for ch in "alice":
        session.handle_key(ch, char=ch)
    session.handle_key("f8", modifiers=("ctrl", "shift"))
    for ch in "SECRET":
        session.handle_key(ch, char=ch)
    session.handle_key("f8", modifiers=("ctrl", "shift"))
    for ch in "bob":
        session.handle_key(ch, char=ch)
    session.handle_mouse_down(200, 200, timestamp=3.0)
    session.stop()
    answers = [step.accepted_answers for step in session.steps if step.action == "type"]
    assert answers == [["alice"], ["bob"]]
    assert ["alicebob"] not in answers
    assert all("SECRET" not in "".join(item) for item in answers)


def test_rerecord_does_not_overwrite_untouched_step_media(tmp_path):
    course_dir = tmp_path / "course"
    media_dir = course_dir / "media"
    first = FakeGrabber()
    first.colors = ["#ff0000", "#00ff00", "#0000ff"]
    session = RecordingSession(first, SessionConfig(media_dir=media_dir), probe=FakeProbe())
    session.start()
    session.handle_mouse_down(10, 10, timestamp=1.0)
    session.handle_mouse_down(20, 20, timestamp=2.0)
    session.handle_mouse_down(30, 30, timestamp=3.0)
    session.stop()
    write_sim_course(course_dir, session, course_id="c1", title="Acme Orders")
    course = load_course(course_dir)
    sim = course.find_sim("sim-recorded")
    step1_before = Image.open(course_dir / sim.steps[0].screenshot).getpixel((0, 0))
    step1_id = sim.steps[0].id
    step1_shot = sim.steps[0].screenshot
    step3_id = sim.steps[2].id

    second = FakeGrabber()
    second.colors = ["#ffff00"]
    engine = RecorderEngine(grabber=second, media_dir=media_dir)
    engine.record_into(sim, step3_id, step3_id, course=course)
    engine.session.handle_mouse_down(99, 99, timestamp=10.0)
    engine.stop()
    step1_after = Image.open(course_dir / step1_shot).getpixel((0, 0))
    meta1 = load_capture_metadata(course_dir / step1_shot)
    assert step1_before == (255, 0, 0)
    assert step1_after == (255, 0, 0)
    assert meta1["step_id"] == step1_id
    assert sim.steps[0].screenshot == step1_shot


def test_replace_screenshot_rejects_traversal_and_missing_step_before_write(tmp_path):
    media_dir = tmp_path / "course" / "media"
    media_dir.mkdir(parents=True)
    step = SimStep(id="s1", screenshot="media/s1.png", hotspot=Rect(10, 10, 40, 40), action="click")
    sim = Block(id="sim1", type="sim", steps=[step])
    course = Course(id="c1", title="T", lessons=[Lesson(id="l1", title="L", blocks=[sim])])

    with pytest.raises(Exception):
        replace_screenshot(
            course, sim, "s1", media_dir=media_dir, grabber=FakeGrabber(), filename="../../escaped.png"
        )
    assert not (tmp_path / "escaped.png").is_file()
    assert not (tmp_path / "escaped.json").is_file()
    assert step.screenshot == "media/s1.png"
    assert validate_course(course) == []

    orphan_dir = tmp_path / "orphan_media"
    with pytest.raises(KeyError):
        replace_screenshot(course, sim, "does-not-exist", media_dir=orphan_dir, grabber=FakeGrabber())
    written = list(orphan_dir.iterdir()) if orphan_dir.exists() else []
    assert written == []


def test_dpi_scale_mixed_monitors_and_uia_snap_use_image_pixels(tmp_path):
    class FakeRaw:
        def __init__(self, w, h):
            self.size = (w, h)
            self.bgra = b"\x00\x00\x00\xff" * (w * h)

    class FakeSct:
        monitors = [
            {"left": 0, "top": 0, "width": 1280, "height": 720},
            {"left": 0, "top": 0, "width": 1280, "height": 720},
        ]

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return None

        def grab(self, mon):
            return FakeRaw(1920, 1080)

    fake_mss = types.SimpleNamespace(mss=lambda: FakeSct())
    with patch.dict(sys.modules, {"mss": fake_mss}):
        shot = MssGrabber().grab()
        assert click_to_image_pixels(640, 360, shot.geometry) == (960, 540)

    mixed = GrabGeometry(
        origin_x=-1920,
        origin_y=0,
        width=4800,
        height=1620,
        scale=1.0,
        monitors=(
            MonitorRegion(left=-1920, top=0, width=1920, height=1080, scale=1.5, image_x=0, image_y=0),
            MonitorRegion(left=0, top=0, width=1920, height=1080, scale=1.0, image_x=2880, image_y=0),
        ),
    )
    assert click_to_image_pixels(-960, 540, mixed) == (1440, 810)
    assert click_to_image_pixels(960, 540, mixed) == (3840, 540)

    fake_rect = types.SimpleNamespace(left=-1800, top=100, right=-1650, bottom=140)
    fake_elem = types.SimpleNamespace(BoundingRectangle=fake_rect)
    fake_uia = types.SimpleNamespace(ControlFromPoint=lambda x, y: fake_elem)
    geom = GrabGeometry(origin_x=-1920, origin_y=0, width=3840, height=1080, scale=1.0)
    session = RecordingSession(
        FakeGrabber(geometry=geom),
        SessionConfig(media_dir=tmp_path / "media", snap_to_uia=True),
        probe=FakeProbe(),
    )
    session.start()
    with patch("one4all.recorder.uia.sys.platform", "win32"), patch.dict(sys.modules, {"uiautomation": fake_uia}):
        session.handle_mouse_down(-1725, 120, button="left", timestamp=1.0)
    session.stop()
    hotspot = session.steps[0].hotspot
    assert hotspot.x == 120.0
    assert hotspot.x >= 0


def test_stop_hotkey_stops_hooks_and_hook_failures_are_contained(tmp_path):
    hooks = MagicMock()
    engine = RecorderEngine(grabber=FakeGrabber(), media_dir=tmp_path / "media", hooks=hooks, start_hooks=True)
    engine.start()
    engine.session.handle_key("f9", modifiers=("ctrl", "shift"))
    assert engine.session.stopped is True
    assert engine.hooks_started is False
    assert hooks.stop.called

    mouse_l = MagicMock()
    kb_l = MagicMock()
    kb_l.start.side_effect = RuntimeError("kb hook failed")
    mouse_mod = MagicMock()
    kb_mod = MagicMock()
    mouse_mod.Listener.return_value = mouse_l
    kb_mod.Listener.return_value = kb_l
    hooks_obj = PynputHooks(on_mouse_down=lambda *a: None, on_key=lambda *a: None)
    with patch("one4all.recorder.hooks._import_pynput", return_value=(mouse_mod, kb_mod)):
        with pytest.raises(RuntimeError, match="kb hook failed"):
            hooks_obj.start()
    assert mouse_l.start.called
    assert mouse_l.stop.called

    mouse_l2 = MagicMock()
    mouse_l2.stop.side_effect = RuntimeError("mouse stop failed")
    kb_l2 = MagicMock()
    hooks_obj2 = PynputHooks(on_mouse_down=lambda *a: None, on_key=lambda *a: None)
    hooks_obj2._mouse = mouse_l2
    hooks_obj2._keyboard = kb_l2
    hooks_obj2.stop()
    assert kb_l2.stop.called
    assert hooks_obj2._keyboard is None

    class CallbackHooks:
        def __init__(self, on_mouse_down, on_key, on_error=None):
            self.on_mouse_down = on_mouse_down
            self.on_key = on_key
            self._on_error = on_error
            self.stopped = False

        def start(self):
            try:
                self.on_mouse_down(10, 20, "left")
            except Exception:
                if self._on_error:
                    self._on_error()

        def stop(self):
            self.stopped = True

    class FlakyGrabber:
        def grab(self):
            raise OSError("transient grab error")

    engine = RecorderEngine(grabber=FlakyGrabber(), media_dir=tmp_path / "flaky", start_hooks=True)
    hooks = CallbackHooks(
        on_mouse_down=lambda x, y, button: engine.session.handle_mouse_down(x, y, button=button),
        on_key=lambda key, char, modifiers: engine.session.handle_key(key, char=char, modifiers=modifiers),
        on_error=engine._on_hook_error,
    )
    engine.hooks = hooks
    engine.start()
    assert engine.session.stopped is False
    assert engine.hooks_started is True
    assert hooks.stopped is False
    for _ in range(engine.hook_error_limit - 2):
        engine._on_hook_error(OSError("transient grab error"))
    assert engine.session.stopped is False
    engine._on_hook_error(OSError("transient grab error"))
    assert engine.session.stopped is True
    assert engine.stopped_for_hook_errors is True
    assert engine.hooks_started is False
    assert hooks.stopped is True
    engine.stop()


def test_clicks_on_recording_control_are_not_recorded(qapp, tmp_path):
    from one4all.recorder.control import RecordingControl, ThreadSafeOverlay

    ctrl = RecordingControl()
    ctrl.move(100, 100)
    ctrl.show_recording()
    qapp.processEvents()
    overlay = ThreadSafeOverlay(ctrl)
    session = RecordingSession(
        FakeGrabber(overlay=overlay),
        SessionConfig(media_dir=tmp_path / "media"),
        overlay=overlay,
        probe=FakeProbe(),
    )
    ctrl.bind(on_pause=session.toggle_pause, on_stop=session.stop)
    session.start()
    stop_center = ctrl.stop_btn.mapToGlobal(ctrl.stop_btn.rect().center())
    session.handle_mouse_down(stop_center.x(), stop_center.y(), button="left", timestamp=1.0)
    ctrl.stop_btn.click()
    qapp.processEvents()
    assert session.steps == []
    ctrl.close_control()


def test_keyboard_labels_shift_combos_and_editing_keys(tmp_path):
    class FakeKeyCode:
        def __init__(self, char=None, vk=None):
            self.char = char
            self.vk = vk

    class FakeKey:
        def __init__(self, name):
            self.name = name

    session = _session(tmp_path)
    session.start()
    tok1, ch1, mods1 = _normalize_pynput_key(FakeKeyCode(char="\x16"), {"ctrl"})
    session.handle_key(tok1, char=ch1, modifiers=mods1, timestamp=1.0)
    tok2, ch2, mods2 = _normalize_pynput_key(FakeKeyCode(vk=86), {"ctrl"})
    session.handle_key(tok2, char=ch2, modifiers=mods2, timestamp=1.1)
    tok3, ch3, mods3 = _normalize_pynput_key(FakeKey(name="tab"), {"shift"})
    session.handle_key(tok3, char=ch3, modifiers=mods3, timestamp=1.2)
    tok4, ch4, mods4 = _normalize_pynput_key(FakeKey(name="enter"), {"shift"})
    session.handle_key(tok4, char=ch4, modifiers=mods4, timestamp=1.3)
    session.stop()
    assert [step.key for step in session.steps] == ["Ctrl+V", "Ctrl+V", "Shift+Tab", "Shift+Enter"]

    session = _session(tmp_path / "edit")
    session.start()
    for ch in "hello world":
        session.handle_key(ch, char=ch)
    session.handle_key("backspace", char=None, modifiers=("ctrl",))
    session.handle_key("enter", char=None)
    for ch in "ac":
        session.handle_key(ch, char=ch)
    session.handle_key("left", char=None)
    session.handle_key("b", char="b")
    session.handle_key("enter", char=None)
    session.stop()
    recorded = [(step.action, step.accepted_answers, step.key) for step in session.steps]
    assert ("type", ["hello worl"], "") not in recorded
    assert ("type", ["acb"], "") not in recorded
    keys = [step.key for step in session.steps if step.action == "key"]
    assert "Ctrl+Backspace" in keys
    assert "Left" in keys


def test_type_step_sidecar_is_not_overwritten_by_following_click(tmp_path):
    session = _session(tmp_path)
    session.start()
    session.handle_mouse_down(50, 50, timestamp=1.0)
    for ch in "hello":
        session.handle_key(ch, char=ch)
    session.handle_mouse_down(200, 200, timestamp=2.0)
    session.stop()
    type_step, click2 = session.steps[1], session.steps[2]
    assert type_step.screenshot == click2.screenshot
    type_meta = load_step_metadata(tmp_path / type_step.screenshot, type_step.id)
    click_meta = load_step_metadata(tmp_path / click2.screenshot, click2.id)
    assert type_meta["step_id"] == type_step.id
    assert click_meta["step_id"] == click2.id


def test_replace_screenshot_hashes_effective_masks_and_rejects_stale_masks(tmp_path):
    class ImgGrabber:
        def __init__(self, img):
            self.img = img

        def grab(self):
            shot = FakeShot(self.img.width, self.img.height, "#000000", GrabGeometry(0, 0, self.img.width, self.img.height))
            shot.image = self.img
            return shot

    media_dir = tmp_path / "media"
    step = SimStep(id="s1", screenshot="media/s1.png", hotspot=Rect(10, 10, 40, 40), action="click")
    sim = Block(id="sim1", type="sim", steps=[step], masks=[SimMask(id="m1", x=0, y=0, w=200, h=100, style="blur")])
    course = Course(id="c1", title="T", lessons=[Lesson(id="l1", title="L", blocks=[sim])])
    img_a = Image.new("RGB", (320, 200), "#f4f7fb")
    ImageDraw.Draw(img_a).rectangle((0, 0, 200, 100), fill="#000000")
    img_b = Image.new("RGB", (320, 200), "#f4f7fb")
    ImageDraw.Draw(img_b).rectangle((0, 0, 200, 100), fill="#ffffff")
    replace_screenshot(course, sim, "s1", media_dir=media_dir, grabber=ImgGrabber(img_a), filename="a.png")
    replace_screenshot(course, sim, "s1", media_dir=media_dir, grabber=ImgGrabber(img_b), filename="b.png")
    da = load_capture_metadata(media_dir / "a.png")["dhash"]
    db = load_capture_metadata(media_dir / "b.png")["dhash"]
    assert hamming_distance(da, db) == 0
    assert hamming_distance(dhash_hex(img_a, masks=sim.masks), dhash_hex(img_b, masks=sim.masks)) == 0

    sim_bad = Block(
        id="sim-bad",
        type="sim",
        steps=[SimStep(id="s1", screenshot="media/1.png", hotspot=Rect(0, 0, 10, 10), action="click")],
        masks=[SimMask(id="m-stale", x=0, y=0, w=50, h=50, from_step="removed-step", to_step="s1")],
    )
    course_bad = Course(id="c-bad", title="T", lessons=[Lesson(id="l1", title="L", blocks=[sim_bad])])
    with pytest.raises(Exception):
        replace_screenshot(course_bad, sim_bad, "s1", media_dir=tmp_path / "bad_media", grabber=FakeGrabber())
    # Stale ranges must not crash mask lookup.
    effective_masks(sim_bad, sim_bad.steps[0])


def test_recording_support_requires_display_and_failed_start_leaves_session_stopped(tmp_path, monkeypatch):
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.delenv("XDG_SESSION_TYPE", raising=False)
    if sys.platform.startswith("linux"):
        support = recording_support()
        assert support.supported is False
        engine = RecorderEngine(media_dir=tmp_path / "media", start_hooks=True, grabber=FakeGrabber())
        with pytest.raises(RecorderUnsupported):
            engine.start()
        assert engine.session.stopped is True
        assert engine.hooks_started is False


def test_preview_stays_inside_course_folder(tmp_path):
    session = RecordingSession(FakeGrabber(), SessionConfig(media_dir=tmp_path / "rec"), probe=FakeProbe())
    session.start()
    session.handle_mouse_down(40, 50, timestamp=1.0)
    for ch in "practice-input":
        session.handle_key(ch, char=ch)
    session.handle_mouse_down(80, 90, timestamp=2.0)
    session.stop()
    course_dir = write_sim_course(tmp_path / "course", session, course_id="c1", title="Acme Orders")
    with patch("webbrowser.open", return_value=True):
        index = open_course_preview(course_dir)
    assert str(index).startswith(str(course_dir))
    assert "practice-input" in (index.parent / "course-data.js").read_text(encoding="utf-8")


def test_double_click_does_not_span_pause(tmp_path):
    session = _session(tmp_path)
    session.start()
    session.handle_mouse_down(100, 100, timestamp=1.0)
    session.pause()
    session.resume()
    session.handle_mouse_down(100, 100, timestamp=1.2)
    session.stop()
    assert [step.action for step in session.steps] == ["click", "click"]


def test_empty_record_into_leaves_sim_unchanged_and_failed_start_cleans_dirs(qapp, tmp_path):
    from one4all.config import Settings
    from one4all.library import Library
    from one4all.main_window import MainWindow
    from one4all.qt import QMessageBox
    from one4all.recorder.platform import RecordingSupport

    sim = Block(
        id="sim1",
        type="sim",
        steps=[SimStep(id="s1", screenshot="media/1.png", hotspot=Rect(0, 0, 10, 10), action="click")],
    )
    course = Course(id="c1", title="T", lessons=[Lesson(id="l1", title="L", blocks=[sim])])
    engine = RecorderEngine(grabber=FakeGrabber(), media_dir=tmp_path / "media")
    engine.record_into(sim, "s1", "s1", course=course)
    engine.stop()
    assert [step.id for step in sim.steps] == ["s1"]

    with patch("one4all.main_window.data_dir", return_value=tmp_path, create=True), patch(
        "one4all.config.data_dir", return_value=tmp_path
    ):
        window = MainWindow(Library(), Settings())
        with patch("one4all.recorder.platform.recording_support", return_value=RecordingSupport(True, "x11", "ok")), patch.object(
            QMessageBox, "question", return_value=QMessageBox.StandardButton.Ok
        ), patch.object(QMessageBox, "warning"), patch(
            "one4all.recorder.engine.RecorderEngine.start", side_effect=RuntimeError("hook boom")
        ):
            window.record_simulation()
            leftovers = list((tmp_path / "courses").rglob("*")) if (tmp_path / "courses").exists() else []
            assert leftovers == []
        window.close()
