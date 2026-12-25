"""Screenshot grabbers. mss is imported only when a live grab is requested."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from PIL import Image

from one4all.recorder.coords import GrabGeometry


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

    def __init__(self, *, monitor: int = 0, scale: float = 1.0):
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
            geometry = GrabGeometry(
                origin_x=float(mon.get("left", 0)),
                origin_y=float(mon.get("top", 0)),
                width=int(raw.size[0]),
                height=int(raw.size[1]),
                scale=self.scale,
            )
            return PillowShot(image=image, geometry=geometry)
