"""Rotating log file for the desktop app, including the windowed frozen build."""

from __future__ import annotations

import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

_CONFIGURED = False


def log_dir() -> Path:
    """Return the directory that holds One4All log files."""
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        return base / "One4All" / "logs"
    state = os.environ.get("XDG_STATE_HOME")
    base = Path(state) if state else Path.home() / ".local" / "state"
    return base / "one4all" / "logs"


def log_file() -> Path:
    return log_dir() / "one4all.log"


def configure_logging() -> Path:
    """Attach a rotating file handler once and return the log file path."""
    global _CONFIGURED
    path = log_file()
    if _CONFIGURED:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(path, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    if root.level == logging.NOTSET or root.level > logging.INFO:
        root.setLevel(logging.INFO)
    _CONFIGURED = True
    logging.getLogger(__name__).info("Logging to %s", path)
    return path
