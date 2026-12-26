"""Collect non-Python package data files for PyInstaller --add-data."""

from __future__ import annotations

import os
from pathlib import Path

# Suffixes the app reads from disk next to package modules.
DATA_SUFFIXES = {".html", ".css", ".js", ".json", ".png", ".svg", ".ico", ".webp", ".jpg", ".jpeg"}
SKIP_DIR_NAMES = {"__pycache__", "examples", ".pytest_cache"}


def iter_package_data(root: Path, packages: tuple[str, ...] = ("one4all", "elearn")) -> list[tuple[Path, str]]:
    """Return (source file, destination dir relative to bundle root) pairs."""
    found: list[tuple[Path, str]] = []
    for package in packages:
        base = root / package
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*")):
            if not path.is_file():
                continue
            if any(part in SKIP_DIR_NAMES for part in path.parts):
                continue
            if path.suffix.lower() not in DATA_SUFFIXES:
                continue
            dest = path.parent.relative_to(root).as_posix()
            found.append((path, dest))
    return found


def add_data_args(root: Path, *, sep: str | None = None, packages: tuple[str, ...] = ("one4all", "elearn")) -> list[str]:
    """Build repeated ``--add-data SRC<sep>DEST`` arguments for PyInstaller."""
    separator = os.pathsep if sep is None else sep
    args: list[str] = []
    for src, dest in iter_package_data(root, packages):
        args.extend(["--add-data", f"{src}{separator}{dest}"])
    return args
