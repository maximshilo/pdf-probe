"""Making untrusted text safe to put in a report or on a terminal.

File names, metadata, page text and the error messages they end up in all
come from the PDF or its sender. A control character such as ESC in one of
them would act on whatever displays it: a terminal showing pdf-probe's
diagnostics, or one that later `cat`s a report. These helpers replace such
characters with U+FFFD, so they are visibly there but inert.
"""

from __future__ import annotations

import re
import unicodedata

REPLACEMENT = "\ufffd"

# C0 controls except tab and newline (which callers treat as whitespace),
# DEL, and C1 controls.
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")
# Everything unsafe in one line of terminal output: every C0 control
# (a newline or tab in a crafted name must not start or shift a fake line),
# DEL, C1, the Unicode line and paragraph separators, and bidi overrides and
# isolates, which can reorder the rest of a line.
_TERMINAL_UNSAFE = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029\u202a-\u202e\u2066-\u2069]")


def neutralise_controls(text: str) -> str:
    """`text` with control characters (except tab and newline) replaced by U+FFFD.

    Zero-width and bidi characters are kept: they're harmless in a Markdown
    file, and they are evidence that detection needs to see (P002).
    """
    return _CONTROL.sub(REPLACEMENT, text)


def for_terminal(text: str) -> str:
    """`text` made safe to print as (part of) one terminal line."""
    return _TERMINAL_UNSAFE.sub(REPLACEMENT, text)


def for_terminal_lines(text: str) -> str:
    """Multi-line `text` (a traceback, say) made safe to print, keeping its line breaks."""
    return "\n".join(for_terminal(line) for line in text.split("\n"))


def escape_format_characters(text: str) -> str:
    """`text` (JSON, say) with format characters (bidi controls, zero-width
    characters) and line separators written as `\\uXXXX` escapes, so text
    from a PDF can't reorder or split a line in a viewer that shows it."""
    return "".join(
        f"\\u{ord(char):04x}" if unicodedata.category(char) in ("Cf", "Zl", "Zp") else char
        for char in text
    )


def without_surrogates(text: str) -> str:
    """`text` with lone UTF-16 surrogates replaced by U+FFFD (pairs joined).

    pypdf can return them from badly encoded strings; they can't be
    written as UTF-8, so they would break any output that holds them."""
    if not any("\ud800" <= char <= "\udfff" for char in text):
        return text
    return text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
