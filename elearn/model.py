"""Versioned course model: Course -> Lessons -> Blocks, including simulations."""

from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

from elearn.language import is_valid_language, normalize_language
from elearn.paths import is_safe_media_path

SCHEMA_VERSION = 1
SCHEMA_PATH = Path(__file__).resolve().parent / "schema" / "course.schema.json"

BLOCK_TYPES = ("text", "image", "video", "quiz", "sim")
SIM_ACTIONS = ("click", "double_click", "right_click", "type", "key")
MASK_STYLES = ("blur", "pixelate")


class CourseValidationError(ValueError):
    """Raised when course data fails schema or semantic checks."""

    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("; ".join(errors))


@dataclass
class Rect:
    x: float
    y: float
    w: float
    h: float

    def to_dict(self) -> dict[str, float]:
        return {"x": self.x, "y": self.y, "w": self.w, "h": self.h}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Rect":
        return cls(x=float(data["x"]), y=float(data["y"]), w=float(data["w"]), h=float(data["h"]))


@dataclass
class Mask:
    x: float
    y: float
    w: float
    h: float
    style: str = "blur"

    def to_dict(self) -> dict[str, Any]:
        return {"x": self.x, "y": self.y, "w": self.w, "h": self.h, "style": self.style}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Mask":
        return cls(
            x=float(data["x"]),
            y=float(data["y"]),
            w=float(data["w"]),
            h=float(data["h"]),
            style=str(data.get("style", "blur")),
        )


@dataclass
class SimMask:
    """A mask owned by the simulation, applied to a range of steps.

    ``from_step`` and ``to_step`` are step ids. Empty values mean the first
    and last steps, so the mask follows the current order after a splice.
    """

    id: str
    x: float
    y: float
    w: float
    h: float
    style: str = "blur"
    from_step: str = ""
    to_step: str = ""

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "id": self.id,
            "x": self.x,
            "y": self.y,
            "w": self.w,
            "h": self.h,
            "style": self.style,
        }
        if self.from_step:
            data["from_step"] = self.from_step
        if self.to_step:
            data["to_step"] = self.to_step
        return data

    def as_mask(self) -> Mask:
        return Mask(x=self.x, y=self.y, w=self.w, h=self.h, style=self.style)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SimMask":
        return cls(
            id=data["id"],
            x=float(data["x"]),
            y=float(data["y"]),
            w=float(data["w"]),
            h=float(data["h"]),
            style=str(data.get("style", "blur")),
            from_step=str(data.get("from_step") or ""),
            to_step=str(data.get("to_step") or ""),
        )


@dataclass
class SimStep:
    """One simulation step.

    The screenshot is a path only. Hotspot, caption, hint, and masks live on
    the step, so replacing the image later does not drop interaction data.
    """

    id: str
    screenshot: str
    hotspot: Rect
    action: str
    accepted_answers: list[str] = field(default_factory=list)
    key: str = ""
    caption: str = ""
    hint: str = ""
    masks: list[Mask] = field(default_factory=list)
    opt_out_masks: list[str] = field(default_factory=list)
    field_name: str = ""

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "id": self.id,
            "screenshot": self.screenshot,
            "hotspot": self.hotspot.to_dict(),
            "action": self.action,
        }
        if self.accepted_answers:
            data["accepted_answers"] = list(self.accepted_answers)
        if self.key:
            data["key"] = self.key
        if self.caption:
            data["caption"] = self.caption
        if self.hint:
            data["hint"] = self.hint
        if self.masks:
            data["masks"] = [mask.to_dict() for mask in self.masks]
        if self.opt_out_masks:
            data["opt_out_masks"] = list(self.opt_out_masks)
        if self.field_name:
            data["field_name"] = self.field_name
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SimStep":
        return cls(
            id=data["id"],
            screenshot=data["screenshot"],
            hotspot=Rect.from_dict(data["hotspot"]),
            action=data["action"],
            accepted_answers=list(data.get("accepted_answers") or []),
            key=str(data.get("key") or ""),
            caption=str(data.get("caption") or ""),
            hint=str(data.get("hint") or ""),
            masks=[Mask.from_dict(item) for item in data.get("masks") or []],
            opt_out_masks=list(data.get("opt_out_masks") or []),
            field_name=str(data.get("field_name") or ""),
        )


