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


def step_sidecar_path_for(screenshot: str | Path, step_id: str) -> Path:
    path = Path(screenshot)
    return path.with_name(f"{path.stem}.{step_id}.json")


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
    capture_path = sidecar_path_for(image_path)
    existing = load_capture_metadata(image_path) or {}
    step_ids = list(existing.get("step_ids") or [])
    if existing.get("step_id") and existing["step_id"] not in step_ids:
        step_ids.append(existing["step_id"])
    if step_id not in step_ids:
        step_ids.append(step_id)
    capture_payload = dict(payload)
    capture_payload["step_id"] = step_ids[0]
    capture_payload["step_ids"] = step_ids
    capture_path.write_text(json.dumps(capture_payload, indent=2) + "\n", encoding="utf-8")
    step_path = step_sidecar_path_for(image_path, step_id)
    step_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return step_path


def load_capture_metadata(screenshot_file: str | Path) -> dict[str, Any] | None:
    path = sidecar_path_for(screenshot_file)
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def load_step_metadata(screenshot_file: str | Path, step_id: str) -> dict[str, Any] | None:
    path = step_sidecar_path_for(screenshot_file, step_id)
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    data = load_capture_metadata(screenshot_file)
    if data and data.get("step_id") == step_id:
        return data
    return None
