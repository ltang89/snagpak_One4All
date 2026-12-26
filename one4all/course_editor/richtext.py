"""Convert lesson text between the course HTML subset and a QTextDocument."""

from __future__ import annotations

from html import escape

from elearn.sanitize import sanitize_html
from one4all.qt import QTextDocument, QTextListFormat


def document_html(document: QTextDocument) -> str:
    """Return sanitized HTML for the blocks a learner should see."""
    parts: list[str] = []
    block = document.begin()
    while block.isValid():
        inner = _inline(block)
        listing = block.textList()
        if listing is not None:
            tag = "ol" if listing.format().style() == QTextListFormat.Style.ListDecimal else "ul"
            if parts and parts[-1].startswith(f"<{tag}>") and parts[-1].endswith(f"</{tag}>"):
                parts[-1] = parts[-1][: -len(f"</{tag}>")] + f"<li>{inner}</li></{tag}>"
            else:
                parts.append(f"<{tag}><li>{inner}</li></{tag}>")
        else:
            level = block.blockFormat().headingLevel()
            tag = f"h{level}" if 1 <= level <= 6 else "p"
            parts.append(f"<{tag}>{inner or '<br>'}</{tag}>")
        block = block.next()
    return sanitize_html("".join(parts))


def _inline(block) -> str:
    pieces = []
    cursor = block.begin()
    while not cursor.atEnd():
        fragment = cursor.fragment()
        if fragment.isValid():
            pieces.append(_fragment(fragment.text(), fragment.charFormat()))
        cursor += 1
    return "".join(pieces)


def _fragment(text: str, fmt) -> str:
    html = escape(text).replace("\u2028", "<br>")
    if fmt.fontUnderline() or fmt.isAnchor():
        html = f"<u>{html}</u>"
    if fmt.fontItalic():
        html = f"<em>{html}</em>"
    if fmt.fontWeight() >= 600:
        html = f"<strong>{html}</strong>"
    href = fmt.anchorHref()
    if href:
        html = f'<a href="{escape(href, quote=True)}">{html}</a>'
    return html
