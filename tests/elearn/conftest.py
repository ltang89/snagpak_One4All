"""Shared fixtures for Qt-free elearn tests."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

DEMO_COURSE = ROOT / "elearn" / "examples" / "demo_course"
SCHEMA_DIR = Path(__file__).resolve().parent / "schemas"
VENDOR_DIR = Path(__file__).resolve().parent / "vendor"


@pytest.fixture(scope="session")
def demo_course_dir() -> Path:
    return DEMO_COURSE


@pytest.fixture
def demo_course():
    from elearn.model import load_course

    return load_course(DEMO_COURSE)
