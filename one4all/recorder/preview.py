"""Export a recorded course and open the web player so Show/Try/Test is immediate."""

from __future__ import annotations

import shutil
import webbrowser
import zipfile
from pathlib import Path

from elearn.export import export_web
from elearn.model import load_course
from elearn.review import enable_preview_review


def open_course_preview(course_dir: str | Path) -> Path:
    """Export *course_dir* as a web package inside the course folder and open it."""
    course_dir = Path(course_dir)
    staging = course_dir / ".preview"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True, exist_ok=True)
    zip_path = staging / "course.zip"
    export_web(course_dir, zip_path)
    player_dir = staging / "player"
    player_dir.mkdir()
    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(player_dir)
    enable_preview_review(player_dir, course_dir, load_course(course_dir).id)
    index = player_dir / "index.html"
    webbrowser.open(index.resolve().as_uri())
    return index
