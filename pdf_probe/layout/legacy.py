"""The reading order the detectors see: the pre-0.6 layout, kept unchanged.

The semantic detector reads a page's visible text as paragraphs to match
wording rules, and its rules and thresholds were tuned on exactly this
text (P005). The content Markdown now has its own layout engine
(`pdf_probe.layout`, D-028); detection keeps this one until a change to it
is made deliberately, with a benchmark run (P003 plan, risks).
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from pdf_probe.layout.text import clean_text
from pdf_probe.model import Span

_SPACES = re.compile(r"[ \t\u00a0]+")
# A gutter must be at least this wide (points) and run down most of the page.
MIN_GUTTER = 12.0
LINE_TOLERANCE = 0.5
PARAGRAPH_GAP = 1.6


def page_text(spans: Sequence[Span]) -> str:
    """The spans' text in reading order: columns, then lines, then paragraphs."""
    if not spans:
        return ""
    paragraphs: list[str] = []
    for block in _blocks(spans):
        paragraphs += _paragraphs(_lines(block))
    return "\n\n".join(paragraphs)


def _blocks(spans: Sequence[Span]) -> list[list[Span]]:
    """Split a page at a vertical gutter into column blocks, in reading order.

    Spans that cross the gutter (titles, full-width figures) are blocks of
    their own, placed where they occur from top to bottom; the column text
    above them is read left column first.
    """
    gutter = _gutter(spans)
    ordered = sorted(spans, key=lambda s: (-s.bbox.y1, s.bbox.x0))
    if gutter is None:
        return [list(ordered)]
    left_edge, right_edge = gutter
    blocks: list[list[Span]] = []
    left: list[Span] = []
    right: list[Span] = []
    for span in ordered:
        if span.bbox.x1 <= left_edge:
            left.append(span)
        elif span.bbox.x0 >= right_edge:
            right.append(span)
        else:
            blocks += [column for column in (left, right) if column]
            left, right = [], []
            blocks.append([span])
    blocks += [column for column in (left, right) if column]
    # Consecutive full-width spans form one block.
    merged: list[list[Span]] = []
    for block in blocks:
        if merged and _crosses(block, gutter) and _crosses(merged[-1], gutter):
            merged[-1] += block
        else:
            merged.append(block)
    return merged


def _crosses(block: list[Span], gutter: tuple[float, float]) -> bool:
    return all(s.bbox.x0 < gutter[1] and s.bbox.x1 > gutter[0] for s in block)


def _gutter(spans: Sequence[Span]) -> tuple[float, float] | None:
    """The widest empty vertical band in the middle of the text, if the text on
    both sides of it covers most of the page's text height."""
    x0 = min(s.bbox.x0 for s in spans)
    x1 = max(s.bbox.x1 for s in spans)
    width = x1 - x0
    if width <= 0:
        return None
    narrow = [s for s in spans if s.bbox.width < 0.6 * width]
    if len(narrow) < 10:
        return None
    intervals = sorted((s.bbox.x0, s.bbox.x1) for s in narrow)
    best: tuple[float, float] | None = None
    reach = intervals[0][1]
    for start, end in intervals[1:]:
        if start - reach >= MIN_GUTTER:
            centre = (start + reach) / 2
            if x0 + 0.3 * width <= centre <= x0 + 0.7 * width and (
                best is None or start - reach > best[1] - best[0]
            ):
                best = (reach, start)
        reach = max(reach, end)
    if best is None:
        return None
    left = [s for s in narrow if s.bbox.x1 <= best[0]]
    right = [s for s in narrow if s.bbox.x0 >= best[1]]
    if len(left) < 5 or len(right) < 5:
        return None
    return best


def _lines(spans: Sequence[Span]) -> list[tuple[float, float, str]]:
    """(top, height, text) for each line, top to bottom."""
    lines: list[list[Span]] = []
    for span in sorted(spans, key=lambda s: (-_middle(s), s.bbox.x0)):
        height = _height(span)
        if lines and abs(_middle(lines[-1][0]) - _middle(span)) <= LINE_TOLERANCE * height:
            lines[-1].append(span)
        else:
            lines.append([span])
    result = []
    for line in lines:
        line.sort(key=lambda s: s.bbox.x0)
        result.append(
            (
                max(_middle(s) for s in line),
                max(_height(s) for s in line),
                _join(line),
            )
        )
    return result


def _height(span: Span) -> float:
    """The line height a span implies: its font size, not its glyphs' shapes."""
    return max(span.effective_size or span.bbox.height, 1.0)


def _middle(span: Span) -> float:
    """Where the span sits vertically: its baseline when known, so glyph shapes
    (underscores, accents) don't move a line."""
    reach = _height(span)
    if span.baseline is not None and span.bbox.y0 - reach <= span.baseline <= span.bbox.y1 + reach:
        return span.baseline
    return (span.bbox.y0 + span.bbox.y1) / 2


def _join(line: Sequence[Span]) -> str:
    text = ""
    previous: Span | None = None
    for span in line:
        piece = clean_text(span.text)
        if previous is not None and text and not text[-1].isspace() and not piece[:1].isspace():
            gap = span.bbox.x0 - previous.bbox.x1
            if gap > 0.25 * max(span.effective_size, 1.0):
                text += " "
        text += piece
        previous = span
    return _SPACES.sub(" ", text).strip()


def _paragraphs(lines: Sequence[tuple[float, float, str]]) -> list[str]:
    paragraphs: list[list[str]] = []
    previous: tuple[float, float, str] | None = None
    for line in lines:
        top, height, text = line
        if not text:
            continue
        if previous is not None and previous[0] - top <= PARAGRAPH_GAP * max(height, previous[1]):
            paragraphs[-1].append(text)
        else:
            paragraphs.append([text])
        previous = line
    return ["\n".join(lines) for lines in paragraphs]
