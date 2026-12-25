"""Optional Windows UI Automation hotspot snap, behind a flag."""

from __future__ import annotations

import sys

from elearn.model import Rect
from one4all.recorder.coords import GrabGeometry, desktop_rect_to_image


def snap_hotspot_to_element(
    click_x: float,
    click_y: float,
    fallback: Rect,
    geometry: GrabGeometry | None = None,
) -> Rect:
    """Return UI element bounds in image pixels when UI Automation is available."""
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
        if geometry is None:
            return Rect(x=float(rect.left), y=float(rect.top), w=width, h=height)
        return desktop_rect_to_image(rect.left, rect.top, rect.right, rect.bottom, geometry)
    except Exception:
        return fallback
