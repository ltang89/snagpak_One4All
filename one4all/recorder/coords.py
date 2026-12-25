"""Click-to-image coordinate math for DPI scaling and multi-monitor origins."""

from __future__ import annotations

from dataclasses import dataclass, field

from elearn.model import Rect


@dataclass(frozen=True)
class MonitorRegion:
    """One monitor's logical desktop rect and its physical image placement."""

    left: float
    top: float
    width: float
    height: float
    scale: float = 1.0
    image_x: float = 0.0
    image_y: float = 0.0


@dataclass(frozen=True)
class GrabGeometry:
    """Where a screenshot sits on the virtual desktop.

    ``origin_x`` / ``origin_y`` are the grab's top-left in the same coordinate
    space as incoming click points (often virtual-desktop pixels, which may be
    negative on a monitor placed left of the primary). ``scale`` converts those
    click units into screenshot pixels when the click space is logical and the
    grab is physical. ``monitors`` overrides the single scale when a virtual
    grab spans displays with different DPI.
    """

    origin_x: float
    origin_y: float
    width: int
    height: int
    scale: float = 1.0
    monitors: tuple[MonitorRegion, ...] = field(default_factory=tuple)


def click_to_image_pixels(click_x: float, click_y: float, geometry: GrabGeometry) -> tuple[int, int]:
    """Map a desktop click to integer pixels inside the grabbed image."""
    if geometry.monitors:
        for monitor in geometry.monitors:
            if (
                monitor.left <= click_x < monitor.left + monitor.width
                and monitor.top <= click_y < monitor.top + monitor.height
            ):
                scale = monitor.scale if monitor.scale else 1.0
                x = int(round(monitor.image_x + (click_x - monitor.left) * scale))
                y = int(round(monitor.image_y + (click_y - monitor.top) * scale))
                return _clamp_pixel(x, y, geometry)
    scale = geometry.scale if geometry.scale else 1.0
    x = int(round((click_x - geometry.origin_x) * scale))
    y = int(round((click_y - geometry.origin_y) * scale))
    return _clamp_pixel(x, y, geometry)


def desktop_rect_to_image(
    left: float,
    top: float,
    right: float,
    bottom: float,
    geometry: GrabGeometry,
) -> Rect:
    """Convert a desktop-space rectangle into clamped image-pixel coordinates."""
    x1, y1 = click_to_image_pixels(left, top, geometry)
    x2, y2 = click_to_image_pixels(max(left, right - 1), max(top, bottom - 1), geometry)
    x = float(min(x1, x2))
    y = float(min(y1, y2))
    w = float(max(1, abs(x2 - x1) + 1))
    h = float(max(1, abs(y2 - y1) + 1))
    w = min(w, float(geometry.width) - x)
    h = min(h, float(geometry.height) - y)
    return Rect(x=x, y=y, w=max(1.0, w), h=max(1.0, h))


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


def _clamp_pixel(x: int, y: int, geometry: GrabGeometry) -> tuple[int, int]:
    x = max(0, min(geometry.width - 1, x))
    y = max(0, min(geometry.height - 1, y))
    return x, y
