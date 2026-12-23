"""Making untrusted text safe to put in a report or on a terminal.

File names, metadata, page text and the error messages they end up in all
come from the PDF or its sender. A control character such as ESC in one of
them would act on whatever displays it: a terminal showing pdf-probe's
diagnostics, or one that later `cat`s a report. These helpers replace such
characters with U+FFFD, so they are visibly there but inert.
"""

from __future__ import annotations

import re

REPLACEMENT = "\ufffd"

# C0 controls except tab and newline (which callers treat as whitespace),
# DEL, and C1 controls.
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")
# Bidirectional overrides and isolates: on a terminal they can reorder the
# rest of a line, so a crafted name could disguise pdf-probe's own message.
_LINE_BREAKS = re.compile("[\\t\\n\\u2028\\u2029]")
_BIDI = re.compile("[\u202a-\u202e\u2066-\u2069]")


def neutralise_controls(text: str) -> str:
    """`text` with control characters (except tab and newline) replaced by U+FFFD.

    Zero-width and bidi characters are kept: they're harmless in a Markdown
    file, and they are evidence that detection needs to see (P002).
    """
    return _CONTROL.sub(REPLACEMENT, text)


def for_terminal(text: str) -> str:
    """`text` made safe to print as (part of) one line.

    Control and bidi-override characters are replaced, and so are newlines
    and tabs: a crafted file name must not be able to add a fake line to
    pdf-probe's diagnostics.
    """
    return _LINE_BREAKS.sub(REPLACEMENT, _BIDI.sub(REPLACEMENT, neutralise_controls(text)))
