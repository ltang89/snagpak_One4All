"""Suggest similar screenshots. Nothing is linked until the author accepts."""

from __future__ import annotations

import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from elearn.diff import changed_content_share
from elearn.features import locate
from elearn.fingerprint import dhash_hex, hamming_distance
from elearn.library import add_asset, find_asset, resolve_asset_paths, root_asset
from elearn.model import Course
from elearn.paths import confined_resolve

NEAR_DISTANCE = 4
MAYBE_DISTANCE = 10
NEAR_TILES = 0.08
MAYBE_TILES = 0.20


@dataclass
class Suggestion:
    asset_id: str
    match_id: str
    confidence: str
    distance: int
    changed_share: float
    via: str


def pair_key(left: str, right: str) -> list[str]:
    return sorted((left, right))


def suggest_matches(course: Course, course_dir: str | Path) -> list[Suggestion]:
    suggestions: list[Suggestion] = []
    claimed: set[str] = set()
    assets = list(course.assets)
    for index, asset in enumerate(assets):
        if asset.id in claimed:
            continue
        best: Suggestion | None = None
        for other in assets[index + 1 :]:
            if other.id in claimed:
                continue
            found = _compare(course, course_dir, asset, other)
            if found is None:
                continue
            if best is None or _rank(found) < _rank(best):
                best = found
        if best is not None:
            suggestions.append(best)
            claimed.add(best.asset_id)
            claimed.add(best.match_id)
    return suggestions


def accept_match(course: Course, course_dir: str | Path, asset_id: str, match_id: str) -> None:
    left = find_asset(course, asset_id)
    right = find_asset(course, match_id)
    left_root = root_asset(course, left.id)
    right_root = root_asset(course, right.id)
    if left_root.id == right_root.id:
        return
    keep, drop = left_root, right_root
    drop_image = _image(course_dir, drop.file)
    keep_image = _image(course_dir, keep.file)
    if drop_image.size == keep_image.size and not drop.source:
        _retarget(course, drop.id, keep.id)
        drop.source = keep.id
        drop.edits = []
    else:
        located = locate(drop_image, keep_image)
        drop.source = keep.id
        drop.edits = list(located.edits) if located is not None else []
    resolve_asset_paths(course)


def reject_match(course: Course, asset_id: str, match_id: str) -> None:
    key = pair_key(root_asset(course, asset_id).id, root_asset(course, match_id).id)
    if key[0] == key[1]:
        return
    if key not in course.rejected_matches:
        course.rejected_matches.append(key)


def unlink_step(course: Course, course_dir: str | Path, step_id: str) -> str:
    step = course.find_step(step_id)
    if step is None:
        raise KeyError(f"no step with id {step_id!r}")
    if not step.asset:
        raise ValueError(f"step {step_id!r} is not linked to a library asset")
    current = find_asset(course, step.asset)
    source_id = current.source or current.id
    name = f"media/{step.id}-{uuid.uuid4().hex[:8]}.png"
    src = confined_resolve(Path(course_dir), current.file)
    dest = Path(course_dir) / name
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)
    copy = add_asset(course, course_dir, name, capture=current.capture)
    step.asset = copy.id
    step.screenshot = copy.file
    reject_match(course, copy.id, source_id)
    return copy.id


def _compare(course: Course, course_dir, left, right) -> Suggestion | None:
    left_root = root_asset(course, left.id)
    right_root = root_asset(course, right.id)
    if left_root.id == right_root.id:
        return None
    if pair_key(left_root.id, right_root.id) in course.rejected_matches:
        return None
    if pair_key(left.id, right.id) in course.rejected_matches:
        return None
    left_image = _image(course_dir, left_root.file)
    right_image = _image(course_dir, right_root.file)
    masks = _pair_masks(course, left_root.id) + _pair_masks(course, right_root.id)
    same_size = left_image.size == right_image.size
    compared = right_image if same_size else right_image.resize(left_image.size, Image.Resampling.LANCZOS)
    right_image = compared
    distance = hamming_distance(dhash_hex(left_image, masks), dhash_hex(right_image, masks))
    share = changed_content_share(left_image, right_image, masks)
    metadata_ok = _metadata_compatible(left_root, right_root)
    if metadata_ok and distance <= NEAR_DISTANCE and share <= NEAR_TILES:
        return Suggestion(left.id, right.id, "near_certain", distance, share, "fingerprint")
    if metadata_ok and distance <= MAYBE_DISTANCE and share <= MAYBE_TILES:
        return Suggestion(left.id, right.id, "maybe", distance, share, "fingerprint")
    if left_root.capture is None or right_root.capture is None or not same_size:
        located = locate(_image(course_dir, left.file), _image(course_dir, right_root.file))
        if located is None:
            located = locate(_image(course_dir, right.file), _image(course_dir, left_root.file))
        if located is not None:
            return Suggestion(left.id, right.id, "maybe", distance, share, "features")
    return None


def _metadata_compatible(left, right) -> bool:
    if left.capture is None or right.capture is None:
        return left.capture is None and right.capture is None
    if not left.capture.process_name and not right.capture.process_name:
        return True
    return (
        left.capture.process_name == right.capture.process_name
        and left.capture.window_title == right.capture.window_title
    )


def _pair_masks(course: Course, asset_id: str) -> list[dict]:
    masks = []
    family = {asset.id for asset in course.assets if asset.id == asset_id or _in_family(course, asset, asset_id)}
    for lesson in course.lessons:
        for block in lesson.blocks:
            if block.type != "sim":
                continue
            for step in block.steps:
                if step.asset in family:
                    masks.extend(mask.to_dict() for mask in step.masks)
    return masks


def _in_family(course: Course, asset, root_id: str) -> bool:
    try:
        return root_asset(course, asset.id).id == root_id
    except (KeyError, ValueError):
        return False


def _rank(suggestion: Suggestion) -> tuple:
    confidence = 0 if suggestion.confidence == "near_certain" else 1
    return (confidence, suggestion.changed_share, suggestion.distance)


def _retarget(course: Course, old_id: str, new_id: str) -> None:
    for lesson in course.lessons:
        for block in lesson.blocks:
            if block.asset == old_id:
                block.asset = new_id
            for step in block.steps:
                if step.asset == old_id:
                    step.asset = new_id


def _image(course_dir, file: str) -> Image.Image:
    with Image.open(confined_resolve(Path(course_dir), file)) as image:
        return image.convert("RGB")
