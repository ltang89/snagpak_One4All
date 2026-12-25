"""Recorder engine: live or fake capture, range re-record, screenshot replace."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from elearn.model import Block, Course, replace_step_range, replace_step_screenshot
from one4all.recorder.platform import recording_support
from one4all.recorder.screenshot import MssGrabber
from one4all.recorder.session import RecordingSession, SessionConfig


class RecorderUnsupported(RuntimeError):
    """Raised when this desktop session cannot record global clicks."""


@dataclass
class RecorderResult:
    steps: list = field(default_factory=list)
    caption_suggestions: dict[str, str] = field(default_factory=dict)
    sim: Block | None = None


class RecorderEngine:
    """Qt-light recorder. Inject a grabber (and optional hooks) for tests."""

    def __init__(
        self,
        *,
        grabber=None,
        media_dir: str | Path,
        hooks=None,
        overlay=None,
        config: SessionConfig | None = None,
        start_hooks: bool | None = None,
    ):
        self.media_dir = Path(media_dir)
        self.grabber = grabber if grabber is not None else MssGrabber()
        self.hooks = hooks
        self.overlay = overlay
        self.config = config or SessionConfig(media_dir=self.media_dir)
        self.config.media_dir = self.media_dir
        self.session = RecordingSession(self.grabber, self.config, overlay=overlay)
        self.hooks_started = False
        self._start_hooks = start_hooks
        self._splice: tuple[Course, str, str, str] | None = None

    def start(self) -> None:
        live = self._should_start_hooks()
        if live:
            support = recording_support()
            if not support.supported:
                raise RecorderUnsupported(support.message)
        self.session.start()
        if live:
            self._ensure_hooks()
            self.hooks.start()
            self.hooks_started = True

    def record_into(
        self,
        sim: Block,
        from_step_id: str,
        to_step_id: str,
        *,
        course: Course | None = None,
    ) -> None:
        """Record a replacement range. Call ``stop()`` to splice the new steps in."""
        if course is None:
            raise ValueError("record_into needs the Course that owns the simulation")
        self._splice = (course, sim.id, from_step_id, to_step_id)
        self.start()

    def stop(self) -> RecorderResult:
        if self.hooks_started and self.hooks is not None:
            self.hooks.stop()
            self.hooks_started = False
        steps = self.session.stop()
        result = RecorderResult(
            steps=list(steps),
            caption_suggestions=dict(self.session.caption_suggestions),
        )
        if self._splice is not None:
            course, sim_id, from_id, to_id = self._splice
            self._splice = None
            result.sim = splice_recorded_range(course, sim_id, from_id, to_id, steps)
        return result

    def pause(self) -> None:
        self.session.pause()

    def resume(self) -> None:
        self.session.resume()

    def _should_start_hooks(self) -> bool:
        if self._start_hooks is not None:
            return bool(self._start_hooks)
        return self.hooks is not None

    def _ensure_hooks(self) -> None:
        if self.hooks is not None:
            return
        from one4all.recorder.hooks import PynputHooks

        self.hooks = PynputHooks(
            on_mouse_down=lambda x, y, button: self.session.handle_mouse_down(x, y, button=button),
            on_key=lambda key, char, modifiers: self.session.handle_key(key, char=char, modifiers=modifiers),
        )


def splice_recorded_range(course: Course, sim_id: str, from_step_id: str, to_step_id: str, steps) -> Block:
    return replace_step_range(course, sim_id, from_step_id, to_step_id, list(steps))


def replace_screenshot(
    course: Course,
    sim: Block,
    step_id: str,
    *,
    media_dir: str | Path,
    grabber=None,
    overlay=None,
    filename: str | None = None,
) -> str:
    """Capture one fresh screen for *step_id* and keep hotspot, caption, and masks."""
    grabber = grabber if grabber is not None else MssGrabber()
    if overlay is not None:
        overlay.hide_for_capture()
    try:
        shot = grabber.grab()
    finally:
        if overlay is not None:
            overlay.restore_after_capture()
    media = Path(media_dir)
    media.mkdir(parents=True, exist_ok=True)
    name = filename or f"{step_id}-replaced.png"
    dest = media / name
    shot.save(dest)
    ref = f"media/{name}"
    replace_step_screenshot(course, step_id, ref)
    from one4all.recorder.metadata import write_capture_metadata
    from one4all.recorder.windowinfo import WindowProbe

    step = course.find_step(step_id)
    geometry = getattr(shot, "geometry", None)
    write_capture_metadata(
        dest,
        step_id=step_id,
        probe_data=WindowProbe().snapshot(),
        dpi_scale=float(getattr(geometry, "scale", None) or 1.0),
        masks=None if step is None else step.masks,
    )
    return ref