@dataclass
class QuizOption:
    id: str
    text: str
    correct: bool = False
    feedback: str = ""

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"id": self.id, "text": self.text, "correct": self.correct}
        if self.feedback:
            data["feedback"] = self.feedback
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "QuizOption":
        return cls(
            id=data["id"],
            text=data.get("text", ""),
            correct=bool(data.get("correct", False)),
            feedback=str(data.get("feedback") or ""),
        )


@dataclass
class QuizQuestion:
    id: str
    prompt: str
    kind: str
    options: list[QuizOption] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "prompt": self.prompt,
            "kind": self.kind,
            "options": [opt.to_dict() for opt in self.options],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "QuizQuestion":
        return cls(
            id=data["id"],
            prompt=data.get("prompt", ""),
            kind=data.get("kind", "single"),
            options=[QuizOption.from_dict(item) for item in data.get("options") or []],
        )


@dataclass
class Block:
    id: str
    type: str
    html: str = ""
    src: str = ""
    alt: str = ""
    caption: str = ""
    captions: str = ""
    poster: str = ""
    title: str = ""
    pass_score: float | None = None
    questions: list[QuizQuestion] = field(default_factory=list)
    steps: list[SimStep] = field(default_factory=list)
    masks: list[SimMask] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"id": self.id, "type": self.type}
        if self.type == "text":
            data["html"] = self.html
        elif self.type == "image":
            data["src"] = self.src
            data["alt"] = self.alt
            if self.caption:
                data["caption"] = self.caption
        elif self.type == "video":
            data["src"] = self.src
            if self.captions:
                data["captions"] = self.captions
            if self.poster:
                data["poster"] = self.poster
        elif self.type == "quiz":
            if self.title:
                data["title"] = self.title
            if self.pass_score is not None:
                data["pass_score"] = self.pass_score
            data["questions"] = [q.to_dict() for q in self.questions]
        elif self.type == "sim":
            if self.title:
                data["title"] = self.title
            if self.pass_score is not None:
                data["pass_score"] = self.pass_score
            if self.masks:
                data["masks"] = [mask.to_dict() for mask in self.masks]
            data["steps"] = [step.to_dict() for step in self.steps]
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Block":
        return cls(
            id=data["id"],
            type=data["type"],
            html=str(data.get("html") or ""),
            src=str(data.get("src") or ""),
            alt=str(data.get("alt") or ""),
            caption=str(data.get("caption") or ""),
            captions=str(data.get("captions") or ""),
            poster=str(data.get("poster") or ""),
            title=str(data.get("title") or ""),
            pass_score=data.get("pass_score"),
            questions=[QuizQuestion.from_dict(item) for item in data.get("questions") or []],
            steps=[SimStep.from_dict(item) for item in data.get("steps") or []],
            masks=[SimMask.from_dict(item) for item in data.get("masks") or []],
        )


@dataclass
class Lesson:
    id: str
    title: str
    blocks: list[Block] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "blocks": [block.to_dict() for block in self.blocks],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Lesson":
        return cls(
            id=data["id"],
            title=data["title"],
            blocks=[Block.from_dict(item) for item in data.get("blocks") or []],
        )


