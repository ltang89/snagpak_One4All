"""Launch One4All offscreen, quit via app.quit(), and exit with the Qt status.

Used by Windows CI to prove a normal shutdown does not access-violate.
"""
from __future__ import annotations

import faulthandler
import os
import sys
from pathlib import Path

faulthandler.enable()
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("ONE4ALL_NO_IPC", "1")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from one4all.canvas import copy_image_to_clipboard
from one4all.library import Library
from one4all.main_window import MainWindow
from one4all.qt import QApplication, QColor, QImage, QTimer


def main() -> int:
    app = QApplication.instance() or QApplication([])
    lib = Library()
    window = MainWindow(library=lib)
    window.show()
    img = QImage(16, 12, QImage.Format.Format_ARGB32)
    img.fill(QColor("#3366cc"))
    copy_image_to_clipboard(img)

    def _quit() -> None:
        window.close()
        app.quit()

    QTimer.singleShot(400, _quit)
    rc = app.exec()
    lib.close()
    from one4all.canvas import release_python_owned_clipboard
    release_python_owned_clipboard()
    return int(rc)


if __name__ == "__main__":
    sys.exit(main())
