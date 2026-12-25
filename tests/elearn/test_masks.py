"""Mask rendering and sim-level range behavior."""

from __future__ import annotations

from pathlib import Path

from PIL import Image

import elearn_support  # noqa: F401
from elearn.masks import apply_masks
from elearn.model import effective_masks, replace_step_screenshot, splice_steps
from elearn.model import Rect, SimStep
from elearn_support import DEMO_COURSE, load_demo


def _region_variance(image: Image.Image, box: tuple[int, int, int, int]) -> float:
    crop = image.crop(box).convert("L")
    pixels = list(crop.getdata())
    mean = sum(pixels) / len(pixels)
    return sum((p - mean) ** 2 for p in pixels) / len(pixels)


def test_blur_and_pixelate_change_masked_pixels():
    src = DEMO_COURSE / "media" / "step5.png"
    image = Image.open(src)
    original = image.copy()
    blurred = apply_masks(original, [{"x": 620, "y": 78, "w": 300, "h": 36, "style": "blur"}])
    pixelated = apply_masks(original, [{"x": 48, "y": 320, "w": 472, "h": 60, "style": "pixelate"}])
    box_blur = (620, 78, 920, 114)
    box_pix = (48, 320, 520, 380)
    assert list(blurred.crop(box_blur).getdata()) != list(original.crop(box_blur).getdata())
    assert list(pixelated.crop(box_pix).getdata()) != list(original.crop(box_pix).getdata())
    # Unmasked corner stays the same.
    assert blurred.getpixel((5, 5)) == original.convert("RGBA").getpixel((5, 5))


def test_sim_level_mask_covers_range_until_opt_out():
    demo_course = load_demo()
    sim = demo_course.find_sim("sim-create-order")
    for step in sim.steps[:-1]:
        masks = effective_masks(sim, step)
        assert any(mask.x == 620 and mask.style == "blur" for mask in masks)
    last = effective_masks(sim, sim.steps[-1])
    assert not any(mask.x == 620 and mask.style == "blur" for mask in last)


def test_replace_and_splice_keep_sim_masks():
    demo_course = load_demo()
    sim = demo_course.find_sim("sim-create-order")
    replace_step_screenshot(demo_course, "step-new", "media/step2-replaced.png")
    splice_steps(
        demo_course,
        sim.id,
        1,
        [
            SimStep(
                id="step-extra",
                screenshot="media/step1.png",
                hotspot=Rect(20, 20, 30, 20),
                action="click",
            )
        ],
    )
    extra = next(step for step in sim.steps if step.id == "step-extra")
    assert extra.screenshot == "media/step1.png"
    assert any(mask.style == "blur" for mask in effective_masks(sim, extra))
    replaced = demo_course.find_step("step-new")
    assert replaced.screenshot == "media/step2-replaced.png"
    assert any(mask.style == "blur" for mask in effective_masks(sim, replaced))
