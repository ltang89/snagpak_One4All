"""Package data files the frozen app and Linux packages must ship."""

from __future__ import annotations

import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from pyinstaller_data import iter_package_data  # noqa: E402


def test_pyinstaller_data_includes_player_and_schema():
    dests = {src.relative_to(ROOT).as_posix() for src, _dest in iter_package_data(ROOT)}
    for rel in (
        "one4all/logo.png",
        "elearn/player/index.html",
        "elearn/player/player.css",
        "elearn/player/player.js",
        "elearn/player/tracker.js",
        "elearn/schema/course.schema.json",
    ):
        assert rel in dests


def test_export_web_cli_writes_player_index(tmp_path):
    from one4all.app import main

    out = tmp_path / "demo-web.zip"
    assert main(["--export-web", str(ROOT / "elearn" / "examples" / "demo_course"), str(out)]) == 0
    with zipfile.ZipFile(out) as zf:
        names = zf.namelist()
    assert any(name.endswith("index.html") for name in names)


def test_export_storyboard_cli_writes_docx(tmp_path):
    from one4all.app import main

    import shutil

    course = tmp_path / "course"
    shutil.copytree(ROOT / "elearn" / "examples" / "demo_course", course)
    out = tmp_path / "demo-storyboard.docx"
    assert main(["--export-storyboard", str(course), str(out)]) == 0
    assert out.is_file() and out.stat().st_size > 1000


def test_export_web_cli_returns_nonzero_when_course_is_missing(tmp_path):
    from one4all.app import main

    out = tmp_path / "missing-web.zip"
    assert main(["--export-web", str(tmp_path / "no-such-course"), str(out)]) == 1
    assert not out.exists()
