"""Export a recorded course and open the web player so Show/Try/Test is immediate."""

from __future__ import annotations

import tempfile
import webbrowser
import zipfile
from pathlib import Path

from elearn.export import export_web


def open_course_preview(course_dir: str | Path) -> Path:
    """Export *course_dir* as a web package, unzip it, and open the player."""
    course_dir = Path(course_dir)
    staging = Path(tempfile.mkdtemp(prefix="one4all-sim-preview-"))
    zip_path = staging / "course.zip"
    export_web(course_dir, zip_path)
    player_dir = staging / "player"
    player_dir.mkdir()
    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(player_dir)
    index = player_dir / "index.html"
    webbrowser.open(index.resolve().as_uri())
    return index
