"""Making untrusted text safe to put in a report or on a terminal.

File names, metadata, page text and the error messages they end up in all
come from the PDF or its sender. A control character such as ESC in one of
them would act on whatever displays it: a terminal showing pdf-probe's
diagnostics, or one that later `cat`s a report. These helpers replace such
characters with U+FFFD, so they are visibly there but inert.
"""

from __future__ import annotations

import json
import re
import unicodedata

from pdf_probe.layout.ignorable import is_ignorable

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


def one_line(text: str) -> str:
    """`text` as one line: whitespace runs collapsed, control characters replaced."""
    return neutralise_controls(" ".join(text.split()))


def exception_reason(exc: BaseException) -> str:
    """`exc` as one line for an analysis gap: its type, then its message.

    Library messages can quote names and values from the PDF, so the
    message is made one line and control-free (`AnalysisGap` does it
    again, for reasons built elsewhere)."""
    message = one_line(str(exc))
    return f"{type(exc).__name__}: {message}" if message else type(exc).__name__


def for_terminal(text: str) -> str:
    """`text` made safe to print as (part of) one terminal line."""
    return _TERMINAL_UNSAFE.sub(REPLACEMENT, text)


def shown_name(name: str, limit: int = 120) -> str:
    """A file name or path as a message to an agent or a person shows it:
    terminal-safe and capped. Whoever sent the file chose its name."""
    name = for_terminal(name)
    return name if len(name) <= limit else name[: limit - 1] + ELLIPSIS


def for_terminal_lines(text: str) -> str:
    """Multi-line `text` (a traceback, say) made safe to print, keeping its line breaks."""
    return "\n".join(for_terminal(line) for line in text.split("\n"))


# What a terminal shows as itself: letters, marks, numbers, punctuation,
# symbols and plain spaces. Everything else (controls, format characters,
# separators, private-use, unassigned and surrogate code points) is
# escaped, so a new Unicode version can only add to what is shown.
_SHOWN = frozenset("Lu Ll Lt Lm Lo Mn Mc Me Nd Nl No Pc Pd Ps Pe Pi Pf Po Sm Sc Sk So Zs".split())
# Shown categories, but blank on a terminal or hiding what was there:
# besides the default-ignorable code points (variation selectors, Hangul
# fillers...), the blank Braille pattern and the replacement characters.
_BLANK = frozenset("\u2800\ufffc\ufffd")
# Combining marks shown on one base character; more are escaped, so text
# can't stack marks over the lines around it.
_MAX_MARKS = 2
ELLIPSIS = "\u2026"


def for_terminal_excerpt(text: str, width: int) -> str:
    """Untrusted `text` as evidence on one terminal line of at most `width` columns.

    `for_terminal` replaces what it blocks with U+FFFD, which is right for
    a file name but destroys evidence, and a blocklist misses characters
    that are invisible on a terminal. This allows only characters a
    terminal shows as themselves, and writes every other one as a visible
    escape (`shown_tokens`). Whitespace, which isn't evidence, collapses to
    single spaces first. A cut ends with `…`, never inside an escape; wide
    characters count two columns.
    """
    if width < 2:
        return ELLIPSIS
    tokens = [(token, cost) for token, cost, _ in shown_tokens(" ".join(text.split()))]
    if sum(cost for _, cost in tokens) <= width:
        return "".join(token for token, _ in tokens)
    out: list[str] = []
    used = 0
    for token, cost in tokens:
        if used + cost > width - 1:
            break
        out.append(token)
        used += cost
    return "".join(out) + ELLIPSIS


def show_invisible(text: str) -> str:
    """Untrusted multi-line `text` as evidence for a report: every character
    a reader wouldn't see as itself written as a visible escape, with line
    breaks and tabs kept."""
    return "".join(token for token, _, _ in shown_tokens(text, keep="\n\t"))


def shown_tokens(text: str, keep: str = "") -> list[tuple[str, int, str | None]]:
    """`text` as (shown text, display columns, escaped character or None) tokens.

    Characters a reader sees as themselves (letters, marks, numbers,
    punctuation, symbols, plain spaces; at most two combining marks on
    one base) stay; every other one, and anything invisible, becomes
    `\\xNN`, `\\uNNNN` or `\\UNNNNNNNN`. A backslash that precedes `x`,
    `u`, `U` or another backslash is doubled, so text can't pass for an
    escape. Characters in `keep` stay as they are.
    """
    tokens: list[tuple[str, int, str | None]] = []
    marks = 0
    for index, char in enumerate(text):
        category = unicodedata.category(char)
        marks = marks + 1 if category[0] == "M" else 0
        if char in keep:
            tokens.append((char, 1, None))
        elif char == "\\":
            doubled = text[index + 1 : index + 2] in ("x", "u", "U", "\\")
            tokens.append(("\\\\" if doubled else "\\", 2 if doubled else 1, None))
        elif category in _SHOWN and marks <= _MAX_MARKS and not _hidden(char):
            wide = unicodedata.east_asian_width(char) in ("W", "F")
            tokens.append((char, 0 if category[0] == "M" else 2 if wide else 1, None))
        else:
            escape = _escape(ord(char))
            tokens.append((escape, len(escape), char))
    return tokens


def _hidden(char: str) -> bool:
    return char in _BLANK or is_ignorable(char)


def _escape(code: int) -> str:
    if code <= 0xFF:
        return f"\\x{code:02x}"
    if code <= 0xFFFF:
        return f"\\u{code:04x}"
    return f"\\U{code:08x}"


def escape_control_characters(json_text: str) -> str:
    """JSON text (from `json.dumps(..., ensure_ascii=False)`) with every
    control, format and separator character `\\u`-escaped.

    `json.dumps` escapes only U+0000-U+001F, so DEL, C1 controls (U+009B
    is a one-character CSI on some terminals), bidi controls and invisible
    characters would reach a terminal that shows the JSON. Astral
    characters (tag characters) become surrogate pairs, as JSON requires.
    The newline is left alone: outside strings it is the indentation's,
    and inside them `json.dumps` has already escaped it.
    """
    return "".join(
        (
            _json_escape(char)
            if char != "\n" and unicodedata.category(char) in ("Cc", "Cf", "Zl", "Zp")
            else char
        )
        for char in json_text
    )


def _json_escape(char: str) -> str:
    code = ord(char)
    if code <= 0xFFFF:
        return f"\\u{code:04x}"
    code -= 0x10000
    return f"\\u{0xD800 + (code >> 10):04x}\\u{0xDC00 + (code & 0x3FF):04x}"


def dump_json(data: object, *, indent: int | None = None) -> str:
    """`data` as JSON for output: UTF-8 text with every control and format
    character escaped (`escape_control_characters`), on one line (compact)
    or indented. Every JSON pdf-probe writes goes through here (D-045)."""
    separators = (",", ":") if indent is None else None
    return escape_control_characters(
        json.dumps(data, ensure_ascii=False, indent=indent, separators=separators)
    )


def without_surrogates(text: str) -> str:
    """`text` with lone UTF-16 surrogates replaced by U+FFFD (pairs joined).

    pypdf can return them from badly encoded strings; they can't be
    written as UTF-8, so they would break any output that holds them."""
    if not any("\ud800" <= char <= "\udfff" for char in text):
        return text
    return text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
