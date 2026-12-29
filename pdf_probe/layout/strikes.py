"""Text struck through with a drawn line, written as `~~struck~~`.

A person reads crossed-out words as withdrawn ("the fee is ~~4,900~~
9,400"); the text layer has no trace of the line, so an agent reads them
as live. Like an underscore (`layout.underscores`), a strike is a thin,
straight, visibly painted horizontal mark, recognised by its place
against the text, never by one producer's constants: its middle is
between 0.15 and 0.45 ems above the baseline (an underline or an
underscore sits at the baseline), and it runs along the letters of at
least half an em of words on its line. A rule through an empty table cell
runs along no letters, and a fraction bar has no words on its line.

The struck characters are wrapped in two Unicode noncharacters that PDF
text can never carry (the content strips them from every span), so the
markup written for them (`~~`) is pdf-probe's own (D-009): text in a PDF
can't produce strikethrough, since `~` in PDF text is escaped.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

from pdf_probe.model import BBox, PageObject, Span

STRUCK_OPEN, STRUCK_CLOSE = "﷓", "﷔"
"""Around struck characters in span text, for the layout only."""
MAX_THICKNESS = 0.17
LOW, HIGH = 0.15, 0.45
"""Ems above the baseline the mark's middle may sit."""
MIN_STRUCK = 0.5
"""Ems of letters the mark must run along."""
WHOLE_WORD = 0.6
"""A word struck over this share of its width is struck as a whole."""
MAX_HEIGHT = 1.6
"""Ems: taller text beside a rule is maths."""
MAX_CROWD = 6
"""Other vector paths within two ems beyond which the mark is in a figure."""
VISIBLE_ALPHA = 0.05
WHITE = 0.94


def with_strikes(spans: Sequence[Span], objects: Sequence[PageObject]) -> list[Span]:
    """`spans` with the characters drawn lines strike through wrapped in
    `STRUCK_OPEN` / `STRUCK_CLOSE`."""
    marks = [obj.bbox for obj in objects if _mark_like(obj)]
    if not marks:
        return list(spans)
    others = [obj.bbox for obj in objects if obj.kind == "path" and not _mark_like(obj)]
    words = [span for span in spans if _wordlike(span)]
    ranges: dict[str, list[tuple[float, float]]] = {}
    for mark in marks:
        struck = [(span, hit) for span in words if (hit := _struck(mark, span)) is not None]
        if not struck:
            continue
        em = max(span.effective_size or span.size for span, _ in struck)
        start = min(hit[0] for _, hit in struck)
        stop = max(hit[1] for _, hit in struck)
        if mark.x0 < start - em or mark.x1 > stop + em:
            continue  # runs well past the words: a line through a figure, an arrow
        if _crowded(mark, others, em):
            continue
        for span, hit in struck:
            ranges.setdefault(span.id, []).append(hit)
    return [_wrapped(span, ranges[span.id]) if span.id in ranges else span for span in spans]


def _wordlike(span: Span) -> bool:
    """Text a strike can cross out: letters or digits, at text height (not
    a root sign, a big operator or a bracket, which a maths rule meets)."""
    em = span.effective_size or span.size
    if em <= 0 or span.baseline is None or span.rotation != 0:
        return False
    if span.bbox.y1 - span.bbox.y0 > MAX_HEIGHT * em:
        return False
    return sum(char.isalnum() for char in span.text) >= 2


def _crowded(box: BBox, others: Sequence[BBox], em: float) -> bool:
    around = BBox(box.x0 - 2 * em, box.y0 - 2 * em, box.x1 + 2 * em, box.y1 + 2 * em)
    return sum(1 for other in others if other.intersection(around) is not None) > MAX_CROWD


def _mark_like(obj: PageObject) -> bool:
    shape = obj.shape
    if obj.kind != "path" or shape is None or shape.curves or shape.diagonals:
        return False
    if not 1 <= shape.segments <= 6:
        return False
    paint = shape.stroke if shape.stroked else obj.fill if shape.filled else None
    if paint is None or paint.alpha <= VISIBLE_ALPHA or min(paint.r, paint.g, paint.b) >= WHITE:
        return False
    if obj.clip is not None and obj.clip.intersection(obj.bbox) is None:
        return False
    box = obj.bbox
    return box.x1 - box.x0 > 3 * (box.y1 - box.y0)


def _struck(mark: BBox, span: Span) -> tuple[float, float] | None:
    """The span's struck x-range, if the mark strikes it."""
    assert span.baseline is not None
    em = span.effective_size or span.size
    if mark.y1 - mark.y0 > MAX_THICKNESS * em:
        return None
    middle = (mark.y0 + mark.y1) / 2
    if not span.baseline + LOW * em <= middle <= span.baseline + HIGH * em:
        return None
    x0, x1 = max(mark.x0, span.bbox.x0), min(mark.x1, span.bbox.x1)
    if x1 - x0 < min(MIN_STRUCK * em, 0.9 * (span.bbox.x1 - span.bbox.x0)):
        return None
    return x0, x1


def _wrapped(span: Span, ranges: Sequence[tuple[float, float]]) -> Span:
    """The span with the characters under `ranges` (by position, the
    span's glyphs taken as evenly wide) wrapped, widened to whole words a
    strike covers mostly."""
    text = span.text
    width = (span.bbox.x1 - span.bbox.x0) or 1.0
    struck = [False] * len(text)
    for x0, x1 in ranges:
        first = int((x0 - span.bbox.x0) / width * len(text) + 0.5)
        last = int((x1 - span.bbox.x0) / width * len(text) + 0.5)
        for index in range(max(first, 0), min(last, len(text))):
            struck[index] = True
    # Whole words: a word mostly struck is struck, a word barely touched isn't.
    words: list[range] = []
    start = 0
    for index in range(len(text) + 1):
        if index == len(text) or text[index].isspace():
            if index > start:
                words.append(range(start, index))
            start = index + 1
    flags = [False] * len(text)
    for number, word in enumerate(words):
        if sum(struck[i] for i in word) >= WHOLE_WORD * len(word):
            for i in word:
                flags[i] = True
            # The spaces between two struck words are struck too.
            following = words[number + 1] if number + 1 < len(words) else None
            if following is not None and sum(struck[i] for i in following) >= WHOLE_WORD * len(
                following
            ):
                for i in range(word.stop, following.start):
                    flags[i] = True
    out = []
    for index, char in enumerate(text):
        if flags[index] and (index == 0 or not flags[index - 1]):
            out.append(STRUCK_OPEN)
        out.append(char)
        if flags[index] and (index + 1 == len(text) or not flags[index + 1]):
            out.append(STRUCK_CLOSE)
    return replace(span, text="".join(out))
