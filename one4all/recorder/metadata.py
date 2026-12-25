"""Sidecar capture metadata stored next to each recorded screenshot."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from PIL import Image

from one4all.recorder.fingerprint import dhash_hex


def sidecar_path_for(screenshot: str | Path) -> Path:
    path = Path(screenshot)
    return path.with_suffix(".json")


def write_capture_metadata(
    screenshot_file: str | Path,
    *,
    step_id: str,
    probe_data: dict[str, Any],
    dpi_scale: float | None = None,
    masks=None,
) -> Path:
    image_path = Path(screenshot_file)
    with Image.open(image_path) as image:
        digest = dhash_hex(image, masks=masks)
    payload = {
        "step_id": step_id,
        "window_title": str(probe_data.get("window_title") or ""),
        "process_name": str(probe_data.get("process_name") or ""),
        "window_rect": dict(probe_data.get("window_rect") or {"x": 0, "y": 0, "w": 0, "h": 0}),
        "monitor_id": str(probe_data.get("monitor_id") or ""),
        "dpi_scale": float(dpi_scale if dpi_scale is not None else probe_data.get("dpi_scale") or 1.0),
        "dhash": digest,
    }
    dest = sidecar_path_for(image_path)
    dest.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return dest


def load_capture_metadata(screenshot_file: str | Path) -> dict[str, Any] | None:
    path = sidecar_path_for(screenshot_file)
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))
