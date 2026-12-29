"""Underscores drawn as rules, written back as `_`.

LaTeX's default (OT1) underscore isn't a glyph but a short rule drawn
between two runs of text, so the text layer reads `ai model` for what a
person sees as `ai_model`. Other producers draw it differently: a filled
rectangle, other lengths, offsets and heights. What every underscore has
in common is its shape relative to the text around it, whatever the font
or size, so that is all this module tests (no producer's constants):

- a **thin, short, horizontal mark**: straight segments only, at most a
  sixth of an em thick, 0.2 to 1.2 ems long;
- **at the baseline**: its middle between 0.3 em below and 0.15 em above
  the neighbouring text's baseline (strikethrough, minus signs and
  fraction bars sit higher, at mid-height);
- **snug against text**: within 0.2 em of a word on the same line, at the
  end of one word or the start of the next, and not running under either
  word's letters (an underline runs under them);
- **visibly painted**, so a white or clipped-away line can't plant one.

Form blanks, signature lines, table rules and rules closing a paragraph
are longer, and underlines run under their words, so none of them
qualifies. A path can't be drawn inside a text object (PDF's syntax
forbids it), so a drawn underscore always falls between two text
objects: each qualifying mark becomes a one-character `_` span between
them, for the layout only (detection never sees these spans), and line
joining does the rest.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

from pdf_probe.model import BBox, Color, PageObject, Span

MAX_THICKNESS = 0.17
"""Ems: a mark thicker than this is a bar, not an underscore."""
MIN_LENGTH = 0.2
MAX_LENGTH = 1.2
BELOW = 0.3
"""Ems below the baseline the mark's middle may sit."""
ABOVE = 0.15
"""Ems above the baseline (an x-height strike sits at about 0.25)."""
SNUG = 0.2
"""Ems between the mark and the word it belongs to."""
OVERLAP = 0.15
"""Ems a mark may run under a neighbouring word's letters."""
MAX_SEGMENTS = 6
MAX_WORD_HEIGHT = 1.6
"""Ems: a glyph taller than this beside the mark is maths (a root's sign)."""
STACKED = 0.35
"""Ems within which text above or below makes the mark a bar."""
MAX_CROWD = 6
"""Other vector paths within two ems beyond which the mark is in a figure."""
VISIBLE_ALPHA = 0.05
WHITE = 0.94


def with_underscores(spans: Sequence[Span], objects: Sequence[PageObject]) -> list[Span]:
    """`spans` plus a `_` span for each underscore drawn as a rule, with the
    space pdfium guessed into the gap the rule fills taken off the word
    before it (`replacement ` + `_` + `cost` is `replacement_cost`)."""
    added = underscore_spans(spans, objects)
    if not added:
        return list(spans)
    result = []
    for span in spans:
        em = span.effective_size or span.size or 1.0
        text = span.text
        # pdfium ends a text object's text with the space it guesses before
        # the next one; a space at the start is the document's own.
        for mark in added:
            if abs(mark.bbox.x0 - span.bbox.x1) <= SNUG * em and _same_line(mark, span):
                text = text.rstrip()
        result.append(span if text == span.text else replace(span, text=text))
    return result + added


def _same_line(first: Span, second: Span) -> bool:
    return first.bbox.y0 < second.bbox.y1 and second.bbox.y0 < first.bbox.y1


def underscore_spans(spans: Sequence[Span], objects: Sequence[PageObject]) -> list[Span]:
    """One `_` span for each underscore drawn as a rule among `spans`."""
    marks = [obj for obj in objects if _mark_like(obj)]
    if not marks or not spans:
        return []
    others = [obj.bbox for obj in objects if obj.kind == "path" and not _mark_like(obj)]
    rules = [obj.bbox for obj in objects if obj.kind == "path" and _horizontal(obj.bbox)]
    words = [span for span in spans if span.rotation == 0 and span.text.strip()]
    pending = sorted(marks, key=lambda m: (m.bbox.y0, m.bbox.x0))
    found: list[Span] = []
    # A double underscore's outer rule touches the inner one, not a word:
    # accepted underscores count as words for the marks still pending.
    while pending:
        left = []
        for mark in pending:
            neighbour = _owner(mark.bbox, words, found, others)
            if (
                neighbour is None
                or _crowded(mark.bbox, others, neighbour)
                or _underline(mark.bbox, words, rules)
                or _stacked(mark.bbox, words, neighbour)
            ):
                left.append(mark)
                continue
            found.append(
                replace(
                    neighbour,
                    id=f"{neighbour.id.split(':u')[0]}:u{len(found)}",
                    text="_",
                    bbox=BBox(mark.bbox.x0, neighbour.bbox.y0, mark.bbox.x1, neighbour.bbox.y1),
                    pieces=(),
                )
            )
        if len(left) == len(pending):
            break
        pending = left
    return found


def _horizontal(box: BBox) -> bool:
    return box.x1 - box.x0 > 3 * (box.y1 - box.y0)


