"""Reading order: a recursive XY-cut over line fragments.

A region of the page is either split into columns at vertical gutters
or, without columns, into rows at large vertical gaps; each part is cut
again until nothing splits. Columns come first, because cutting rows
through a two-column page at a gap both columns happen to share would
interleave them.

A gutter is a vertical band, away from the region's edges, that few
fragments cover compared with the busiest part of the region. Fragments
that span a gutter completely (a title over both columns, a wide caption)
split the columns into bands, read top to bottom. So does a short block
(a caption narrower than the columns it sits under) that reaches into a
gutter with nothing beside it in the other columns, while they have text
above and below it: a reader takes it as a band, not as part of one
column. The text on each side
of a gutter must look like running text, so a table's or a form's aligned
columns aren't read as page columns: several fragments, most of them
long, side by side with the neighbouring column.
"""

from __future__ import annotations

import statistics
from collections.abc import Sequence

from pdf_probe.layout.lines import Line

# A gutter is at least this many times the body size wide, and at least
# MIN_GUTTER_POINTS (small print, such as an encyclopedia's 6 pt columns,
# has gutters of 5 or 6 pt).
MIN_GUTTER = 0.8
MIN_GUTTER_POINTS = 3.0
# At a gutter, at most this share of the region's peak coverage may cross.
CROSSING_SHARE = 0.35
# Gutters lie at least this fraction of the region's width from its edges.
EDGE = 0.1
# A column has at least this many fragments, and most of them at least this
# many times the body size wide (lines of text, not a table's cells).
MIN_COLUMN_FRAGMENTS = 3
MIN_COLUMN_WIDTH = 6.0
# Neighbouring columns overlap vertically by at least this share.
MIN_SIDE_BY_SIDE = 0.3
# Rows are split at vertical gaps wider than this many times the body size.
ROW_GAP = 0.9
# A band block has at most this many lines and reaches at least this share
# of the way into a gutter.
MAX_BAND_LINES = 3
BAND_REACH = 0.25
MAX_DEPTH = 32

Gutter = tuple[float, float]


def reading_order(fragments: Sequence[Line], size: float, rtl: bool) -> list[list[Line]]:
    """The fragments grouped into leaf regions, in reading order."""
    return _cut(list(fragments), size, rtl, 0)


def _cut(fragments: list[Line], size: float, rtl: bool, depth: int) -> list[list[Line]]:
    if len(fragments) <= 1 or depth >= MAX_DEPTH:
        return [fragments] if fragments else []
    gutters = _gutters(fragments, size)
    if gutters:
        return _by_columns(fragments, gutters, size, rtl, depth)
    rows = _rows(fragments, size)
    if len(rows) == 1:
        return [fragments]
    result: list[list[Line]] = []
    for row in rows:
        result += _cut(row, size, rtl, depth + 1)
    return result


def _rows(fragments: Sequence[Line], size: float) -> list[list[Line]]:
    """Fragments split at vertical gaps wider than ROW_GAP times the larger of
    the body size and the text on either side (big type has big line gaps)."""
    rows: list[list[Line]] = []
    bottom = 0.0
    above = size
    for fragment in sorted(fragments, key=_top_down):
        gap = ROW_GAP * max(size, above, fragment.size)
        if rows and fragment.bbox.y1 >= bottom - gap:
            rows[-1].append(fragment)
            bottom = min(bottom, fragment.bbox.y0)
        else:
            rows.append([fragment])
            bottom = fragment.bbox.y0
        above = fragment.size
    return rows


def _top_down(fragment: Line) -> tuple[float, float, str]:
    return (-fragment.bbox.y1, fragment.bbox.x0, fragment.spans[0].id)


# ---------------------------------------------------------------- columns


def _gutters(fragments: Sequence[Line], size: float) -> list[Gutter]:
    """The region's column gutters, left to right, or [] if it has no columns."""
    candidates = _candidates(fragments, size)
    if not candidates:
        return []
    if _valid(fragments, candidates, size):
        return candidates
    widest = max(candidates, key=lambda g: g[1] - g[0])
    return [widest] if _valid(fragments, [widest], size) else []


def _candidates(fragments: Sequence[Line], size: float) -> list[Gutter]:
    left = min(f.bbox.x0 for f in fragments)
    right = max(f.bbox.x1 for f in fragments)
    width = right - left
    if width <= 0:
        return []
    events: list[tuple[float, int]] = []
    for fragment in fragments:
        events += [(fragment.bbox.x0, 1), (fragment.bbox.x1, -1)]
    events.sort()
    coverage = 0
    steps: list[tuple[float, float, int]] = []
    for (x, change), (next_x, _) in zip(events, events[1:], strict=False):
        coverage += change
        if next_x > x:
            steps.append((x, next_x, coverage))
    if not steps:
        return []
    allowance = int(CROSSING_SHARE * max(c for _, _, c in steps))
    minimum = max(MIN_GUTTER_POINTS, MIN_GUTTER * size)
    gutters: list[Gutter] = []
    start: float | None = None
    end = 0.0
    for x0, x1, count in [*steps, (right, right, allowance + 1)]:
        if count <= allowance:
            start = x0 if start is None else start
            end = x1
            continue
        if start is not None:
            centre = (start + end) / 2
            if end - start >= minimum and left + EDGE * width <= centre <= right - EDGE * width:
                gutters.append((start, end))
            start = None
    return gutters


