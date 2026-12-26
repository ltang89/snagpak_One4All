"""Screenshot grabbers. mss is imported only when a live grab is requested."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from PIL import Image

from one4all.recorder.coords import GrabGeometry, MonitorRegion


class Shot(Protocol):
    width: int
    height: int
    geometry: GrabGeometry

    def save(self, path: str | Path) -> Path: ...


@dataclass
class PillowShot:
    image: Image.Image
    geometry: GrabGeometry

    @property
    def width(self) -> int:
        return self.image.width

    @property
    def height(self) -> int:
        return self.image.height

    def save(self, path: str | Path) -> Path:
        dest = Path(path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        self.image.save(dest)
        return dest


class MssGrabber:
    """Fast virtual-screen (or active monitor) grab using mss."""

    def __init__(self, *, monitor: int = 0, scale: float | None = None):
        self.monitor = monitor
        self.scale = scale

    def grab(self) -> PillowShot:
        import mss

        with mss.mss() as sct:
            monitors = sct.monitors
            index = self.monitor if 0 <= self.monitor < len(monitors) else 0
            mon = monitors[index]
            raw = sct.grab(mon)
            image = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
            geometry = _geometry_for_grab(sct, monitors, index, mon, raw.size, self.scale)
            return PillowShot(image=image, geometry=geometry)


def _geometry_for_grab(sct, monitors, index, mon, raw_size, scale_override) -> GrabGeometry:
    raw_w, raw_h = int(raw_size[0]), int(raw_size[1])
    logical_w = float(mon.get("width") or raw_w)
    logical_h = float(mon.get("height") or raw_h)
    scale = scale_override
    if scale is None:
        scale_x = (raw_w / logical_w) if logical_w else 1.0
        scale_y = (raw_h / logical_h) if logical_h else 1.0
        scale = scale_x if abs(scale_x - scale_y) < 0.05 else scale_x
    regions: list[MonitorRegion] = []
    if index == 0 and len(monitors) > 2:
        image_x = 0.0
        for item in monitors[1:]:
            item_raw = sct.grab(item)
            item_scale = (item_raw.size[0] / float(item.get("width") or item_raw.size[0])) if item.get("width") else 1.0
            regions.append(
                MonitorRegion(
                    left=float(item.get("left", 0)),
                    top=float(item.get("top", 0)),
                    width=float(item.get("width") or item_raw.size[0]),
                    height=float(item.get("height") or item_raw.size[1]),
                    scale=item_scale,
                    image_x=image_x,
                    image_y=0.0,
                )
            )
            image_x += float(item_raw.size[0])
    return GrabGeometry(
        origin_x=float(mon.get("left", 0)),
        origin_y=float(mon.get("top", 0)),
        width=raw_w,
        height=raw_h,
        scale=float(scale or 1.0),
        monitors=tuple(regions),
    )
