"""Cleaning a span's text before layout: what a reader sees, nothing invisible."""

from __future__ import annotations

import re
import unicodedata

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
