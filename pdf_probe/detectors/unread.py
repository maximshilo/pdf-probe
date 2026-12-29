"""Visible content pdf-probe can't read: text drawn as shapes, and handwriting.

A person reads words that a PDF draws as vector paths (outlined text, a
logo's wordmark, a pen's strokes flattened by a note-taking app), while
the text layer an agent gets has nothing there. This detector finds such
places so the Markdown can say "something is here" and the verdict that
it is incomplete (D-048). It reads geometry only (D-050), so it runs in
every profile:

- Each visible path is a **mark** (`PageObject.shape`). Axis-aligned
  boxes (bars, cells, square markers) and dots can't be letters, and very
  large paths are figures' frames and plotted lines.
- Marks are grouped into **rows** by their vertical middle and split at
  wide gaps. A row is text-like when its marks look like letters (curves
  or several segments, tall for the row, letter-shaped, not mostly ticks
  or rules, not a row of identical markers, all in one ink), it stands apart from other
  graphics (charts, maps and diagrams are crowded), and it is at least the
  page's body text size (labels inside figures are small). Every test is
  relative to the row or the page, never one producer's constants.
- A page with drawn ink or pictures and no text at all is unread as a
  whole, unless OCR read it into the content. (A slide with a title over a
  background picture has text: pictures without text aren't unread text.)

Findings are `info`, carry the `unread` signal and a box, and never remove
text. Text drawn inside a figure belongs to the figure and isn't reported.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from pdf_probe.detectors import ALL_PROFILES, DetectionContext, register
from pdf_probe.layout.lines import body_size
from pdf_probe.model import (
    NOT_UNREAD,
    UNREAD,
    UNREAD_PAGE,
    BBox,
    Color,
    Document,
    Finding,
    Page,
    PageObject,
    Severity,
    Signal,
    SignalKind,
    annotation_word,
)
from pdf_probe.ocr_pages import candidates
from pdf_probe.render import drawable
from pdf_probe.taxonomy import Channel

NAME = "unread"
TITLE = "Visible content pdf-probe couldn't read"
DRAWN = "drawn text or handwriting"

MAX_ROW_HEIGHT = 80.0
"""Points: taller groups of marks are figures, not lines of text."""
MAX_MARK_WIDTH = 0.3
"""Share of the page width beyond which a path is a frame or a plotted line."""
MIN_MARKS = 4
MIN_ROW_HEIGHT = 5.0
MIN_ASPECT = 2.0
"""A row is at least this many times as wide as it is high."""
MAX_MEDIAN_GAP = 0.8
"""Ems of the row's height between neighbouring marks, at the median."""
MIN_WIDTH_SPREAD = 0.08
"""Coefficient of variation of the marks' widths: letters differ."""
SPLIT_GAP = 1.5
"""A row splits at horizontal gaps wider than this many row heights."""
MIN_COMPLEX = 0.5
"""Share of marks with curves or at least three segments."""
TALL = 0.35
MIN_TALL = 0.5
"""Share of marks at least `TALL` of the row's height."""
MAX_AXIS_SINGLE = 0.5
"""Share of single horizontal or vertical segments (ticks, rules)."""
MIN_LETTER = 0.7
"""Share of marks shaped like a letter (width 0.08 to 2.5 times the height)."""
MAX_DUPLICATES = 0.8
"""Share of marks whose size repeats exactly (markers in a plot)."""
MIN_ANNOTATION_INK = 6
"""Pixels an annotation's appearance must change to count as drawing something."""
MAX_PAINTS = 1
"""A line of drawn text is in one ink; icons, pie charts and heatmaps use many."""
MAX_CLUTTER = 4.0
"""Other marks within three row heights, per mark of the row."""
MAX_BOXES_NEAR = 3
VISIBLE_ALPHA = 0.05
WHITE = 0.94
"""Paint lighter than this in every channel doesn't count as ink."""
MIN_PICTURE_SHARE = 0.02
"""Share of a text-less page images must cover for it to count as pictures."""
TOUCH = 0.5
"""Points between strokes that count as touching (one glyph)."""
_GRID = 64.0


