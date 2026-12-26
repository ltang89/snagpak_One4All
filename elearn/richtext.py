"""Read course HTML as paragraphs and write text edits back without losing markup.

A text block is represented as plain text with one paragraph per line. A line
break inside a paragraph (``<br>``, or a newline in ``<pre>``) is U+2028.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from html import escape

import lxml.html

from elearn.sanitize import sanitize_html

LINE_BREAK = "\u2028"
BLOCK_TAGS = {
    "p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "pre",
    "ul", "ol", "li", "table", "thead", "tbody", "tr", "td", "th",
}
_CELLS = {"td", "th"}
_CONTROL_CHARS = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff\ufffe\uffff]")
_TOKENS = re.compile(r"\w+|\s|[^\w\s]")


def clean_text(value: str) -> str:
    """Drop characters XML cannot store and use one newline style."""
    return _CONTROL_CHARS.sub("", value.replace("\r\n", "\n").replace("\r", "\n"))


@dataclass
class Segment:
    """A piece of a paragraph: an element's text, its tail, or a ``<br>``."""

    node: lxml.html.HtmlElement
    slot: str
    text: str

    @property
    def parent(self) -> lxml.html.HtmlElement:
        return self.node if self.slot == "text" else self.node.getparent()


@dataclass
class Paragraph:
    segments: list[Segment]
    owner: lxml.html.HtmlElement
    owns_whole_element: bool

    @property
    def text(self) -> str:
        return "".join(segment.text for segment in self.segments)

    @property
    def can_repeat(self) -> bool:
        """Whether a new paragraph can be added as a sibling element.

        Bare text and table cells cannot, so they take line breaks instead.
        """
        return self.owns_whole_element and self.owner.tag not in _CELLS and self.owner.getparent() is not None


def parse(html: str) -> lxml.html.HtmlElement:
    return lxml.html.fragment_fromstring(sanitize_html(clean_text(html)), create_parent="div")


def paragraphs(root: lxml.html.HtmlElement) -> list[Paragraph]:
    """Return the visible paragraphs under *root* in reading order."""
    found: list[Paragraph] = []
    _collect(root, found)
    return found


def to_text(html: str) -> str:
    return "\n".join(paragraph.text for paragraph in paragraphs(parse(html)))


def edit_html(html: str, new_text: str) -> str:
    """Return *html* changed so that its text is *new_text*.

    Untouched paragraphs keep their markup. Inside an edited paragraph only the
    changed words move, so links and emphasis around them survive.
    """
    root = parse(html)
    old = paragraphs(root)
    new = [line for line in new_text.split("\n") if line.strip()]
    matcher = SequenceMatcher(None, [item.text for item in old], new, autojunk=False)
    # Work backwards so an edit cannot move the anchor of an earlier one.
    for op, start, end, new_start, new_end in reversed(matcher.get_opcodes()):
        if op == "equal":
            continue
        kept = min(end - start, new_end - new_start)
        for paragraph in reversed(old[start + kept:end]):
            _remove(paragraph)
        replaced = new[new_start:new_start + kept]
        added = new[new_start + kept:new_end]
        if added and kept and not old[start + kept - 1].can_repeat:
            replaced[-1] = LINE_BREAK.join([replaced[-1], *added])
        elif added:
            _insert(root, old, start + kept, added)
        for paragraph, text in zip(old[start:start + kept], replaced):
            _rewrite(paragraph, text)
    result = escape(root.text or "", quote=False) + "".join(
        lxml.html.tostring(child, encoding="unicode") for child in root
    )
    if squash(to_text(result)) != squash("\n".join(new)):
        raise ValueError("the edited text does not fit the structure of this text block")
    return result


def squash(text: str) -> str:
    """Form used to compare text: spacing that HTML and Word ignore is dropped."""
    lines = (re.sub(r"[ \t]+", " ", line).strip() for line in re.split(f"[\n{LINE_BREAK}]", text))
    return "\n".join(line for line in lines if line)


def _is_block(element: lxml.html.HtmlElement) -> bool:
    return any(node.tag in BLOCK_TAGS for node in element.iter())


def _collect(owner: lxml.html.HtmlElement, found: list[Paragraph]) -> None:
    pending: list[Segment] = []
    whole = not any(_is_block(child) for child in owner)

    def flush() -> None:
        _collapse(pending, keep_space=owner.tag == "pre")
        if any(segment.text.strip() for segment in pending):
            found.append(Paragraph(list(pending), owner, whole))
        pending.clear()

    def inline(element: lxml.html.HtmlElement) -> None:
        if element.tag == "br":
            pending.append(Segment(element, "br", LINE_BREAK))
            return
        pending.append(Segment(element, "text", element.text or ""))
        for child in element:
            inline(child)
            pending.append(Segment(child, "tail", child.tail or ""))

    pending.append(Segment(owner, "text", owner.text or ""))
    for child in owner:
        if _is_block(child):
            flush()
            _collect(child, found)
        else:
            inline(child)
        pending.append(Segment(child, "tail", child.tail or ""))
    flush()


