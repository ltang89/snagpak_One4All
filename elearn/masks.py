"""Apply blur and pixelate masks to screenshots with Pillow."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageFilter


def _clamp_rect(rect: dict, width: int, height: int) -> tuple[int, int, int, int]:
    x = max(0, int(rect["x"]))
    y = max(0, int(rect["y"]))
    w = max(0, int(rect["w"]))
    h = max(0, int(rect["h"]))
    x2 = min(width, x + w)
    y2 = min(height, y + h)
    return x, y, x2, y2


def apply_masks(image: Image.Image, masks: list[dict]) -> Image.Image:
    """Return a copy of *image* with each mask region blurred or pixelated."""
    out = image.convert("RGBA")
    for mask in masks:
        style = mask.get("style", "blur")
        x1, y1, x2, y2 = _clamp_rect(mask, out.width, out.height)
        if x2 <= x1 or y2 <= y1:
            continue
        region = out.crop((x1, y1, x2, y2))
        if style == "pixelate":
            block = max(4, min(region.width, region.height) // 8 or 4)
            small = region.resize(
                (max(1, region.width // block), max(1, region.height // block)),
                Image.Resampling.NEAREST,
            )
            region = small.resize(region.size, Image.Resampling.NEAREST)
        else:
            radius = max(6, min(region.width, region.height) // 6 or 6)
            region = region.filter(ImageFilter.GaussianBlur(radius=radius))
        out.paste(region, (x1, y1))
    return out


def render_masked_screenshot(src: str | Path, masks: list[dict], dest: str | Path) -> Path:
    """Load *src*, apply *masks*, and write the result to *dest*."""
    dest_path = Path(dest)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src) as image:
        apply_masks(image, masks).save(dest_path)
    return dest_path
