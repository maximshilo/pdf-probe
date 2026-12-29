"""Tables: ruled grids and clearly aligned columns of short cells.

Tables are found on a page's line fragments (pieces of lines that never
cross a wide gap, so each is a cell candidate) before reading order is
worked out; a table then takes part in the reading order as one piece.

- **Ruled tables** come from thin path objects: horizontal rules that
  overlap and sit within a few rows of each other outline a region, split
  where a band between two rules holds a caption rather than a row (tables
  stacked a caption apart). The region's columns come from vertical rules
  or, without them (the three rules of a typical paper table), from gaps
  most of its rows share (cells are split at narrower gaps inside a ruled
  region, and at narrower still where the header and the rows agree on a
  column's start). Rows come from the horizontal rules when they separate
  most of the text's rows (a grid, where a cell's wrapped text stays one
  cell), otherwise from the text's baselines, with a cell's wrapped lines
  joined to its row. A row drawn as one text object (as TeX often does)
  arrives already split at its wide character gaps (`Span.pieces`).
- **Whitespace tables** have no rules: at least three consecutive rows of
  at least two fragments that line up in columns, each fragment in one
  column. To keep label/value forms, prose in columns, side-by-side lists
  and indexes out, cells must be short (a few words), most mustn't start
  in lowercase (as lines continuing a sentence do), no column may be
  mostly labels ending in ":" or only bullets, and a two-column table
  needs a column of numbers.

Anything doubtful stays text: too many empty cells, too many columns, or
fewer than two rows or columns. Cell text is cleaned and joined here and
escaped by the renderer like every other piece of PDF text.
"""

from __future__ import annotations

import re
import statistics
from collections.abc import Sequence
from dataclasses import dataclass, replace

from pdf_probe.layout.lines import WORD_GAP, Line, join_line
from pdf_probe.layout.lines import fragments as split_fragments
from pdf_probe.layout.lists import BULLETS
from pdf_probe.layout.text import PDFIUM_HYPHEN, glyph_offsets
from pdf_probe.model import BBox, PageObject, Span

# A path this thin (points) and at least this long is a rule.
RULE_THICKNESS = 2.5
MIN_RULE = 8.0
# Horizontal rules of one table are at most this many text sizes apart,
# or up to MAX_BODY_HEIGHT when the text between them is shaped like a
# table's body (a paper table's rule under its header and the bottom rule):
# most rows with two cells or more, mostly short, and rules of about the
# same width.
MAX_ROW_HEIGHT = 6.0
MAX_BODY_HEIGHT = 60.0
BODY_MULTI_CELL = 0.6
BODY_CELL_CHARS = 30
BODY_PROSE_CHARS = 60
SAME_WIDTH = 0.9
# A path at least this many text sizes wide and high is a drawing.
DRAWING_SIZE = 3.0
MAX_COLUMNS = 50
# A caption between two ruled tables has at most this many pieces a line.
MAX_CAPTION_CELLS = 2
# Cells of a ruled table are split at gaps this many text sizes wide, and a
# column boundary needs this share of the rows to leave it free.
CELL_GAP = 0.6
COLUMN_VOTES = 0.7
# Horizontal rules mark the rows when there are at least this many rows'
# worth of them.
GRID_RULES = 0.75
# A band between rules is split into its text lines when each fills this
# share of the columns.
BAND_ROW_SHARE = 0.75
MAX_EMPTY_RULED = 0.5
MAX_EMPTY_WHITESPACE = 0.3
# Whitespace tables: rows at most this many text sizes apart, cells short.
MAX_ROW_GAP = 2.5
CONTINUATION_GAP = 0.6
"""Sizes between a row and a line continuing one of its cells."""
WRAPPING_WIDTH = 8.0
"""Sizes a ruled table's column spans at least if its cells wrap."""
MAX_CELL_CHARS = 30
MAX_CELL_WORDS = 4
# Lines of prose mostly continue a sentence; table cells rarely start in
# lowercase. (Only cased scripts can trip this.)
MAX_LOWERCASE_STARTS = 0.4
LABEL_SHARE = 0.8
NUMERIC_SHARE = 0.6
_NUMERIC = re.compile(r"^[\s$€£¥%+\-−–.,:/()\d]*\d[\s$€£¥%+\-−–.,:/()\d]*[kKmMbB%]?$")


@dataclass(frozen=True, slots=True)
class Table:
    bbox: BBox
    rows: tuple[tuple[str, ...], ...]
    """Cell text, row by row; the first row is the header."""
    fragments: tuple[Line, ...]
    kind: str
    """`ruled` or `whitespace`."""


def find_tables(
    fragments: Sequence[Line], objects: Sequence[PageObject], size: float
) -> tuple[list[Table], list[Line]]:
    """The page's tables, and the fragments that aren't in one."""
    tables: list[Table] = []
    remaining = list(fragments)
    for region in _ruled_regions(objects, size, fragments):
        table = _ruled_table(
            _with_resting_header(region, remaining, size), remaining, objects, size
        )
        if table is not None:
            tables.append(table)
            used = {id(f) for f in table.fragments}
            remaining = [f for f in remaining if id(f) not in used]
    for table in _whitespace_tables(remaining, size):
        tables.append(table)
        used = {id(f) for f in table.fragments}
        remaining = [f for f in remaining if id(f) not in used]
    return tables, remaining


# ------------------------------------------------------------------ rules


