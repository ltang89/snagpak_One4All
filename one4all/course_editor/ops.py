"""Course edits that need no Qt. Each one leaves the course valid."""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path

from elearn.model import (
    Block,
    Course,
    Lesson,
    Mask,
    QuizOption,
    QuizQuestion,
    Rect,
    SimMask,
    SimStep,
    mask_applies_to_step,
)

MIN_REGION = 4.0
HOTSPOT = "hotspot"
Region = Rect | Mask | SimMask


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


def new_lesson(title: str) -> Lesson:
    return Lesson(id=new_id("lesson"), title=title)


def new_option(correct: bool = False) -> QuizOption:
    return QuizOption(id=new_id("option"), text="", correct=correct)


def new_question() -> QuizQuestion:
    return QuizQuestion(
        id=new_id("question"), prompt="", kind="single", options=[new_option(correct=True), new_option()]
    )


def new_block(kind: str, **values) -> Block:
    block = Block(id=new_id("block"), type=kind, **values)
    if kind == "quiz":
        block.questions = [new_question()]
    return block


def reorder(items: list, ids: list[str]) -> None:
    """Sort *items* in place to match *ids*."""
    items.sort(key=lambda item: ids.index(item.id))


def import_media(media_dir: Path, source: str | Path) -> str:
    """Copy a file into the course and return its course-relative path."""
    source = Path(source)
    stem = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in source.stem).strip("-") or "media"
    name = f"{stem}-{uuid.uuid4().hex[:6]}{source.suffix.lower()}"
    media_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, media_dir / name)
    return f"media/{name}"


# ---------------------------------------------------------------- quiz
def set_correct(question: QuizQuestion, option_id: str, correct: bool) -> None:
    """Mark an option. A question always keeps at least one correct answer."""
    for option in question.options:
        if option.id == option_id:
            option.correct = correct
        elif question.kind == "single" and correct:
            option.correct = False
    if not any(option.correct for option in question.options):
        next(option for option in question.options if option.id == option_id).correct = True


def set_question_kind(question: QuizQuestion, kind: str) -> None:
    question.kind = kind
    if kind == "single":
        set_correct(question, next(option.id for option in question.options if option.correct), True)


def remove_option(question: QuizQuestion, option_id: str) -> None:
    question.options = [option for option in question.options if option.id != option_id]
    if not any(option.correct for option in question.options):
        question.options[0].correct = True


# ---------------------------------------------------------------- simulation steps
def blank_screenshot(media_dir: Path, width: int = 960, height: int = 600) -> str:
    """Write a plain placeholder screen and return its course-relative path."""
    from PIL import Image, ImageDraw

    media_dir.mkdir(parents=True, exist_ok=True)
    name = f"blank-{uuid.uuid4().hex[:8]}.png"
    image = Image.new("RGB", (width, height), "#f5f7fa")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, width, 56), fill="#1f3b57")
    draw.text((24, 18), "Add a screenshot for this step", fill="white")
    image.save(media_dir / name)
    return f"media/{name}"


def blank_step(media_dir: Path) -> SimStep:
    return SimStep(
        id=new_id("step"),
        screenshot=blank_screenshot(media_dir),
        hotspot=Rect(40, 80, 160, 48),
        action="click",
        caption="Click the highlighted area.",
        hint="Use the highlighted area.",
    )


def recorded_steps(session) -> list[SimStep]:
    """Copy a recording's steps, using its suggested captions."""
    steps = [SimStep.from_dict(step.to_dict()) for step in session.steps]
    for step in steps:
        step.caption = step.caption or session.caption_suggestions.get(step.id, "")
    return steps


def delete_steps(sim: Block, ids: set[str]) -> None:
    """Delete steps, shrinking any mask range that started or ended on one."""
    if not ids or ids.issuperset(step.id for step in sim.steps):
        raise ValueError("a simulation needs at least one step")
    order = [step.id for step in sim.steps]
    for mask in list(sim.masks):
        start = order.index(mask.from_step) if mask.from_step else 0
        end = order.index(mask.to_step) if mask.to_step else len(order) - 1
        covered = [step_id for step_id in order[start:end + 1] if step_id not in ids]
        if not covered:
            _drop_sim_mask(sim, mask)
            continue
        if mask.from_step:
            mask.from_step = covered[0]
        if mask.to_step:
            mask.to_step = covered[-1]
    sim.steps = [step for step in sim.steps if step.id not in ids]


def reorder_steps(sim: Block, ids: list[str]) -> None:
    if sorted(ids) != sorted(step.id for step in sim.steps):
        raise ValueError("step order must list every step once")
    reorder(sim.steps, ids)
    for mask in sim.masks:
        if mask.from_step and mask.to_step and ids.index(mask.from_step) > ids.index(mask.to_step):
            mask.from_step, mask.to_step = mask.to_step, mask.from_step


