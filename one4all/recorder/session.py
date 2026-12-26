"""Turn fake or live input events into elearn simulation steps."""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from elearn.model import Rect, SimStep
from one4all.recorder.coords import GrabGeometry, click_to_image_pixels, hotspot_around
from one4all.recorder.metadata import write_capture_metadata
from one4all.recorder.uia import snap_hotspot_to_element
from one4all.recorder.windowinfo import WindowProbe

log = logging.getLogger(__name__)

PRINTABLE_SKIP = {"enter", "tab", "esc", "escape", "backspace"}
KEY_STEP_NAMES = {
    "enter": "Enter",
    "tab": "Tab",
    "esc": "Escape",
    "escape": "Escape",
}
NAV_KEYS = {
    "left": "Left",
    "right": "Right",
    "up": "Up",
    "down": "Down",
    "home": "Home",
    "end": "End",
    "delete": "Delete",
}
MODIFIER_ORDER = ("ctrl", "alt", "shift", "cmd")
PAUSE_HOTKEY = ("f8", frozenset({"ctrl", "shift"}))
STOP_HOTKEY = ("f9", frozenset({"ctrl", "shift"}))


@dataclass
class SessionConfig:
    media_dir: Path
    hotspot_w: float = 64
    hotspot_h: float = 40
    double_click_ms: float = 400
    double_click_px: float = 8
    snap_to_uia: bool = False
    screenshot_prefix: str = "media"


