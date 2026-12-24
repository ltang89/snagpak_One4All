"""PySide6 must survive process exit after One4All puts image MIME data on the clipboard."""
from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_copy_image_to_clipboard_then_interpreter_exit_is_clean():
    """A copied screenshot must not crash the process on the way out.

    QClipboard.setMimeData takes ownership of a Python-created QMimeData. Qt
    later destroys that object from a C++ exit handler, after Python has been
    finalized, and Shiboken then segfaults. The child process copies an image
    the same way the app does and exits normally.
    """
    script = textwrap.dedent(
        """
        import os, sys
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        sys.path.insert(0, %r)
        from one4all.qt import QApplication, QImage, QColor
        from one4all.canvas import copy_image_to_clipboard
        app = QApplication([])
        img = QImage(16, 12, QImage.Format.Format_ARGB32)
        img.fill(QColor("#3366cc"))
        copy_image_to_clipboard(img)
        # Leave the image on the clipboard, matching a user copy followed by quit.
        raise SystemExit(0)
        """
        % str(ROOT)
    )
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONFAULTHANDLER="1")
    proc = subprocess.run(
        [sys.executable, "-X", "faulthandler", "-c", script],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, (
        f"clipboard shutdown exited {proc.returncode}\n"
        f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
    )
    assert "Segmentation fault" not in proc.stderr
    assert "access violation" not in proc.stderr.lower()
