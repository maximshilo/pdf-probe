"""Bullet and numbered lists from a block's lines.

A line starts an item when it begins with a bullet glyph or an
enumerator (`1.`, `2)`, `(3)`, `a.`, `(b)`, `iv.`) followed by a space.
An item's following lines belong to it while they start at or past its
text (hanging indentation) and aren't items themselves. A run of items is
a list when it has at least two items, or one whose marker stands apart
from its text (a gap, as typesetters leave after a bullet); a lone line
that merely starts with "1." or "-" stays a paragraph. Markers indented
by about an em or more than the run's first are one level deeper.

Uppercase letters aren't enumerators: "A. Author" starts many reference
entries. Text at heading size is never a list item.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from pdf_probe.layout.lines import Line

BULLETS = "•◦▪‣·–—-*○●■□►▶✓✔➢➤→➔⇒◆◇❖"
_BULLET = re.compile(f"^([{re.escape(BULLETS)}])\\s+(?=\\S)")
_ROMAN = r"(?:x{0,2}(?:ix|iv|v?i{0,3}))"
_ENUMERATOR = re.compile(
    rf"^(\(?(?:\d{{1,3}}|[a-z]|{_ROMAN})[.)])\s+(?=\S)|^(\((?:\d{{1,3}}|[a-z]|{_ROMAN})\))\s+(?=\S)"
)
# A marker this many text sizes from its text stands apart.
APART = 0.4
# A deeper item's marker is indented by at least this many text sizes.
NESTED = 0.8
# An item's continuation starts no further left than its text minus this.
CONTINUATION_SLACK = 0.5
# Lines further apart than this many line heights end the list.
MAX_GAP = 2.2


@dataclass(frozen=True)
class Item:
    marker: str
    text_lines: tuple[str, ...]
    """The item's text: the first line without its marker, then its other lines."""
    ordered: bool
    number: int | None
    """The marker's number, for numeric enumerators."""
    level: int


@dataclass(frozen=True)
class Marker:
    marker: str
    rest: str
    ordered: bool
    number: int | None
    apart: bool
    text_x: float


def marker(line: Line) -> Marker | None:
    """The list marker that starts `line`, if any."""
    text = line.text
    bullet = _BULLET.match(text)
    enumerator = None if bullet else _ENUMERATOR.match(text)
    match = bullet or enumerator
    if match is None or (enumerator and not _valid_roman(match.group(0))):
        return None
    token = match.group(1) or match.group(2) if enumerator else match.group(1)
    digits = re.sub(r"\D", "", token) if enumerator else ""
    first = line.spans[0]
    rest_spans = line.spans[1:]
    apart = False
    text_x = first.bbox.x1
    if first.text.strip() == token and rest_spans:
        gap = rest_spans[0].bbox.x0 - first.bbox.x1
        apart = gap >= APART * max(line.size, 1.0)
        text_x = rest_spans[0].bbox.x0
    else:
        # The marker shares a span with its text: estimate where the text starts.
        raw = first.text.lstrip()
        share = (len(token) + 1) / max(len(raw), 1)
        text_x = first.bbox.x0 + first.bbox.width * min(share, 1.0)
        apart = "\t" in raw[len(token) : len(token) + 3] or raw[len(token) :].startswith("  ")
    return Marker(
        marker=token,
        rest=text[match.end() :],
        ordered=enumerator is not None,
        number=int(digits) if digits and token.strip("().").isdigit() else None,
        apart=apart,
        text_x=text_x,
    )


def _valid_roman(token: str) -> bool:
    core = token.strip().strip("().")
    if core.isdigit() or len(core) == 1:
        return True
    return bool(re.fullmatch(_ROMAN, core)) and core != ""


Segment = tuple[str, Sequence[Line] | Sequence[Item]]
"""("lines", lines) or ("list", items)."""


def split_lists(lines: Sequence[Line], heading_size: float) -> list[Segment]:
    """The block's lines as runs of plain lines and lists, in order."""
    markers = [None if line.size >= heading_size else marker(line) for line in lines]
    segments: list[Segment] = []
    plain: list[Line] = []
    index = 0
    while index < len(lines):
        run = _run(lines, markers, index)
        if run is None:
            plain.append(lines[index])
            index += 1
            continue
        items, end = run
        if plain:
            segments.append(("lines", plain))
            plain = []
        segments.append(("list", items))
        index = end
    if plain:
        segments.append(("lines", plain))
    return segments


def _run(
    lines: Sequence[Line], markers: Sequence[Marker | None], start: int
) -> tuple[list[Item], int] | None:
    """The list starting at `start`, and the index after it, or None."""
    first = markers[start]
    if first is None:
        return None
    base_x = lines[start].bbox.x0
    entries: list[tuple[Marker, Line, list[str]]] = []
    index = start
    while index < len(lines):
        line, found = lines[index], markers[index]
        if entries and lines[index - 1].baseline - line.baseline > MAX_GAP * line.size:
            break
        if found is not None and line.bbox.x0 >= base_x - CONTINUATION_SLACK * line.size:
            entries.append((found, line, [found.rest]))
        elif entries and line.bbox.x0 >= entries[-1][0].text_x - CONTINUATION_SLACK * line.size:
            entries[-1][2].append(line.text)
        else:
            break
        index += 1
    if len(entries) < 2 and not (entries and entries[0][0].apart):
        return None
    items = [
        Item(
            marker=found.marker,
            text_lines=tuple(texts),
            ordered=found.ordered,
            number=found.number,
            level=1 if line.bbox.x0 - base_x >= NESTED * line.size else 0,
        )
        for found, line, texts in entries
    ]
    return items, index
