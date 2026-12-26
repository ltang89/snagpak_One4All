"""64-bit dHash for matching near-identical simulation screenshots."""

from __future__ import annotations

from typing import Any, Iterable

from PIL import Image, ImageDraw


def dhash_hex(image: Image.Image, masks: Iterable[Any] | None = None) -> str:
    """Return a 16-hex-digit dHash of *image*.

    Mask rects are blanked first so clocks, badges, and redacted fields do not
    dominate the fingerprint. The image is then reduced to a 9x8 grayscale copy.
    """
    gray = _blank_masks(image, masks).convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    pixels = list(gray.get_flattened_data()) if hasattr(gray, "get_flattened_data") else list(gray.getdata())
    bits = 0
    for row in range(8):
        for col in range(8):
            left = pixels[row * 9 + col]
            right = pixels[row * 9 + col + 1]
            bits = (bits << 1) | (1 if left > right else 0)
    return f"{bits:016x}"


def hamming_distance(left: str, right: str) -> int:
    return (int(left, 16) ^ int(right, 16)).bit_count()


def _blank_masks(image: Image.Image, masks: Iterable[Any] | None) -> Image.Image:
    canvas = image.convert("RGB")
    if not masks:
        return canvas
    draw = ImageDraw.Draw(canvas)
    for mask in masks:
        if isinstance(mask, dict):
            x, y, w, h = mask["x"], mask["y"], mask["w"], mask["h"]
        else:
            x, y, w, h = mask.x, mask.y, mask.w, mask.h
        draw.rectangle((x, y, x + w, y + h), fill=(128, 128, 128))
    return canvas
