"""Guard against pytest import-file mismatches from duplicate test module names."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

TESTS = Path(__file__).resolve().parent


def test_test_module_basenames_are_unique():
    found: dict[str, list[str]] = defaultdict(list)
    for path in TESTS.rglob("test_*.py"):
        found[path.name].append(str(path.relative_to(TESTS)))
    duplicates = {name: paths for name, paths in found.items() if len(paths) > 1}
    assert duplicates == {}, f"duplicate test module basenames: {duplicates}"
