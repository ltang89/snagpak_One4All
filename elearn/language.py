"""Normalize course language tags to BCP-47 / xs:language form."""

from __future__ import annotations

import re

_LANG = re.compile(r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*$")


def normalize_language(tag: str | None) -> str:
    raw = (tag or "en").strip().replace("_", "-")
    if not raw:
        return "en"
    parts = raw.split("-")
    parts[0] = parts[0].lower()
    if len(parts) > 1 and len(parts[1]) == 2:
        parts[1] = parts[1].upper()
    return "-".join(parts)


def is_valid_language(tag: str) -> bool:
    return bool(_LANG.match(tag))
