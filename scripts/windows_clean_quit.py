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

from one4all.library import Library
from one4all.main_window import MainWindow
from one4all.qt import QApplication, QTimer


def main() -> int:
    app = QApplication.instance() or QApplication([])
    lib = Library()
    window = MainWindow(library=lib)
    window.show()

    def _quit() -> None:
        window.close()
        app.quit()

    QTimer.singleShot(400, _quit)
    rc = app.exec()
    lib.close()
    return int(rc)


if __name__ == "__main__":
    sys.exit(main())
