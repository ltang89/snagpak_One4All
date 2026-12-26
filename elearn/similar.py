"""Suggest similar screenshots. Nothing is linked until the author accepts."""

from __future__ import annotations

import shutil
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

from elearn.diff import TileSignature, signature_share, tile_signature
from elearn.features import locate
from elearn.fingerprint import dhash_hex, hamming_distance
from elearn.library import add_asset, asset_masks, find_asset, require_id, resolve_asset_paths, root_asset
from elearn.model import Course
from elearn.paths import confined_dest, confined_resolve

NEAR_DISTANCE = 4
MAYBE_DISTANCE = 10
NEAR_TILES = 0.08
MAYBE_TILES = 0.20
SHORTLIST_DISTANCE = MAYBE_DISTANCE


@dataclass
class Suggestion:
    asset_id: str
    match_id: str
    confidence: str
    distance: int
    changed_share: float
    via: str


@dataclass
class _Prepared:
    asset_id: str
    root_id: str
    file: str
    image: Image.Image
    asset_image: Image.Image
    dhash: str
    signature: TileSignature
    masks: list[dict] = field(default_factory=list)
    process_name: str = ""
    window_title: str = ""
    has_capture: bool = False


def pair_key(left: str, right: str) -> list[str]:
    return sorted((left, right))


def suggest_matches(course: Course, course_dir: str | Path, cancel=None) -> list[Suggestion]:
    """Return similar-screen suggestions.

    *cancel*, if given, is called between pairs. When it returns true the search
    stops and the partial result is discarded.
    """
    prepared = _prepare(course, course_dir)
    tree = _BKTree()
    for item in prepared:
        tree.add(item)
    suggestions: list[Suggestion] = []
    claimed: set[str] = set()
    missing_capture = [item for item in prepared if not item.has_capture]
    for item in prepared:
        if cancel is not None and cancel():
            return []
        if item.asset_id in claimed:
            continue
        best: Suggestion | None = None
        seen: set[str] = set()
        if item.has_capture:
            candidates = tree.query(item.dhash, SHORTLIST_DISTANCE)
            candidates.extend(missing_capture)
            candidates.extend(other for other in prepared if other.image.size != item.image.size)
        else:
            candidates = list(prepared)
        for other in candidates:
            if cancel is not None and cancel():
                return []
            if other.asset_id == item.asset_id or other.asset_id in claimed or other.asset_id in seen:
                continue
            seen.add(other.asset_id)
            found = _compare(course, item, other)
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
    masks = asset_masks(course, keep.id) + asset_masks(course, drop.id)
    if drop_image.size == keep_image.size and not drop.source:
        _retarget(course, drop.id, keep.id)
        drop.source = keep.id
        drop.edits = []
    else:
        located = locate(drop_image, keep_image, masks)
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
    require_id(step_id, "step")
    step = course.find_step(step_id)
    if step is None:
        raise KeyError(f"no step with id {step_id!r}")
    if not step.asset:
        raise ValueError(f"step {step_id!r} is not linked to a library asset")
    current = find_asset(course, step.asset)
    source_id = current.source or current.id
    name = f"media/unlink-{uuid.uuid4().hex[:8]}.png"
    dest = confined_dest(Path(course_dir), name)
    src = confined_resolve(Path(course_dir), current.file)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)
    copy = add_asset(course, course_dir, name, capture=current.capture)
    step.asset = copy.id
    step.screenshot = copy.file
    reject_match(course, copy.id, source_id)
    return copy.id


