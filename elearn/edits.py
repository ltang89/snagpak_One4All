"""Replayable screenshot edits and the coordinate maps they imply."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from PIL import Image

EDIT_KINDS = ("crop", "cutout", "resize", "retouch")


@dataclass
class Edit:
    kind: str
    x: float = 0.0
    y: float = 0.0
    w: float = 0.0
    h: float = 0.0
    orientation: str = ""
    pos1: int = 0
    pos2: int = 0

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"kind": self.kind}
        if self.kind == "crop":
            data.update({"x": self.x, "y": self.y, "w": self.w, "h": self.h})
        elif self.kind == "cutout":
            data.update({"orientation": self.orientation, "pos1": self.pos1, "pos2": self.pos2})
        elif self.kind == "resize":
            data.update({"w": self.w, "h": self.h})
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Edit":
        return cls(
            kind=str(data["kind"]),
            x=float(data.get("x") or 0),
            y=float(data.get("y") or 0),
            w=float(data.get("w") or 0),
            h=float(data.get("h") or 0),
            orientation=str(data.get("orientation") or ""),
            pos1=int(data.get("pos1") or 0),
            pos2=int(data.get("pos2") or 0),
        )


def apply_edits(image: Image.Image, edits: list[Edit]) -> Image.Image:
    out = image.convert("RGB")
    for edit in edits:
        if edit.kind == "retouch":
            raise ValueError("retouch edits cannot be replayed")
        if edit.kind == "crop":
            box = (int(edit.x), int(edit.y), int(edit.x + edit.w), int(edit.y + edit.h))
            out = out.crop(box)
        elif edit.kind == "cutout":
            out = _cutout(out, edit)
        elif edit.kind == "resize":
            out = out.resize((max(1, int(edit.w)), max(1, int(edit.h))), Image.Resampling.LANCZOS)
        else:
            raise ValueError(f"unknown edit kind {edit.kind!r}")
    return out


def map_rect(rect: dict[str, float], edits: list[Edit], *, inverse: bool = False) -> dict[str, float] | None:
    """Map a rect through *edits*. Return None if a crop or cut-out removes it."""
    current = dict(rect)
    sequence = list(reversed(edits)) if inverse else list(edits)
    for edit in sequence:
        mapped = _unmap_rect(current, edit) if inverse else _map_rect(current, edit)
        if mapped is None:
            return None
        current = mapped
    return current


def replayable(edits: list[Edit]) -> bool:
    return all(edit.kind != "retouch" for edit in edits)


def _map_rect(rect: dict[str, float], edit: Edit) -> dict[str, float] | None:
    x, y, w, h = rect["x"], rect["y"], rect["w"], rect["h"]
    if edit.kind == "crop":
        nx, ny = x - edit.x, y - edit.y
        if nx + w <= 0 or ny + h <= 0 or nx >= edit.w or ny >= edit.h:
            return None
        return {"x": nx, "y": ny, "w": w, "h": h}
    if edit.kind == "cutout":
        return _map_cutout(x, y, w, h, edit)
    if edit.kind == "resize":
        return {"x": x, "y": y, "w": w, "h": h}
    return {"x": x, "y": y, "w": w, "h": h}


def _unmap_rect(rect: dict[str, float], edit: Edit) -> dict[str, float] | None:
    x, y, w, h = rect["x"], rect["y"], rect["w"], rect["h"]
    if edit.kind == "crop":
        return {"x": x + edit.x, "y": y + edit.y, "w": w, "h": h}
    if edit.kind == "cutout":
        return _unmap_cutout(x, y, w, h, edit)
    return {"x": x, "y": y, "w": w, "h": h}


def _cut_bounds(edit: Edit) -> tuple[int, int]:
    start, end = sorted((int(edit.pos1), int(edit.pos2)))
    return start, max(start + 1, end)


def _map_cutout(x: float, y: float, w: float, h: float, edit: Edit) -> dict[str, float] | None:
    start, end = _cut_bounds(edit)
    gap = end - start
    if edit.orientation == "vertical":
        if x >= end:
            return {"x": x - gap, "y": y, "w": w, "h": h}
        if x + w <= start:
            return {"x": x, "y": y, "w": w, "h": h}
        return None
    if y >= end:
        return {"x": x, "y": y - gap, "w": w, "h": h}
    if y + h <= start:
        return {"x": x, "y": y, "w": w, "h": h}
    return None


def _unmap_cutout(x: float, y: float, w: float, h: float, edit: Edit) -> dict[str, float]:
    start, end = _cut_bounds(edit)
    gap = end - start
    if edit.orientation == "vertical":
        if x >= start:
            return {"x": x + gap, "y": y, "w": w, "h": h}
        return {"x": x, "y": y, "w": w, "h": h}
    if y >= start:
        return {"x": x, "y": y + gap, "w": w, "h": h}
    return {"x": x, "y": y, "w": w, "h": h}


def _cutout(image: Image.Image, edit: Edit) -> Image.Image:
    start, end = _cut_bounds(edit)
    if edit.orientation == "vertical":
        start = max(0, min(image.width - 1, start))
        end = max(start + 1, min(image.width, end))
        left = image.crop((0, 0, start, image.height))
        right = image.crop((end, 0, image.width, image.height))
        out = Image.new("RGB", (left.width + right.width, image.height))
        out.paste(left, (0, 0))
        out.paste(right, (left.width, 0))
        return out
    start = max(0, min(image.height - 1, start))
    end = max(start + 1, min(image.height, end))
    top = image.crop((0, 0, image.width, start))
    bottom = image.crop((0, end, image.width, image.height))
    out = Image.new("RGB", (image.width, top.height + bottom.height))
    out.paste(top, (0, 0))
    out.paste(bottom, (0, top.height))
    return out
