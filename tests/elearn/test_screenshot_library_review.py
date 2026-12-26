"""Regression tests for the screenshot-library review findings."""

from __future__ import annotations

import json
import time
import zipfile
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

import elearn_support  # noqa: F401
from elearn.diff import hotspot_changed
from elearn.export import export_web
from elearn.features import locate
from elearn.library import add_asset, add_edit, adopt_screenshot_paths, replace_asset
from elearn.model import SimMask, load_course
from elearn.similar import suggest_matches, unlink_step
from elearn.edits import Edit
from elearn_support import DEMO_COURSE


def _font(size: int):
    return ImageFont.load_default(size=size)


def screen(clock: str = "09:41", rows: list[str] | None = None) -> Image.Image:
    image = Image.new("RGB", (960, 600), "#f8fafc")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 960, 56), fill="#0f3d4c")
    draw.text((20, 14), "Acme Orders", fill="white", font=_font(24))
    draw.text((860, 16), clock, fill="white", font=_font(20))
    draw.rectangle((0, 56, 200, 600), fill="#e7eef0")
    draw.text((24, 98), "Orders", fill="#0f172a", font=_font(18))
    draw.text((230, 80), "Orders", fill="#0f172a", font=_font(28))
    labels = rows or ["AO-1001 Paper cups", "AO-1002 Desk lamps", "AO-1003 Blue notebook"]
    for index, row in enumerate(labels):
        draw.rectangle((230, 140 + index * 36, 900, 170 + index * 36), outline="#cbd5e1")
        draw.text((244, 146 + index * 36), row, fill="#334155", font=_font(16))
    draw.rounded_rectangle((760, 500, 920, 546), 8, fill="#0f766e")
    draw.text((790, 510), "New Order", fill="white", font=_font(16))
    return image


CAPTURE = {
    "window_title": "Acme Orders",
    "process_name": "acme-orders.exe",
    "window_rect": {"x": 0, "y": 0, "w": 960, "h": 600},
    "monitor_id": "monitor-1",
    "dpi_scale": 1.0,
}


def _course(folder: Path, shots: dict[str, Image.Image], steps: list[dict], capture: dict | None = CAPTURE) -> Path:
    media = folder / "media"
    media.mkdir(parents=True)
    for name, image in shots.items():
        image.save(media / name)
        if capture is not None:
            (media / Path(name).with_suffix(".json")).write_text(json.dumps(capture), encoding="utf-8")
    data = {
        "schema_version": 1,
        "id": "acme-lib",
        "title": "Acme library",
        "lessons": [{
            "id": "lesson-1",
            "title": "Practice",
            "blocks": [{"id": "sim-1", "type": "sim", "steps": steps}],
        }],
    }
    (folder / "course.json").write_text(json.dumps(data), encoding="utf-8")
    return folder


def _step(step_id: str, shot: str, hotspot: dict | None = None) -> dict:
    return {
        "id": step_id,
        "screenshot": shot,
        "hotspot": hotspot or {"x": 760, "y": 500, "w": 160, "h": 46},
        "action": "click",
    }


def test_edit_unlink_and_replace_reject_path_ids(tmp_path):
    folder = _course(
        tmp_path / "course",
        {"a.png": screen(), "b.png": screen("17:28")},
        [_step("s1", "media/a.png"), _step("s2", "media/b.png")],
    )
    course = load_course(folder)
    adopt_screenshot_paths(course, folder)
    outside = tmp_path / "outside"
    outside.mkdir()
    source = course.find_step("s1").asset
    with pytest.raises(ValueError, match="unsafe"):
        add_edit(course, folder, source, [Edit(kind="resize", w=100, h=80)], asset_id="../../outside/pwned")
    assert list(outside.glob("pwned*")) == []
    assert list((tmp_path / "outside").glob("*")) == []

    course.find_step("s2").id = "../../outside/pwned"
    with pytest.raises(ValueError, match="unsafe"):
        unlink_step(course, folder, "../../outside/pwned")
    assert list(outside.glob("pwned*")) == []

    evil = course.assets[0]
    evil.id = "../../outside/pwned"
    course.find_step("s1").asset = evil.id
    screen("12:00").save(folder / "media" / "new.png")
    with pytest.raises(ValueError, match="unsafe"):
        replace_asset(course, folder, evil.id, "media/new.png")
    assert list(outside.glob("pwned*")) == []
    assert course.find_step("s1").screenshot == "media/a.png"


def test_sim_level_masks_are_used_in_matching(tmp_path):
    folder = _course(
        tmp_path / "course",
        {
            "a.png": screen(rows=[f"AO-100{i} Paper cups item {i}" for i in range(8)]),
            "b.png": screen(rows=[f"ZZ-900{i} Completely different {i}" for i in range(8)]),
        },
        [_step("s1", "media/a.png"), _step("s2", "media/b.png")],
    )
    course = load_course(folder)
    adopt_screenshot_paths(course, folder)
    assert suggest_matches(course, folder) == []
    course.find_sim("sim-1").masks = [SimMask(id="mask-rows", x=220, y=120, w=700, h=320)]
    found = suggest_matches(course, folder)
    assert found and found[0].confidence == "near_certain"


def test_replace_clamps_hotspot_and_commits_atomically(tmp_path):
    folder = _course(
        tmp_path / "course",
        {"a.png": screen()},
        [_step("s1", "media/a.png", {"x": 1000, "y": 10, "w": 40, "h": 20})],
    )
    course = load_course(folder)
    adopt_screenshot_paths(course, folder)
    original = course.find_step("s1").asset
    add_edit(course, folder, original, [Edit(kind="crop", x=10, y=10, w=200, h=120)], asset_id="asset-crop")
    screen("12:00").save(folder / "media" / "new.png")
    report = replace_asset(course, folder, original, "media/new.png")
    assert report.file == "media/new.png"
    assert course.find_step("s1").screenshot == "media/new.png"
    cropped = next(asset for asset in course.assets if asset.id == "asset-crop")
    assert cropped.file.startswith("media/edit-")
    assert (folder / cropped.file).is_file()


