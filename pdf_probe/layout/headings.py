"""Headings from font statistics.

A paragraph is a heading candidate when it is short and set apart from
the body text by its style: noticeably larger, or bold at the body size
when the body isn't bold. Statistics are per document:

- **Body style:** the most common (size, weight) by characters.
- **Candidate styles** are ranked by size, then weight. The largest one
  is the title (`#`) when it is used only on the first page, at most
  twice; the others become `##`, `###` and `####` in rank order.
- **Numbering** refines levels within a style: if a style holds both
  "2 Method" and "2.1 Data", the deeper number is one level down.
- **Guards:** a style that covers much of the document is body text of
  its own, not headings; on a page whose candidates would be more than a
  third of its text (a cover page), only its largest style counts; on a
  page whose paragraphs mostly end with a page number (a table of
  contents), entries ending with one aren't headings.
  Lone numbers and roman numerals are never headings.

Nothing here reads words: no heading vocabulary, no capitalisation rules.
The punctuation guard (a heading doesn't end with `.`, `,` or `;`, or
their CJK forms) is the only script-specific rule, and does nothing in
scripts without them.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from pdf_probe.layout.lines import Line

# A heading is larger than the body by at least this factor, or bold at
# (nearly) the body size when the body isn't bold.
LARGER = 1.15
BODY_LIKE = 0.9
MAX_CHARS = 120
MAX_LINES = 2
# A style holding more than this share of the document's text is body text.
MAX_STYLE_SHARE = 0.35
# ...except in a document this short, where a title alone can be that much.
SHORT_DOCUMENT = 2000
# On a page where candidates are more than this share of the text, only
# the page's largest candidate style counts.
MAX_PAGE_SHARE = 0.34
MAX_LEVEL = 4
# A page with at least this many paragraphs ending in a page number, and
# this share of all its paragraphs, is a table of contents.
CONTENTS_ENTRIES = 5
CONTENTS_SHARE = 0.4
# Candidate styles whose sizes differ by less than this share are one level.
SAME_LEVEL = 0.07
# Words of a heading are never this many text sizes apart.
CELL_GAP = 2.0
_NOT_AT_END = ".,;。，；"
_PAGE_REFERENCE = re.compile(r"\s(\d{1,4}|[ivxlc]{1,6})$")
_ROMAN_NUMBER = re.compile(r"[ivxlcdm]{1,8}\.?|[IVXLCDM]{1,8}\.?")
_NUMBERED = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){0,4})\.?\s+\S")

Style = tuple[float, bool]
"""(size rounded to half a point, bold)."""


def style_of(group: Sequence[Line]) -> Style:
    """The style most of the paragraph's characters are set in."""
    weights: list[tuple[float, int]] = []
    bold = total = 0
    for line in group:
        for span in line.spans:
            count = len(span.text.strip()) or 1
            weights.append((span.effective_size or span.size, count))
            total += count
            bold += count if span.bold else 0
    ordered = sorted(weights)
    half, seen, size = total / 2, 0, ordered[-1][0]
    for value, count in ordered:
        seen += count
        if seen >= half:
            size = value
            break
    return (round(size * 2) / 2, bold >= 0.8 * total)


def _chars(group: Sequence[Line]) -> int:
    return sum(len(line.text) for line in group)


@dataclass(frozen=True)
class _Candidate:
    page: int
    style: Style
    text: str
    chars: int


