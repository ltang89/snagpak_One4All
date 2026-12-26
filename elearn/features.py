"""Locate a cropped, resized, or cut-out image inside another screenshot."""

from __future__ import annotations

from dataclasses import dataclass

from PIL import Image, ImageChops, ImageStat

from elearn.edits import Edit, apply_edits
from elearn.fingerprint import blank_masks

WORK_SIDE = 160
MATCH_SCORE = 14.0
VERIFY_SCORE = 4.0
CUT_GAP = 8
SCALES = (1.0, 0.75, 0.5, 1.25)


@dataclass
class Location:
    edits: list[Edit]
    score: float


def locate(part: Image.Image, whole: Image.Image, masks=None) -> Location | None:
    """Return edits that turn *whole* into *part*, or None if they do not match."""
    part_rgb = blank_masks(part, masks)
    whole_rgb = blank_masks(whole, masks)
    candidates = []
    direct = _best_crop(part_rgb, whole_rgb)
    if direct is not None:
        candidates.append(direct)
    cut = _locate_cutout(part_rgb, whole_rgb)
    if cut is not None:
        candidates.append(cut)
    best = None
    best_score = VERIFY_SCORE
    for candidate in candidates:
        score = _verify(part_rgb, whole_rgb, candidate.edits)
        if score <= best_score:
            best = candidate
            best_score = score
    return best


def _verify(part: Image.Image, whole: Image.Image, edits: list[Edit]) -> float:
    try:
        rebuilt = apply_edits(whole, edits) if edits else whole.convert("RGB")
    except ValueError:
        return 999.0
    if rebuilt.size != part.size:
        rebuilt = rebuilt.resize(part.size, Image.Resampling.BOX)
    diff = ImageChops.difference(part.convert("L"), rebuilt.convert("L"))
    return float(ImageStat.Stat(diff).mean[0])


def _best_crop(part: Image.Image, whole: Image.Image) -> Location | None:
    best: Location | None = None
    for scale in SCALES:
        found = _crop_at_scale(part, whole, scale)
        if found is None:
            continue
        if best is None or found.score < best.score:
            best = found
    return best


def _crop_at_scale(part: Image.Image, whole: Image.Image, scale: float) -> Location | None:
    sample = part if scale == 1.0 else part.resize(
        (max(8, int(round(part.width / scale))), max(8, int(round(part.height / scale)))),
        Image.Resampling.BOX,
    )
    if sample.width > whole.width + 2 or sample.height > whole.height + 2:
        return None
    hit = _slide(sample, whole)
    if hit is None:
        return None
    dx, dy, score = hit
    crop_w = float(sample.width)
    crop_h = float(sample.height)
    edits: list[Edit] = []
    cropped = abs(dx) > 2 or abs(dy) > 2 or abs(crop_w - whole.width) > 3 or abs(crop_h - whole.height) > 3
    if cropped:
        edits.append(Edit(kind="crop", x=float(dx), y=float(dy), w=crop_w, h=crop_h))
    if abs(part.width - crop_w) > 2 or abs(part.height - crop_h) > 2:
        edits.append(Edit(kind="resize", w=float(part.width), h=float(part.height)))
    return Location(edits=edits, score=score)


def _slide(part: Image.Image, whole: Image.Image) -> tuple[int, int, float] | None:
    scale = min(1.0, WORK_SIDE / max(whole.size))
    part_g = _scaled(part, scale)
    whole_g = _scaled(whole, scale)
    if part_g.width > whole_g.width or part_g.height > whole_g.height:
        return None
    best = _scan(part_g, whole_g, 2 if max(whole_g.size) > 80 else 1)
    if best is None or best[2] > MATCH_SCORE:
        return None
    refined = _scan_window(part_g, whole_g, best[0], best[1], best[2])
    return int(round(refined[0] / scale)), int(round(refined[1] / scale)), refined[2]


def _scaled(image: Image.Image, scale: float) -> Image.Image:
    gray = image.convert("L")
    if scale >= 1.0:
        return gray
    return gray.resize(
        (max(1, int(gray.width * scale)), max(1, int(gray.height * scale))),
        Image.Resampling.BOX,
    )


def _scan(part: Image.Image, whole: Image.Image, step: int) -> tuple[int, int, float] | None:
    best = None
    for y in range(0, whole.height - part.height + 1, step):
        for x in range(0, whole.width - part.width + 1, step):
            score = _sad(part, whole, x, y)
            if best is None or score < best[2]:
                best = (x, y, score)
    return best


def _scan_window(part: Image.Image, whole: Image.Image, x: int, y: int, score: float) -> tuple[int, int, float]:
    best = (x, y, score)
    for yy in range(max(0, y - 2), min(whole.height - part.height, y + 2) + 1):
        for xx in range(max(0, x - 2), min(whole.width - part.width, x + 2) + 1):
            current = _sad(part, whole, xx, yy)
            if current < best[2]:
                best = (xx, yy, current)
    return best


def _sad(part: Image.Image, whole: Image.Image, x: int, y: int) -> float:
    region = whole.crop((x, y, x + part.width, y + part.height))
    diff = ImageChops.difference(part, region)
    return float(ImageStat.Stat(diff).mean[0])


def _locate_cutout(part: Image.Image, whole: Image.Image) -> Location | None:
    for orientation, length in (("horizontal", part.height), ("vertical", part.width)):
        if length < 40:
            continue
        split = length // 2
        first, second = _split(part, orientation, split)
        left = _best_crop(first, whole)
        right = _best_crop(second, whole)
        if left is None or right is None:
            continue
        gap = _cut_gap(left, right, orientation, first, second, whole)
        if gap is None:
            continue
        return Location(
            edits=[Edit(kind="cutout", orientation=orientation, pos1=gap[0], pos2=gap[1])],
            score=(left.score + right.score) / 2,
        )
    return None


def _cut_gap(left: Location, right: Location, orientation: str, first: Image.Image, second: Image.Image, whole: Image.Image):
    a = _region(left, first, whole)
    b = _region(right, second, whole)
    if orientation == "horizontal":
        pos1, pos2 = int(round(a[1] + a[3])), int(round(b[1]))
    else:
        pos1, pos2 = int(round(a[0] + a[2])), int(round(b[0]))
    if pos2 - pos1 < CUT_GAP:
        return None
    return pos1, pos2


def _region(location: Location, part: Image.Image, whole: Image.Image) -> tuple[float, float, float, float]:
    for edit in location.edits:
        if edit.kind == "crop":
            return edit.x, edit.y, edit.w, edit.h
    return 0.0, 0.0, float(min(part.width, whole.width)), float(min(part.height, whole.height))


def _split(image: Image.Image, orientation: str, split: int) -> tuple[Image.Image, Image.Image]:
    if orientation == "vertical":
        return image.crop((0, 0, split, image.height)), image.crop((split, 0, image.width, image.height))
    return image.crop((0, 0, image.width, split)), image.crop((0, split, image.width, image.height))
