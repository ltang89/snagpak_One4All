"""Shared screenshot library, similar-screen suggestions, and objectives."""

from __future__ import annotations

import json
import shutil
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

import elearn_support  # noqa: F401
from elearn.edits import Edit
from elearn.export import export_cmi5, export_web
from elearn.library import add_asset, add_edit, adopt_screenshot_paths, replace_asset
from elearn.model import Objective, load_course, save_course, validate_course
from elearn.objectives import objective_warnings
from elearn.similar import accept_match, reject_match, suggest_matches, unlink_step
from elearn_support import DEMO_COURSE


def _font(size: int):
    return ImageFont.load_default(size=size)


def screen(clock: str, kind: str = "orders") -> Image.Image:
    image = Image.new("RGB", (960, 600), "#f8fafc")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 960, 56), fill="#0f3d4c")
    draw.text((20, 14), "Acme Orders", fill="white", font=_font(24))
    draw.text((860, 16), clock, fill="white", font=_font(20))
    draw.rectangle((0, 56, 200, 600), fill="#e7eef0")
    draw.text((24, 98), "Orders", fill="#0f172a", font=_font(18))
    if kind == "orders":
        draw.text((230, 80), "Orders", fill="#0f172a", font=_font(28))
        for index, row in enumerate(["AO-1001 Paper cups", "AO-1002 Desk lamps", "AO-1003 Blue notebook"]):
            draw.rectangle((230, 140 + index * 50, 900, 180 + index * 50), outline="#cbd5e1")
            draw.text((244, 150 + index * 50), row, fill="#334155", font=_font(16))
        draw.rounded_rectangle((760, 500, 920, 546), 8, fill="#0f766e")
        draw.text((790, 510), "New Order", fill="white", font=_font(16))
    else:
        draw.text((230, 80), "New Order", fill="#0f172a", font=_font(28))
        draw.text((230, 150), "Customer", fill="#334155", font=_font(16))
        draw.rounded_rectangle((230, 174, 790, 216), 6, outline="#64748b", width=2, fill="white")
        draw.rounded_rectangle((230, 500, 390, 546), 8, fill="#0f766e")
        draw.text((268, 510), "Save", fill="white", font=_font(16))
    return image


def _course(folder: Path, shots: dict[str, Image.Image], steps: list[dict], capture: dict | None = None) -> Path:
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
            "blocks": [{
                "id": "sim-1",
                "type": "sim",
                "steps": steps,
            }],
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


CAPTURE = {
    "window_title": "Acme Orders",
    "process_name": "acme-orders.exe",
    "window_rect": {"x": 0, "y": 0, "w": 960, "h": 600},
    "monitor_id": "monitor-1",
    "dpi_scale": 1.0,
}


def test_old_course_loads_and_can_be_migrated(tmp_path):
    course = load_course(DEMO_COURSE)
    assert course.schema_version == 2
    assert course.assets == []
    folder = tmp_path / "demo"
    shutil.copytree(DEMO_COURSE, folder)
    loaded = load_course(folder)
    created = adopt_screenshot_paths(loaded, folder)
    assert created
    assert loaded.find_step("step-orders").asset
    assert validate_course(loaded) == []
    save_course(loaded, folder)
    again = load_course(folder)
    assert again.schema_version == 2
    assert again.find_step("step-orders").screenshot == again.assets[0].file or again.find_step("step-orders").asset


def test_near_identical_clock_change_is_suggested(tmp_path):
    folder = _course(
        tmp_path / "course",
        {"a.png": screen("09:41"), "b.png": screen("17:28")},
        [_step("s1", "media/a.png"), _step("s2", "media/b.png")],
        capture=CAPTURE,
    )
    course = load_course(folder)
    adopt_screenshot_paths(course, folder)
    found = suggest_matches(course, folder)
    assert len(found) == 1
    assert found[0].confidence == "near_certain"
    assert found[0].via == "fingerprint"


def test_different_screens_are_not_suggested(tmp_path):
    folder = _course(
        tmp_path / "course",
        {"a.png": screen("09:41"), "b.png": screen("09:41", "form")},
        [_step("s1", "media/a.png"), _step("s2", "media/b.png")],
        capture=CAPTURE,
    )
    course = load_course(folder)
    adopt_screenshot_paths(course, folder)
    assert suggest_matches(course, folder) == []


def test_masked_clock_is_ignored(tmp_path):
    folder = _course(
        tmp_path / "course",
        {"a.png": screen("09:41"), "b.png": screen("17:28")},
        [_step("s1", "media/a.png"), _step("s2", "media/b.png")],
        capture=CAPTURE,
    )
    course = load_course(folder)
    adopt_screenshot_paths(course, folder)
    for step in course.find_sim("sim-1").steps:
        step.masks = []
    course.find_step("s1").masks = []
    from elearn.model import Mask

    for step in course.find_sim("sim-1").steps:
        step.masks = [Mask(x=850, y=8, w=100, h=36, style="blur")]
    found = suggest_matches(course, folder)
    assert found and found[0].confidence == "near_certain"


