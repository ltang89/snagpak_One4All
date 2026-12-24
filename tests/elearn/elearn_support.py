"""Shared paths and loaders for elearn tests.

This file is intentionally not named conftest.py so it cannot shadow
tests/conftest.py when the full suite does `from conftest import make_image`.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

DEMO_COURSE = ROOT / "elearn" / "examples" / "demo_course"
SCHEMA_DIR = HERE / "schemas"
VENDOR_DIR = HERE / "vendor"


def load_demo():
    from elearn.model import load_course

    return load_course(DEMO_COURSE)
