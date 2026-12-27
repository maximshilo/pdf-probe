"""Running headers, footers and page numbers ("furniture").

They repeat on every page: tokens without information for an agent, and
they interrupt text that runs on from one page to the next. A line is
furniture when it sits in the top or bottom band of its page and either

- **repeats:** its text, with digits ignored, is in the same band on at
  least three pages, and on at least a quarter of the pages from the
  first of them to the last (so a chapter's running header counts, and a
  line that recurs by chance across a long document doesn't); on a two-
  or three-page document, on every page; or
- **is a page number:** a number alone, roman or arabic, optionally as
  "Page 3", "3 of 10", "3/10" or "- 3 -", whose values rise with the
  pages (on a one-page document, a number alone at the bottom); or
- **carries one:** a short line that starts or ends with its page's
  number, as books' running headers do ("12 Chapter 1. Introduction",
  "1.3 The first program 13").

On a one-page document nothing can repeat, so a line in the top or bottom
band is furniture when it **stands apart**: short, no larger than the body
text, and separated from the body by a clear gap (a journal's running
head, "Downloaded from …", a copyright line, a page number at the top).
A title is larger than the body text, so it stays.

"Rise with the pages" means the page's position minus the printed number
is the same for at least three pages, so front matter numbered on its own
and documents that start at any number both work.

A line that carries a finding is never furniture: removing it could hide
a visible instruction from the agent. Every removal is reported as an
omission. Pages printed sideways (rotated 90° or 270°) are left alone,
since their visual top isn't the top of the page's coordinates.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from pdf_probe.layout.lines import Block, Line, body_size
from pdf_probe.model import Page

# The top and bottom bands are this share of the page's height.
BAND = 0.1
# Repeated text is on at least this many pages, and on at least this share
# of the pages from its first to its last (a chapter's running header is on
# every other page of the chapter).
MIN_PAGES = 3
MIN_DENSITY = 0.25
RUNNING_HEADER = "running header"
RUNNING_FOOTER = "running footer"
PAGE_NUMBER = "page number"
_NUMBER = r"(\d{1,4}|[ivxlcdm]{1,7}|[IVXLCDM]{1,7})"
_PAGE_NUMBER = re.compile(
    rf"^\s*(?:(?:page|p\.|pg\.?)\s*)?[-–—]?\s*{_NUMBER}\s*[-–—]?\s*(?:(?:of|/)\s*\d{{1,4}})?\s*$",
    re.IGNORECASE,
)
_DIGITS = re.compile(r"\d+")
_NUMBER_TOKEN = re.compile(r"\d{1,4}|[ivxlc]{1,7}")
# A running header that carries its page number is at most this long.
MAX_HEADER_CHARS = 100
# One page: a line standing apart is at most this long, at most this much
# larger than the body text, and this many body sizes from the nearest
# line outside the bands.
MAX_APART_CHARS = 160
MAX_APART_SIZE = 1.1
MIN_APART_GAP = 1.5
MIN_PHONE_DIGITS = 9
"""Digits a phone number has at least: page ranges ("1234-1256") and ISSNs
have eight."""
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(
    r"(?<![\w./])(?:\+\d{1,3}[\s.-]?)?(?:\(\d{1,4}\)[\s.-]?)?\d{1,4}(?:[\s.-]\d{1,4}){1,5}(?![\w/])"
)
_DIGITS_ONLY = re.compile(r"\D")
_ROMAN = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100, "d": 500, "m": 1000}


@dataclass(frozen=True)
class Furniture:
    page: int
    line: Line
    reason: str


def find_furniture(
    pages: Sequence[tuple[Page, Sequence[Block]]], protected: Callable[[Line, int], bool]
) -> list[Furniture]:
    """The lines to leave out of the content, with why."""
    banded: list[tuple[Page, Line, str]] = []
    for page, blocks in pages:
        if page.rotation % 180:
            continue
        height = page.crop_box.height
        for block in blocks:
            if block.kind != "text":
                continue
            for line in block.lines:
                middle = (line.bbox.y0 + line.bbox.y1) / 2
                if middle >= page.crop_box.y1 - BAND * height:
                    banded.append((page, line, "top"))
                elif middle <= page.crop_box.y0 + BAND * height:
                    banded.append((page, line, "bottom"))
    result: list[Furniture] = []
    total = len(pages)
    seen: dict[tuple[str, str], set[int]] = defaultdict(set)
    for page, line, band in banded:
        seen[(band, _key(line.text))].add(page.number)
    numbers, numbered_headers = _page_numbers(banded, total)
    apart = _standing_apart(pages, banded) if total == 1 else set()
    for page, line, band in banded:
        if protected(line, page.number):
            continue
        pages_with = seen[(band, _key(line.text))]
        stretch = max(pages_with) - min(pages_with) + 1
        repeated = (len(pages_with) >= MIN_PAGES and len(pages_with) >= MIN_DENSITY * stretch) or (
            2 <= total <= 3 and len(pages_with) == total
        )
        if id(line) in numbers:
            result.append(Furniture(page.number, line, PAGE_NUMBER))
        elif repeated or id(line) in numbered_headers or id(line) in apart:
            reason = RUNNING_HEADER if band == "top" else RUNNING_FOOTER
            result.append(Furniture(page.number, line, reason))
    return result


def _standing_apart(
    pages: Sequence[tuple[Page, Sequence[Block]]], banded: Sequence[tuple[Page, Line, str]]
) -> set[int]:
    """The ids of band lines on a one-page document that stand apart: walking
    in from the page's edge, the lines before the first clear gap, if that
    gap comes inside the band, every line before it is short and no larger
    than the body text, and none gives contact details."""
    lines = [
        line
        for _, blocks in pages
        for block in blocks
        if block.kind == "text"
        for line in block.lines
    ]
    if not lines:
        return set()
    size = body_size([span for line in lines for span in line.spans])
    bands = {id(line): band for _, line, band in banded}
    found: set[int] = set()
    for band, ordered in (
        ("top", sorted(lines, key=lambda line: -line.bbox.y1)),
        ("bottom", sorted(lines, key=lambda line: line.bbox.y0)),
    ):
        group: list[Line] = []
        edge = None
        for line in ordered:
            if group and edge is not None:
                gap = edge - line.bbox.y1 if band == "top" else line.bbox.y0 - edge
                if gap >= MIN_APART_GAP * size:
                    # Only with body text beyond the gap: the only text on a
                    # page is never furniture.
                    if (
                        id(line) not in bands
                        and all(_apart(m, size) for m in group)
                        and not any(_contact(m.text) for m in group)
                    ):
                        found.update(id(member) for member in group)
                    break
            if bands.get(id(line)) != band:
                break
            group.append(line)
            inner = line.bbox.y0 if band == "top" else line.bbox.y1
            edge = (
                inner if edge is None else (min(edge, inner) if band == "top" else max(edge, inner))
            )
    return found


def _contact(text: str) -> bool:
    """Whether a line gives an email address or a phone number: on a one-page
    document, a letterhead or an invoice's footer says who sent it, which
    a running head or a copyright line never does."""
    if _EMAIL.search(text):
        return True
    return any(
        len(_DIGITS_ONLY.sub("", m.group())) >= MIN_PHONE_DIGITS for m in _PHONE.finditer(text)
    )


def _apart(line: Line, size: float) -> bool:
    return len(line.text) <= MAX_APART_CHARS and line.size <= MAX_APART_SIZE * size


def _key(text: str) -> str:
    return " ".join(_DIGITS.sub("#", text).casefold().split())


def _page_numbers(
    banded: Sequence[tuple[Page, Line, str]], total: int
) -> tuple[set[int], set[int]]:
    """The ids of lines that are page numbers, and of short lines that start
    or end with their page's number (a running header with its number)."""
    bare = []
    edged = []
    for page, line, band in banded:
        match = _PAGE_NUMBER.match(line.text)
        if match:
            value = _value(match.group(1))
            if value is not None:
                bare.append((page.number, value, line, band))
            continue
        words = line.text.split()
        if 2 <= len(words) and len(line.text) <= MAX_HEADER_CHARS:
            for token in {words[0], words[-1]}:
                value = _value(token) if _NUMBER_TOKEN.fullmatch(token) else None
                if value is not None:
                    edged.append((page.number, value, line, band))
    if total == 1:
        return {id(line) for _, _, line, band in bare if band == "bottom"}, set()
    # Numbers that rise with the pages: page index minus value is the same
    # offset for several of them (front matter numbered separately is fine).
    offsets: dict[int, set[int]] = defaultdict(set)
    for number, value, _, _ in bare + edged:
        offsets[number - value].add(number)
    common = {offset for offset, pages in offsets.items() if len(pages) >= MIN_PAGES}
    numbered = {id(line) for number, value, line, _ in bare if number - value in common}
    headers = {id(line) for number, value, line, _ in edged if number - value in common}
    return numbered, headers - numbered


def _value(token: str) -> int | None:
    if token.isdigit():
        return int(token)
    total, previous = 0, 0
    for char in reversed(token.lower()):
        value = _ROMAN.get(char)
        if value is None:
            return None
        total = total - value if value < previous else total + value
        previous = max(previous, value)
    return total or None