def _prepare(course: Course, course_dir: str | Path) -> list[_Prepared]:
    prepared = []
    images: dict[str, Image.Image] = {}
    prints: dict[tuple, tuple[str, object]] = {}
    mask_cache: dict[str, list[dict]] = {}
    pending = []
    for asset in course.assets:
        root = root_asset(course, asset.id)
        if root.file not in images:
            images[root.file] = _image(course_dir, root.file)
        image = images[root.file]
        if asset.file not in images:
            images[asset.file] = _image(course_dir, asset.file)
        if root.id not in mask_cache:
            mask_cache[root.id] = asset_masks(course, root.id)
        masks = mask_cache[root.id]
        key = (root.file, tuple((mask["x"], mask["y"], mask["w"], mask["h"]) for mask in masks))
        pending.append((asset, root, image, masks, key))
    missing = []
    seen = set()
    for _asset, _root, image, masks, key in pending:
        if key not in seen:
            seen.add(key)
            missing.append((key, image, masks))
    if missing:
        workers = min(4, len(missing))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = pool.map(lambda item: (item[0], dhash_hex(item[1], item[2]), tile_signature(item[1], item[2])), missing)
            for key, digest, signature in results:
                prints[key] = (digest, signature)
    for asset, root, image, masks, key in pending:
        digest, signature = prints[key]
        capture = root.capture
        prepared.append(
            _Prepared(
                asset_id=asset.id,
                root_id=root.id,
                file=asset.file,
                image=image,
                asset_image=images[asset.file],
                dhash=digest,
                signature=signature,
                masks=masks,
                process_name="" if capture is None else capture.process_name,
                window_title="" if capture is None else capture.window_title,
                has_capture=capture is not None,
            )
        )
    return prepared


def _compare(course: Course, left: _Prepared, right: _Prepared) -> Suggestion | None:
    if left.root_id == right.root_id:
        return None
    if pair_key(left.root_id, right.root_id) in course.rejected_matches:
        return None
    if pair_key(left.asset_id, right.asset_id) in course.rejected_matches:
        return None
    masks = left.masks + right.masks
    same_size = left.image.size == right.image.size
    compared = right.image if same_size else right.image.resize(left.image.size, Image.Resampling.LANCZOS)
    if left.masks == right.masks and same_size:
        left_hash, right_hash = left.dhash, right.dhash
        left_sig, right_sig = left.signature, right.signature
    else:
        left_hash = dhash_hex(left.image, masks)
        right_hash = dhash_hex(compared, masks)
        left_sig = tile_signature(left.image, masks)
        right_sig = tile_signature(compared, masks)
    distance = hamming_distance(left_hash, right_hash)
    share = None
    if distance <= MAYBE_DISTANCE:
        share = signature_share(left_sig, right_sig)
        if _near_certain(left, right) and distance <= NEAR_DISTANCE and share <= NEAR_TILES:
            return Suggestion(left.asset_id, right.asset_id, "near_certain", distance, share, "fingerprint")
        if share <= MAYBE_TILES:
            return Suggestion(left.asset_id, right.asset_id, "maybe", distance, share, "fingerprint")
    if not left.has_capture or not right.has_capture or not same_size:
        located = locate(left.asset_image, right.image, masks)
        if located is None:
            located = locate(right.asset_image, left.image, masks)
        if located is not None:
            if share is None:
                share = signature_share(left_sig, right_sig)
            return Suggestion(left.asset_id, right.asset_id, "maybe", distance, share, "features")
    return None


def _near_certain(left: _Prepared, right: _Prepared) -> bool:
    if not left.process_name or not right.process_name:
        return False
    return left.process_name == right.process_name and left.window_title == right.window_title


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


class _BKTree:
    def __init__(self) -> None:
        self.root: _Prepared | None = None
        self.children: dict[int, _BKTree] = {}

    def add(self, item: _Prepared) -> None:
        if self.root is None:
            self.root = item
            return
        distance = hamming_distance(self.root.dhash, item.dhash)
        child = self.children.get(distance)
        if child is None:
            child = _BKTree()
            self.children[distance] = child
        child.add(item)

    def query(self, digest: str, radius: int) -> list[_Prepared]:
        if self.root is None:
            return []
        found: list[_Prepared] = []
        distance = hamming_distance(self.root.dhash, digest)
        if distance <= radius:
            found.append(self.root)
        for edge, child in self.children.items():
            if distance - radius <= edge <= distance + radius:
                found.extend(child.query(digest, radius))
        return found
