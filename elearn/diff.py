"""Pixel diffs used for similar-screen scoring and hotspot change reports."""

from __future__ import annotations

from typing import Any, Iterable

from PIL import Image, ImageChops, ImageFilter

from elearn.fingerprint import blank_masks

TILE = 32
PIXEL_LIMIT = 24
HOTSPOT_CHANGE_SHARE = 0.08


def changed_mask(left: Image.Image, right: Image.Image, masks: Iterable[Any] | None = None) -> Image.Image:
    a = blank_masks(left, masks).convert("L").filter(ImageFilter.BoxBlur(1))
    b = blank_masks(right, masks).convert("L").filter(ImageFilter.BoxBlur(1))
    if a.size != b.size:
        b = b.resize(a.size, Image.Resampling.LANCZOS)
    return ImageChops.difference(a, b).point(lambda value: 255 if value > PIXEL_LIMIT else 0)


def changed_content_share(left: Image.Image, right: Image.Image, masks: Iterable[Any] | None = None) -> float:
    """Share of content tiles that differ after blanking *masks*."""
    changed = changed_mask(left, right, masks)
    content = _content_mask(blank_masks(left, masks), blank_masks(right, masks), changed)
    changed_tiles = _tile_flags(changed)
    content_tiles = _tile_flags(content)
    marked = [index for index, flag in enumerate(content_tiles) if flag or changed_tiles[index]]
    if not marked:
        return 0.0
    return sum(1 for index in marked if changed_tiles[index]) / len(marked)


def hotspot_changed(left: Image.Image, right: Image.Image, hotspot: dict[str, float], masks=None) -> bool:
    mask = changed_mask(left, right, masks)
    x = max(0, int(hotspot["x"]))
    y = max(0, int(hotspot["y"]))
    w = max(1, int(hotspot["w"]))
    h = max(1, int(hotspot["h"]))
    region = mask.crop((x, y, min(mask.width, x + w), min(mask.height, y + h)))
    if region.width == 0 or region.height == 0:
        return False
    pixels = list(region.get_flattened_data()) if hasattr(region, "get_flattened_data") else list(region.getdata())
    if not pixels:
        return False
    return (sum(1 for value in pixels if value) / len(pixels)) >= HOTSPOT_CHANGE_SHARE


def align_to(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    if image.size == size:
        return image.convert("RGB")
    return image.convert("RGB").resize(size, Image.Resampling.LANCZOS)


def _content_mask(left: Image.Image, right: Image.Image, changed: Image.Image) -> Image.Image:
    return ImageChops.lighter(ImageChops.lighter(_ink(left), _ink(right)), changed)


def _ink(image: Image.Image) -> Image.Image:
    gray = image.convert("L").filter(ImageFilter.BoxBlur(1))
    shifted = ImageChops.offset(gray, 2, 2)
    return ImageChops.difference(gray, shifted).point(lambda value: 255 if value > 24 else 0)


def _tile_flags(mask: Image.Image) -> bytes:
    width = max(1, mask.width // TILE)
    height = max(1, mask.height // TILE)
    return mask.resize((width, height), Image.Resampling.BOX).tobytes()
