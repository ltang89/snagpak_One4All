"""Safe course-relative media paths and directory confinement."""

from __future__ import annotations

import re
from pathlib import Path

_DRIVE = re.compile(r"^[A-Za-z]:")


class UnsafeMediaPath(ValueError):
    """Raised when a media reference is not a safe course-relative path."""


def is_safe_media_path(ref: str) -> bool:
    """Return True if *ref* is a relative path with no traversal or drive tricks."""
    if not isinstance(ref, str) or not ref or ref.strip() != ref:
        return False
    if "\\" in ref or ref.startswith("/") or ref.startswith("~"):
        return False
    if _DRIVE.match(ref):
        return False
    path = Path(ref)
    if path.is_absolute():
        return False
    if any(part in ("..", "") for part in path.parts):
        return False
    return True


def confined_resolve(root: Path, ref: str) -> Path:
    """Resolve *ref* under *root* and reject escapes, including symlink escapes."""
    if not is_safe_media_path(ref):
        raise UnsafeMediaPath(f"unsafe media path: {ref!r}")
    root_res = root.resolve()
    candidate = (root / ref).resolve()
    try:
        candidate.relative_to(root_res)
    except ValueError as exc:
        raise UnsafeMediaPath(f"media path escapes course directory: {ref!r}") from exc
    return candidate


def confined_dest(root: Path, ref: str) -> Path:
    """Return a destination path that stays inside *root*."""
    if not is_safe_media_path(ref):
        raise UnsafeMediaPath(f"unsafe media path: {ref!r}")
    root_res = root.resolve()
    dest = root / ref
    dest_res = dest.resolve()
    try:
        dest_res.relative_to(root_res)
    except ValueError as exc:
        raise UnsafeMediaPath(f"destination escapes staging directory: {ref!r}") from exc
    return dest