@dataclass
class RecordingSession:
    grabber: object
    config: SessionConfig
    overlay: object | None = None
    probe: object | None = None
    steps: list[SimStep] = field(default_factory=list)
    caption_suggestions: dict[str, str] = field(default_factory=dict)
    paused: bool = False
    stopped: bool = True
    _type_buffer: list[str] = field(default_factory=list)
    _last_click: dict | None = None
    _shot_index: int = 0
    _last_shot_meta: dict = field(default_factory=dict)
    on_stopped: object | None = None

    def start(self) -> None:
        self.steps = []
        self.caption_suggestions = {}
        self.paused = False
        self.stopped = False
        self._type_buffer = []
        self._last_click = None
        self._shot_index = 0
        self._last_shot_meta = {}
        Path(self.config.media_dir).mkdir(parents=True, exist_ok=True)
        self._sync_overlay()

    def pause(self) -> None:
        if self.stopped or self.paused:
            return
        self._flush_type_buffer(allow_grab=True)
        self.paused = True
        self._last_click = None

    def resume(self) -> None:
        if not self.stopped:
            self.paused = False
            self._last_click = None

    def toggle_pause(self) -> None:
        if self.paused:
            self.resume()
        else:
            self.pause()

    def stop(self) -> list[SimStep]:
        if self.stopped:
            return list(self.steps)
        if self.paused:
            self._type_buffer = []
        elif self._type_buffer:
            self._flush_type_buffer(allow_grab=True)
        self.stopped = True
        self.paused = False
        self._sync_overlay()
        callback = self.on_stopped
        if callable(callback):
            callback()
        return list(self.steps)

    def handle_mouse_down(
        self,
        x: float,
        y: float,
        button: str = "left",
        timestamp: float | None = None,
    ) -> None:
        if self.stopped or self.paused:
            return
        if self.overlay is not None and hasattr(self.overlay, "contains_point"):
            if self.overlay.contains_point(x, y):
                return
        button = (button or "left").lower()
        if button not in ("left", "right"):
            return
        now = time.monotonic() if timestamp is None else float(timestamp)
        if (
            button == "left"
            and self._last_click
            and self._last_click["button"] == "left"
            and self.steps
            and self.steps[-1].action == "click"
            and (now - self._last_click["t"]) * 1000.0 <= self.config.double_click_ms
            and abs(x - self._last_click["x"]) <= self.config.double_click_px
            and abs(y - self._last_click["y"]) <= self.config.double_click_px
            and not self._type_buffer
        ):
            step = self.steps[-1]
            step.action = "double_click"
            self.caption_suggestions[step.id] = "Double-click here"
            self._last_click = {"x": x, "y": y, "t": now, "button": button}
            self._sync_overlay()
            return

        shot, geometry = self._grab()
        screenshot = self._save_shot(shot)
        if self._type_buffer:
            self._emit_type_step(shot, geometry, screenshot)
        image_x, image_y = click_to_image_pixels(x, y, geometry)
        hotspot = hotspot_around(
            image_x,
            image_y,
            image_w=shot.width,
            image_h=shot.height,
            width=self.config.hotspot_w,
            height=self.config.hotspot_h,
        )
        if self.config.snap_to_uia:
            try:
                hotspot = snap_hotspot_to_element(x, y, hotspot, geometry)
            except Exception:
                log.exception("UI Automation snap failed; keeping the default hotspot")
        action = "right_click" if button == "right" else "click"
        suggestion = "Right-click here" if action == "right_click" else "Click here"
        self._append_step(
            screenshot=screenshot,
            hotspot=hotspot,
            action=action,
            suggestion=suggestion,
        )
        self._last_click = {"x": x, "y": y, "t": now, "button": button}

    def handle_key(
        self,
        key: str,
        char: str | None = None,
        modifiers: tuple[str, ...] | list[str] = (),
        timestamp: float | None = None,
    ) -> None:
        if self.stopped:
            return
        token = (key or "").lower()
        mods = frozenset(m.lower() for m in modifiers)
        if token == PAUSE_HOTKEY[0] and PAUSE_HOTKEY[1] <= mods:
            self.toggle_pause()
            return
        if token == STOP_HOTKEY[0] and STOP_HOTKEY[1] <= mods:
            self.stop()
            return
        if self.paused:
            return
        if token in ("ctrl", "shift", "alt", "cmd"):
            return
        shortcut = bool(mods - {"shift"})
        if token == "backspace" and not shortcut:
            if self._type_buffer:
                self._type_buffer.pop()
            return

        if token in KEY_STEP_NAMES or token in NAV_KEYS or shortcut or (token == "backspace" and shortcut):
            shot, geometry = self._grab()
            screenshot = self._save_shot(shot)
            if self._type_buffer:
                self._emit_type_step(shot, geometry, screenshot)
            label = _key_label(token, char, mods)
            self._append_step(
                screenshot=screenshot,
                hotspot=_center_hotspot(shot, self.config),
                action="key",
                key=label,
                suggestion=f"Press {label}",
            )
            return

        typed = char if char is not None else (token if len(token) == 1 else "")
        if typed and typed.isprintable() and not shortcut:
            self._type_buffer.append(typed)

    def _emit_type_step(self, shot, geometry: GrabGeometry, screenshot: str) -> None:
        text = "".join(self._type_buffer)
        self._type_buffer = []
        if not text:
            return
        hotspot = _center_hotspot(shot, self.config)
        if self.steps and self.steps[-1].action in ("click", "double_click"):
            hotspot = Rect.from_dict(self.steps[-1].hotspot.to_dict())
        self._append_step(
            screenshot=screenshot,
            hotspot=hotspot,
            action="type",
            accepted_answers=[text],
            suggestion=f"Type {text}",
        )

    def _append_step(
        self,
        *,
        screenshot: str,
        hotspot: Rect,
        action: str,
        suggestion: str,
        accepted_answers: list[str] | None = None,
        key: str = "",
    ) -> SimStep:
        step = SimStep(
            id=f"step-{uuid.uuid4().hex[:10]}",
            screenshot=screenshot,
            hotspot=hotspot,
            action=action,
            accepted_answers=list(accepted_answers or []),
            key=key,
            caption="",
            hint="",
        )
        self.steps.append(step)
        self.caption_suggestions[step.id] = suggestion
        try:
            self._write_sidecar(step)
        except Exception:
            log.exception("Capture metadata sidecar failed for step %s", step.id)
        self._sync_overlay()
        return step

    def _grab(self):
        overlay = self.overlay
        if overlay is not None:
            overlay.hide_for_capture()
        try:
            shot = self.grabber.grab()
        finally:
            if overlay is not None:
                overlay.restore_after_capture()
        geometry = getattr(shot, "geometry", None) or GrabGeometry(
            origin_x=0, origin_y=0, width=shot.width, height=shot.height, scale=1.0
        )
        return shot, geometry

    def _save_shot(self, shot) -> str:
        self._shot_index += 1
        name = f"rec-{uuid.uuid4().hex[:12]}.png"
        dest = Path(self.config.media_dir) / name
        shot.save(dest)
        probe = self.probe if self.probe is not None else WindowProbe()
        try:
            snapshot = probe.snapshot()
        except Exception:
            snapshot = {}
        geometry = getattr(shot, "geometry", None)
        dpi = snapshot.get("dpi_scale")
        if dpi in (None, ""):
            dpi = getattr(geometry, "scale", None) or 1.0
        self._last_shot_meta = {
            "path": dest,
            "snapshot": snapshot,
            "dpi_scale": float(dpi),
        }
        prefix = self.config.screenshot_prefix.strip("/").replace("\\", "/")
        return f"{prefix}/{name}" if prefix else name

    def _write_sidecar(self, step: SimStep) -> None:
        meta = self._last_shot_meta
        path = meta.get("path")
        if not path:
            name = Path(step.screenshot).name
            path = Path(self.config.media_dir) / name
        write_capture_metadata(
            path,
            step_id=step.id,
            probe_data=meta.get("snapshot") or {},
            dpi_scale=meta.get("dpi_scale"),
            masks=step.masks,
        )

    def _sync_overlay(self) -> None:
        if self.overlay is not None and hasattr(self.overlay, "set_step_count"):
            self.overlay.set_step_count(len(self.steps))


    def _flush_type_buffer(self, *, allow_grab: bool) -> None:
        if not self._type_buffer:
            return
        if self.steps and not allow_grab:
            last = self.steps[-1]
            self._emit_type_on_screenshot(last.screenshot, last.hotspot)
            return
        if self.steps and self._last_shot_meta.get("path"):
            last = self.steps[-1]
            self._emit_type_on_screenshot(last.screenshot, last.hotspot)
            return
        if not allow_grab:
            self._type_buffer = []
            return
        shot, geometry = self._grab()
        self._emit_type_step(shot, geometry, self._save_shot(shot))

    def _emit_type_on_screenshot(self, screenshot: str, hotspot: Rect) -> None:
        text = "".join(self._type_buffer)
        self._type_buffer = []
        if not text:
            return
        self._append_step(
            screenshot=screenshot,
            hotspot=Rect.from_dict(hotspot.to_dict()),
            action="type",
            accepted_answers=[text],
            suggestion=f"Type {text}",
        )


def _center_hotspot(shot, config: SessionConfig) -> Rect:
    return hotspot_around(
        shot.width / 2.0,
        shot.height / 2.0,
        image_w=shot.width,
        image_h=shot.height,
        width=config.hotspot_w,
        height=config.hotspot_h,
    )


def _key_label(token: str, char: str | None, mods: frozenset[str]) -> str:
    parts = [name.capitalize() if name != "cmd" else "Cmd" for name in MODIFIER_ORDER if name in mods]
    if token in KEY_STEP_NAMES:
        key_name = KEY_STEP_NAMES[token]
    elif token in NAV_KEYS:
        key_name = NAV_KEYS[token]
    elif token == "backspace":
        key_name = "Backspace"
    elif token == "space":
        key_name = "Space"
    elif len(token) == 1:
        key_name = token.upper()
    else:
        key_name = token.upper() if token.startswith("f") and token[1:].isdigit() else token.capitalize()
    parts.append(key_name)
    return "+".join(parts)