@dataclass
class Course:
    id: str
    title: str
    lessons: list[Lesson] = field(default_factory=list)
    schema_version: int = SCHEMA_VERSION
    description: str = ""
    language: str = "en"
    pass_score: float = 80.0

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "schema_version": self.schema_version,
            "id": self.id,
            "title": self.title,
            "lessons": [lesson.to_dict() for lesson in self.lessons],
        }
        if self.description:
            data["description"] = self.description
        if self.language:
            data["language"] = self.language
        data["pass_score"] = self.pass_score
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Course":
        return cls(
            id=data["id"],
            title=data["title"],
            lessons=[Lesson.from_dict(item) for item in data.get("lessons") or []],
            schema_version=int(data.get("schema_version", SCHEMA_VERSION)),
            description=str(data.get("description") or ""),
            language=normalize_language(str(data.get("language") or "en")),
            pass_score=float(data.get("pass_score", 80.0)),
        )

    def find_step(self, step_id: str) -> SimStep | None:
        for lesson in self.lessons:
            for block in lesson.blocks:
                for step in block.steps:
                    if step.id == step_id:
                        return step
        return None

    def find_sim(self, sim_id: str) -> Block | None:
        for lesson in self.lessons:
            for block in lesson.blocks:
                if block.type == "sim" and block.id == sim_id:
                    return block
        return None


def load_schema() -> dict[str, Any]:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def _schema_errors(data: dict[str, Any]) -> list[str]:
    try:
        import jsonschema
    except ImportError:
        return _fallback_validate(data)
    validator = jsonschema.Draft202012Validator(load_schema())
    errors = []
    for error in sorted(validator.iter_errors(data), key=lambda e: list(e.path)):
        path = ".".join(str(part) for part in error.path) or "(root)"
        errors.append(f"{path}: {error.message}")
    return errors


def _fallback_validate(data: dict[str, Any]) -> list[str]:
    """Minimal checks when jsonschema is not installed."""
    errors = []
    if not isinstance(data, dict):
        return ["course data must be an object"]
    for key in ("schema_version", "id", "title", "lessons"):
        if key not in data:
            errors.append(f"missing {key}")
    if data.get("schema_version") != SCHEMA_VERSION:
        errors.append(f"unsupported schema_version {data.get('schema_version')}")
    if not data.get("lessons"):
        errors.append("lessons must not be empty")
    language = data.get("language")
    if language:
        normalized = normalize_language(str(language))
        if not is_valid_language(normalized):
            errors.append(f"invalid language {language!r}")
    for lesson in data.get("lessons") or []:
        for block in lesson.get("blocks") or []:
            if block.get("type") == "quiz" and not block.get("questions"):
                errors.append(f"quiz {block.get('id')}: needs at least one question")
            for key in ("src", "captions", "poster"):
                if block.get(key) and not is_safe_media_path(str(block.get(key))):
                    errors.append(f"unsafe media path {block.get(key)!r}")
            for step in block.get("steps") or []:
                shot = step.get("screenshot")
                if shot and not is_safe_media_path(str(shot)):
                    errors.append(f"unsafe media path {shot!r}")
    return errors


