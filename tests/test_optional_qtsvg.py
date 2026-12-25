"""Regression: One4All must start when PySide6.QtSvg is missing.

QtSvg stays optional so a minimal PySide6 install can still launch: without it,
the app icon is drawn with the built-in QPainter logo and SVG imports fall back
cleanly.
"""
from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

_CHILD = r"""
import sys
BLOCKED = {"PySide6.QtSvg"}

class Blocker:
    def find_spec(self, name, path=None, target=None):
        if name in BLOCKED:
            raise ImportError("blocked for test: " + name)
        return None

for m in list(sys.modules):
    if m in BLOCKED:
        del sys.modules[m]
sys.meta_path.insert(0, Blocker())

import importlib
for m in BLOCKED:
    try:
        importlib.import_module(m)
    except ImportError:
        pass
    else:
        raise SystemExit("blocker did not work for " + m)

import one4all.qt as qt
assert qt.QtSvg is None, "QtSvg should be None when the module is missing"
assert qt.QSvgRenderer is None, "QSvgRenderer should be None when QtSvg is missing"
assert qt.QPixmap is not None
try:
    qt.DefinitelyNotAQtName
except AttributeError:
    pass
else:
    raise SystemExit("expected AttributeError")

from one4all.qt import QApplication
app = QApplication.instance() or QApplication([])

from one4all.icons import app_icon, app_logo_pixmap
pm = app_logo_pixmap(64)
assert not pm.isNull() and pm.width() == 64
c = pm.toImage().pixelColor(32, 32)
assert c.alpha() > 0, "fallback logo is blank"
ic = app_icon()
assert not ic.isNull()

from one4all.editor import load_image_with_alpha
assert load_image_with_alpha(sys.argv[1]) is None, "SVG should fall back cleanly without QtSvg"
im = load_image_with_alpha(sys.argv[2])
assert im is not None and not im.isNull()

import one4all.app  # noqa: F401
print("OK", qt.QT_API)
"""


def _have(mod):
    try:
        return importlib.util.find_spec(mod) is not None
    except (ImportError, ValueError):
        return False


def test_starts_without_qtsvg(tmp_path):
    if not _have("PySide6"):
        pytest.skip("PySide6 not installed")
    svg = tmp_path / "x.svg"
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10">'
                   '<rect width="10" height="10" fill="red"/></svg>')
    png = ROOT / "assets" / "one4all-128.png"
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONPATH=str(ROOT))
    res = subprocess.run([sys.executable, "-c", _CHILD, str(svg), str(png)],
                         cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=120)
    assert res.returncode == 0, res.stdout + "\n" + res.stderr
    assert "OK" in res.stdout
