"""Detect whether global click recording can run on this session."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass


WAYLAND_MESSAGE = (
    "Simulation recording is not supported yet on Wayland. "
    "Use Windows, or a Linux X11 session, to record clicks."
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
) -> RecordingSupport:
    """Return whether this environment can record global clicks and screenshots."""
    plat = sys.platform if platform is None else platform
    if plat == "win32":
        return RecordingSupport(True, "windows", "Windows global hooks and mss screenshots.")
    env_session = os.environ.get("XDG_SESSION_TYPE", "") if session_type is None else session_type
    env_wayland = os.environ.get("WAYLAND_DISPLAY", "") if wayland_display is None else wayland_display
    session = (env_session or "").lower()
    if session == "wayland" or bool(env_wayland):
        return RecordingSupport(False, "wayland", WAYLAND_MESSAGE)
    if plat.startswith("linux"):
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