@dataclass(frozen=True)
class _Rule:
    position: float
    start: float
    end: float


def _rules(objects: Sequence[PageObject]) -> tuple[list[_Rule], list[_Rule]]:
    """Horizontal rules (y, x0, x1) and vertical rules (x, y0, y1)."""
    horizontal: list[_Rule] = []
    vertical: list[_Rule] = []
    for obj in objects:
        if obj.kind != "path":
            continue
        box = obj.bbox
        if box.height <= RULE_THICKNESS and box.width >= MIN_RULE:
            horizontal.append(_Rule((box.y0 + box.y1) / 2, box.x0, box.x1))
        elif box.width <= RULE_THICKNESS and box.height >= MIN_RULE:
            vertical.append(_Rule((box.x0 + box.x1) / 2, box.y0, box.y1))
    return _merge(horizontal), _merge(vertical)


# Collinear rules this close become one (a rule broken where a vertical
# rule crosses it, or drawn cell by cell).
MERGE_GAP = 12.0


def _merge(rules: list[_Rule]) -> list[_Rule]:
    """Collinear rules that touch, overlap or nearly meet become one."""
    merged: list[_Rule] = []
    for rule in sorted(rules, key=lambda r: (round(r.position), r.start)):
        last = merged[-1] if merged else None
        if (
            last
            and abs(last.position - rule.position) <= 1.0
            and rule.start <= last.end + MERGE_GAP
        ):
            merged[-1] = _Rule(last.position, last.start, max(last.end, rule.end))
        else:
            merged.append(rule)
    return merged


def _overlap(a: _Rule, b: _Rule) -> float:
    shorter = min(a.end - a.start, b.end - b.start)
    if shorter <= 0:
        return 0.0
    return max(0.0, min(a.end, b.end) - max(a.start, b.start)) / shorter


def _ruled_regions(
    objects: Sequence[PageObject], size: float, fragments: Sequence[Line] = ()
) -> list[list[_Rule]]:
    """Groups of horizontal rules that outline one table, top to bottom.
    A form's blanks (`_blank`) aren't a table's rules."""
    horizontal, vertical = _rules(objects)
    horizontal = [rule for rule in horizontal if not _blank(rule, fragments, size)]
    regions: list[list[_Rule]] = []
    for rule in sorted(horizontal, key=lambda r: -r.position):
        region = regions[-1] if regions else None
        if region and _overlap(region[-1], rule) >= 0.6:
            gap = region[-1].position - rule.position
            if gap <= MAX_ROW_HEIGHT * size or (
                gap <= MAX_BODY_HEIGHT * size
                and _same_width(region[-1], rule)
                and _body_between(region[-1], rule, fragments, size)
                and not _drawing_between(region[-1], rule, objects, size)
            ):
                region.append(rule)
                continue
        regions.append([rule])
    split = [part for region in regions for part in _at_captions(region, fragments, vertical, size)]
    return [region for region in split if len(region) >= 2]


def _with_resting_header(
    region: list[_Rule], fragments: Sequence[Line], size: float
) -> list[_Rule]:
    """The region with a rule added above a header that rests on its top
    rule (a table ruled under each row, its header's included): a row just
    above the rule whose cells start where the cells of the row below it
    do. A caption above a table doesn't line up with its columns."""
    top = region[0]
    if len(region) < 2:
        return region

    def cells_between(low: float, high: float) -> list[Line]:
        inside = [
            f
            for f in fragments
            if low <= f.bbox.y0 <= high and top.start - 1 <= f.bbox.x0 and f.bbox.x1 <= top.end + 1
        ]
        return split_fragments([span for f in inside for span in f.spans], size, CELL_GAP)

    header = cells_between(top.position - 0.3 * size, top.position + 0.8 * size)
    below = _rows_by_baseline(cells_between(region[1].position, top.position), size)
    if len(header) < 2 or not below or len(below[0]) != len(header):
        return region
    starts = sorted(f.bbox.x0 for f in below[0])
    if any(
        abs(f.bbox.x0 - x) > 0.5 * size
        for f, x in zip(sorted(header, key=lambda f: f.bbox.x0), starts, strict=True)
    ):
        return region
    above = max(f.bbox.y1 for f in header) + 0.2 * size
    return [_Rule(above, top.start, top.end), *region]


def _blank(rule: _Rule, fragments: Sequence[Line], size: float) -> bool:
    """Whether the rule is a form's blank: nothing written on it, and a
    label just before it on its line (`Date: ____`, `Total ..... 4,900`)
    or a short one just under its start (a signature line). A table's
    rules run under or over its rows' text, from the table's edge."""
    length = rule.end - rule.start
    on_it = [
        f
        for f in fragments
        if f.bbox.x0 < rule.end - 0.5 * size
        and f.bbox.x1 > rule.start + 0.5 * size
        and 0 <= f.bbox.y0 - rule.position + 0.5 * size <= 1.5 * size
    ]
    if on_it:
        return False
    before = any(
        rule.start - 1.5 * size <= f.bbox.x1 <= rule.start + 0.2 * size
        and f.bbox.y0 - 0.5 * size <= rule.position <= f.bbox.y1
        for f in fragments
    )
    under = [
        f
        for f in fragments
        if f.bbox.x0 < rule.end
        and f.bbox.x1 > rule.start
        and 0 <= rule.position - f.bbox.y1 <= 1.2 * size
    ]
    signature = (
        len(under) == 1
        and abs(under[0].bbox.x0 - rule.start) <= 0.5 * size
        and under[0].bbox.x1 - under[0].bbox.x0 < 0.5 * length
    )
    return before or signature


