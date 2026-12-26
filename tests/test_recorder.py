"""Click-recorder mapping, coordinates, splice, and capture exclusion.

Uses fake input events and fake screenshots. Real global hooks are never started.
Fixtures use the fictional Acme Orders desk app only.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from elearn.model import (
    Block,
    Course,
    Lesson,
    Mask,
    Rect,
    SimMask,
    SimStep,
    effective_masks,
    load_course,
    validate_course,
)
from one4all.recorder.coords import GrabGeometry, click_to_image_pixels, hotspot_around
from one4all.recorder.engine import RecorderEngine, replace_screenshot, splice_recorded_range
from one4all.recorder.fingerprint import dhash_hex, hamming_distance
from one4all.recorder.platform import recording_support
from one4all.recorder.project import write_sim_course
from one4all.recorder.session import RecordingSession, SessionConfig


class FakeShot:
    def __init__(self, width: int, height: int, color: str, geometry: GrabGeometry):
        self.width = width
        self.height = height
        self.color = color
        self.geometry = geometry
        self.image = Image.new("RGB", (width, height), color)

    def save(self, path: str | Path) -> Path:
        dest = Path(path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        self.image.save(dest)
        return dest


class FakeGrabber:
    def __init__(self, geometry: GrabGeometry | None = None, overlay=None):
        self.geometry = geometry or GrabGeometry(
            origin_x=0, origin_y=0, width=800, height=600, scale=1.0
        )
        self.overlay = overlay
        self.grabs = 0
        self.hidden_during_grab: list[bool] = []
        self.colors = ["#1f3b57", "#2d5277", "#3d6a94", "#4d82b1", "#5d9ace", "#6db2eb"]

    def grab(self) -> FakeShot:
        if self.overlay is not None:
            self.hidden_during_grab.append(not self.overlay.visible)
        color = self.colors[self.grabs % len(self.colors)]
        self.grabs += 1
        return FakeShot(self.geometry.width, self.geometry.height, color, self.geometry)


class FakeOverlay:
    def __init__(self):
        self.visible = True
        self.step_count = 0
        self.hide_calls = 0
        self.show_calls = 0

    def hide_for_capture(self) -> None:
        self.hide_calls += 1
        self.visible = False

    def restore_after_capture(self) -> None:
        self.show_calls += 1
        self.visible = True

    def set_step_count(self, count: int) -> None:
        self.step_count = count


class FakeProbe:
    def snapshot(self) -> dict:
        return {
            "window_title": "Acme Orders",
            "process_name": "acme-orders.exe",
            "window_rect": {"x": 40, "y": 20, "w": 960, "h": 600},
            "monitor_id": "monitor-1",
            "dpi_scale": 1.25,
        }


def _session(tmp_path: Path, grabber: FakeGrabber | None = None, overlay=None, probe=None, **kwargs) -> RecordingSession:
    media = tmp_path / "media"
    media.mkdir(parents=True, exist_ok=True)
    config = SessionConfig(media_dir=media, hotspot_w=64, hotspot_h=40, **kwargs)
    return RecordingSession(grabber or FakeGrabber(), config, overlay=overlay, probe=probe or FakeProbe())


def test_click_becomes_step_with_hotspot_on_click(tmp_path):
    session = _session(tmp_path)
    session.start()
    session.handle_mouse_down(120, 80, button="left", timestamp=1.0)
    session.stop()
    assert len(session.steps) == 1
    step = session.steps[0]
    assert step.action == "click"
    assert step.screenshot.startswith("media/")
    assert (tmp_path / step.screenshot).is_file()
    assert step.hotspot.x <= 120 <= step.hotspot.x + step.hotspot.w
    assert step.hotspot.y <= 80 <= step.hotspot.y + step.hotspot.h
    assert step.caption == ""
    assert step.hint == ""
    assert session.caption_suggestions[step.id] == "Click here"


def test_right_click_and_double_click_detection(tmp_path):
    session = _session(tmp_path)
    session.start()
    session.handle_mouse_down(40, 40, button="right", timestamp=1.0)
    session.handle_mouse_down(200, 90, button="left", timestamp=2.0)
    session.handle_mouse_down(202, 91, button="left", timestamp=2.2)
    session.stop()
    assert [step.action for step in session.steps] == ["right_click", "double_click"]
    assert session.caption_suggestions[session.steps[0].id] == "Right-click here"
    assert session.caption_suggestions[session.steps[1].id] == "Double-click here"


def test_typing_aggregates_into_one_type_step_on_next_screenshot(tmp_path):
    session = _session(tmp_path)
    session.start()
    session.handle_mouse_down(50, 50, button="left", timestamp=1.0)
    for index, char in enumerate("Blue Notebook"):
        session.handle_key(char, char=char, timestamp=1.1 + index * 0.05)
    session.handle_mouse_down(300, 200, button="left", timestamp=3.0)
    session.stop()
    actions = [step.action for step in session.steps]
    assert actions == ["click", "type", "click"]
    type_step = session.steps[1]
    assert type_step.accepted_answers == ["Blue Notebook"]
    assert session.caption_suggestions[type_step.id] == "Type Blue Notebook"
    # Type step is attached to the screenshot taken for the following click.
    assert type_step.screenshot == session.steps[2].screenshot
    assert type_step.screenshot != session.steps[0].screenshot


def test_enter_tab_and_shortcut_become_key_steps(tmp_path):
    session = _session(tmp_path)
    session.start()
    session.handle_key("enter", char=None, timestamp=1.0)
    session.handle_key("tab", char=None, timestamp=1.2)
    session.handle_key("s", char="s", modifiers=("ctrl",), timestamp=1.4)
    session.stop()
    assert [step.action for step in session.steps] == ["key", "key", "key"]
    assert [step.key for step in session.steps] == ["Enter", "Tab", "Ctrl+S"]
    assert session.caption_suggestions[session.steps[2].id] == "Press Ctrl+S"


def test_pause_ignores_input_and_stop_hotkeys_are_not_recorded(tmp_path):
    session = _session(tmp_path)
    session.start()
    session.handle_mouse_down(10, 10, button="left", timestamp=1.0)
    session.handle_key("f8", char=None, modifiers=("ctrl", "shift"), timestamp=1.1)
    assert session.paused
    session.handle_mouse_down(20, 20, button="left", timestamp=1.2)
    session.handle_key("a", char="a", timestamp=1.3)
    session.handle_key("f8", char=None, modifiers=("ctrl", "shift"), timestamp=1.4)
    assert not session.paused
    session.handle_mouse_down(30, 30, button="left", timestamp=1.5)
    session.handle_key("f9", char=None, modifiers=("ctrl", "shift"), timestamp=1.6)
    assert session.stopped
    assert [step.action for step in session.steps] == ["click", "click"]


def test_dpi_and_multi_monitor_click_math():
    # Secondary monitor sits left of the primary; virtual origin is negative.
    geometry = GrabGeometry(origin_x=-1920, origin_y=0, width=3840, height=1080, scale=1.0)
    x, y = click_to_image_pixels(-100, 50, geometry)
    assert (x, y) == (1820, 50)

    # 150% DPI: logical click, physical screenshot.
    scaled = GrabGeometry(origin_x=0, origin_y=0, width=1920, height=1080, scale=1.5)
    x, y = click_to_image_pixels(100, 80, scaled)
    assert (x, y) == (150, 120)

    # Active-monitor grab with a non-zero origin and mixed DPI.
    monitor = GrabGeometry(origin_x=1920, origin_y=-200, width=2560, height=1440, scale=2.0)
    x, y = click_to_image_pixels(2020, -100, monitor)
    assert (x, y) == (200, 200)

    hotspot = hotspot_around(10, 10, image_w=100, image_h=80, width=64, height=40)
    assert hotspot.w == 64
    assert hotspot.h == 40
    assert hotspot.x >= 0
    assert hotspot.y >= 0
    assert hotspot.x + hotspot.w <= 100
    assert hotspot.y + hotspot.h <= 80


def test_floating_control_is_hidden_during_screenshot(tmp_path):
    overlay = FakeOverlay()
    grabber = FakeGrabber(overlay=overlay)
    session = _session(tmp_path, grabber=grabber, overlay=overlay)
    session.start()
    session.handle_mouse_down(15, 15, button="left", timestamp=1.0)
    session.stop()
    assert grabber.grabs == 1
    assert grabber.hidden_during_grab == [True]
    assert overlay.visible is True
    assert overlay.step_count == 1


def test_wayland_reports_not_supported_yet():
    support = recording_support(platform="linux", session_type="wayland", wayland_display="wayland-0")
    assert support.supported is False
    assert "not supported yet" in support.message.lower()
    x11 = recording_support(platform="linux", session_type="x11", wayland_display="", display=":0")
    assert x11.supported is True
    windows = recording_support(platform="win32", session_type="", wayland_display="")
    assert windows.supported is True


def _demo_sim() -> tuple[Course, Block]:
    steps = [
        SimStep(id="step-orders", screenshot="media/step1.png", hotspot=Rect(24, 118, 150, 36), action="click", caption="Open Orders."),
        SimStep(id="step-new", screenshot="media/step2.png", hotspot=Rect(760, 118, 160, 40), action="click", caption="Start a new order."),
        SimStep(
            id="step-customer",
            screenshot="media/step3.png",
            hotspot=Rect(48, 200, 360, 40),
            action="type",
            accepted_answers=["Jordan Hale"],
            caption="Type the practice customer name.",
            masks=[Mask(48, 320, 200, 40, "pixelate")],
        ),
        SimStep(id="step-item", screenshot="media/step4.png", hotspot=Rect(48, 280, 280, 44), action="click", caption="Choose Blue Notebook."),
        SimStep(id="step-save", screenshot="media/step5.png", hotspot=Rect(48, 500, 140, 44), action="click", caption="Save the order."),
    ]
    sim = Block(
        id="sim-create-order",
        type="sim",
        title="Create a practice order",
        steps=steps,
        masks=[SimMask(id="mask-account", x=620, y=78, w=300, h=36, style="blur", from_step="step-orders", to_step="step-save")],
    )
    course = Course(
        id="acme-orders-rerecord",
        title="Acme Orders Basics",
        lessons=[Lesson(id="lesson-sim", title="Create an order", blocks=[sim])],
    )
    return course, sim


def test_rerecord_splice_keeps_sim_level_masks(tmp_path):
    course, sim = _demo_sim()
    media = tmp_path / "media"
    media.mkdir()
    for name in ("step1.png", "step2.png", "step3.png", "step4.png", "step5.png"):
        Image.new("RGB", (80, 60), "#3366cc").save(media / name)

    session = _session(tmp_path)
    session.start()
    session.handle_mouse_down(70, 210, button="left", timestamp=1.0)
    for index, char in enumerate("J. Hale"):
        session.handle_key(char, char=char, timestamp=1.1 + index * 0.04)
    session.handle_key("enter", char=None, timestamp=2.0)
    session.stop()
    new_steps = session.steps
    assert [step.action for step in new_steps] == ["click", "type", "key"]

    splice_recorded_range(course, sim.id, "step-customer", "step-item", new_steps)
    ids = [step.id for step in sim.steps]
    assert ids[0] == "step-orders"
    assert ids[1] == "step-new"
    assert ids[-1] == "step-save"
    assert "step-customer" not in ids
    assert "step-item" not in ids
    assert sim.masks[0].from_step == "step-orders"
    assert sim.masks[0].to_step == "step-save"
    for step in sim.steps:
        applied = effective_masks(sim, step)
        assert any(mask.style == "blur" and mask.x == 620 for mask in applied)
    assert validate_course(course) == []


def test_replace_screenshot_keeps_hotspot_caption_and_masks(tmp_path):
    course, sim = _demo_sim()
    step = sim.steps[2]
    hotspot = step.hotspot.to_dict()
    caption = step.caption
    masks = [mask.to_dict() for mask in step.masks]
    sim_masks = [mask.to_dict() for mask in sim.masks]
    media = tmp_path / "media"
    media.mkdir()
    overlay = FakeOverlay()
    grabber = FakeGrabber(overlay=overlay)
    new_path = replace_screenshot(
        course,
        sim,
        step.id,
        media_dir=media,
        grabber=grabber,
        overlay=overlay,
        filename="step3-replaced.png",
    )
    assert step.screenshot == new_path
    assert (tmp_path / new_path).is_file() or (media / "step3-replaced.png").is_file()
    assert step.hotspot.to_dict() == hotspot
    assert step.caption == caption
    assert [mask.to_dict() for mask in step.masks] == masks
    assert [mask.to_dict() for mask in sim.masks] == sim_masks
    assert overlay.visible is True
    assert grabber.hidden_during_grab == [True]


def test_record_into_replaces_range_after_fake_session(tmp_path):
    course, sim = _demo_sim()
    grabber = FakeGrabber()
    engine = RecorderEngine(grabber=grabber, media_dir=tmp_path / "media")
    engine.record_into(sim, "step-new", "step-new", course=course)
    engine.session.handle_mouse_down(90, 90, button="left", timestamp=1.0)
    engine.stop()
    ids = [step.id for step in sim.steps]
    assert "step-new" not in ids
    assert ids[0] == "step-orders"
    assert ids[-1] == "step-save"
    assert sim.masks[0].from_step == "step-orders"
    assert sim.masks[0].to_step == "step-save"


def test_write_sim_course_from_fake_session(tmp_path):
    session = _session(tmp_path)
    session.start()
    session.handle_mouse_down(40, 120, button="left", timestamp=1.0)
    session.handle_mouse_down(200, 120, button="left", timestamp=2.0)
    for index, char in enumerate("Jordan Hale"):
        session.handle_key(char, char=char, timestamp=2.1 + index * 0.03)
    session.handle_mouse_down(80, 280, button="left", timestamp=4.0)
    session.handle_key("s", char="s", modifiers=("ctrl",), timestamp=4.5)
    session.stop()
    course_dir = write_sim_course(
        tmp_path / "course",
        session,
        course_id="acme-recorded",
        title="Acme Orders recorded practice",
        lesson_title="Create an order",
        sim_title="Recorded practice order",
    )
    course = load_course(course_dir)
    assert validate_course(course) == []
    sim = course.find_sim(course.lessons[0].blocks[-1].id)
    assert sim is not None
    assert [step.action for step in sim.steps] == ["click", "click", "type", "click", "key"]
    assert sim.steps[2].accepted_answers == ["Jordan Hale"]
    for step in sim.steps:
        assert (course_dir / step.screenshot).is_file()
        assert "epic" not in step.screenshot.lower()
        assert "hopkins" not in (step.caption + step.hint).lower()


def test_engine_does_not_start_real_hooks_when_fakes_are_injected(tmp_path):
    engine = RecorderEngine(grabber=FakeGrabber(), media_dir=tmp_path / "media", hooks=None)
    engine.start()
    engine.session.handle_mouse_down(12, 12, button="left", timestamp=1.0)
    result = engine.stop()
    assert result.steps
    assert engine.hooks_started is False


def test_main_window_has_record_simulation_action(qapp, data_dir):
    from one4all.config import Settings
    from one4all.library import Library
    from one4all.main_window import MainWindow
    from one4all.qt import QKeySequence

    window = MainWindow(Library(), Settings())
    assert window.act_record_sim.text() == "Record simulation"
    assert window.act_record_sim.shortcut() == QKeySequence("Ctrl+Shift+R")
    window.close()


def test_recording_control_hides_for_capture(qapp):
    from one4all.recorder.control import RecordingControl

    control = RecordingControl()
    control.show_recording()
    qapp.processEvents()
    assert control.visible is True
    control.hide_for_capture()
    qapp.processEvents()
    assert control.visible is False
    assert control.isVisible() is False
    control.restore_after_capture()
    qapp.processEvents()
    assert control.visible is True
    control.close_control()


def _desk_image(clock: str, *, variant: str = "orders") -> Image.Image:
    from PIL import ImageDraw

    image = Image.new("RGB", (320, 200), "#f4f7fb" if variant == "orders" else "#203040")
    draw = ImageDraw.Draw(image)
    if variant == "orders":
        draw.rectangle((0, 0, 320, 28), fill="#1f3b57")
        draw.rectangle((0, 28, 80, 200), fill="#e8eef5")
        draw.rectangle((12, 48, 68, 68), fill="#d2e3fc")
        draw.text((16, 8), "Acme Orders", fill="white")
        draw.text((16, 52), "Orders", fill="#1f3b57")
        draw.text((240, 8), clock, fill="white")
        draw.rectangle((120, 80, 280, 120), outline="#1a73e8")
    else:
        draw.ellipse((40, 40, 180, 160), fill="#f0c040")
        draw.rectangle((200, 20, 300, 180), fill="#40c0a0")
        draw.text((210, 30), clock, fill="black")
    return image


def test_dhash_near_identical_clock_change_vs_different_screen():
    base = _desk_image("12:00")
    clock_changed = _desk_image("12:01")
    other = _desk_image("12:00", variant="chart")
    near = hamming_distance(dhash_hex(base), dhash_hex(clock_changed))
    far = hamming_distance(dhash_hex(base), dhash_hex(other))
    assert near <= 8
    assert far >= 16
    assert far > near


def test_dhash_blanks_mask_rects_before_hashing():
    clean = _desk_image("12:00")
    dirty = _desk_image("12:00")
    from PIL import ImageDraw

    ImageDraw.Draw(dirty).rectangle((230, 0, 319, 27), fill="#ff00aa")
    unmasked = hamming_distance(dhash_hex(clean), dhash_hex(dirty))
    masked = hamming_distance(
        dhash_hex(clean, masks=[{"x": 230, "y": 0, "w": 90, "h": 28}]),
        dhash_hex(dirty, masks=[{"x": 230, "y": 0, "w": 90, "h": 28}]),
    )
    assert masked == 0
    assert unmasked > masked


def test_captured_step_writes_sidecar_metadata(tmp_path):
    session = _session(tmp_path)
    session.start()
    session.handle_mouse_down(40, 50, button="left", timestamp=1.0)
    session.stop()
    step = session.steps[0]
    sidecar = tmp_path / Path(step.screenshot).with_suffix(".json")
    assert sidecar.is_file()
    import json

    meta = json.loads(sidecar.read_text(encoding="utf-8"))
    assert meta["step_id"] == step.id
    assert meta["window_title"] == "Acme Orders"
    assert meta["process_name"] == "acme-orders.exe"
    assert meta["window_rect"] == {"x": 40, "y": 20, "w": 960, "h": 600}
    assert meta["monitor_id"] == "monitor-1"
    assert meta["dpi_scale"] == 1.25
    assert len(meta["dhash"]) == 16
    course_dir = write_sim_course(
        tmp_path / "course",
        session,
        course_id="acme-meta",
        title="Acme Orders recorded practice",
    )
    copied = course_dir / Path(step.screenshot).with_suffix(".json")
    assert copied.is_file()
    course = load_course(course_dir)
    raw_step = course.find_step(step.id)
    assert raw_step is not None
    assert "dhash" not in raw_step.to_dict()

    from elearn.export import export_web
    import zipfile

    zip_path = tmp_path / "web.zip"
    export_web(course_dir, zip_path)
    with zipfile.ZipFile(zip_path) as zf:
        names = zf.namelist()
    assert not any(name.endswith(".json") and "rec-" in name for name in names)
    assert "course.json" in names