def set_action(step: SimStep, action: str) -> None:
    """Change the action and drop data that only the old action used.

    Typed answers may hold private text, so they must not linger in a click step.
    A type step without answers gets one blank answer; ``unfinished`` reports it.
    """
    step.action = action
    step.accepted_answers = (step.accepted_answers or [""]) if action == "type" else []
    step.key = (step.key or "Enter") if action == "key" else ""


def parse_answers(text: str) -> list[str]:
    """One accepted answer per line."""
    return [line.strip() for line in text.splitlines() if line.strip()] or [""]


def unfinished(course: Course) -> list[tuple[str, str, str, str]]:
    """Steps a learner could not pass, as (message, lesson id, block id, step id)."""
    found = []
    for lesson in course.lessons:
        for block in lesson.blocks:
            for number, step in enumerate(block.steps, start=1):
                if step.action == "type" and not any(answer.strip() for answer in step.accepted_answers):
                    message = f"{lesson.title}: step {number} needs at least one accepted answer."
                    found.append((message, lesson.id, block.id, step.id))
    return found


# ---------------------------------------------------------------- hotspots and masks
def fit_rect(x: float, y: float, w: float, h: float, bounds: tuple[float, float]) -> Rect:
    """Round to whole pixels and keep the rectangle inside the screenshot."""
    width, height = bounds
    w = min(max(MIN_REGION, round(w)), width)
    h = min(max(MIN_REGION, round(h)), height)
    return Rect(min(max(0.0, round(x)), width - w), min(max(0.0, round(y)), height - h), w, h)


def set_region(region: Region, rect: Rect) -> None:
    region.x, region.y, region.w, region.h = rect.x, rect.y, rect.w, rect.h


def regions(sim: Block, step: SimStep) -> dict[str, Region]:
    """The hotspot and every mask that covers this step, including hidden sim masks."""
    found: dict[str, Region] = {HOTSPOT: step.hotspot}
    found.update({f"step:{index}": mask for index, mask in enumerate(step.masks)})
    for mask in sim.masks:
        if mask.id in step.opt_out_masks or mask_applies_to_step(sim, mask, step):
            found[f"sim:{mask.id}"] = mask
    return found


def add_mask(sim: Block, step: SimStep, rect: Rect, *, every_step: bool) -> str:
    """Add a blur mask and return its region key."""
    if every_step:
        mask = SimMask(new_id("mask"), rect.x, rect.y, rect.w, rect.h)
        sim.masks.append(mask)
        return f"sim:{mask.id}"
    step.masks.append(Mask(rect.x, rect.y, rect.w, rect.h))
    return f"step:{len(step.masks) - 1}"


def remove_mask(sim: Block, step: SimStep, key: str) -> None:
    mask = regions(sim, step)[key]
    if isinstance(mask, SimMask):
        _drop_sim_mask(sim, mask)
    else:
        step.masks.remove(mask)


def set_every_step(sim: Block, step: SimStep, key: str, every_step: bool) -> str:
    """Move a mask between this step and the whole simulation. Returns its new key."""
    mask = regions(sim, step)[key]
    remove_mask(sim, step, key)
    new_key = add_mask(sim, step, Rect(mask.x, mask.y, mask.w, mask.h), every_step=every_step)
    regions(sim, step)[new_key].style = mask.style
    return new_key


def set_mask_hidden(step: SimStep, mask_id: str, hidden: bool) -> None:
    """Turn a whole-simulation mask off or on for one step."""
    step.opt_out_masks = [item for item in step.opt_out_masks if item != mask_id]
    if hidden:
        step.opt_out_masks.append(mask_id)


def adopt_recorded_media(session, media_dir: Path) -> list[SimStep]:
    """Copy a recording into the course media folder and return captioned steps."""
    steps = recorded_steps(session)
    media_dir.mkdir(parents=True, exist_ok=True)
    source_dir = Path(session.config.media_dir)
    for step in steps:
        name = Path(step.screenshot).name
        source = source_dir / name
        dest = media_dir / name
        if source.is_file() and source.resolve() != dest.resolve():
            shutil.copy2(source, dest)
        for sidecar in source_dir.glob(f"{source.stem}*.json"):
            target = media_dir / sidecar.name
            if sidecar.is_file() and sidecar.resolve() != target.resolve():
                shutil.copy2(sidecar, target)
        step.screenshot = f"media/{name}"
    return steps


def _drop_sim_mask(sim: Block, mask: SimMask) -> None:
    sim.masks = [item for item in sim.masks if item.id != mask.id]
    for step in sim.steps:
        set_mask_hidden(step, mask.id, False)