def _collapse(segments: list[Segment], *, keep_space: bool) -> None:
    """Apply HTML whitespace rules across the segments of one paragraph."""
    if keep_space:
        for segment in segments:
            segment.text = segment.text.replace("\n", LINE_BREAK)
        return
    after_space = True
    for segment in segments:
        if segment.slot == "br":
            after_space = True
            continue
        text = re.sub(r"[ \t\n\u2028]+", " ", segment.text)
        if after_space:
            text = text.lstrip(" ")
        segment.text = text
        if text:
            after_space = text.endswith(" ")
    for segment in reversed(segments):
        segment.text = segment.text.rstrip(" ")
        if segment.text:
            break


def _rewrite(paragraph: Paragraph, new: str) -> None:
    segments = paragraph.segments
    owners = [index for index, segment in enumerate(segments) for _ in segment.text]
    result = [""] * len(segments)
    old_tokens = _TOKENS.findall(paragraph.text)
    new_tokens = _TOKENS.findall(new)
    offsets = [0]
    for token in old_tokens:
        offsets.append(offsets[-1] + len(token))
    matcher = SequenceMatcher(None, old_tokens, new_tokens, autojunk=False)
    for op, start, end, new_start, new_end in matcher.get_opcodes():
        if op == "equal":
            for char, owner in zip(paragraph.text[offsets[start]:offsets[end]], owners[offsets[start]:offsets[end]]):
                result[owner] += char
        elif new_end > new_start:
            target = _target(paragraph, offsets[start], replacing=op == "replace")
            result[target] += "".join(new_tokens[new_start:new_end])
    dropped = []
    for segment, text in zip(segments, result):
        if segment.slot != "br":
            _write(segment, text, keep_newlines=paragraph.owner.tag == "pre")
        elif not text:
            dropped.append(segment.node)
    for node in dropped:
        node.drop_tree()


def _target(paragraph: Paragraph, position: int, *, replacing: bool) -> int:
    """Pick the segment that receives text typed at *position*.

    A replacement stays where the old words were. Text typed at the edge of a
    link or bold run goes to the least formatted neighbour, outside the run.
    """
    candidates = []
    start = 0
    for index, segment in enumerate(paragraph.segments):
        end = start + len(segment.text)
        if segment.slot != "br":
            if replacing and start <= position < end:
                return index
            if start <= position <= end:
                candidates.append((sum(1 for _ in segment.parent.iterancestors()), index))
        start = end
    return min(candidates)[1]


def _write(segment: Segment, text: str, *, keep_newlines: bool) -> None:
    if keep_newlines:
        first, rest = text.replace(LINE_BREAK, "\n"), []
    else:
        first, *rest = text.split(LINE_BREAK)
    setattr(segment.node, segment.slot, first)
    parent = segment.parent
    index = 0 if segment.slot == "text" else parent.index(segment.node) + 1
    for offset, line in enumerate(rest):
        line_break = lxml.html.Element("br")
        line_break.tail = line
        parent.insert(index + offset, line_break)


def _remove(paragraph: Paragraph) -> None:
    if not paragraph.can_repeat:
        _rewrite(paragraph, "")
        return
    element = paragraph.owner
    while element.getparent() is not None and element.tag not in _CELLS:
        parent = element.getparent()
        element.drop_tree()
        if len(parent) or (parent.text or "").strip():
            break
        element = parent


def _insert(root: lxml.html.HtmlElement, old: list[Paragraph], index: int, lines: list[str]) -> None:
    """Add new paragraphs after ``old[index - 1]``, or at the start of the block."""
    anchor = old[index - 1] if index else (old[0] if old else None)
    if anchor is not None and not anchor.can_repeat:
        joined = LINE_BREAK.join(lines)
        text = anchor.text + LINE_BREAK + joined if index else joined + LINE_BREAK + anchor.text
        _rewrite(anchor, text)
        return
    if anchor is None:
        parent, position, tag = root, len(root), "p"
    else:
        parent = anchor.owner.getparent()
        position = parent.index(anchor.owner) + (1 if index else 0)
        tag = "p" if re.fullmatch(r"h\d", anchor.owner.tag) else anchor.owner.tag
    for offset, line in enumerate(lines):
        element = lxml.html.Element(tag)
        parent.insert(position + offset, element)
        _write(Segment(element, "text", ""), line, keep_newlines=tag == "pre")
