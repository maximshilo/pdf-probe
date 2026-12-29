"""Tables: ruled grids and clearly aligned columns of short cells.

Tables are found on a page's line fragments (pieces of lines that never
cross a wide gap, so each is a cell candidate) before reading order is
worked out; a table then takes part in the reading order as one piece.

- **Ruled tables** come from thin path objects: horizontal rules that
  overlap and sit within a few rows of each other outline a region, and
  the region's columns come from vertical rules or, without them (the
  three rules of a typical paper table), from gaps most of its rows share
  (cells are split at narrower gaps inside a ruled region). Rows come
  from the horizontal rules when they separate most of the text's rows (a
  grid, where a cell's wrapped text stays one cell), otherwise from the
  text's baselines. A row drawn as one text object (as TeX often does)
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

from pdf_probe.layout.lines import Line, join_line
from pdf_probe.layout.lines import fragments as split_fragments
from pdf_probe.layout.lists import BULLETS
from pdf_probe.layout.text import PDFIUM_HYPHEN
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
        table = _ruled_table(region, remaining, objects, size)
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
    """Groups of horizontal rules that outline one table, top to bottom."""
    horizontal, _ = _rules(objects)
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
    return [region for region in regions if len(region) >= 2]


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
        columns = sorted(columns + [x for x in voted if all(abs(x - c) > size for c in columns)])
    if not columns or len(columns) + 1 > MAX_COLUMNS:
        return None
    bands = [rule.position for rule in region]
    # Rules mark the rows only when they separate most of the text's rows
    # (a grid); the three rules of a paper table don't.
    rows = baseline_rows
    if len(bands) - 1 >= GRID_RULES * len(baseline_rows):
        rows = _rows_between(cells, bands) or baseline_rows
        rows = [part for row in rows for part in _split_band(row, columns, size)]
    if len(rows) < 2 and len(region) < 3:
        return None
    grid = _without_empty_columns(_grid(rows, columns))
    if len(grid) < 2 or len(grid[0]) < 2 or _empty_share(grid) > MAX_EMPTY_RULED:
        return None
    return Table(box, grid, tuple(inside), "ruled")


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
    ordered = sorted(fragments, key=lambda f: (-f.baseline, f.bbox.x0))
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
    if not cuts:
        return [span]
    parts = []
    begin = 0
    for cut in sorted(set(cuts)) + [len(text)]:
        piece = text[begin:cut]
        if piece.strip():
            x0 = span.bbox.x0 + width * begin / len(text)
            x1 = span.bbox.x0 + width * cut / len(text)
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
