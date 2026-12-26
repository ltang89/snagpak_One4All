"""Upgrade version 1 course files to the current schema."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

LEGACY_SCHEMA_VERSION = 1
CURRENT_SCHEMA_VERSION = 2


def migrate_course_data(data: dict[str, Any]) -> dict[str, Any]:
    """Return course data at the current schema version.

    Version 1 is a subset of version 2. Paths stay on steps and image blocks
    until ``adopt_screenshot_paths`` turns them into library assets.
    """
    migrated = deepcopy(data)
    version = int(migrated.get("schema_version") or LEGACY_SCHEMA_VERSION)
    if version == LEGACY_SCHEMA_VERSION:
        migrated["schema_version"] = CURRENT_SCHEMA_VERSION
        migrated.setdefault("assets", [])
        migrated.setdefault("rejected_matches", [])
    return migrated
