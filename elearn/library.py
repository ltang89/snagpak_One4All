"""Course-level screenshot library: assets, lineage, and replacement."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

from elearn.diff import hotspot_changed
from elearn.edits import Edit, apply_edits, replayable
from elearn.fingerprint import dhash_hex
from elearn.model import Asset, CaptureInfo, Course, effective_masks
from elearn.paths import confined_dest, confined_resolve, is_safe_media_path

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")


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


def require_id(value: str, kind: str) -> str:
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError(f"unsafe {kind} id {value!r}")
    return value


def asset_masks(course: Course, asset_id: str) -> list[dict]:
    masks = []
    family = _family_ids(course, asset_id)
    for lesson in course.lessons:
        for block in lesson.blocks:
            if block.type != "sim":
                continue
            for step in block.steps:
                if step.asset in family or (not step.asset and _step_file(course, step) == find_asset(course, asset_id).file):
                    masks.extend(mask.to_dict() for mask in effective_masks(block, step))
    return masks


def _family_ids(course: Course, asset_id: str) -> set[str]:
    root_id = root_asset(course, asset_id).id
    found = {root_id}
    for asset in course.assets:
        try:
            if root_asset(course, asset.id).id == root_id:
                found.add(asset.id)
        except (KeyError, ValueError):
            continue
    return found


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
    chosen = asset_id or f"asset-{uuid.uuid4().hex[:10]}"
    require_id(chosen, "asset")
    asset = Asset(
        id=chosen,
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
    require_id(source_id, "asset")
    source = find_asset(course, source_id)
    if asset_id is not None:
        require_id(asset_id, "asset")
    source_path = confined_resolve(Path(course_dir), source.file)
    with Image.open(source_path) as image:
        edited = apply_edits(image, edits)
    name = f"media/edit-{uuid.uuid4().hex[:8]}.png"
    dest = confined_dest(Path(course_dir), name)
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
    require_id(root.id, "asset")
    if not is_safe_media_path(new_file):
        raise ValueError(f"unsafe media path {new_file!r}")
    new_path = confined_resolve(Path(course_dir), new_file)
    if not new_path.is_file():
        raise FileNotFoundError(new_file)
    old_images = {asset.id: _open(course_dir, asset.file) for asset in course.assets}
    with Image.open(new_path) as image:
        new_root = image.convert("RGB")
        root_hash = dhash_hex(image)
    planned: list[tuple[Asset, str, Image.Image, str]] = []
    skipped: list[str] = []
    for asset in course.assets:
        if asset.id == root.id or root_asset(course, asset.id).id != root.id:
            continue
        require_id(asset.id, "asset")
        if not replayable(asset.edits):
            skipped.append(asset.id)
            continue
        replayed = apply_edits(new_root, _lineage_edits(course, asset))
        name = f"media/edit-{uuid.uuid4().hex[:8]}.png"
        confined_dest(Path(course_dir), name)
        planned.append((asset, name, replayed, dhash_hex(replayed)))
    new_images = {root.id: new_root}
    for asset, _name, replayed, _digest in planned:
        new_images[asset.id] = replayed
    flags = _hotspot_flags(course, old_images, new_images)
    written: list[tuple[Asset, str, str]] = []
    for asset, name, replayed, digest in planned:
        dest = confined_dest(Path(course_dir), name)
        dest.parent.mkdir(parents=True, exist_ok=True)
        replayed.save(dest)
        written.append((asset, name, digest))
    root.file = new_file
    root.dhash = root_hash
    report = ReplaceReport(asset_id=root.id, file=new_file, updated_assets=[root.id], skipped_assets=skipped)
    for asset, name, digest in written:
        asset.file = name
        asset.dhash = digest
        report.updated_assets.append(asset.id)
    resolve_asset_paths(course)
    report.hotspot_flags = flags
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


def _hotspot_flags(course: Course, old_images: dict, new_images: dict) -> list[HotspotFlag]:
    flags: list[HotspotFlag] = []
    for lesson in course.lessons:
        for block in lesson.blocks:
            if block.type != "sim":
                continue
            for step in block.steps:
                asset_id = step.asset
                if asset_id not in new_images:
                    continue
                before = old_images.get(asset_id)
                after = new_images.get(asset_id)
                if before is None or after is None:
                    continue
                masks = [mask.to_dict() for mask in effective_masks(block, step)]
                if hotspot_changed(before, after, step.hotspot.to_dict(), masks):
                    flags.append(HotspotFlag(step.id, "hotspot pixels changed"))
    return flags