def _at_captions(
    region: list[_Rule], fragments: Sequence[Line], vertical: Sequence[_Rule], size: float
) -> list[list[_Rule]]:
    """The region split at each band that holds a caption between two
    tables rather than a row: tables stacked a caption apart have their
    rules a row or two apart, like one table's.

    A caption comes after the previous table's body (a band of several
    rows; a table's header comes after its caption or nothing), its lines
    are one or two pieces (a label and its text), and its text crosses the
    columns of the rows above it or of those below it (each table's own),
    and no vertical rule passes through it (a row spanning a
    grid's columns has the grid's borders on either side)."""
    if len(region) < 3:
        return [region]
    bands = [
        _band_rows(upper, lower, fragments, size)
        for upper, lower in zip(region, region[1:], strict=False)
    ]
    parts: list[list[_Rule]] = [[region[0]]]
    for index in range(len(bands)):
        lower = region[index + 1]
        # The band after a caption is the next table's header.
        if (len(parts[-1]) > 1 or index == 0) and _caption(index, bands, region, vertical, size):
            parts.append([lower])
        else:
            parts[-1].append(lower)
    return parts


def _band_rows(
    upper: _Rule, lower: _Rule, fragments: Sequence[Line], size: float
) -> list[list[Line]]:
    box = BBox(
        min(upper.start, lower.start), lower.position, max(upper.end, lower.end), upper.position
    )
    inside = [f for f in fragments if _centre_in(f, box)]
    cells = split_fragments([span for f in inside for span in f.spans], size, CELL_GAP)
    return _rows_by_baseline(cells, size, own_size=True)


def _caption(
    index: int,
    bands: Sequence[list[list[Line]]],
    region: Sequence[_Rule],
    vertical: Sequence[_Rule],
    size: float,
) -> bool:
    """Whether band `index` (between `region[index]` and the rule below)
    holds a caption (or nothing) between two tables, judged against the
    bands on either side. Next to a grid it's a band the grid's borders
    don't run through (a rule above a grid, or two grids apart); at the
    region's top or bottom, a band of prose."""

    def crossed(band: int) -> bool:
        top, bottom = region[band].position, region[band + 1].position
        return any(rule.start < bottom + 1 and rule.end > top - 1 for rule in vertical)

    if crossed(index):
        return False
    beside = [band for band in (index - 1, index + 1) if 0 <= band < len(bands)]
    if beside and all(crossed(band) for band in beside):
        return True
    rows = bands[index]
    if index in (0, len(bands) - 1) and _prose(rows):
        return True  # a title above the table, notes or a paragraph below it
    if not rows or index < 2 or index + 2 >= len(bands) or len(bands[index - 1]) < 2:
        return False
    if any(len(row) > MAX_CAPTION_CELLS for row in rows):
        return False  # a row of the table: its cells fill the columns
    above = _voted_columns([row for band in bands[index - 2 : index] for row in band], size)
    below = _voted_columns([row for band in bands[index + 1 : index + 3] for row in band], size)
    # A caption's last line may be short; one of its lines runs across.
    return any(_crosses(row, above) or _crosses(row, below) for row in rows)


def _prose(rows: Sequence[Sequence[Line]]) -> bool:
    """Whether a band's lines are prose: one piece each, one of them longer
    than a cell."""
    return (
        bool(rows)
        and all(len(row) == 1 for row in rows)
        and any(len(row[0].text.split()) > MAX_CELL_WORDS for row in rows)
    )


def _crosses(row: Sequence[Line], columns: Sequence[float]) -> bool:
    return any(f.bbox.x0 < x < f.bbox.x1 for f in row for x in columns)


def _same_width(a: _Rule, b: _Rule) -> bool:
    wider = max(a.end - a.start, b.end - b.start)
    return wider > 0 and min(a.end - a.start, b.end - b.start) >= SAME_WIDTH * wider


def _drawing_between(
    upper: _Rule, lower: _Rule, objects: Sequence[PageObject], size: float
) -> bool:
    """Whether a drawing (a chart's plotted series, a diagram) lies between
    two rules: a large path that isn't a rule or a background box. A
    figure framed by rules isn't a table, however its labels line up."""
    box = BBox(
        min(upper.start, lower.start), lower.position, max(upper.end, lower.end), upper.position
    )
    for obj in objects:
        if obj.kind != "path" or obj.bbox.intersection(box) is None:
            continue
        large = obj.bbox.width >= DRAWING_SIZE * size and obj.bbox.height >= DRAWING_SIZE * size
        if large and box.overlap_fraction(obj.bbox) < 0.9:
            return True
    return False


