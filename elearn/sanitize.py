"""Allowlist sanitizer for course rich text."""

from __future__ import annotations

from html.parser import HTMLParser
from urllib.parse import urlparse

ALLOWED_TAGS = {
    "p", "br", "strong", "em", "b", "i", "u", "ul", "ol", "li",
    "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "code", "pre",
    "span", "div", "a", "table", "thead", "tbody", "tr", "th", "td",
}
ALLOWED_ATTRS = {
    "a": {"href", "title"},
    "td": {"colspan", "rowspan"},
    "th": {"colspan", "rowspan"},
}
VOID_TAGS = {"br"}
SAFE_HREF = ("http", "https", "mailto")


def _safe_href(value: str) -> str | None:
    raw = (value or "").strip()
    if not raw:
        return None
    parsed = urlparse(raw)
    scheme = (parsed.scheme or "").lower()
    if scheme and scheme not in SAFE_HREF:
        return None
    if raw.lower().startswith("javascript:") or raw.lower().startswith("data:"):
        return None
    return raw


class _Sanitizer(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag in {"script", "style", "iframe", "object", "embed", "link", "meta"}:
            self.skip += 1
            return
        if self.skip or tag not in ALLOWED_TAGS:
            return
        kept = []
        allowed = ALLOWED_ATTRS.get(tag, set())
        for name, value in attrs:
            name = name.lower()
            if name.startswith("on") or name in {"style", "srcdoc"}:
                continue
            if name not in allowed:
                continue
            if name == "href":
                safe = _safe_href(value or "")
                if safe is None:
                    continue
                value = safe
            kept.append(f' {name}="{_escape_attr(value or "")}"')
        close = " /" if tag in VOID_TAGS else ""
        self.parts.append(f"<{tag}{''.join(kept)}{close}>")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in {"script", "style", "iframe", "object", "embed", "link", "meta"}:
            if self.skip:
                self.skip -= 1
            return
        if self.skip or tag not in ALLOWED_TAGS or tag in VOID_TAGS:
            return
        self.parts.append(f"</{tag}>")

    def handle_data(self, data: str) -> None:
        if self.skip:
            return
        self.parts.append(_escape_text(data))

    def handle_entityref(self, name: str) -> None:
        if not self.skip:
            self.parts.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        if not self.skip:
            self.parts.append(f"&#{name};")


def _escape_text(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _escape_attr(text: str) -> str:
    return _escape_text(text).replace('"', "&quot;")


def sanitize_html(html: str) -> str:
    parser = _Sanitizer()
    parser.feed(html or "")
    parser.close()
    return "".join(parser.parts)


def sanitize_course_html(course) -> None:
    for lesson in course.lessons:
        for block in lesson.blocks:
            if block.type == "text":
                block.html = sanitize_html(block.html)