def _underline(box: BBox, words: Sequence[Span], rules: Sequence[BBox]) -> bool:
    """Whether the mark is part of an underline: it runs under a word on its
    line, or a word it touches has a rule of its own under it at the same
    height (underlines drawn word by word, the spaces between included)."""
    height = max(box.y1 - box.y0, 0.5)
    middle = (box.y0 + box.y1) / 2
    for word in words:
        em = word.effective_size or word.size or 1.0
        if not _in_band(box, word):
            continue  # another line's word
        under = min(box.x1, word.bbox.x1) - max(box.x0, word.bbox.x0)
        if under > OVERLAP * em:
            return True
        touching = (
            abs(box.x0 - word.bbox.x1) <= SNUG * em or abs(word.bbox.x0 - box.x1) <= SNUG * em
        )
        if not touching:
            continue
        width = word.bbox.x1 - word.bbox.x0
        for rule in rules:
            if rule == box or abs((rule.y0 + rule.y1) / 2 - middle) > 2 * height:
                continue
            if rule.x1 - rule.x0 > width + 2 * em:
                continue  # longer than the word: a table's rule, not its underline
            covered = min(rule.x1, word.bbox.x1) - max(rule.x0, word.bbox.x0)
            if covered >= 0.5 * width:
                return True
    return False


def _stacked(box: BBox, words: Sequence[Span], word: Span) -> bool:
    """Whether text sits just above or below the mark, over most of its
    length: a fraction's bar or a root's vinculum, not an underscore (the
    nearest text above or below an underscore is the next line)."""
    em = word.effective_size or word.size or 1.0
    covered = 0.0
    for other in words:
        overlap = min(box.x1, other.bbox.x1) - max(box.x0, other.bbox.x0)
        if overlap <= 0 or _in_band(box, other):
            continue
        if max(other.bbox.y0 - box.y1, box.y0 - other.bbox.y1) < STACKED * em:
            covered += overlap
    return covered >= 0.5 * (box.x1 - box.x0)


def _crowded(box: BBox, others: Sequence[BBox], word: Span) -> bool:
    """Whether the mark sits among a figure's graphics (a chart's ticks and
    gridlines, a matrix of cells) rather than in a line of text."""
    em = word.effective_size or word.size or 1.0
    around = BBox(box.x0 - 2 * em, box.y0 - 2 * em, box.x1 + 2 * em, box.y1 + 2 * em)
    return sum(1 for other in others if other.intersection(around) is not None) > MAX_CROWD


def _mark_like(obj: PageObject) -> bool:
    shape = obj.shape
    if obj.kind != "path" or shape is None or shape.curves or shape.diagonals:
        return False
    if not 1 <= shape.segments <= MAX_SEGMENTS:
        return False
    paint = shape.stroke if shape.stroked else obj.fill if shape.filled else None
    if paint is None or not _visible(paint):
        return False
    if obj.clip is not None and obj.clip.intersection(obj.bbox) is None:
        return False
    box = obj.bbox
    return box.x1 - box.x0 > 0 and (box.x1 - box.x0) > (box.y1 - box.y0)


def _visible(color: Color) -> bool:
    return color.alpha > VISIBLE_ALPHA and min(color.r, color.g, color.b) < WHITE


def _owner(
    box: BBox, words: Sequence[Span], underscores: Sequence[Span], others: Sequence[BBox]
) -> Span | None:
    """The word the mark is an underscore of, or None if it isn't one.

    A mark between two words must sit at both their baselines and touch a
    letter or digit on each side. With a word on one side only, it must
    come before a word (`_private`), or after a word with letters in it
    (`value_`; a chart's tick after a number isn't one). Another underscore
    counts as a word on its side (`__init__`). A one-sided mark whose open
    end touches another line (an axis, after a label) is a tick."""
    before = _snug(box, words, underscores, side="before")
    after = _snug(box, words, underscores, side="after")
    if before is not None and after is not None:
        return before if _in_band(box, after) else None
    if after is not None:  # a word follows: a leading underscore
        return None if _touches(box.x0, box, others) else after
    if before is not None and (before.text == "_" or any(c.isalpha() for c in before.text)):
        return None if _touches(box.x1, box, others) else before
    return None


def _touches(x: float, box: BBox, others: Sequence[BBox]) -> bool:
    """Whether another path meets the mark's end at `x`."""
    end = BBox(x - 1.0, box.y0 - 1.0, x + 1.0, box.y1 + 1.0)
    return any(other.intersection(end) is not None for other in others)


def _snug(
    box: BBox, words: Sequence[Span], underscores: Sequence[Span], *, side: str
) -> Span | None:
    """The word (or underscore) just `before` or `after` the mark on its line."""
    for span in [*words, *underscores]:
        em = span.effective_size or span.size
        if em <= 0 or span.baseline is None:
            continue
        length, thickness = box.x1 - box.x0, box.y1 - box.y0
        if not (MIN_LENGTH * em <= length <= MAX_LENGTH * em and thickness <= MAX_THICKNESS * em):
            continue
        if not _in_band(box, span):
            continue
        if span.bbox.y1 - span.bbox.y0 > MAX_WORD_HEIGHT * em:
            continue  # a radical, a big operator or a tall bracket, not a word
        under = min(box.x1, span.bbox.x1) - max(box.x0, span.bbox.x0)
        if under > OVERLAP * em:
            continue  # runs under the word: an underline, not an underscore
        text = span.text.strip()
        if side == "before":
            gap = box.x0 - span.bbox.x1
            edge = text[-1:] if text else ""
        else:
            gap = span.bbox.x0 - box.x1
            edge = text[:1]
        if -OVERLAP * em <= gap <= SNUG * em and (edge.isalnum() or edge == "_"):
            return span
    return None


def _in_band(box: BBox, span: Span) -> bool:
    """Whether the mark's middle is at `span`'s baseline (not at mid-height)."""
    em = span.effective_size or span.size
    if span.baseline is None or em <= 0:
        return False
    middle = (box.y0 + box.y1) / 2
    return span.baseline - BELOW * em <= middle <= span.baseline + ABOVE * em