def _body_between(upper: _Rule, lower: _Rule, fragments: Sequence[Line], size: float) -> bool:
    """Whether the text between two rules looks like a table's body."""
    box = BBox(
        min(upper.start, lower.start), lower.position, max(upper.end, lower.end), upper.position
    )
    inside = [f for f in fragments if _centre_in(f, box)]
    if not inside:
        return False
    cells = split_fragments([span for f in inside for span in f.spans], size, CELL_GAP)
    rows = _rows_by_baseline(cells, size)
    if len(rows) < 2:
        return False
    multi = sum(1 for row in rows if len(row) >= 2)
    lengths = sorted(len(cell.text.strip()) for cell in cells)
    # A sentence across the whole width is prose between two tables or
    # boxes, not a row of this one.
    prose = any(len(row) == 1 and len(row[0].text.strip()) > BODY_PROSE_CHARS for row in rows)
    return (
        not prose
        and multi >= BODY_MULTI_CELL * len(rows)
        and lengths[len(lengths) // 2] <= BODY_CELL_CHARS
    )


def _ruled_table(
    region: list[_Rule], fragments: Sequence[Line], objects: Sequence[PageObject], size: float
) -> Table | None:
    top, bottom = region[0].position, region[-1].position
    left = min(rule.start for rule in region)
    right = max(rule.end for rule in region)
    box = BBox(left, bottom, right, top)
    inside = [f for f in fragments if _centre_in(f, box)]
    if not inside:
        return None
    # Columns in a table can be closer than in running text: split cells at
    # narrower gaps than the page's fragments were.
    cells = split_fragments([span for f in inside for span in f.spans], size, CELL_GAP)
    _, vertical = _rules(objects)
    height = top - bottom
    columns = sorted(
        rule.position
        for rule in vertical
        if left + 2 < rule.position < right - 2
        and min(rule.end, top) - max(rule.start, bottom) >= 0.5 * height
    )
    baseline_rows = _rows_by_baseline(cells, size, own_size=True)
    if len(columns) <= 1:
        # No vertical rules, or one dividing two groups of columns (a full
        # grid is ruled throughout): the gaps most rows share are columns.
        voted = _voted_columns(baseline_rows, size)
        header = _header(region, cells, baseline_rows, left, right)
        voted = _seconded(voted, baseline_rows, header, right, size)
        columns = sorted(columns + [x for x in voted if all(abs(x - c) > size for c in columns)])
        columns = sorted(columns + _narrow_columns(baseline_rows, header, columns, size))
    if not columns or len(columns) + 1 > MAX_COLUMNS:
        return None
    bands = [rule.position for rule in region]
    # Rules mark the rows only when they separate most of the text's rows
    # (a grid); the three rules of a paper table don't.
    rows = [_split_crossing(row, columns, size) for row in baseline_rows]
    if len(bands) - 1 >= GRID_RULES * len(baseline_rows):
        rows = _rows_between(cells, bands) or rows
        rows = [part for row in rows for part in _split_band(row, columns, size)]
    else:
        rows = _with_wrapped_cells(rows, columns, size)
    if len(rows) < 2 and len(region) < 3:
        return None
    grid = _without_empty_columns(_grid(rows, columns))
    if len(grid) < 2 or len(grid[0]) < 2 or _empty_share(grid) > MAX_EMPTY_RULED:
        return None
    return Table(box, grid, tuple(inside), "ruled")


def _header(
    region: Sequence[_Rule],
    cells: Sequence[Line],
    rows: Sequence[Sequence[Line]],
    left: float,
    right: float,
) -> list[Line]:
    """The table's header: the text above the first rule across the table
    under its top one (a rule under part of the header groups its columns),
    or else the first row; nothing if that is a single cell (a title)."""
    header = [f for row in rows[:1] for f in row]
    across = [rule for rule in region[1:-1] if rule.end - rule.start >= SAME_WIDTH * (right - left)]
    if across:
        header = [f for f in cells if f.baseline > across[0].position] or header
    return header if len(header) >= 2 else []


def _seconded(
    columns: Sequence[float],
    rows: Sequence[Sequence[Line]],
    header: Sequence[Line],
    right: float,
    size: float,
) -> list[float]:
    """The voted column boundaries that rows agree on: at least three rows
    have a cell gap there, or two and the header has text in the column.
    The wide spaces of a justified line in a wrapped cell win the vote (no
    other row reaches across them) but start no column."""
    kept: list[float] = []
    for index, x in enumerate(columns):
        gaps = 0
        for row in rows:
            ordered = sorted(row, key=lambda f: f.bbox.x0)
            if any(
                a.bbox.x1 < x < b.bbox.x0 and b.bbox.x0 - a.bbox.x1 >= CELL_GAP * size
                for a, b in zip(ordered, ordered[1:], strict=False)
            ):
                gaps += 1
        end = columns[index + 1] if index + 1 < len(columns) else right
        headed = not header or any(f.bbox.x0 < end and f.bbox.x1 > x for f in header)
        if gaps >= 3 or (gaps >= 2 and headed):
            kept.append(x)
    return kept


def _narrow_columns(
    rows: Sequence[Sequence[Line]], header: Sequence[Line], columns: Sequence[float], size: float
) -> list[float]:
    """Column boundaries at gaps narrower than a cell gap (columns set
    tight, a few points apart) where the table agrees on them: a word of
    most body rows starts there, no word of any body row runs across it,
    and a word of the header starts there too (a header wider than its
    columns is split by `_split_crossing`), after no word ending in a
    comma (a list going on). Words of prose start all over; a column
    starts in one place. A gap that already has one of `columns` gets no
    second."""
    heads = {id(f) for f in header}
    body = [row for row in rows if not any(id(f) in heads for f in row)]
    texts = [[word for f in row for word in _word_boxes(f)] for row in body]
    lines = [[(start, end) for start, end, _ in line] for line in texts]
    titles = [(start, end) for f in header for start, end, _ in _word_boxes(f)]
    needed = max(2, COLUMN_VOTES * len(lines))
    found: list[float] = []
    candidates = sorted({round(start, 1) for line in lines for start, _ in line[1:]})
    for x0 in candidates:
        aligned = [start for line in lines for start, _ in line if abs(start - x0) <= 0.5 * size]
        if len(aligned) < needed:
            continue
        boundary = min(aligned) - 0.1 * size
        if any(start < boundary < end for line in lines for start, end in line):
            continue
        near = any(-0.3 * size <= start - boundary <= size for start, _ in titles)
        # The header's word positions are estimates (`glyph_offsets`).
        across = any(
            start < boundary - 0.3 * size and end > boundary + 0.3 * size for start, end in titles
        )
        if across or not near:
            continue
        before = [
            max((w for w in line if w[1] <= boundary), key=lambda w: w[1], default=None)
            for line in texts
        ]
        if any(word is not None and word[2].endswith((",", ";")) for word in before):
            continue  # a list going on (`3.8, 4.9, 5.6`), not a new column
        if any(
            not any(
                min(boundary, x) <= start and end <= max(boundary, x)
                for line in lines
                for start, end in line
            )
            for x in [*columns, *found]
        ):
            continue  # no word between them: the same gap
        found.append(boundary)
    return found


def _word_boxes(fragment: Line) -> list[tuple[float, float, str]]:
    """The fragment's words as (x0, x1, text)."""
    return [
        (word[0].bbox.x0, word[-1].bbox.x1, "".join(part.text for part in word))
        for word in _words(fragment)
    ]


def _split_crossing(row: Sequence[Line], columns: Sequence[float], size: float) -> list[Line]:
    """The row with each cell that runs across column boundaries split at
    the word gap nearest each boundary: a header wider than its column
    (`emp_id first_name`), or two cells closer than a cell gap. A cell
    stays whole if its pieces wouldn't each land in a column of their own,
    or would be more than a word each (a heading spanning columns, a line
    of prose or a footnote)."""
    result: list[Line] = []
    for fragment in row:
        inside = [
            x for x in columns if fragment.bbox.x0 + 0.5 * size < x < fragment.bbox.x1 - 0.5 * size
        ]
        words = _words(fragment) if inside else []
        if len(words) < 2:
            result.append(fragment)
            continue
        gaps = [(a[-1].bbox.x1 + b[0].bbox.x0) / 2 for a, b in zip(words, words[1:], strict=False)]
        cuts = sorted({min(range(len(gaps)), key=lambda i: abs(gaps[i] - x)) for x in inside})
        lines = []
        begin = 0
        for cut in [*cuts, len(words) - 1]:
            group = words[begin : cut + 1]
            line = join_line([span for word in group for span in word])
            # The words' boxes are estimates: keep the spaces between them.
            lines.append(replace(line, text=" ".join(join_line(word).text for word in group)))
            begin = cut + 1
        placed = [
            sum(1 for x in columns if (line.bbox.x0 + line.bbox.x1) / 2 > x) for line in lines
        ]
        distinct = len(set(placed)) == len(placed) == len(inside) + 1
        # Columns this close hold a word each (names, types, numbers); only
        # the last may hold text.
        single = all(len(line.text.split()) == 1 for line in lines[:-1])
        short = len(lines[-1].text.split()) <= MAX_CELL_WORDS
        result += lines if distinct and single and short else [fragment]
    return result


def _words(fragment: Line) -> list[list[Span]]:
    """The fragment's words, each the spans (or parts of spans) it's made of."""
    size = fragment.size or 1.0
    parts = sorted(
        (part for span in fragment.spans for part in _split_words(span)), key=lambda s: s.bbox.x0
    )
    words: list[list[Span]] = []
    for part in parts:
        # Parts of one span were cut at its spaces: each starts a word.
        joins = words and _source(part) != _source(words[-1][-1])
        if joins and part.bbox.x0 - words[-1][-1].bbox.x1 <= WORD_GAP * size:
            words[-1].append(part)
        else:
            words.append([part])
    return words


def _source(span: Span) -> str:
    """The id of the span `span` was cut from (`_split_span`)."""
    return span.id.split(":c", 1)[0]


def _split_words(span: Span) -> list[Span]:
    """`span` cut at each space inside it, each word placed by its
    characters' typical widths (`glyph_offsets`)."""
    text = span.text
    if not text.strip() or span.bbox.x1 <= span.bbox.x0:
        return [span] if text.strip() else []
    spaces = [i for i, char in enumerate(text) if char.isspace() and 0 < i < len(text) - 1]
    return _cut(span, spaces, glyph_offsets(text, span.monospace))


def _with_wrapped_cells(
    rows: Sequence[Sequence[Line]], columns: Sequence[float], size: float
) -> list[list[Line]]:
    """Rows with the lines that continue a cell of the row above joined to
    it: all in one column after the first, starting where that column's
    text above starts, below a line that ran to the column's right edge (it
    wrapped because it was full) in a column wide enough to hold text that
    wraps (a column of numbers is as wide as each of them). A justified
    line's wide spaces can make it several cells."""

    def column(fragment: Line) -> int:
        centre = (fragment.bbox.x0 + fragment.bbox.x1) / 2
        return sum(1 for x in columns if centre > x)

    widest: dict[int, float] = {}
    starts: dict[int, float] = {}
    for row in rows:
        for fragment in row:
            index = column(fragment)
            widest[index] = max(widest.get(index, fragment.bbox.x1), fragment.bbox.x1)
            starts[index] = min(starts.get(index, fragment.bbox.x0), fragment.bbox.x0)
    joined: list[list[Line]] = []
    for row in rows:
        previous = joined[-1] if joined else None
        indices = {column(fragment) for fragment in row}
        if previous is not None and len(indices) == 1 and 0 not in indices:
            index = indices.pop()
            above = [f for f in previous if column(f) == index]
            lowest = min(above, key=lambda f: f.baseline) if above else None
            if (
                lowest is not None
                and lowest.bbox.y0 - max(f.bbox.y1 for f in row) <= CONTINUATION_GAP * size
                and abs(min(f.bbox.x0 for f in above) - min(f.bbox.x0 for f in row)) <= 0.5 * size
                and max(f.bbox.x1 for f in above if f.baseline == lowest.baseline)
                >= widest[index] - size
                and widest[index] - starts[index] >= WRAPPING_WIDTH * size
            ):
                joined[-1] = [*previous, *row]
                continue
        joined.append(list(row))
    return joined


def _without_empty_columns(grid: Sequence[Sequence[str]]) -> tuple[tuple[str, ...], ...]:
    """The grid without columns that no row has text in (two boundaries on
    either side of one gap)."""
    if not grid:
        return ()
    keep = [c for c in range(len(grid[0])) if any(c < len(row) and row[c] for row in grid)]
    return tuple(tuple(row[c] for c in keep if c < len(row)) for row in grid)


def _centre_in(fragment: Line, box: BBox) -> bool:
    x = (fragment.bbox.x0 + fragment.bbox.x1) / 2
    y = (fragment.bbox.y0 + fragment.bbox.y1) / 2
    return box.x0 <= x <= box.x1 and box.y0 <= y <= box.y1


def _voted_columns(rows: Sequence[Sequence[Line]], size: float) -> list[float]:
    """Column boundaries where most rows have a gap.

    Every gap between two cells of a row proposes a boundary; one that most
    rows leave free is kept. A header spanning two columns (or a cell that
    runs over) then doesn't merge them.
    """
    proposals: list[float] = []
    for row in rows:
        ordered = sorted(row, key=lambda f: f.bbox.x0)
        for a, b in zip(ordered, ordered[1:], strict=False):
            if b.bbox.x0 - a.bbox.x1 >= CELL_GAP * size:
                proposals.append((a.bbox.x1 + b.bbox.x0) / 2)
    needed = max(2, COLUMN_VOTES * len(rows))
    kept = sorted(
        x
        for x in proposals
        if sum(1 for row in rows if not any(f.bbox.x0 < x < f.bbox.x1 for f in row)) >= needed
    )
    boundaries: list[list[float]] = []
    for x in kept:
        if boundaries and x - boundaries[-1][-1] <= size:
            boundaries[-1].append(x)
        else:
            boundaries.append([x])
    return [statistics.median(group) for group in boundaries]


def _rows_between(fragments: Sequence[Line], bands: Sequence[float]) -> list[list[Line]] | None:
    """Fragments grouped by the horizontal rules, if every band has text."""
    if len(bands) < 3:
        return None
    rows: list[list[Line]] = [[] for _ in range(len(bands) - 1)]
    for fragment in fragments:
        middle = (fragment.bbox.y0 + fragment.bbox.y1) / 2
        for index in range(len(bands) - 1):
            if bands[index + 1] <= middle <= bands[index]:
                rows[index].append(fragment)
                break
    if any(not row for row in rows):
        return None
    return rows


def _split_band(row: Sequence[Line], columns: Sequence[float], size: float) -> list[list[Line]]:
    """A band between two rules, as several rows when its text lines each
    fill most of the columns (rules every few rows), else as one row (a
    cell's text wrapped over lines)."""
    lines = _rows_by_baseline(row, size)
    if len(lines) < 2:
        return [list(row)]

    def filled(line: Sequence[Line]) -> int:
        return len({sum(1 for c in columns if (f.bbox.x0 + f.bbox.x1) / 2 > c) for f in line})

    if all(filled(line) >= BAND_ROW_SHARE * (len(columns) + 1) for line in lines):
        return [list(line) for line in lines]
    return [list(row)]


def _rows_by_baseline(
    fragments: Sequence[Line], size: float, own_size: bool = False
) -> list[list[Line]]:
    rows: list[list[Line]] = []
    for fragment in sorted(fragments, key=lambda f: (-f.baseline, f.bbox.x0)):
        # Ruled tables are often set smaller than the body text: their rows
        # are as close as their own text, not the page's.
        local = max(fragment.size, rows[-1][0].size) if rows else size
        near = 0.7 * min(size, local)
        if rows and abs(rows[-1][0].baseline - fragment.baseline) <= near:
            rows[-1].append(fragment)
        else:
            rows.append([fragment])
    return rows


def _grid(rows: Sequence[Sequence[Line]], columns: Sequence[float]) -> tuple[tuple[str, ...], ...]:
    grid = []
    for row in rows:
        cells: list[list[Line]] = [[] for _ in range(len(columns) + 1)]
        for fragment in row:
            centre = (fragment.bbox.x0 + fragment.bbox.x1) / 2
            cells[sum(1 for boundary in columns if centre > boundary)].append(fragment)
        grid.append(tuple(_cell_text(cell) for cell in cells))
    return tuple(grid)


def _cell_text(fragments: Sequence[Line]) -> str:
    # Line by line, left to right: pieces of one line (a box and its label)
    # can sit a point or two apart in height.
    lines: list[list[Line]] = []
    for fragment in sorted(fragments, key=lambda f: -f.baseline):
        if lines and lines[-1][0].baseline - fragment.baseline <= 0.5 * fragment.size:
            lines[-1].append(fragment)
        else:
            lines.append([fragment])
    ordered = [f for line in lines for f in sorted(line, key=lambda f: f.bbox.x0)]
    text = ""
    previous: Line | None = None
    for fragment in ordered:
        piece = fragment.text.strip()
        if not piece:
            continue
        if not text:
            text = piece
        elif (
            previous is not None
            and fragment.baseline < previous.baseline - 0.5 * fragment.size
            and text[-1:] in ("-", PDFIUM_HYPHEN)
            and text[-2:-1].isalpha()
            and piece[:1].isalpha()
            and "-" not in text[:-1].rsplit(" ", 1)[-1]  # safe-and- / sound keeps it
        ):
            # A word the cell wrapped with a line-end hyphen: CAS- / CADE.
            text = text[:-1] + piece
        else:
            text += " " + piece
        previous = fragment
    return text.replace(PDFIUM_HYPHEN, "-")


def _empty_share(grid: Sequence[Sequence[str]]) -> float:
    cells = [cell for row in grid for cell in row]
    return sum(1 for cell in cells if not cell) / len(cells) if cells else 1.0


# ------------------------------------------------------------- whitespace


def _whitespace_tables(fragments: Sequence[Line], size: float) -> list[Table]:
    origin: dict[int, Line] = {}
    rows = _split_by_rows_below(_rows_by_baseline(fragments, size), size, origin)
    tables: list[Table] = []
    index = 0
    while index < len(rows):
        run, columns = _run(rows, index, size)
        table = _whitespace_table(run, columns) if len(run) >= 3 else None
        if table is not None:
            # The fragments a split came from are the ones the table uses up.
            used = tuple(dict.fromkeys(origin.get(id(f), f) for f in table.fragments))
            tables.append(replace(table, fragments=used))
            index += len(run)
        else:
            index += 1
    return tables


def _split_by_rows_below(
    rows: list[list[Line]], size: float, origin: dict[int, Line]
) -> list[list[Line]]:
    """Rows whose fragments are split where the next two rows both start a
    column inside them, at a gap between words: a header whose narrow first
    column ran into the second (`emp_id first_name` over `1` and `Noa`)."""
    result = [list(row) for row in rows]
    for index in range(len(result) - 2):
        below = result[index + 1 : index + 3]
        if any(len(row) <= len(result[index]) for row in below):
            continue
        starts = [f.bbox.x0 for f in below[0]]
        agreed = [x for x in starts if any(abs(x - f.bbox.x0) <= 0.5 * size for f in below[1])]
        split: list[Line] = []
        for fragment in result[index]:
            parts = _split_at(fragment, agreed, size)
            if any(len(part.text.split()) > MAX_CELL_WORDS for part in parts):
                parts = [fragment]  # a line of prose above the table, not a header
            if len(parts) > 1:
                origin.update((id(part), fragment) for part in parts)
            split += parts
        result[index] = split
    return result


def _split_at(fragment: Line, starts: Sequence[float], size: float) -> list[Line]:
    """`fragment` split before the spans that begin at one of `starts`."""
    inside = [x for x in starts if fragment.bbox.x0 + 0.5 * size < x < fragment.bbox.x1]
    if not inside:
        return [fragment]
    spans = sorted(
        (part for span in fragment.spans for part in _split_span(span, inside, size)),
        key=lambda s: s.bbox.x0,
    )
    pieces: list[list[Span]] = [[]]
    for span in spans:
        begins = any(abs(span.bbox.x0 - x) <= 0.5 * size for x in inside)
        if begins and pieces[-1] and span.bbox.x0 - pieces[-1][-1].bbox.x1 > 0.15 * size:
            pieces.append([])
        pieces[-1].append(span)
    if len(pieces) == 1:
        return [fragment]
    return [join_line(piece) for piece in pieces]


def _split_span(span: Span, starts: Sequence[float], size: float) -> list[Span]:
    """`span` split at the word gap nearest each of `starts` that falls
    inside it: one text object can hold the words of two columns (a
    header's `id model`, the end of `model_id` and the start of
    `model_name`). The position is estimated from the span's width, its
    glyphs taken as evenly wide, and the cut moved to the nearest space."""
    text = span.text
    width = span.bbox.x1 - span.bbox.x0
    cuts = []
    for x in starts:
        if not span.bbox.x0 + 0.5 * size < x < span.bbox.x1 - 0.5 * size or width <= 0:
            continue
        estimate = round((x - span.bbox.x0) / width * len(text))
        spaces = [i for i, char in enumerate(text) if char.isspace() and 0 < i < len(text) - 1]
        if spaces:
            cuts.append(min(spaces, key=lambda i: abs(i - estimate)))
    return _cut(span, cuts, [i / len(text) for i in range(len(text) + 1)])


def _cut(span: Span, cuts: Sequence[int], offsets: Sequence[float]) -> list[Span]:
    """`span` cut at the spaces at `cuts`, each part's box placed by
    `offsets` (the share of the span's width before each character)."""
    if not cuts:
        return [span]
    text = span.text
    width = span.bbox.x1 - span.bbox.x0
    parts = []
    begin = 0
    for cut in sorted(set(cuts)) + [len(text)]:
        piece = text[begin:cut]
        if piece.strip():
            x0 = span.bbox.x0 + width * offsets[begin]
            x1 = span.bbox.x0 + width * offsets[cut]
            parts.append(
                replace(
                    span,
                    id=f"{span.id}:c{begin}",
                    text=piece.strip(),
                    bbox=BBox(x0, span.bbox.y0, x1, span.bbox.y1),
                    pieces=(),
                )
            )
        begin = cut + 1
    return parts


def _run(
    rows: Sequence[Sequence[Line]], start: int, size: float
) -> tuple[list[Sequence[Line]], list[list[float]]]:
    """The longest run of rows from `start` whose fragments line up in columns."""
    first = rows[start]
    if len(first) < 2:
        return [], []
    columns = [[f.bbox.x0, f.bbox.x1] for f in sorted(first, key=lambda f: f.bbox.x0)]
    if not _disjoint(columns):
        return [], []
    run: list[Sequence[Line]] = [first]
    for row in rows[start + 1 :]:
        previous = run[-1]
        gap = min(f.bbox.y0 for f in previous) - max(f.bbox.y1 for f in row)
        if len(row) == 1 and len(run) >= 2 and _continues(row[0], previous, columns, size):
            # A cell's text wrapped onto a line of its own: part of the row above.
            run[-1] = [*previous, row[0]]
            continue
        if len(row) < 2 or gap > MAX_ROW_GAP * size:
            break
        updated = [column[:] for column in columns]
        fits = True
        for fragment in row:
            hits = [
                i
                for i, (x0, x1) in enumerate(updated)
                if fragment.bbox.x0 < x1 and fragment.bbox.x1 > x0
            ]
            if len(hits) != 1:
                fits = False
                break
            column = updated[hits[0]]
            column[0], column[1] = min(column[0], fragment.bbox.x0), max(
                column[1], fragment.bbox.x1
            )
        if not fits or not _disjoint(updated):
            break
        columns = updated
        run.append(row)
    return run, columns


def _continues(
    fragment: Line, previous: Sequence[Line], columns: Sequence[Sequence[float]], size: float
) -> bool:
    """Whether `fragment`, alone on its line, continues a cell of the row
    above: right under it, inside one column after the first, starting
    where that column's text in the row above starts."""
    gap = min(f.bbox.y0 for f in previous) - fragment.bbox.y1
    if gap > CONTINUATION_GAP * size:
        return False
    hits = [
        i for i, (x0, x1) in enumerate(columns) if fragment.bbox.x0 < x1 and fragment.bbox.x1 > x0
    ]
    if len(hits) != 1 or hits[0] == 0:
        return False
    x0, x1 = columns[hits[0]]
    above = [f for f in previous if f.bbox.x0 < x1 and f.bbox.x1 > x0]
    return bool(above) and abs(above[0].bbox.x0 - fragment.bbox.x0) <= 0.5 * size


def _disjoint(columns: Sequence[Sequence[float]]) -> bool:
    ordered = sorted(columns, key=lambda column: column[0])
    return all(a[1] < b[0] for a, b in zip(ordered, ordered[1:], strict=False))


def _whitespace_table(
    run: Sequence[Sequence[Line]], columns: Sequence[Sequence[float]]
) -> Table | None:
    ordered = sorted(columns, key=lambda column: column[0])
    if len(ordered) < 2 or len(ordered) > MAX_COLUMNS:
        return None
    boundaries = [(a[1] + b[0]) / 2 for a, b in zip(ordered, ordered[1:], strict=False)]
    grid = _grid(run, boundaries)
    cells = [cell for row in grid for cell in row if cell]
    if not cells or statistics.median(len(cell) for cell in cells) > MAX_CELL_CHARS:
        return None
    if statistics.median(len(cell.split()) for cell in cells) > MAX_CELL_WORDS:
        return None
    lettered = [cell for row in grid[1:] for cell in row if cell and cell[0].isalpha()]
    if lettered and sum(c[0].islower() for c in lettered) > MAX_LOWERCASE_STARTS * len(lettered):
        return None  # prose in columns: most lines continue a sentence
    if _empty_share(grid) > MAX_EMPTY_WHITESPACE:
        return None
    by_column = list(zip(*grid, strict=True))
    for column in by_column:
        filled = [cell for cell in column if cell]
        if (
            filled
            and statistics.median(len(cell) for cell in filled) > MAX_CELL_CHARS
            and sum(not cell[0].isupper() and not cell[0].isdigit() for cell in filled)
            > MAX_LOWERCASE_STARTS * len(filled)
        ):
            return None  # running prose beside short labels (a chart's axis)
        if (
            filled
            and sum(cell.endswith(":") for cell in filled[1:])
            >= LABEL_SHARE * (len(filled) - 1)
            > 0
        ):
            return None
        if len(filled) >= 2 and all(cell in BULLETS for cell in filled):
            return None  # list markers in a column of their own: side-by-side lists
    numeric = any(
        sum(bool(_NUMERIC.match(cell)) for cell in column[1:] if cell)
        >= NUMERIC_SHARE * max(1, sum(1 for cell in column[1:] if cell))
        for column in by_column
    )
    if len(ordered) == 2 and not numeric:
        return None
    fragments = tuple(f for row in run for f in row)
    box = fragments[0].bbox
    for fragment in fragments[1:]:
        box = box.union(fragment.bbox)
    return Table(box, grid, fragments, "whitespace")