def _semantic_errors(course: Course) -> list[str]:
    errors: list[str] = []
    seen_ids: set[str] = set()

    def take(kind: str, ident: str) -> None:
        if ident in seen_ids:
            errors.append(f"duplicate id {ident!r} ({kind})")
        seen_ids.add(ident)

    take("course", course.id)
    if course.schema_version != SCHEMA_VERSION:
        errors.append(f"unsupported schema_version {course.schema_version}")
    if course.language and not is_valid_language(course.language):
        errors.append(f"invalid language {course.language!r}")
    for lesson in course.lessons:
        take("lesson", lesson.id)
        for block in lesson.blocks:
            take("block", block.id)
            if block.type not in BLOCK_TYPES:
                errors.append(f"unknown block type {block.type!r}")
            for ref in (block.src, block.captions, block.poster):
                if ref and not is_safe_media_path(ref):
                    errors.append(f"unsafe media path {ref!r}")
            if block.type == "quiz":
                if not block.questions:
                    errors.append(f"quiz {block.id}: needs at least one question")
                for question in block.questions:
                    take("question", question.id)
                    if question.kind not in ("single", "multi"):
                        errors.append(f"question {question.id}: kind must be single or multi")
                    correct = [opt for opt in question.options if opt.correct]
                    if not correct:
                        errors.append(f"question {question.id}: needs at least one correct option")
                    if question.kind == "single" and len(correct) != 1:
                        errors.append(f"question {question.id}: single choice needs exactly one correct option")
                    for opt in question.options:
                        take("option", opt.id)
            if block.type == "sim":
                if not block.steps:
                    errors.append(f"sim {block.id}: needs at least one step")
                for step in block.steps:
                    take("step", step.id)
                    if step.screenshot and not is_safe_media_path(step.screenshot):
                        errors.append(f"unsafe media path {step.screenshot!r}")
                    if step.action not in SIM_ACTIONS:
                        errors.append(f"step {step.id}: unknown action {step.action!r}")
                    if step.action == "type" and not step.accepted_answers:
                        errors.append(f"step {step.id}: type steps need accepted_answers")
                    if step.hotspot.w <= 0 or step.hotspot.h <= 0:
                        errors.append(f"step {step.id}: hotspot must have positive size")
                    for mask in step.masks:
                        if mask.style not in MASK_STYLES:
                            errors.append(f"step {step.id}: mask style must be blur or pixelate")
                step_ids = [step.id for step in block.steps]
                mask_ids: set[str] = set()
                for mask in block.masks:
                    take("sim-mask", mask.id)
                    if mask.id in mask_ids:
                        errors.append(f"sim {block.id}: duplicate mask id {mask.id!r}")
                    mask_ids.add(mask.id)
                    if mask.style not in MASK_STYLES:
                        errors.append(f"sim mask {mask.id}: style must be blur or pixelate")
                    if mask.from_step and mask.from_step not in step_ids:
                        errors.append(f"sim mask {mask.id}: from_step {mask.from_step!r} is not in this sim")
                    if mask.to_step and mask.to_step not in step_ids:
                        errors.append(f"sim mask {mask.id}: to_step {mask.to_step!r} is not in this sim")
                    if (
                        mask.from_step
                        and mask.to_step
                        and mask.from_step in step_ids
                        and mask.to_step in step_ids
                    ):
                        start = step_ids.index(mask.from_step)
                        end = step_ids.index(mask.to_step)
                        if start > end:
                            errors.append(f"sim mask {mask.id}: from_step comes after to_step")
                for step in block.steps:
                    for mask_id in step.opt_out_masks:
                        if mask_id not in mask_ids:
                            errors.append(f"step {step.id}: opt_out_masks refers to unknown mask {mask_id!r}")
    return errors


def validate_course_data(data: dict[str, Any]) -> list[str]:
    errors = _schema_errors(data)
    if errors:
        return errors
    try:
        course = Course.from_dict(data)
    except (KeyError, TypeError, ValueError) as exc:
        return [f"could not parse course: {exc}"]
    return _semantic_errors(course)


def validate_course(course: Course | dict[str, Any]) -> list[str]:
    data = course.to_dict() if isinstance(course, Course) else course
    return validate_course_data(data)


def course_dir_from(path: str | Path) -> Path:
    path = Path(path)
    if path.is_dir():
        return path
    return path.parent


def course_json_path(path: str | Path) -> Path:
    path = Path(path)
    if path.is_dir():
        return path / "course.json"
    return path


def load_course(path: str | Path, *, validate: bool = True) -> Course:
    json_path = course_json_path(path)
    data = json.loads(json_path.read_text(encoding="utf-8"))
    if validate:
        errors = validate_course_data(data)
        if errors:
            raise CourseValidationError(errors)
    return Course.from_dict(data)


def save_course(course: Course, path: str | Path, *, validate: bool = True) -> Path:
    json_path = course_json_path(path)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    data = course.to_dict()
    if validate:
        errors = validate_course_data(data)
        if errors:
            raise CourseValidationError(errors)
    json_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return json_path


