"""Lines of text from spans: fragments, joining, and set-aside rotated text."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from pdf_probe.layout.text import clean_text, is_rtl, strip_invisible
from pdf_probe.model import BBox, Span

if TYPE_CHECKING:
    from pdf_probe.layout.tables import Table

_SPACES = re.compile(r"[ \t\u00a0]+")
# Spans on one baseline are one line when their middles are within this
# fraction of the smaller one's line height of each other.
LINE_TOLERANCE = 0.7
# A horizontal gap wider than this many times the text size ends a
# fragment: wider than any word space, narrower than a column gutter.
FRAGMENT_GAP = 0.8
# A gap wider than this many times the text size gets a space when joining.
WORD_GAP = 0.25


@dataclass(frozen=True, slots=True)
class Line:
    """Spans on one baseline, joined into text (cleaned, not escaped)."""

    spans: tuple[Span, ...]
    bbox: BBox
    text: str
    baseline: float
    """Where the line sits vertically: its spans' baseline (or middle)."""
    size: float
    """The line height its spans imply (their largest font size)."""
    rotation: float = 0.0


@dataclass(frozen=True, slots=True)
class Block:
    """Lines read together: a column's run of text, a title, a margin note."""

    lines: tuple[Line, ...]
    bbox: BBox
    kind: str = "text"
    """`text`, `table`, `margin` for text set aside from the page body,
    `note` for pdf-probe's own note about the place (content it couldn't
    read), or `ocr` for text OCR read there."""
    table: Table | None = None
    note: str = ""
    """For a `note` block: pdf-probe's words, never the PDF's. For an `ocr`
    block: what OCR read (untrusted, escaped like PDF text)."""


def height(span: Span) -> float:
    """The line height a span implies: its font size, not its glyphs' shapes."""
    return max(span.effective_size or span.bbox.height, 1.0)


def middle(span: Span) -> float:
    """Where the span sits vertically: its baseline when known, so glyph shapes
    (underscores, accents) don't move a line."""
    reach = height(span)
    if span.baseline is not None and span.bbox.y0 - reach <= span.baseline <= span.bbox.y1 + reach:
        return span.baseline
    return (span.bbox.y0 + span.bbox.y1) / 2


def body_size(spans: Sequence[Span]) -> float:
    """The most common text size, weighted by characters (the body text's)."""
    weights: dict[float, int] = {}
    for span in spans:
        size = round(height(span) * 2) / 2
        weights[size] = weights.get(size, 0) + len(span.text.strip())
    if not weights:
        return 10.0
    return max(weights, key=lambda size: (weights[size], -size))


def fragments(spans: Sequence[Span], size: float, gap: float = FRAGMENT_GAP) -> list[Line]:
    """Spans grouped into pieces of lines that never cross a wide gap.

    Within a fragment the text is joined in the line's direction. `size` is
    the body text size, the floor for the gap that ends a fragment; `gap`
    is that gap in text sizes.
    """
    rows: list[list[Span]] = []
    for span in sorted(spans, key=lambda s: (-middle(s), s.bbox.x0, s.id)):
        seed = rows[-1][0] if rows else None
        if seed is not None and abs(middle(seed) - middle(span)) <= LINE_TOLERANCE * min(
            height(seed), height(span)
        ):
            rows[-1].append(span)
        else:
            rows.append([span])
    result: list[Line] = []
    for row in rows:
        row.sort(key=lambda s: (s.bbox.x0, s.id))
        rtl = is_rtl("".join(span.text for span in row))
        piece: list[Span] = [row[0]]
        reach = row[0].bbox.x1
        for span in row[1:]:
            limit = gap * max(size, height(span), height(piece[-1]))
            if span.bbox.x0 - reach > limit:
                result.append(join_line(piece, rtl))
                piece = []
            piece.append(span)
            reach = max(reach, span.bbox.x1)
        result.append(join_line(piece, rtl))
    return result


def join_line(spans: Sequence[Span], rtl: bool = False) -> Line:
    """One line from spans on a baseline, in reading order (right to left for RTL)."""
    ordered = sorted(spans, key=lambda s: (-s.bbox.x1, s.id) if rtl else (s.bbox.x0, s.id))
    text = ""
    previous: Span | None = None
    for span in ordered:
        piece = strip_invisible(clean_text(span.text, keep_line_hyphen=True))[0]
        if previous is not None and text and not text[-1].isspace() and not piece[:1].isspace():
            gap = previous.bbox.x0 - span.bbox.x1 if rtl else span.bbox.x0 - previous.bbox.x1
            if gap > WORD_GAP * max(span.effective_size, 1.0):
                text += " "
        text += piece
        previous = span
    box = ordered[0].bbox
    for span in ordered[1:]:
        box = box.union(span.bbox)
    return Line(
        spans=tuple(ordered),
        bbox=box,
        text=_SPACES.sub(" ", text).strip(),
        baseline=_main_baseline(ordered),
        size=max(height(span) for span in ordered),
        rotation=ordered[0].rotation,
    )


def _main_baseline(spans: Sequence[Span]) -> float:
    """The baseline most of the line's characters sit on, so a superscript or
    subscript doesn't move the line."""
    weighted = sorted((middle(span), len(span.text.strip()) or 1) for span in spans)
    half = sum(weight for _, weight in weighted) / 2
    seen = 0
    for value, weight in weighted:
        seen += weight
        if seen >= half:
            return value
    return weighted[-1][0]


def margin_blocks(spans: Sequence[Span]) -> list[Block]:
    """Rotated text set aside from the page body, one block per direction and
    position, read along its own baseline."""
    groups: dict[tuple[float, int], list[Span]] = {}
    for span in spans:
        vertical = 45 <= span.rotation % 180 <= 135
        across = (span.bbox.x0 + span.bbox.x1) / 2 if vertical else middle(span)
        key = (span.rotation, round(across / max(height(span), 1.0)))
        groups.setdefault(key, []).append(span)
    blocks = []
    for (rotation, _), group in sorted(groups.items(), key=lambda item: _position(item[1])):
        upwards = 0 < rotation < 180
        ordered = sorted(group, key=lambda s: (s.bbox.y0 if upwards else -s.bbox.y1, s.id))
        text = " ".join(
            strip_invisible(clean_text(span.text, keep_line_hyphen=True))[0].strip()
            for span in ordered
        )
        box = ordered[0].bbox
        for span in ordered[1:]:
            box = box.union(span.bbox)
        line = Line(
            spans=tuple(ordered),
            bbox=box,
            text=_SPACES.sub(" ", text).strip(),
            baseline=box.y1,
            size=max(height(span) for span in ordered),
            rotation=rotation,
        )
        blocks.append(Block((line,), box, kind="margin"))
    return blocks


def _position(spans: Sequence[Span]) -> tuple[float, float, str]:
    return (-max(s.bbox.y1 for s in spans), min(s.bbox.x0 for s in spans), spans[0].id)