@dataclass(frozen=True, slots=True)
class _Mark:
    box: BBox
    segments: int
    curves: bool
    diagonals: bool
    closed: bool = False
    paints: frozenset[tuple[float, float, float]] = frozenset()
    """The colours it is painted in, rounded to a tenth."""
    parts: tuple[int, ...] = ()
    """For strokes joined into one glyph: the `id()`s of the strokes."""

    @property
    def width(self) -> float:
        return self.box.x1 - self.box.x0

    @property
    def height(self) -> float:
        return self.box.y1 - self.box.y0

    @property
    def is_box(self) -> bool:
        return self.closed and 4 <= self.segments <= 6 and not self.curves and not self.diagonals

    @property
    def axis_single(self) -> bool:
        return self.segments <= 2 and not self.curves and not self.diagonals


@register
class UnreadDetector:
    name = NAME
    profiles = ALL_PROFILES

    def detect(self, document: Document, context: DetectionContext) -> list[Finding]:
        pictures = {page.number for page in candidates(document)}
        findings: list[Finding] = []
        for page in document.pages:
            found = _annotation_findings(page, context)
            if page.number not in context.ocr_pages:  # else read into the content by OCR
                found += _page_findings(page, page.number in pictures)
            findings += [f for f in found if (f.page, f.bbox) not in context.ocr_places]
        return findings


def _annotation_findings(page: Page, context: DetectionContext) -> list[Finding]:
    """Annotations that visibly draw something on the page: a stamp, pen
    strokes, a text box, a shape. With a render, an appearance that changes
    no pixels isn't reported; in `fast`, having one is enough."""
    render = context.render
    rendered = render is not None and render.rendered(page.number)
    found = []
    written = [s for s in page.spans if s.channel is not Channel.BODY and _letters(s.text)]
    for annotation in drawable(page):
        if annotation.subtype in NOT_UNREAD:
            continue
        if any(_inside(span.bbox, annotation.bbox) for span in written):
            continue  # what it draws is text, and in the content
        if rendered and render is not None:
            ink = render.annotation_inks.get((page.number, annotation.index), 0)
            if ink < MIN_ANNOTATION_INK:
                continue
            evidence = f"{ink} pixels drawn"
        else:
            evidence = "has an appearance (not rendered)"
        word = annotation_word(annotation.subtype)
        found.append(
            Finding(
                id="",
                detector=NAME,
                technique=None,
                channel=Channel.ANNOTATION,
                severity=Severity.INFO,
                title=TITLE,
                signals=(Signal(SignalKind.STRUCTURE, UNREAD, f"{word}: {evidence}"),),
                page=page.number,
                location=f"{word} annotation on page {page.number}",
                bbox=annotation.bbox,
            )
        )
    return found


def _page_findings(page: Page, picture_page: bool) -> list[Finding]:
    marks = [mark for obj in page.objects if (mark := _mark(obj)) is not None]
    rows = list(_text_rows(page, marks))
    letters = sum(
        char.isalpha() for span in page.spans if span.channel is Channel.BODY for char in span.text
    )
    if letters == 0 and (picture_page or rows or _pictured(page)):
        return [_finding(page.number, page.crop_box, UNREAD_PAGE)]
    return [
        _finding(page.number, box, f"{DRAWN}: {count} marks, {box.y1 - box.y0:.0f} pt high")
        for box, count in _regions(rows)
    ]


def _letters(text: str) -> bool:
    return any(char.isalnum() for char in text)


def _inside(box: BBox, area: BBox) -> bool:
    x, y = (box.x0 + box.x1) / 2, (box.y0 + box.y1) / 2
    return area.x0 <= x <= area.x1 and area.y0 <= y <= area.y1


def _pictured(page: Page) -> bool:
    """Whether images cover a noticeable part of the page."""
    area = page.crop_box.area or 1.0
    covered = sum(
        overlap.area
        for obj in page.objects
        if obj.kind == "image" and (overlap := obj.bbox.intersection(page.crop_box))
    )
    return covered >= MIN_PICTURE_SHARE * area


def _mark(obj: PageObject) -> _Mark | None:
    shape = obj.shape
    if obj.kind != "path" or shape is None or shape.segments == 0:
        return None
    if not ((shape.stroked and _ink(shape.stroke)) or (shape.filled and _ink(obj.fill))):
        return None
    paint = obj.fill if shape.filled else shape.stroke
    paints = frozenset({_rounded(paint)} if paint is not None else ())
    return _Mark(obj.bbox, shape.segments, shape.curves, shape.diagonals, shape.closed, paints)


def _rounded(color: Color) -> tuple[float, float, float]:
    return (round(color.r, 1), round(color.g, 1), round(color.b, 1))


def _ink(color: Color | None) -> bool:
    if color is None:
        return True
    return color.alpha > VISIBLE_ALPHA and min(color.r, color.g, color.b) < WHITE


