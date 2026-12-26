import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from one4all.qt import QColor, QImage, QPainter
from one4all.qt import QApplication


_APP = QApplication.instance() or QApplication([])   # lives for the whole session

from one4all.canvas import arm_clipboard_shutdown_release
from one4all.qt import QEvent, QMouseEvent, QPoint, QPointF, QTest, Qt

arm_clipboard_shutdown_release()


@pytest.fixture(scope="session")
def qapp():
    return _APP


@pytest.fixture(autouse=True)
def decline_library_adopt(monkeypatch):
    """Opening a version 1 course offers the screenshot library. Tests decline unless they opt in."""
    from one4all.course_editor.workspace import CourseEditor

    monkeypatch.setattr(CourseEditor, "ask_adopt_library", lambda self: False)


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("ONE4ALL_DATA_DIR", str(tmp_path / "data"))
    return tmp_path / "data"


@pytest.fixture
def library(qapp, data_dir):
    from one4all.library import Library
    lib = Library()
    yield lib
    lib.close()


def make_image(w=200, h=120, color="#3366cc"):
    img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QColor(color))
    p = QPainter(img)
    for x in range(0, w, 10):    # stripes so blur/pixelate changes pixels
        p.fillRect(x, 0, 5, h, QColor("white"))
    p.end()
    return img


@pytest.fixture
def scene(qapp):
    from one4all.canvas import CanvasScene
    return CanvasScene(make_image())
