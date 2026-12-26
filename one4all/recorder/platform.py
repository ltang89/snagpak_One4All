"""Detect whether global click recording can run on this session."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass


WAYLAND_MESSAGE = (
    "Simulation recording is not supported yet on Wayland. "
    "Use Windows, or a Linux X11 session, to record clicks."
)
NO_DISPLAY_MESSAGE = (
    "Simulation recording needs an X11 display. "
    "DISPLAY is not set, so global hooks cannot start."
)


@dataclass(frozen=True)
class RecordingSupport:
    supported: bool
    backend: str
    message: str


def recording_support(
    *,
    platform: str | None = None,
    session_type: str | None = None,
    wayland_display: str | None = None,
    display: str | None = None,
) -> RecordingSupport:
    """Return whether this environment can record global clicks and screenshots."""
    plat = sys.platform if platform is None else platform
    if plat == "win32":
        return RecordingSupport(True, "windows", "Windows global hooks and mss screenshots.")
    env_session = os.environ.get("XDG_SESSION_TYPE", "") if session_type is None else session_type
    env_wayland = os.environ.get("WAYLAND_DISPLAY", "") if wayland_display is None else wayland_display
    env_display = os.environ.get("DISPLAY", "") if display is None else display
    session = (env_session or "").lower()
    if session == "wayland" or bool(env_wayland):
        return RecordingSupport(False, "wayland", WAYLAND_MESSAGE)
    if plat.startswith("linux"):
        # Explicit session_type='x11' from tests still requires a display for live hooks.
        if not env_display:
            return RecordingSupport(False, "x11", NO_DISPLAY_MESSAGE)
        return RecordingSupport(
            True,
            "x11",
            "Linux X11 best-effort recording with pynput and mss.",
        )
    return RecordingSupport(
        False,
        plat or "unknown",
        f"Simulation recording is not supported yet on {plat or 'this platform'}.",
    )