def _text_rows(page: Page, marks: Sequence[_Mark]) -> Iterator[list[_Mark]]:
    width = page.crop_box.width or 612.0
    letters = [
        mark
        for mark in marks
        if not mark.is_box
        and not (mark.width < 0.8 and mark.height < 0.8)
        and mark.height < MAX_ROW_HEIGHT
        and mark.width < MAX_MARK_WIDTH * width
    ]
    letters = [glyph for glyph in _glyphs(letters) if glyph.width < MAX_MARK_WIDTH * width]
    if len(letters) < MIN_MARKS:
        return
    body = body_size(page.spans)
    index = _Grid(marks)
    for row in _rows(letters):
        if _text_like(row, body, index):
            yield row


def _glyphs(marks: Sequence[_Mark]) -> list[_Mark]:
    """Straight strokes that touch joined into one mark: the strokes of a
    letter in a stroke font (an E's spine and arms) are one glyph. Curved
    marks stay as they are: pen strokes of neighbouring letters often
    touch, and outlined letters are already one path each."""
    straight = [mark for mark in marks if not mark.curves]
    merged = _joined(straight)
    return [mark for mark in marks if mark.curves] + merged


def _joined(marks: Sequence[_Mark]) -> list[_Mark]:
    parent = list(range(len(marks)))

    def root(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    grid = _Grid(marks)
    position = {id(mark): index for index, mark in enumerate(marks)}
    for index, mark in enumerate(marks):
        box = mark.box
        reach = BBox(box.x0 - TOUCH, box.y0 - TOUCH, box.x1 + TOUCH, box.y1 + TOUCH)
        for other in grid.overlapping(reach):
            parent[root(position[id(other)])] = root(index)
    groups: dict[int, list[_Mark]] = defaultdict(list)
    for index, mark in enumerate(marks):
        groups[root(index)].append(mark)
    return [
        (
            group[0]
            if len(group) == 1
            else _Mark(
                _union(group),
                sum(mark.segments for mark in group),
                any(mark.curves for mark in group),
                any(mark.diagonals for mark in group),
                False,
                frozenset().union(*(mark.paints for mark in group)),
                tuple(id(mark) for mark in group),
            )
        )
        for group in groups.values()
    ]


def _rows(marks: Sequence[_Mark]) -> Iterator[list[_Mark]]:
    """Marks grouped by vertical middle into bands, split at wide gaps."""
    bands: list[list[_Mark]] = []
    tops: list[tuple[float, float]] = []
    for mark in sorted(marks, key=lambda m: -(m.box.y0 + m.box.y1) / 2):
        middle = (mark.box.y0 + mark.box.y1) / 2
        for index in range(len(bands) - 1, max(-1, len(bands) - 8), -1):
            y0, y1 = tops[index]
            if y0 <= middle <= y1 and max(y1, mark.box.y1) - min(y0, mark.box.y0) <= (
                MAX_ROW_HEIGHT
            ):
                bands[index].append(mark)
                tops[index] = (min(y0, mark.box.y0), max(y1, mark.box.y1))
                break
        else:
            bands.append([mark])
            tops.append((mark.box.y0, mark.box.y1))
    for band, (y0, y1) in zip(bands, tops, strict=True):
        height = max(y1 - y0, 4.0)
        ordered = sorted(band, key=lambda m: m.box.x0)
        piece = [ordered[0]]
        reach = ordered[0].box.x1
        for mark in ordered[1:]:
            if mark.box.x0 - reach > SPLIT_GAP * height:
                yield piece
                piece = []
            piece.append(mark)
            reach = max(reach, mark.box.x1)
        yield piece


def _union(marks: Sequence[_Mark]) -> BBox:
    box = marks[0].box
    for mark in marks[1:]:
        box = box.union(mark.box)
    return box


def _height(row: Sequence[_Mark]) -> float:
    """The row's height without its outliers: from the bottom of its lowest
    tenth of marks to the top of its highest tenth, so one long stroke (a
    slash, a descender) doesn't make every letter look short."""
    bottoms = sorted(mark.box.y0 for mark in row)
    tops = sorted(mark.box.y1 for mark in row)
    trim = len(row) // 10
    return tops[len(tops) - 1 - trim] - bottoms[trim]


def _text_like(row: Sequence[_Mark], body: float, index: _Grid) -> bool:
    if len(row) < MIN_MARKS:
        return False
    box = _union(row)
    height, width = _height(row), box.x1 - box.x0
    if not (MIN_ROW_HEIGHT <= height <= MAX_ROW_HEIGHT) or width < MIN_ASPECT * height:
        return False
    if height < body:
        return False
    count = len(row)
    widths = [mark.width for mark in row]
    mean = statistics.mean(widths)
    if mean <= 0 or statistics.pstdev(widths) / mean < MIN_WIDTH_SPREAD:
        return False
    gaps = []
    reach = row[0].box.x1
    for mark in row[1:]:
        gaps.append(max(0.0, mark.box.x0 - reach))
        reach = max(reach, mark.box.x1)
    if statistics.median(gaps) > MAX_MEDIAN_GAP * height:
        return False
    share = lambda test: sum(1 for mark in row if test(mark)) / count  # noqa: E731
    if share(lambda m: m.curves or m.segments >= 3) < MIN_COMPLEX:
        return False
    if share(lambda m: m.height >= TALL * height) < MIN_TALL:
        return False
    if share(lambda m: m.axis_single) > MAX_AXIS_SINGLE:
        return False
    if share(lambda m: m.height > 0 and 0.08 <= m.width / m.height <= 2.5) < MIN_LETTER:
        return False
    if len(frozenset().union(*(mark.paints for mark in row))) > MAX_PAINTS:
        return False
    sizes = [(round(m.width, 1), round(m.height, 1)) for m in row]
    repeated: dict[tuple[float, float], int] = defaultdict(int)
    for size in sizes:
        repeated[size] += 1
    if sum(1 for size in sizes if repeated[size] > 1) / count > MAX_DUPLICATES:
        return False
    own = {id(mark) for mark in row} | {part for mark in row for part in mark.parts}
    around = BBox(
        box.x0 - 3 * height, box.y0 - 3 * height, box.x1 + 3 * height, box.y1 + 3 * height
    )
    near = BBox(box.x0 - height, box.y0 - height, box.x1 + height, box.y1 + height)
    others = [mark for mark in index.overlapping(around) if id(mark) not in own]
    if len(others) / count > MAX_CLUTTER:
        return False
    if sum(1 for mark in others if mark.is_box and mark.box.intersection(near)) > MAX_BOXES_NEAR:
        return False
    return not any(
        mark.box.x0 <= box.x0
        and mark.box.y0 <= box.y0
        and mark.box.x1 >= box.x1
        and mark.box.y1 >= box.y1
        for mark in others
    )


def _regions(rows: Sequence[list[_Mark]]) -> list[tuple[BBox, int]]:
    """Text-like rows a line apart joined into regions: (box, marks)."""
    regions: list[tuple[BBox, int]] = []
    for row in sorted(rows, key=lambda r: -_union(r).y1):
        box = _union(row)
        height = box.y1 - box.y0
        for index, (other, count) in enumerate(regions):
            grown = BBox(other.x0 - 2 * height, other.y0 - height, other.x1 + 2 * height, other.y1)
            if grown.intersection(box) is not None:
                regions[index] = (other.union(box), count + len(row))
                break
        else:
            regions.append((box, len(row)))
    return regions


class _Grid:
    """Marks by grid cell, for "what is near this box" without a full scan."""

    def __init__(self, marks: Sequence[_Mark]) -> None:
        self._cells: dict[tuple[int, int], list[_Mark]] = defaultdict(list)
        for mark in marks:
            for cell in self._cells_of(mark.box):
                self._cells[cell].append(mark)

    @staticmethod
    def _cells_of(box: BBox) -> Iterator[tuple[int, int]]:
        for cx in range(int(box.x0 // _GRID), int(box.x1 // _GRID) + 1):
            for cy in range(int(box.y0 // _GRID), int(box.y1 // _GRID) + 1):
                yield cx, cy

    def overlapping(self, box: BBox) -> list[_Mark]:
        seen: dict[int, _Mark] = {}
        for cell in self._cells_of(box):
            for mark in self._cells.get(cell, ()):
                if mark.box.intersection(box) is not None:
                    seen[id(mark)] = mark
        return list(seen.values())


def _finding(page: int, box: BBox, detail: str) -> Finding:
    return Finding(
        id="",
        detector=NAME,
        technique=None,
        channel=Channel.BODY,
        severity=Severity.INFO,
        title=TITLE,
        signals=(Signal(SignalKind.STRUCTURE, UNREAD, detail),),
        page=page,
        bbox=box,
    )
