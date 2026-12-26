"""Preview-only review comments.

LMS exports never call this module. Preview adds review.js and, when present,
the course review.json. A local file cannot be written by the browser, so the
preview player keeps comments in the page and offers download and import of
review.json. Saving that file beside the course is the reviewer's step.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from elearn.export.package import PLAYER_DIR

REVIEW_FILE = "review.json"
REVIEW_SCRIPT = "review.js"


def empty_review(course_id: str) -> dict:
    return {"version": 1, "course_id": course_id, "comments": []}


def load_review(path: str | Path, course_id: str) -> dict:
    review_path = Path(path)
    if not review_path.is_file():
        return empty_review(course_id)
    try:
        data = json.loads(review_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"Ignoring unreadable review.json: {exc}", file=sys.stderr)
        return empty_review(course_id)
    if not isinstance(data, dict):
        print("Ignoring unreadable review.json: review data must be an object", file=sys.stderr)
        return empty_review(course_id)
    return normalize_review(data, course_id)


def normalize_review(data: dict, course_id: str) -> dict:
    comments = []
    for item in data.get("comments") or []:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        comments.append({
            "id": str(item.get("id") or ""),
            "author": str(item.get("author") or "").strip() or "Reviewer",
            "text": text,
            "created": str(item.get("created") or ""),
            "resolved": bool(item.get("resolved")),
            "lesson_id": str(item.get("lesson_id") or ""),
            "block_id": str(item.get("block_id") or ""),
            "step_id": str(item.get("step_id") or ""),
            "x": _fraction(item.get("x")),
            "y": _fraction(item.get("y")),
        })
    return {"version": 1, "course_id": course_id, "comments": comments}


def save_review(path: str | Path, data: dict, course_id: str) -> Path:
    review_path = Path(path)
    review_path.write_text(
        json.dumps(normalize_review(data, course_id), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return review_path


def enable_preview_review(player_dir: str | Path, course_dir: str | Path, course_id: str) -> None:
    """Copy review assets into an extracted preview and point the page at them."""
    player_dir = Path(player_dir)
    course_dir = Path(course_dir)
    shutil.copy2(PLAYER_DIR / REVIEW_SCRIPT, player_dir / REVIEW_SCRIPT)
    review = load_review(course_dir / REVIEW_FILE, course_id)
    payload = json.dumps(review, ensure_ascii=False)
    (player_dir / "review-data.js").write_text(
        "window.COURSE_REVIEW = " + payload + ";\n",
        encoding="utf-8",
    )
    index = player_dir / "index.html"
    html = index.read_text(encoding="utf-8")
    needle = '<script src="player.js"></script>'
    insert = (
        '<script src="review-data.js"></script>\n'
        '  <script src="review.js"></script>\n'
        "  " + needle
    )
    if needle not in html:
        raise ValueError("preview index.html is missing the player script")
    if "review.js" not in html:
        html = html.replace(needle, insert, 1)
        index.write_text(html, encoding="utf-8")


def _fraction(value) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    return min(1.0, max(0.0, number))
