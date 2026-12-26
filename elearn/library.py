"""Course-level screenshot library: assets, lineage, and replacement."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

from elearn.diff import align_to, hotspot_changed
from elearn.edits import Edit, apply_edits, map_rect, replayable
from elearn.fingerprint import dhash_hex
from elearn.model import Asset, CaptureInfo, Course
from elearn.paths import confined_resolve, is_safe_media_path


@dataclass
class HotspotFlag:
    step_id: str
    reason: str
    suggested: dict[str, float] | None = None


@dataclass
class ReplaceReport:
    asset_id: str
    file: str
    updated_assets: list[str] = field(default_factory=list)
    skipped_assets: list[str] = field(default_factory=list)
    hotspot_flags: list[HotspotFlag] = field(default_factory=list)


def find_asset(course: Course, asset_id: str) -> Asset:
    for asset in course.assets:
        if asset.id == asset_id:
            return asset
    raise KeyError(f"no asset with id {asset_id!r}")


def root_asset(course: Course, asset_id: str) -> Asset:
    seen: set[str] = set()
    current = find_asset(course, asset_id)
    while current.source:
        if current.id in seen:
            raise ValueError(f"asset lineage cycle at {current.id!r}")
        seen.add(current.id)
        current = find_asset(course, current.source)
    return current


def asset_masks(course: Course, asset_id: str) -> list[dict]:
    masks = []
    for lesson in course.lessons:
        for block in lesson.blocks:
            if block.type != "sim":
                continue
            for step in block.steps:
                if step.asset == asset_id or (not step.asset and _step_file(course, step) == find_asset(course, asset_id).file):
                    masks.extend(mask.to_dict() for mask in step.masks)
    return masks


def add_asset(
    course: Course,
    course_dir: str | Path,
    file: str,
    *,
    asset_id: str | None = None,
    capture: dict | CaptureInfo | None = None,
    source: str = "",
    edits: list[Edit] | None = None,
) -> Asset:
    if not is_safe_media_path(file):
        raise ValueError(f"unsafe media path {file!r}")
    path = confined_resolve(Path(course_dir), file)
    if not path.is_file():
        raise FileNotFoundError(file)
    with Image.open(path) as image:
        digest = dhash_hex(image)
    info = capture if isinstance(capture, CaptureInfo) else CaptureInfo.from_dict(capture or {})
    asset = Asset(
        id=asset_id or f"asset-{uuid.uuid4().hex[:10]}",
        file=file,
        dhash=digest,
        capture=info if info.present() else None,
        source=source,
        edits=list(edits or []),
    )
    if any(item.id == asset.id for item in course.assets):
        raise ValueError(f"duplicate asset id {asset.id!r}")
    course.assets.append(asset)
    course.schema_version = 2
    return asset


def adopt_screenshot_paths(course: Course, course_dir: str | Path) -> list[Asset]:
    """Create one asset per distinct screenshot or image path and point users at it."""
    created: list[Asset] = []
    by_file = {asset.file: asset for asset in course.assets}
    for lesson in course.lessons:
        for block in lesson.blocks:
            if block.type == "sim":
                for step in block.steps:
                    if step.asset:
                        continue
                    asset = by_file.get(step.screenshot)
                    if asset is None:
                        asset = _asset_for_path(course, course_dir, step.screenshot)
                        by_file[asset.file] = asset
                        created.append(asset)
                    step.asset = asset.id
                    step.screenshot = asset.file
            elif block.type == "image" and not block.asset and block.src:
                asset = by_file.get(block.src)
                if asset is None:
                    asset = _asset_for_path(course, course_dir, block.src)
                    by_file[asset.file] = asset
                    created.append(asset)
                block.asset = asset.id
                block.src = asset.file
    course.schema_version = 2
    resolve_asset_paths(course)
    return created


def add_edit(
    course: Course,
    course_dir: str | Path,
    source_id: str,
    edits: list[Edit],
    *,
    asset_id: str | None = None,
) -> Asset:
    source = find_asset(course, source_id)
    source_path = confined_resolve(Path(course_dir), source.file)
    with Image.open(source_path) as image:
        edited = apply_edits(image, edits)
    name = f"media/{(asset_id or 'edit')}-{uuid.uuid4().hex[:8]}.png"
    dest = Path(course_dir) / name
    dest.parent.mkdir(parents=True, exist_ok=True)
    edited.save(dest)
    return add_asset(
        course,
        course_dir,
        name,
        asset_id=asset_id,
        capture=source.capture,
        source=source.id,
        edits=edits,
    )


def replace_asset(course: Course, course_dir: str | Path, asset_id: str, new_file: str) -> ReplaceReport:
    """Replace the original capture and replay derived edits onto new files."""
    root = root_asset(course, asset_id)
    if not is_safe_media_path(new_file):
        raise ValueError(f"unsafe media path {new_file!r}")
    new_path = confined_resolve(Path(course_dir), new_file)
    if not new_path.is_file():
        raise FileNotFoundError(new_file)
    old_root_file = root.file
    old_images = {asset.id: _open(course_dir, asset.file) for asset in course.assets}
    root.file = new_file
    with Image.open(new_path) as image:
        root.dhash = dhash_hex(image)
    report = ReplaceReport(asset_id=root.id, file=new_file, updated_assets=[root.id])
    for asset in course.assets:
        if asset.id == root.id or root_asset(course, asset.id).id != root.id:
            continue
        if not replayable(asset.edits):
            report.skipped_assets.append(asset.id)
            continue
        with Image.open(new_path) as image:
            replayed = apply_edits(image, _lineage_edits(course, asset))
        name = f"media/{asset.id}-{uuid.uuid4().hex[:8]}.png"
        dest = Path(course_dir) / name
        replayed.save(dest)
        asset.file = name
        asset.dhash = dhash_hex(replayed)
        report.updated_assets.append(asset.id)
    resolve_asset_paths(course)
    report.hotspot_flags = _hotspot_flags(course, course_dir, old_images, report.updated_assets)
    del old_root_file
    return report


def resolve_asset_paths(course: Course) -> None:
    by_id = {asset.id: asset for asset in course.assets}
    for lesson in course.lessons:
        for block in lesson.blocks:
            if block.type == "image" and block.asset:
                asset = by_id.get(block.asset)
                if asset is not None:
                    block.src = asset.file
            if block.type != "sim":
                continue
            for step in block.steps:
                if not step.asset:
                    continue
                asset = by_id.get(step.asset)
                if asset is not None:
                    step.screenshot = asset.file


def usages(course: Course, asset_id: str) -> list[tuple[str, str]]:
    found = []
    for lesson in course.lessons:
        for block in lesson.blocks:
            if block.type == "image" and block.asset == asset_id:
                found.append(("block", block.id))
            if block.type != "sim":
                continue
            for step in block.steps:
                if step.asset == asset_id:
                    found.append(("step", step.id))
    return found


def _asset_for_path(course: Course, course_dir: str | Path, file: str) -> Asset:
    capture = _sidecar_capture(course_dir, file)
    return add_asset(course, course_dir, file, capture=capture)


def _sidecar_capture(course_dir: str | Path, file: str) -> dict | None:
    path = Path(course_dir) / file
    sidecar = path.with_suffix(".json")
    if not sidecar.is_file():
        return None
    import json

    data = json.loads(sidecar.read_text(encoding="utf-8"))
    return {
        "window_title": data.get("window_title") or "",
        "process_name": data.get("process_name") or "",
        "window_rect": data.get("window_rect") or {},
        "monitor_id": data.get("monitor_id") or "",
        "dpi_scale": data.get("dpi_scale") or 1.0,
        "dhash": data.get("dhash") or "",
    }


def _lineage_edits(course: Course, asset: Asset) -> list[Edit]:
    chain: list[Edit] = []
    current = asset
    seen: set[str] = set()
    while current.source:
        if current.id in seen:
            break
        seen.add(current.id)
        chain = list(current.edits) + chain
        current = find_asset(course, current.source)
    return chain


def _open(course_dir: str | Path, file: str) -> Image.Image:
    with Image.open(confined_resolve(Path(course_dir), file)) as image:
        return image.convert("RGB")


def _step_file(course: Course, step) -> str:
    if step.asset:
        try:
            return find_asset(course, step.asset).file
        except KeyError:
            return step.screenshot
    return step.screenshot


def _hotspot_flags(course: Course, course_dir, old_images: dict, updated_ids: list[str]) -> list[HotspotFlag]:
    flags: list[HotspotFlag] = []
    updated = set(updated_ids)
    for lesson in course.lessons:
        for block in lesson.blocks:
            if block.type != "sim":
                continue
            for step in block.steps:
                asset_id = step.asset
                if asset_id not in updated:
                    continue
                asset = find_asset(course, asset_id)
                before = old_images.get(asset_id)
                if before is None:
                    continue
                after = _open(course_dir, asset.file)
                aligned_before = align_to(before, after.size)
                hotspot = step.hotspot.to_dict()
                if before.size != after.size:
                    mapped = map_rect(hotspot, asset.edits, inverse=False)
                    flags.append(HotspotFlag(step.id, "image size changed", mapped or hotspot))
                    continue
                if hotspot_changed(aligned_before, after, hotspot, step.masks):
                    flags.append(HotspotFlag(step.id, "hotspot pixels changed"))
    return flags