class Headings:
    """Which paragraphs of a document are headings, and at what level."""

    def __init__(
        self, pages: Sequence[tuple[int, Sequence[Sequence[Line]]]], lines: Sequence[Line]
    ) -> None:
        """`pages` are (page number, paragraph line groups) for the whole document;
        `lines` are all its lines, lists included, for the body style."""
        weights: Counter[Style] = Counter()
        for line in lines:
            weights[style_of([line])] += len(line.text)
        self.body: Style = (
            max(weights, key=lambda s: (weights[s], -s[0])) if weights else (10, False)
        )
        total = sum(weights.values()) or 1
        candidates = [
            _Candidate(number, style_of(group), _text(group), _chars(group))
            for number, groups in pages
            for group in groups
            if self._candidate(group)
        ]
        shares = Counter[Style]()
        for candidate in candidates:
            shares[candidate.style] += candidate.chars
        allowed = {
            style
            for style, chars in shares.items()
            if total < SHORT_DOCUMENT or chars <= MAX_STYLE_SHARE * total
        }
        page_chars = {number: sum(_chars(g) for g in groups) for number, groups in pages}
        contents = {number for number, groups in pages if _contents_page(groups)}
        crowded: dict[int, Style] = {}
        for number in page_chars:
            on_page = [c for c in candidates if c.page == number and c.style in allowed]
            busy = sum(c.chars for c in on_page) > MAX_PAGE_SHARE * page_chars[number]
            if on_page and busy:
                crowded[number] = max((c.style for c in on_page), key=_rank)
        self._crowded = crowded
        self._contents = contents
        self._allowed = allowed
        self.levels = self._levels([c for c in candidates if c.style in allowed])
        self._numbering = self._numbering_depths(candidates)

    def _candidate(self, group: Sequence[Line]) -> bool:
        if len(group) > MAX_LINES:
            return False
        text = _text(group)
        if not text or len(text) > MAX_CHARS or text[-1] in _NOT_AT_END:
            return False
        if not any(unicodedata.category(char).startswith("L") for char in text):
            return False
        if _ROMAN_NUMBER.fullmatch(text):
            return False
        spans = [span for line in group for span in line.spans]
        if sum(len(s.text) for s in spans if s.monospace) * 2 > sum(len(s.text) for s in spans):
            return False
        if any(_spread(line) for line in group):
            return False
        size, bold = style_of(group)
        body_size, body_bold = self.body
        if size >= LARGER * body_size:
            return True
        return bold and not body_bold and size >= BODY_LIKE * body_size

    def _levels(self, candidates: Sequence[_Candidate]) -> dict[Style, int]:
        styles = sorted({c.style for c in candidates}, key=_rank, reverse=True)
        if not styles:
            return {}
        levels: dict[Style, int] = {}
        top = styles[0]
        uses = [c for c in candidates if c.style == top]
        if all(c.page == 1 for c in uses) and len(uses) <= 2:
            levels[top] = 1
            styles = styles[1:]
        level = 1
        previous: Style | None = None
        for style in styles:
            if previous is None or not _same_level(previous, style):
                level += 1
            levels[style] = min(level, MAX_LEVEL)
            previous = style
        return levels

    @staticmethod
    def _numbering_depths(candidates: Sequence[_Candidate]) -> dict[Style, int]:
        depths: dict[Style, int] = {}
        for candidate in candidates:
            match = _NUMBERED.match(candidate.text)
            if match:
                depth = match.group(1).count(".") + 1
                depths[candidate.style] = min(depths.get(candidate.style, depth), depth)
        return depths

    def level(self, group: Sequence[Line], page: int) -> int | None:
        """The heading level of a paragraph, or None if it isn't a heading."""
        if not self._candidate(group):
            return None
        style = style_of(group)
        if style not in self.levels or (page in self._crowded and style != self._crowded[page]):
            return None
        if page in self._contents and _PAGE_REFERENCE.search(_text(group)):
            return None
        level = self.levels[style]
        match = _NUMBERED.match(_text(group))
        if match and style in self._numbering:
            level += match.group(1).count(".") + 1 - self._numbering[style]
        return min(level, MAX_LEVEL)


def _contents_page(groups: Sequence[Sequence[Line]]) -> bool:
    """A table of contents: most of the page's paragraphs end with a page number."""
    numbered = sum(1 for group in groups if _PAGE_REFERENCE.search(_text(group)))
    return numbered >= CONTENTS_ENTRIES and numbered >= CONTENTS_SHARE * len(groups)


def _same_level(larger: Style, smaller: Style) -> bool:
    """Styles this close are one level: sizes rounded or scaled slightly apart."""
    return larger[1] == smaller[1] and smaller[0] >= larger[0] * (1 - SAME_LEVEL)


def _spread(line: Line) -> bool:
    """Whether the line's text is spread out in cells (a table's header row)."""
    ordered = sorted(line.spans, key=lambda s: s.bbox.x0)
    return any(
        b.bbox.x0 - a.bbox.x1 > CELL_GAP * max(line.size, 1.0)
        for a, b in zip(ordered, ordered[1:], strict=False)
    )


def _rank(style: Style) -> tuple[float, bool]:
    return (style[0], style[1])


def _text(group: Sequence[Line]) -> str:
    return " ".join(line.text.strip() for line in group).strip()
