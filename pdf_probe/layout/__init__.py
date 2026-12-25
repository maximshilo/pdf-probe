"""Page layout for the content Markdown: lines and blocks in reading order (D-028).

The content renderer turns the *visible* spans of a page (after every
finding's spans are removed, D-013) into blocks of lines in the order a
person reads them. Detection doesn't use this module: the semantic
detector keeps the reading order its rules were tuned on
(`pdf_probe.layout.legacy`).

The steps:

1. **Fragments** (`lines.py`): spans on the same baseline and close to
   each other become one fragment of a line. A wide gap (a column gutter,
   a table's column) ends a fragment, so a fragment never crosses columns.
   Text that doesn't run left to right on the page (a rotated margin
   stamp) is set aside.
2. **Reading order** (`order.py`): a recursive XY-cut over the fragments.
   Columns are found from vertical gutters that run through most of a
   region; elements that cross a gutter (a title, a wide caption) split
   the columns into bands, read top to bottom. Regions without columns
   are split into rows at large vertical gaps. On a right-to-left page,
   columns are read right to left.
3. **Blocks**: each leaf region's fragments are joined into lines (by
   baseline), top to bottom. Set-aside rotated text becomes `margin`
   blocks after the page body.

Everything here is a heuristic over geometry; nothing reads the text's
meaning, and nothing depends on the language except the direction of
the script (D-023).
"""

from __future__ import annotations

from collections.abc import Sequence

from pdf_probe.layout.lines import (
    LINE_TOLERANCE,
    Block,
    Line,
    body_size,
    fragments,
    join_line,
    margin_blocks,
)
from pdf_probe.layout.order import reading_order
from pdf_probe.layout.text import clean_text, is_rtl
from pdf_probe.model import BBox, Span

__all__ = ["Block", "Line", "body_size", "clean_text", "page_blocks"]


def page_blocks(spans: Sequence[Span]) -> list[Block]:
    """The page's visible spans as blocks of lines, in reading order."""
    usable = [span for span in spans if clean_text(span.text).strip()]
    if not usable:
        return []
    upright = [span for span in usable if span.rotation == 0]
    turned = [span for span in usable if span.rotation != 0]
    rtl = is_rtl("".join(span.text for span in upright))
    size = body_size(upright or usable)
    blocks = [
        Block(lines, _union(lines))
        for lines in (
            _lines(region, rtl) for region in reading_order(fragments(upright, size), size, rtl)
        )
    ]
    return blocks + margin_blocks(turned)


def _lines(region: Sequence[Line], rtl: bool) -> tuple[Line, ...]:
    """A leaf region's fragments joined into lines, top to bottom."""
    rows: list[list[Line]] = []
    for fragment in sorted(region, key=lambda f: (-f.baseline, f.bbox.x0, f.spans[0].id)):
        if rows and abs(rows[-1][0].baseline - fragment.baseline) <= LINE_TOLERANCE * min(
            fragment.size, rows[-1][0].size
        ):
            rows[-1].append(fragment)
        else:
            rows.append([fragment])
    return tuple(join_line([s for f in row for s in f.spans], rtl) for row in rows)


def _union(lines: Sequence[Line]) -> BBox:
    box = lines[0].bbox
    for line in lines[1:]:
        box = box.union(line.bbox)
    return box