def _crosses(fragment: Line, gutter: Gutter) -> bool:
    return fragment.bbox.x0 <= gutter[0] and fragment.bbox.x1 >= gutter[1]


def _columns(fragments: Sequence[Line], gutters: Sequence[Gutter]) -> list[list[Line]]:
    """Non-crossing fragments by column (left to right), by their centres."""
    columns: list[list[Line]] = [[] for _ in range(len(gutters) + 1)]
    for fragment in fragments:
        if any(_crosses(fragment, gutter) for gutter in gutters):
            continue
        centre = (fragment.bbox.x0 + fragment.bbox.x1) / 2
        index = sum(1 for gutter in gutters if centre > (gutter[0] + gutter[1]) / 2)
        columns[index].append(fragment)
    return columns


def _valid(fragments: Sequence[Line], gutters: Sequence[Gutter], size: float) -> bool:
    columns = _columns(fragments, gutters)
    for column in columns:
        if len(column) < MIN_COLUMN_FRAGMENTS:
            return False
        if statistics.median(f.bbox.width for f in column) < MIN_COLUMN_WIDTH * size:
            return False
    for first, second in zip(columns, columns[1:], strict=False):
        top = min(max(f.bbox.y1 for f in first), max(f.bbox.y1 for f in second))
        bottom = max(min(f.bbox.y0 for f in first), min(f.bbox.y0 for f in second))
        extent = min(
            max(f.bbox.y1 for f in column) - min(f.bbox.y0 for f in column)
            for column in (first, second)
        )
        if extent <= 0 or (top - bottom) / extent < MIN_SIDE_BY_SIDE:
            return False
    return True


def _by_columns(
    fragments: Sequence[Line], gutters: Sequence[Gutter], size: float, rtl: bool, depth: int
) -> list[list[Line]]:
    """Bands of columns between the fragments that cross a gutter, top to bottom."""
    bands = _band_blocks(fragments, gutters, size)
    segments: list[tuple[bool, list[Line]]] = []
    for fragment in sorted(fragments, key=_top_down):
        crossing = id(fragment) in bands or any(_crosses(fragment, gutter) for gutter in gutters)
        if segments and segments[-1][0] == crossing:
            segments[-1][1].append(fragment)
        else:
            segments.append((crossing, [fragment]))
    result: list[list[Line]] = []
    for crossing, members in segments:
        if crossing:
            result += _cut(members, size, rtl, depth + 1)
            continue
        columns = _columns(members, gutters)
        for column in reversed(columns) if rtl else columns:
            result += _cut(column, size, rtl, depth + 1)
    return result


def _band_blocks(fragments: Sequence[Line], gutters: Sequence[Gutter], size: float) -> set[int]:
    """The ids of fragments in short blocks that read as bands across the
    columns (see the module docstring), though they cross no gutter."""
    columns = _columns(fragments, gutters)
    found: set[int] = set()
    for index, column in enumerate(columns):
        others = [f for other, members in enumerate(columns) if other != index for f in members]
        for block in _blocks(column, size):
            if len(block) > MAX_BAND_LINES:
                continue
            top = max(f.bbox.y1 for f in block)
            bottom = min(f.bbox.y0 for f in block)
            beside = any(
                f.bbox.y0 < top + size / 2 and f.bbox.y1 > bottom - size / 2 for f in others
            )
            above = any(f.bbox.y0 >= top for f in others)
            below = any(f.bbox.y1 <= bottom for f in others)
            if beside or not (above and below) or not _reaches(block, index, gutters):
                continue
            found.update(id(f) for f in block)
    return found


def _blocks(column: Sequence[Line], size: float) -> list[list[Line]]:
    """A column's fragments split at gaps wider than ROW_GAP times the body size."""
    blocks: list[list[Line]] = []
    for fragment in sorted(column, key=_top_down):
        if blocks and min(f.bbox.y0 for f in blocks[-1]) - fragment.bbox.y1 <= ROW_GAP * size:
            blocks[-1].append(fragment)
        else:
            blocks.append([fragment])
    return blocks


def _reaches(block: Sequence[Line], index: int, gutters: Sequence[Gutter]) -> bool:
    """Whether the block in column `index` reaches into a gutter beside it."""
    if index < len(gutters):
        start, end = gutters[index]
        if max(f.bbox.x1 for f in block) >= start + BAND_REACH * (end - start):
            return True
    if index > 0:
        start, end = gutters[index - 1]
        if min(f.bbox.x0 for f in block) <= end - BAND_REACH * (end - start):
            return True
    return False
