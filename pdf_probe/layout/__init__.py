"""Page layout for the content Markdown: lines and blocks in reading order (D-028).

The content renderer turns the *visible* spans of a page (after every
finding's spans are removed, D-013) into blocks of lines in the order a
person reads them. Detection doesn't use this module: the semantic
detector keeps the reading order its rules were tuned on
(`pdf_probe.layout.legacy`).

The steps:

1. **Pieces:** a span whose characters have wide gaps between them (a
   table row drawn as one text object) is split at those gaps first
   (`Span.pieces`, found by extraction).
2. **Fragments** (`lines.py`): spans on the same baseline and close to
   each other become one fragment of a line. A wide gap (a column gutter,
   a table's column) ends a fragment, so a fragment never crosses columns.
   Text that doesn't run left to right on the page (a rotated margin
   stamp) is set aside.
3. **Reading order** (`order.py`): a recursive XY-cut over the fragments.
   Columns are found from vertical gutters that run through most of a
   region; elements that cross a gutter (a title, a wide caption) split
   the columns into bands, read top to bottom. Regions without columns
   are split into rows at large vertical gaps. On a right-to-left page,
   columns are read right to left.
4. **Tables** (`tables.py`) are found on the fragments first, from rules
   or aligned columns, and take part in the reading order as one piece.
5. **Blocks**: each leaf region's fragments are joined into lines (by
   baseline), top to bottom; a table is a block of its own. Set-aside
   rotated text becomes `margin` blocks after the page body.

Everything here is a heuristic over geometry; nothing reads the text's
meaning, and nothing depends on the language except the direction of
the script (D-023).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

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
from pdf_probe.layout.strikes import with_strikes
from pdf_probe.layout.tables import Table, find_tables
from pdf_probe.layout.text import clean_text, is_rtl
from pdf_probe.layout.underscores import with_underscores
from pdf_probe.model import BBox, PageObject, Span

__all__ = ["Block", "Line", "Table", "body_size", "clean_text", "page_blocks"]


def page_blocks(
    spans: Sequence[Span],
    objects: Sequence[PageObject] = (),
    notes: Sequence[tuple[BBox, str, str]] = (),
) -> list[Block]:
    """The page's visible spans as blocks of lines, in reading order.

    `objects` are the page's painted objects, whose rules outline tables.
    `notes` are places pdf-probe has something to say about, as (box, text,
    kind): a `note` in its own words (content it couldn't read), or `ocr`,
    text OCR read there. They take part in the reading order and become
    blocks of that kind where they are."""
    usable = [span for span in _expanded(spans) if clean_text(span.text).strip()]
    usable = with_strikes(with_underscores(usable, objects), objects)
    if not usable:
        return [Block((), box, kind=kind, note=text) for box, text, kind in _top_down(notes)]
    upright = [span for span in usable if span.rotation == 0]
    turned = [span for span in usable if span.rotation != 0]
    rtl = is_rtl("".join(span.text for span in upright))
    size = body_size(upright or usable)
    tables, pieces = find_tables(fragments(upright, size), objects, size)
    stand_ins: dict[int, Table | tuple[BBox, str, str]] = {}
    for table in tables:
        stand_in = Line(table.fragments[0].spans, table.bbox, "", table.bbox.y1, size)
        stand_ins[id(stand_in)] = table
        pieces.append(stand_in)
    over_text = [note for note in notes if any(s.bbox.intersection(note[0]) for s in usable)]
    free = [note for note in notes if note not in over_text]
    for index, (box, text, kind) in enumerate(free):
        anchor = replace(upright[0] if upright else usable[0], id=f"note-{index:04d}", bbox=box)
        stand_in = Line((anchor,), box, "", box.y1, size)
        stand_ins[id(stand_in)] = (box, text, kind)
        pieces.append(stand_in)
    blocks: list[Block] = []
    for region in reading_order(pieces, size, rtl):
        run: list[Line] = []
        for piece in sorted(region, key=lambda f: (-f.bbox.y1, f.bbox.x0)):
            found = stand_ins.get(id(piece))
            if found is None:
                run.append(piece)
                continue
            if run:
                blocks.append(_block(run, rtl))
                run = []
            if isinstance(found, Table):
                blocks.append(Block((), found.bbox, kind="table", table=found))
            else:
                blocks.append(Block((), found[0], kind=found[2], note=found[1]))
        if run:
            blocks.append(_block(run, rtl))
    for box, text, kind in _top_down(over_text):
        # Drawn over the text (handwriting on a paragraph): after the last
        # block it covers, so the paragraph stays whole.
        covered = [i for i, block in enumerate(blocks) if block.bbox.intersection(box)]
        position = covered[-1] + 1 if covered else len(blocks)
        blocks.insert(position, Block((), box, kind=kind, note=text))
    return blocks + margin_blocks(turned)


def _top_down(notes: Sequence[tuple[BBox, str, str]]) -> list[tuple[BBox, str, str]]:
    return sorted(notes, key=lambda note: (-note[0].y1, note[0].x0))


def _expanded(spans: Sequence[Span]) -> list[Span]:
    """Spans with pieces (a table row drawn as one text object) replaced by
    one span per piece, so the layout can split them like separate objects.
    The derived ids (`<span id>:<n>`) are for layout only: findings and
    removal refer to the original spans (D-013)."""
    result: list[Span] = []
    for span in spans:
        if not span.pieces:
            result.append(span)
            continue
        for number, piece in enumerate(span.pieces):
            box = BBox(piece.x0, span.bbox.y0, piece.x1, span.bbox.y1)
            result.append(
                replace(span, id=f"{span.id}:{number}", text=piece.text, bbox=box, pieces=())
            )
    return result


def _block(region: Sequence[Line], rtl: bool) -> Block:
    lines = _lines(region, rtl)
    return Block(lines, _union(lines))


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