def test_suggest_matches_three_hundred_screenshots_within_budget(tmp_path):
    shots = {}
    steps = []
    for index in range(300):
        name = f"s{index}.png"
        image = Image.new("RGB", (960, 600), ((index * 37) % 200 + 20, (index * 17) % 200 + 20, (index * 53) % 200 + 20))
        draw = ImageDraw.Draw(image)
        draw.rectangle((0, 0, 960, 40 + (index % 80)), fill=((index * 9) % 255, 30, 80))
        draw.rectangle((20 + (index % 40), 120, 400 + (index % 200), 500), outline="white", width=4)
        draw.text((30, 140), f"Screen {index} unique content block", fill="white", font=_font(24))
        draw.ellipse((500, 80 + (index % 100), 900, 400), fill=((index * 3) % 255, (index * 11) % 255, 90))
        shots[name] = image
        steps.append(_step(f"step{index}", f"media/{name}"))
    folder = _course(tmp_path / "course", shots, steps)
    course = load_course(folder)
    adopt_screenshot_paths(course, folder)
    started = time.perf_counter()
    suggest_matches(course, folder)
    elapsed = time.perf_counter() - started
    print(f"suggest_matches 300 screenshots: {elapsed:.2f}s")
    assert elapsed < 15.0, f"suggest_matches took {elapsed:.2f}s"


def test_feature_search_blanks_masks(tmp_path):
    whole = screen()
    dirty = whole.copy()
    ImageDraw.Draw(dirty).rectangle((300, 200, 700, 420), fill="#111827")
    masks = [{"x": 300, "y": 200, "w": 400, "h": 220}]
    assert locate(dirty, whole) is None
    assert locate(dirty, whole, masks) is not None

    folder = _course(tmp_path / "course", {"a.png": whole}, [_step("s1", "media/a.png")])
    dirty.save(folder / "media" / "import.png")
    course = load_course(folder)
    adopt_screenshot_paths(course, folder)
    course.find_sim("sim-1").masks = [SimMask(id="mask-dirty", x=300, y=200, w=400, h=220)]
    add_asset(course, folder, "media/import.png", asset_id="asset-import")
    found = suggest_matches(course, folder)
    assert found


def test_size_only_replacement_does_not_flag_hotspots(tmp_path):
    folder = _course(tmp_path / "course", {"a.png": screen()}, [_step("s1", "media/a.png")])
    course = load_course(folder)
    adopt_screenshot_paths(course, folder)
    screen().resize((480, 300), Image.Resampling.LANCZOS).save(folder / "media" / "half.png")
    report = replace_asset(course, folder, course.find_step("s1").asset, "media/half.png")
    assert report.hotspot_flags == []


def test_scattered_seven_percent_hotspot_change_is_not_flagged():
    before = Image.new("RGB", (200, 120), "#ffffff")
    after = before.copy()
    pixels = after.load()
    hotspot = {"x": 10, "y": 10, "w": 100, "h": 40}
    changed = 0
    target = int(100 * 40 * 0.07)
    for y in range(10, 50):
        for x in range(10, 110):
            if changed >= target:
                break
            if (x * 3 + y) % 4 == 0:
                pixels[x, y] = (0, 0, 0)
                changed += 1
        if changed >= target:
            break
    assert changed / (100 * 40) == pytest.approx(0.07, abs=0.005)
    assert hotspot_changed(before, after, hotspot) is False


def test_maybe_does_not_require_matching_metadata(tmp_path):
    folder = _course(
        tmp_path / "course",
        {"a.png": screen("09:41"), "b.png": screen("17:28")},
        [_step("s1", "media/a.png"), _step("s2", "media/b.png")],
        capture=None,
    )
    (folder / "media" / "a.json").write_text(
        json.dumps({"window_title": "Orders A", "process_name": ""}),
        encoding="utf-8",
    )
    (folder / "media" / "b.json").write_text(
        json.dumps({"window_title": "Orders B", "process_name": ""}),
        encoding="utf-8",
    )
    course = load_course(folder)
    adopt_screenshot_paths(course, folder)
    found = suggest_matches(course, folder)
    assert found
    assert found[0].confidence != "near_certain"

    other = _course(
        tmp_path / "other",
        {"a.png": screen("09:41"), "b.png": screen("17:28")},
        [_step("s1", "media/a.png"), _step("s2", "media/b.png")],
        capture=None,
    )
    (other / "media" / "a.json").write_text(json.dumps(CAPTURE), encoding="utf-8")
    (other / "media" / "b.json").write_text(
        json.dumps({**CAPTURE, "process_name": "other-app.exe"}),
        encoding="utf-8",
    )
    course = load_course(other)
    adopt_screenshot_paths(course, other)
    found = suggest_matches(course, other)
    assert found
    assert found[0].confidence == "maybe"


def test_plain_v1_export_keeps_schema_version_1(tmp_path):
    out = tmp_path / "web.zip"
    export_web(DEMO_COURSE, out)
    with zipfile.ZipFile(out) as zf:
        data = json.loads(zf.read("course.json"))
        player = zf.read("player.js").decode("utf-8")
    assert data["schema_version"] == 1
    assert "assets" not in data
    assert "objectives: step.objectives" in player
