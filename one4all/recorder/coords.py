"""Click-to-image coordinate math for DPI scaling and multi-monitor origins."""

from __future__ import annotations

from dataclasses import dataclass

from elearn.model import Rect


@dataclass(frozen=True)
class GrabGeometry:
    """Where a screenshot sits on the virtual desktop.

    ``origin_x`` / ``origin_y`` are the grab's top-left in the same coordinate
    space as incoming click points (often virtual-desktop pixels, which may be
    negative on a monitor placed left of the primary). ``scale`` converts those
    click units into screenshot pixels when the click space is logical and the
    grab is physical.
    """

    origin_x: float
    origin_y: float
    width: int
    height: int
    scale: float = 1.0


def click_to_image_pixels(click_x: float, click_y: float, geometry: GrabGeometry) -> tuple[int, int]:
    """Map a desktop click to integer pixels inside the grabbed image."""
    scale = geometry.scale if geometry.scale else 1.0
    x = int(round((click_x - geometry.origin_x) * scale))
    y = int(round((click_y - geometry.origin_y) * scale))
    x = max(0, min(geometry.width - 1, x))
    y = max(0, min(geometry.height - 1, y))
    return x, y


def hotspot_around(
    click_x: float,
    click_y: float,
    *,
    image_w: int,
    image_h: int,
    width: float = 64,
    height: float = 40,
) -> Rect:
    """Return a hotspot rectangle centered on the click and clamped to the image."""
    w = max(1.0, float(width))
    h = max(1.0, float(height))
    w = min(w, float(image_w))
    h = min(h, float(image_h))
    x = float(click_x) - w / 2.0
    y = float(click_y) - h / 2.0
    x = max(0.0, min(float(image_w) - w, x))
    y = max(0.0, min(float(image_h) - h, y))
    return Rect(x=x, y=y, w=w, h=h)
