"""Optional Windows UI Automation hotspot snap, behind a flag."""

from __future__ import annotations

import sys

from elearn.model import Rect


def snap_hotspot_to_element(click_x: float, click_y: float, fallback: Rect) -> Rect:
    """Return UI element bounds when UI Automation is cheaply available.

    The recorder keeps this off unless ``SessionConfig.snap_to_uia`` is true.
    Failures fall back to the click-centered rectangle.
    """
    if sys.platform != "win32":
        return fallback
    try:
        import uiautomation as auto  # type: ignore
    except Exception:
        return fallback
    try:
        element = auto.ControlFromPoint(int(click_x), int(click_y))
        if element is None:
            return fallback
        rect = element.BoundingRectangle
        width = float(rect.right - rect.left)
        height = float(rect.bottom - rect.top)
        if width <= 1 or height <= 1:
            return fallback
        return Rect(x=float(rect.left), y=float(rect.top), w=width, h=height)
    except Exception:
        return fallback
