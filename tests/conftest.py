import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from one4all.qt import QColor, QImage, QPainter
from one4all.qt import QApplication


_APP = QApplication.instance() or QApplication([])   # lives for the whole session

from one4all.qt import QEvent, QMouseEvent, QPoint, QPointF, QTest, Qt



@pytest.fixture(scope="session")
def qapp():
    return _APP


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


# Qt's offscreen platform can segfault during interpreter shutdown (garbage collection
# in pytest_unconfigure) after every test has already finished, which makes CI report
# exit code 139. Exit with pytest's real status once the session is done and the
# summary has been printed, before that shutdown crash can happen.
import sys as _sys

_SESSION_EXIT_STATUS = {"code": 0}


def pytest_sessionfinish(session, exitstatus):
    _SESSION_EXIT_STATUS["code"] = int(exitstatus)


@pytest.hookimpl(tryfirst=True)
def pytest_unconfigure(config):
    _sys.stdout.flush()
    _sys.stderr.flush()
    code = _SESSION_EXIT_STATUS["code"]
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.kernel32.ExitProcess(code)
        except Exception:
            pass
    os._exit(code)


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_teardown(item, nextitem):
    # Session-scoped fixture teardown after the LAST test (several test modules define
    # their own session "qapp") can segfault under the offscreen Qt platform on Python
    # 3.12, before pytest_unconfigure below is reached. Once the last test has finished,
    # print the summary and exit with pytest's real status instead.
    if nextitem is None:
        try:
            capman = item.config.pluginmanager.get_plugin("capturemanager")
            if capman is not None:
                capman.suspend_global_capture(in_=True)
        except Exception:
            pass
        try:
            tr = item.config.pluginmanager.get_plugin("terminalreporter")
            if tr is not None:
                tr._tw.write("\n")
                if item.session.testsfailed:
                    tr.summary_failures()
                tr.summary_stats()
                tr._tw.flush()
        except Exception:
            pass
        _sys.stdout.flush()
        _sys.stderr.flush()
        code = 1 if item.session.testsfailed else 0
        # PySide6 on Windows can access-violate while the process is exiting even
        # after every test has passed. ExitProcess skips Qt/Python teardown.
        if sys.platform == "win32":
            try:
                import ctypes
                ctypes.windll.kernel32.ExitProcess(code)
            except Exception:
                pass
        os._exit(code)