def mask_applies_to_step(sim: Block, mask: SimMask, step: SimStep) -> bool:
    """Return True if a sim-level mask covers *step* in the current step order."""
    if mask.id in step.opt_out_masks:
        return False
    ids = [item.id for item in sim.steps]
    if step.id not in ids:
        return False
    if mask.from_step and mask.from_step not in ids:
        return False
    if mask.to_step and mask.to_step not in ids:
        return False
    start = ids.index(mask.from_step) if mask.from_step else 0
    end = ids.index(mask.to_step) if mask.to_step else len(ids) - 1
    if start > end:
        start, end = end, start
    index = ids.index(step.id)
    return start <= index <= end


def effective_masks(sim: Block, step: SimStep) -> list[Mask]:
    """Per-step masks plus sim-level masks that currently cover this step."""
    masks = [Mask.from_dict(mask.to_dict()) for mask in step.masks]
    for sim_mask in sim.masks:
        if mask_applies_to_step(sim, sim_mask, step):
            masks.append(sim_mask.as_mask())
    return masks


def replace_step_screenshot(course: Course, step_id: str, new_screenshot: str) -> SimStep:
    """Point a step at a new screenshot without changing hotspot, caption, or masks.

    Sim-level masks stay on the simulation and keep applying by step range.
    """
    step = course.find_step(step_id)
    if step is None:
        raise KeyError(f"no step with id {step_id!r}")
    step.screenshot = new_screenshot
    return step


def splice_steps(course: Course, sim_id: str, index: int, steps: list[SimStep]) -> Block:
    """Insert *steps* into a simulation at *index* (0 = before the first step)."""
    sim = course.find_sim(sim_id)
    if sim is None:
        raise KeyError(f"no sim with id {sim_id!r}")
    if index < 0 or index > len(sim.steps):
        raise IndexError(f"splice index {index} out of range for sim {sim_id!r}")
    incoming = [deepcopy(step) for step in steps]
    sim.steps[index:index] = incoming
    errors = validate_course(course)
    if errors:
        # Roll back so a bad splice does not leave the course invalid.
        del sim.steps[index:index + len(incoming)]
        raise CourseValidationError(errors)
    return sim


def replace_step_range(
    course: Course,
    sim_id: str,
    from_step_id: str,
    to_step_id: str,
    steps: list[SimStep],
) -> Block:
    """Replace an inclusive step range and keep sim-level masks applying by range.

    Masks whose ``from_step`` / ``to_step`` pointed at a replaced id are retargeted
    to the first / last incoming step so the covered span still follows order.
    """
    sim = course.find_sim(sim_id)
    if sim is None:
        raise KeyError(f"no sim with id {sim_id!r}")
    ids = [step.id for step in sim.steps]
    if from_step_id not in ids:
        raise KeyError(f"no step with id {from_step_id!r}")
    if to_step_id not in ids:
        raise KeyError(f"no step with id {to_step_id!r}")
    start = ids.index(from_step_id)
    end = ids.index(to_step_id)
    if start > end:
        start, end = end, start
    incoming = [deepcopy(step) for step in steps]
    if not incoming:
        raise ValueError("replacement steps must not be empty")
    old_slice = sim.steps[start:end + 1]
    replaced_ids = {step.id for step in old_slice}
    old_masks = [SimMask.from_dict(mask.to_dict()) for mask in sim.masks]
    sim.steps[start:end + 1] = incoming
    first_new = incoming[0].id
    last_new = incoming[-1].id
    for mask in sim.masks:
        if mask.from_step in replaced_ids:
            mask.from_step = first_new
        if mask.to_step in replaced_ids:
            mask.to_step = last_new
    errors = validate_course(course)
    if errors:
        sim.steps[start:start + len(incoming)] = old_slice
        sim.masks = old_masks
        raise CourseValidationError(errors)
    return sim


def clone_course(course: Course) -> Course:
    return Course.from_dict(deepcopy(course.to_dict()))


# Silence unused-import checkers that look at dataclass helpers.
_ = (asdict, fields)
