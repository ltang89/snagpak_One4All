"""Course model round-trip, validation, screenshot replace, splice, and sim masks."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import elearn_support  # noqa: F401
from elearn.model import (
    CourseValidationError,
    SimStep,
    effective_masks,
    load_course,
    replace_step_screenshot,
    save_course,
    splice_steps,
    validate_course,
)
from elearn.model import Rect
from elearn_support import DEMO_COURSE, load_demo


def test_demo_course_loads_and_validates():
    demo_course = load_demo()
    assert demo_course.title == "Acme Orders Basics"
    assert demo_course.schema_version == 2
    assert validate_course(demo_course) == []
    sim = demo_course.find_sim("sim-create-order")
    assert sim is not None
    assert len(sim.steps) == 6
    type_steps = [step for step in sim.steps if step.action == "type"]
    assert len(type_steps) == 1
    assert len(type_steps[0].accepted_answers) == 2
    assert sim.masks
    assert any(step.masks for step in sim.steps)


def test_round_trip(tmp_path):
    demo_course = load_demo()
    dest = tmp_path / "course.json"
    save_course(demo_course, dest)
    loaded = load_course(dest)
    assert loaded.to_dict() == demo_course.to_dict()
    raw = json.loads((DEMO_COURSE / "course.json").read_text(encoding="utf-8"))
    assert raw["schema_version"] == 1


def test_text_block_has_no_character_limit():
    demo_course = load_demo()
    html = demo_course.lessons[0].blocks[0].html
    long_html = html + ("<p>" + ("word " * 5000) + "</p>")
    demo_course.lessons[0].blocks[0].html = long_html
    assert validate_course(demo_course) == []
    assert len(demo_course.lessons[0].blocks[0].html) > 20000


def test_validation_rejects_bad_schema(tmp_path):
    path = tmp_path / "course.json"
    path.write_text(json.dumps({"schema_version": 1, "id": "x", "title": "X", "lessons": []}), encoding="utf-8")
    with pytest.raises(CourseValidationError):
        load_course(path)


def test_replace_screenshot_keeps_hotspot_caption_and_masks():
    demo_course = load_demo()
    sim = demo_course.find_sim("sim-create-order")
    step = sim.steps[4]
    hotspot = step.hotspot.to_dict()
    caption = step.caption
    masks = [mask.to_dict() for mask in step.masks]
    sim_masks = [mask.to_dict() for mask in sim.masks]
    replace_step_screenshot(demo_course, step.id, "media/replaced.png")
    assert step.screenshot == "media/replaced.png"
    assert step.hotspot.to_dict() == hotspot
    assert step.caption == caption
    assert [mask.to_dict() for mask in step.masks] == masks
    assert [mask.to_dict() for mask in sim.masks] == sim_masks
    assert effective_masks(sim, step)


def test_splice_steps_keeps_sim_level_mask_range():
    demo_course = load_demo()
    sim = demo_course.find_sim("sim-create-order")
    original_ids = [step.id for step in sim.steps]
    incoming = [
        SimStep(
            id="step-inserted",
            screenshot="media/step2.png",
            hotspot=Rect(10, 10, 40, 20),
            action="click",
            caption="Inserted from a new recording.",
        )
    ]
    splice_steps(demo_course, sim.id, 2, incoming)
    assert [step.id for step in sim.steps][2] == "step-inserted"
    # Default range is all steps, so the inserted step inherits the account mask.
    inserted = sim.steps[2]
    applied = effective_masks(sim, inserted)
    assert any(mask.style == "blur" for mask in applied)
    # Original first/last ids still bound a ranged mask after the splice.
    sim.masks[0].from_step = original_ids[0]
    sim.masks[0].to_step = original_ids[-2]
    assert validate_course(demo_course) == []
    covered = [step.id for step in sim.steps if any(m.style == "blur" for m in effective_masks(sim, step) if m not in step.masks)]
    assert "step-inserted" in covered
    assert original_ids[-1] not in covered or sim.steps[-1].opt_out_masks


def test_step_can_opt_out_of_sim_mask():
    demo_course = load_demo()
    sim = demo_course.find_sim("sim-create-order")
    last = sim.steps[-1]
    assert "mask-account" in last.opt_out_masks
    applied_ids_styles = [(mask.style, mask.x) for mask in effective_masks(sim, last)]
    sim_mask = sim.masks[0]
    assert (sim_mask.style, sim_mask.x) not in applied_ids_styles
    first = sim.steps[0]
    assert any(mask.x == sim_mask.x and mask.style == "blur" for mask in effective_masks(sim, first))
