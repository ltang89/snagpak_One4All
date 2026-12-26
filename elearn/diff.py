"""Pixel diffs used for similar-screen scoring and hotspot change reports."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

from PIL import Image, ImageChops, ImageFilter

from elearn.fingerprint import blank_masks

TILE = 32
TILE_CELLS = 4
TILE_SIGNATURE_LIMIT = 12
PIXEL_LIMIT = 24
HOTSPOT_CHANGE_SHARE = 0.08


@dataclass(frozen=True)
class TileSignature:
    """Per-asset tile means and content flags, computed once and reused for pairs."""

    small: Image.Image
    content: Image.Image


def changed_content_share(left: Image.Image, right: Image.Image, masks: Iterable[Any] | None = None) -> float:
    """Share of content tiles that differ after blanking *masks*."""
    return signature_share(tile_signature(left, masks), tile_signature(right, masks))


def tile_signature(image: Image.Image, masks: Iterable[Any] | None = None) -> TileSignature:
    """Cache 32 px tile means and content flags after blanking *masks*."""
    gray = blank_masks(image, masks).convert("L").filter(ImageFilter.BoxBlur(1))
    width, height = gray.size
    tiles_w = max(1, width // TILE)
    tiles_h = max(1, height // TILE)
    small = gray.resize((tiles_w * TILE_CELLS, tiles_h * TILE_CELLS), Image.Resampling.BOX)
    shifted = ImageChops.offset(gray, 2, 2)
    ink = ImageChops.difference(gray, shifted).point(lambda value: 255 if value > PIXEL_LIMIT else 0)
    content = ink.resize((tiles_w, tiles_h), Image.Resampling.BOX)
    return TileSignature(small=small, content=content)


def signature_share(left: TileSignature, right: TileSignature) -> float:
    """Share of content tiles whose cached means differ."""
    small_right = right.small
    content_right = right.content
    if small_right.size != left.small.size:
        small_right = small_right.resize(left.small.size, Image.Resampling.BOX)
        content_right = content_right.resize(left.content.size, Image.Resampling.BOX)
    changed = ImageChops.difference(left.small, small_right).point(
        lambda value: 255 if value > TILE_SIGNATURE_LIMIT else 0
    )
    changed_tiles = changed.resize(left.content.size, Image.Resampling.BOX).tobytes()
    content_tiles = ImageChops.lighter(left.content, content_right).tobytes()
    marked = 0
    differed = 0
    for content_flag, changed_flag in zip(content_tiles, changed_tiles):
        if content_flag or changed_flag:
            marked += 1
            if changed_flag:
                differed += 1
    if not marked:
        return 0.0
    return differed / marked


def hotspot_changed(left: Image.Image, right: Image.Image, hotspot: dict[str, float], masks=None) -> bool:
    """Return True when at least 8% of the hotspot's pixels changed.

    A pixel counts as changed when any RGB channel differs by more than 24.
    After a size-only scale the limit is 40, so resampling noise is ignored.
    The images are not blurred first, so a scatter of changed pixels is not
    inflated into neighboring pixels. The hotspot is clamped to the image.
    """
    limit = PIXEL_LIMIT
    if left.size != right.size:
        right = right.resize(left.size, Image.Resampling.LANCZOS)
        limit = 56
    box = clamp_box(hotspot, left.size)
    if box is None:
        return False
    a = blank_masks(left, masks).crop(box)
    b = blank_masks(right, masks).crop(box)
    diff = ImageChops.difference(a, b)
    red, green, blue = diff.split()
    peak = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    pixels = list(peak.get_flattened_data()) if hasattr(peak, "get_flattened_data") else list(peak.getdata())
    if not pixels:
        return False
    changed = sum(1 for value in pixels if value > limit)
    return (changed / len(pixels)) >= HOTSPOT_CHANGE_SHARE


def clamp_box(hotspot: dict[str, float], size: tuple[int, int]) -> tuple[int, int, int, int] | None:
    width, height = size
    left = max(0, min(width, int(hotspot["x"])))
    top = max(0, min(height, int(hotspot["y"])))
    right = max(0, min(width, int(hotspot["x"] + hotspot["w"])))
    bottom = max(0, min(height, int(hotspot["y"] + hotspot["h"])))
    if right <= left or bottom <= top:
        return None
    return left, top, right, bottom


def align_to(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    if image.size == size:
        return image.convert("RGB")
    return image.convert("RGB").resize(size, Image.Resampling.LANCZOS)
