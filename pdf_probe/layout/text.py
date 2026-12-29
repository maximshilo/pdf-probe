"""Cleaning a span's text before layout: what a reader sees, nothing invisible."""

from __future__ import annotations

import re
import unicodedata

from pdf_probe.layout.ignorable import PATTERN as IGNORABLE_PATTERN
from pdf_probe.layout.ignorable import is_ignorable

# Tag characters, zero-width characters other than joiners, and bidi controls.
_INVISIBLE = re.compile("[\U000e0000-\U000e007f\u200b\u2060\ufeff\u180e\u202a-\u202e\u2066-\u2069]")
_JOINERS = re.compile("[\u200c\u200d]")
# pdfium reports a hyphen that ends a line as U+0002; other C0 controls carry nothing.
PDFIUM_HYPHEN = "\x02"
_CONTROLS = re.compile("[\x00\x01\x03-\x08\x0b-\x1f\x7f]")


def clean_text(text: str, *, keep_line_hyphen: bool = False) -> str:
    """NFC text without invisible characters; joiners kept only between letters.

    pdfium's line-end hyphen (U+0002) becomes `-`, unless `keep_line_hyphen`
    keeps it for the paragraph joiner to decide about."""
    text = unicodedata.normalize("NFC", text)
    if not keep_line_hyphen:
        text = text.replace(PDFIUM_HYPHEN, "-")
    text = _CONTROLS.sub("", _INVISIBLE.sub("", text))
    return _JOINERS.sub(lambda m: m.group() if _between_letters(text, m.start()) else "", text)


def _between_letters(text: str, index: int) -> bool:
    return 0 < index < len(text) - 1 and text[index - 1].isalpha() and text[index + 1].isalpha()


def is_rtl(text: str) -> bool:
    """Whether most of the letters in `text` belong to right-to-left scripts."""
    rtl = ltr = 0
    for char in text:
        direction = unicodedata.bidirectional(char)
        if direction in ("R", "AL"):
            rtl += 1
        elif direction == "L":
            ltr += 1
    return rtl > ltr


# Kept when they do their job: joiners between letters (they shape Arabic,
# Indic and emoji sequences) and a text/emoji presentation selector right
# after a symbol.
_JOINER_CHARS = "\u200c\u200d"
_PRESENTATION = "\ufe0e\ufe0f"
SOFT_HYPHEN = "\u00ad"


def strip_invisible(text: str) -> tuple[str, int]:
    """`text` without default-ignorable characters (D-030), and how many were
    removed apart from soft hyphens (which are only line-break hints).

    Joiners between letters and a presentation selector after a symbol are
    kept, since they change what is shown."""
    if not IGNORABLE_PATTERN.search(text):
        return text, 0  # the common case, checked in C
    out: list[str] = []
    removed = 0
    for index, char in enumerate(text):
        if not is_ignorable(char):
            out.append(char)
            continue
        before = text[index - 1] if index else ""
        after = text[index + 1] if index + 1 < len(text) else ""
        if char in _JOINER_CHARS and before.isalpha() and after.isalpha():
            out.append(char)
        elif char in _PRESENTATION and before and unicodedata.category(before) == "So":
            out.append(char)
        elif char != SOFT_HYPHEN:
            removed += 1
    return "".join(out), removed


# Dot leaders ("Contents ........ 5", or spaced ". . . .") and fill-in blanks
# ("Name: ________"): four or more leader characters, optionally one space
# apart. They carry no words, and escaped underscores cost two characters each.
_LEADERS = re.compile(r"[ \t]*(?:[.\u00b7\u2024\u2025\u2026_][ \t]?){4,}[ \t]*")
LEADER = "\u2026"


def collapse_leaders(text: str) -> str:
    """`text` with each run of leaders replaced by one ellipsis ("Contents … 5")."""
    if len(text) < 4:
        return text
    return _LEADERS.sub(_leader, text)


def _leader(match: re.Match[str]) -> str:
    start = " " if match.start() > 0 else ""
    end = " " if match.end() < len(match.string) else ""
    return f"{start}{LEADER}{end}"


# Rough advance widths (thousandths of an em) by kind of character, close to
# Helvetica's and Times's: a fair guess at where a character sits inside a
# span, of which pdfium gives the box but not the glyphs'.
_NARROW = frozenset("ijlI.,:;'!|`")
_THIN = frozenset('frt()[]{}-/ "')
_WIDE = frozenset("mwMW@%")


def _advance(char: str) -> float:
    if char in _NARROW:
        return 250.0
    if char in _THIN:
        return 320.0
    if char in _WIDE:
        return 880.0
    if char.isupper():
        return 690.0
    if char.isdigit() or char == "_":
        return 556.0
    return 520.0


def glyph_offsets(text: str, monospace: bool = False) -> list[float]:
    """The share of the text's drawn width before each character, and 1.0
    at the end. Leading and trailing spaces take no width (pdfium's box
    doesn't cover a space it guessed in at the end)."""
    stripped = text.strip()
    lead = len(text) - len(text.lstrip())
    widths = [
        (1.0 if monospace else _advance(char)) if lead <= index < lead + len(stripped) else 0.0
        for index, char in enumerate(text)
    ]
    total = sum(widths) or 1.0
    offsets = [0.0]
    for width in widths:
        offsets.append(offsets[-1] + width / total)
    return offsets
