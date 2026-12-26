"""Recorder engine: live or fake capture, range re-record, screenshot replace."""

from __future__ import annotations

import logging
import threading
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from elearn.model import (
    Block,
    Course,
    CourseValidationError,
    effective_masks,
    replace_step_range,
    replace_step_screenshot,
    validate_course,
)
from elearn.paths import UnsafeMediaPath, is_safe_media_path
from one4all.recorder.platform import recording_support
from one4all.recorder.screenshot import MssGrabber
from one4all.recorder.session import RecordingSession, SessionConfig

log = logging.getLogger(__name__)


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
        self.session.on_stopped = self._on_session_stopped
        self.hooks_started = False
        self._start_hooks = start_hooks
        self._splice: tuple[Course, str, str, str] | None = None
        self._stopping = False
        self._hook_failures = 0
        self.stopped_for_hook_errors = False
        self.hook_error_limit = 5

    def start(self) -> None:
        live = self._should_start_hooks()
        self._hook_failures = 0
        self.stopped_for_hook_errors = False
        try:
            if live and self.hooks is None:
                support = recording_support()
                if not support.supported:
                    raise RecorderUnsupported(support.message)
            self.session.start()
            if live:
                self._ensure_hooks()
                self.hooks_started = True
                self.hooks.start()
                if self.session.stopped:
                    self._release_hooks()
        except Exception:
            self.session.stopped = True
            self.session.paused = False
            if self.hooks is not None:
                try:
                    self.hooks.stop()
                except Exception:
                    log.exception("Failed to stop hooks after start error")
            self.hooks_started = False
            raise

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
        self._stopping = True
        try:
            self._release_hooks()
            steps = self.session.stop()
            result = RecorderResult(
                steps=list(steps),
                caption_suggestions=dict(self.session.caption_suggestions),
            )
            if self._splice is not None:
                course, sim_id, from_id, to_id = self._splice
                self._splice = None
                if steps:
                    result.sim = splice_recorded_range(course, sim_id, from_id, to_id, steps)
                else:
                    result.sim = course.find_sim(sim_id)
            return result
        finally:
            self._stopping = False

    def pause(self) -> None:
        self.session.pause()

    def resume(self) -> None:
        self.session.resume()

    def _on_session_stopped(self) -> None:
        if self._stopping:
            return
        self._release_hooks()

    def _on_hook_error(self, exc: BaseException | None = None) -> None:
        self._hook_failures += 1
        log.error(
            "Recorder hook event failed (%s/%s): %s",
            self._hook_failures,
            self.hook_error_limit,
            exc or "unknown error",
        )
        if self._hook_failures < self.hook_error_limit:
            return
        self.stopped_for_hook_errors = True
        log.error("Stopping recording after %s consecutive hook callback errors", self._hook_failures)
        try:
            self.stop()
        except Exception:
            log.exception("Failed to stop recording after hook error")

    def _note_hook_success(self) -> None:
        self._hook_failures = 0

    def _release_hooks(self) -> None:
        if not self.hooks_started or self.hooks is None:
            return
        hooks = self.hooks
        self.hooks_started = False

        def _stop() -> None:
            try:
                hooks.stop()
            except Exception:
                log.exception("Failed to stop recorder hooks")

        # Never join listener threads from inside a hook callback.
        if threading.current_thread() is threading.main_thread():
            _stop()
        else:
            threading.Thread(target=_stop, name="one4all-recorder-stop", daemon=True).start()

    def _should_start_hooks(self) -> bool:
        if self._start_hooks is not None:
            return bool(self._start_hooks)
        return self.hooks is not None

    def _ensure_hooks(self) -> None:
        if self.hooks is not None:
            if hasattr(self.hooks, "_on_error") and self.hooks._on_error is None:
                self.hooks._on_error = self._on_hook_error
            return
        from one4all.recorder.hooks import PynputHooks

        def on_mouse_down(x, y, button):
            self.session.handle_mouse_down(x, y, button=button)
            self._note_hook_success()

        def on_key(key, char, modifiers):
            self.session.handle_key(key, char=char, modifiers=modifiers)
            self._note_hook_success()

        self.hooks = PynputHooks(
            on_mouse_down=on_mouse_down,
            on_key=on_key,
            on_error=self._on_hook_error,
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
    step = course.find_step(step_id)
    if step is None or step not in sim.steps:
        raise KeyError(f"no step with id {step_id!r}")
    errors = validate_course(course)
    if errors:
        raise CourseValidationError(errors)
    name = filename or f"{step_id}-{uuid.uuid4().hex[:10]}-replaced.png"
    if not is_safe_media_path(name) or Path(name).name != name:
        raise UnsafeMediaPath(f"unsafe media path: {name!r}")
    media = Path(media_dir)
    dest = (media / name).resolve()
    try:
        dest.relative_to(media.resolve())
    except ValueError as exc:
        raise UnsafeMediaPath(f"destination escapes media directory: {name!r}") from exc

    grabber = grabber if grabber is not None else MssGrabber()
    if overlay is not None:
        overlay.hide_for_capture()
    try:
        shot = grabber.grab()
    finally:
        if overlay is not None:
            overlay.restore_after_capture()
    media.mkdir(parents=True, exist_ok=True)
    dest = media / name
    shot.save(dest)
    ref = f"media/{name}"
    replace_step_screenshot(course, step_id, ref)
    from one4all.recorder.metadata import write_capture_metadata
    from one4all.recorder.windowinfo import WindowProbe

    geometry = getattr(shot, "geometry", None)
    write_capture_metadata(
        dest,
        step_id=step_id,
        probe_data=WindowProbe().snapshot(),
        dpi_scale=float(getattr(geometry, "scale", None) or 1.0),
        masks=effective_masks(sim, step),
    )
    return ref