def test_crop_and_cutout_match_through_lineage(tmp_path):
    folder = _course(
        tmp_path / "course",
        {"a.png": screen("09:41"), "b.png": screen("17:28")},
        [_step("s1", "media/a.png"), _step("s2", "media/b.png")],
        capture=CAPTURE,
    )
    course = load_course(folder)
    adopt_screenshot_paths(course, folder)
    original = course.find_step("s1").asset
    cropped = add_edit(course, folder, original, [Edit(kind="crop", x=180, y=40, w=640, h=440)])
    cut = add_edit(
        course,
        folder,
        course.find_step("s2").asset,
        [Edit(kind="cutout", orientation="horizontal", pos1=200, pos2=320)],
    )
    course.find_step("s1").asset = cropped.id
    course.find_step("s2").asset = cut.id
    found = suggest_matches(course, folder)
    assert found
    assert found[0].via == "fingerprint"


def test_imported_crop_matches_with_features(tmp_path):
    folder = _course(
        tmp_path / "course",
        {"a.png": screen("09:41")},
        [_step("s1", "media/a.png")],
        capture=CAPTURE,
    )
    crop = screen("17:28").crop((180, 40, 820, 480))
    crop.save(folder / "media" / "import.png")
    course = load_course(folder)
    adopt_screenshot_paths(course, folder)
    add_asset(course, folder, "media/import.png", asset_id="asset-import")
    found = suggest_matches(course, folder)
    assert found
    assert found[0].via == "features"


def test_reject_is_remembered(tmp_path):
    folder = _course(
        tmp_path / "course",
        {"a.png": screen("09:41"), "b.png": screen("17:28")},
        [_step("s1", "media/a.png"), _step("s2", "media/b.png")],
        capture=CAPTURE,
    )
    course = load_course(folder)
    adopt_screenshot_paths(course, folder)
    first = suggest_matches(course, folder)[0]
    reject_match(course, first.asset_id, first.match_id)
    assert suggest_matches(course, folder) == []
    save_course(course, folder)
    again = load_course(folder)
    assert suggest_matches(again, folder) == []


def test_accept_and_replace_updates_every_linked_step(tmp_path):
    folder = _course(
        tmp_path / "course",
        {"a.png": screen("09:41"), "b.png": screen("17:28")},
        [_step("s1", "media/a.png"), _step("s2", "media/b.png")],
        capture=CAPTURE,
    )
    course = load_course(folder)
    adopt_screenshot_paths(course, folder)
    suggestion = suggest_matches(course, folder)[0]
    accept_match(course, folder, suggestion.asset_id, suggestion.match_id)
    assert course.find_step("s1").asset == course.find_step("s2").asset
    shared = course.find_step("s1").asset
    replacement = screen("09:41")
    ImageDraw.Draw(replacement).rectangle((760, 500, 920, 546), fill="#b91c1c")
    replacement.save(folder / "media" / "new.png")
    report = replace_asset(course, folder, shared, "media/new.png")
    assert course.find_step("s1").screenshot == "media/new.png"
    assert course.find_step("s2").screenshot == "media/new.png"
    assert any(flag.step_id in {"s1", "s2"} for flag in report.hotspot_flags)


def test_unlink_gives_the_step_its_own_copy(tmp_path):
    folder = _course(
        tmp_path / "course",
        {"a.png": screen("09:41"), "b.png": screen("17:28")},
        [_step("s1", "media/a.png"), _step("s2", "media/b.png")],
        capture=CAPTURE,
    )
    course = load_course(folder)
    adopt_screenshot_paths(course, folder)
    suggestion = suggest_matches(course, folder)[0]
    accept_match(course, folder, suggestion.asset_id, suggestion.match_id)
    copy_id = unlink_step(course, folder, "s2")
    assert course.find_step("s2").asset == copy_id
    assert course.find_step("s1").asset != copy_id
    assert suggest_matches(course, folder) == []


def test_objective_warnings(tmp_path):
    folder = _course(
        tmp_path / "course",
        {"a.png": screen("09:41")},
        [_step("s1", "media/a.png")],
    )
    course = load_course(folder)
    course.lessons[0].objectives = [
        Objective(id="obj-open", text="Open a new order"),
        Objective(id="obj-save", text="Save the order"),
    ]
    course.find_step("s1").objectives = ["obj-open", "obj-missing"]
    warnings = objective_warnings(course)
    assert any("obj-save" in item and "no quiz" in item for item in warnings)
    assert any("obj-missing" in item for item in warnings)
    assert validate_course(course) == []


def test_export_of_plain_course_omits_library_fields(tmp_path):
    out = tmp_path / "web.zip"
    export_web(DEMO_COURSE, out)
    with zipfile.ZipFile(out) as zf:
        data = json.loads(zf.read("course.json"))
        names = zf.namelist()
    assert "assets" not in data
    assert "rejected_matches" not in data
    assert data["lessons"][2]["blocks"][0]["steps"][0]["screenshot"].startswith("media/masked/")
    assert not any(name.endswith(".json") and "media/" in name and name != "course.json" for name in names)
    export_cmi5(DEMO_COURSE, tmp_path / "cmi5.zip")
