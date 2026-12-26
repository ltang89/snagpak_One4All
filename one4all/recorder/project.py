"""Write a recorded session into an elearn course folder."""

from __future__ import annotations

import shutil
from pathlib import Path

from elearn.library import adopt_screenshot_paths
from elearn.model import Block, Course, Lesson, save_course
from one4all.recorder.session import RecordingSession


def write_sim_course(
    course_dir: str | Path,
    session: RecordingSession,
    *,
    course_id: str,
    title: str,
    lesson_title: str = "Recorded task",
    sim_title: str = "Recorded simulation",
    sim_id: str = "sim-recorded",
    lesson_id: str = "lesson-recorded",
    fill_captions: bool = False,
) -> Path:
    """Copy step screenshots into *course_dir* and save a one-sim course."""
    dest = Path(course_dir)
    media = dest / "media"
    media.mkdir(parents=True, exist_ok=True)
    steps = []
    for step in session.steps:
        copied = _copy_step_media(session, step.screenshot, media)
        clone = type(step).from_dict(step.to_dict())
        clone.screenshot = copied
        if fill_captions and not clone.caption:
            clone.caption = session.caption_suggestions.get(step.id, "")
        steps.append(clone)
    sim = Block(id=sim_id, type="sim", title=sim_title, steps=steps)
    course = Course(
        id=course_id,
        title=title,
        description=(
            "Recorded with One4All. Typed text is stored in this project as accepted answers. "
            "Pause recording before entering secrets."
        ),
        lessons=[
            Lesson(
                id=lesson_id,
                title=lesson_title,
                blocks=[
                    Block(
                        id="block-recorded-intro",
                        type="text",
                        html=(
                            "<p>This simulation was recorded from a real task. "
                            "Tidy the hotspots and captions, then try Show Me, Try Me, and Test Me.</p>"
                        ),
                    ),
                    sim,
                ],
            )
        ],
    )
    adopt_screenshot_paths(course, dest)
    save_course(course, dest)
    return dest


def _copy_step_media(session: RecordingSession, screenshot: str, media_dir: Path) -> str:
    name = Path(screenshot).name
    src = Path(session.config.media_dir) / name
    dest = media_dir / name
    if src.is_file() and src.resolve() != dest.resolve():
        shutil.copy2(src, dest)
    elif not dest.is_file() and src.is_file():
        shutil.copy2(src, dest)
    for sidecar_src in src.parent.glob(f"{src.stem}*.json"):
        sidecar_dest = media_dir / sidecar_src.name
        if sidecar_src.is_file() and sidecar_src.resolve() != sidecar_dest.resolve():
            shutil.copy2(sidecar_src, sidecar_dest)
    return f"media/{name}"
