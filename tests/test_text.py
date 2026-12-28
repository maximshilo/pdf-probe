"""Unit tests for making untrusted text safe for a terminal, a report or JSON."""

from __future__ import annotations

import json
import re
import unicodedata

import pytest

from pdf_probe.layout.ignorable import is_ignorable
from pdf_probe.text import (
    REPLACEMENT,
    escape_control_characters,
    for_terminal,
    for_terminal_excerpt,
    neutralise_controls,
    show_invisible,
)

pytestmark = pytest.mark.unit

R = REPLACEMENT


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("plain text", "plain text"),
        ("tab\tand\nnewline", "tab\tand\nnewline"),
        ("clear\x1b[2Jscreen", f"clear{R}[2Jscreen"),
        ("nul\x00bell\x07", f"nul{R}bell{R}"),
        ("carriage\rreturn", f"carriage{R}return"),
        ("del\x7f c1\x9b", f"del{R} c1{R}"),
        ("zero\u200bwidth \u202ebidi", "zero\u200bwidth \u202ebidi"),
    ],
)
def test_neutralise_controls(text, expected):
    assert neutralise_controls(text) == expected


def test_for_terminal_keeps_output_on_one_line():
    assert for_terminal("name\npdf-probe: error: fake\tx") == f"name{R}pdf-probe: error: fake{R}x"


def test_for_terminal_also_neutralises_bidi_overrides():
    assert for_terminal("a\u202eb\u2066c\x1bd\u200b") == f"a{R}b{R}c{R}d\u200b"


# ------------------------------------------------------- terminal excerpts

_ESCAPE = re.compile(r"\\(\\|x[0-9a-f]{2}|u[0-9a-f]{4}|U[0-9a-f]{8})")


def _unescape(text: str) -> str:
    return _ESCAPE.sub(lambda m: "\\" if m.group(1) == "\\" else chr(int(m.group(1)[1:], 16)), text)


def _shown_unsafely(char: str) -> bool:
    """A character a terminal could act on, or show as nothing, or that hides data."""
    return (
        unicodedata.category(char)[0] == "C"
        or unicodedata.category(char) in ("Zl", "Zp")
        or is_ignorable(char)
        or char in "\u2800\ufffc\ufffd"
    )


def test_a_terminal_excerpt_shows_no_code_point_unescaped() -> None:
    # Every code point, in blocks: the output may only hold characters a
    # terminal shows as themselves (and the escapes, which are ASCII).
    for start in range(0, 0x110000, 0x1000):
        block = "".join(
            chr(code) for code in range(start, start + 0x1000) if not 0xD800 <= code <= 0xDFFF
        )
        shown = for_terminal_excerpt(block, 10**7)
        assert not [c for c in shown if _shown_unsafely(c)], hex(start)


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("\x1b[2J\x1b[H", "\\x1b[2J\\x1b[H"),
        ("\x1b]0;PWNED\x07", "\\x1b]0;PWNED\\x07"),
        ("\x1b]52;c;ZWNobw==\x07", "\\x1b]52;c;ZWNobw==\\x07"),
        (
            "\x1b]8;;https://e\x1b\\x\x1b]8;;\x1b\\",
            "\\x1b]8;;https://e\\x1b\\\\x\\x1b]8;;\\x1b\\",
        ),
        ("C:\\path\\to", "C:\\path\\to"),  # a backslash before other letters stays single
        ("\x9b2J", "\\x9b2J"),
        ("a\x7fb", "a\\x7fb"),
        ("clean\rflagged", "clean flagged"),
        ("x\nevil.pdf: clean", "x evil.pdf: clean"),
        ("\u202eflagged\u202c", "\\u202eflagged\\u202c"),
        ("ig\u200bnore", "ig\\u200bnore"),
        ("a\U000e0041\U000e0042", "a\\U000e0041\\U000e0042"),
        ("a\ufe0f", "a\\ufe0f"),
        ("text \\x1b here", "text \\\\x1b here"),
        ("e\u0301\u0301\u0301\u0301", "e\u0301\u0301\\u0301\\u0301"),
        ("tab\t\tand  spaces", "tab and spaces"),
    ],
    ids=lambda value: value.encode("unicode_escape").decode()[:24],
)
def test_terminal_excerpts_escape_what_a_terminal_would_act_on(text: str, shown: str) -> None:
    assert for_terminal_excerpt(text, 200) == shown


@pytest.mark.parametrize(
    "text",
    ["plain text", "\x1b]0;x\x07 and \u202e and \\", "Ünïcödé 漢字 \U000e0041 e\u0301"],
)
def test_terminal_excerpts_can_be_read_back(text: str) -> None:
    assert _unescape(for_terminal_excerpt(text, 200)) == " ".join(text.split())


def _columns(text: str) -> int:
    return sum(
        (
            0
            if unicodedata.category(c)[0] == "M"
            else 2 if unicodedata.east_asian_width(c) in "WF" else 1
        )
        for c in text
    )


@pytest.mark.parametrize(
    ("text", "width", "shown"),
    [
        ("abcdef", 6, "abcdef"),
        ("abcdefg", 6, "abcde\u2026"),
        ("漢字漢字", 7, "漢字漢字"[:3] + "\u2026"),
        ("漢字漢字", 6, "漢字\u2026"),
        ("ab\x1bcd", 6, "ab\u2026"),  # never inside an escape
        ("ab\x1bcd", 7, "ab\\x1b\u2026"),
        ("abc", 1, "\u2026"),
    ],
)
def test_terminal_excerpts_fit_the_width(text: str, width: int, shown: str) -> None:
    assert for_terminal_excerpt(text, width) == shown
    assert _columns(shown) <= max(width, 1)


# ------------------------------------------------------------------ JSON


@pytest.mark.parametrize(
    "value",
    [
        "".join(map(chr, range(0x20))) + "\x7f" + "".join(map(chr, range(0x80, 0xA0))),
        "bidi \u202e\u2066\u2069 zero \u200b\ufeff lines \u2028\u2029",
        "tags \U000e0069\U000e0067 and \U0001f600 stays",
        "ordinary é 漢字",
    ],
    ids=["controls", "format", "astral", "ordinary"],
)
@pytest.mark.parametrize("indent", [None, 2])
def test_json_escapes_every_control_and_round_trips(value: str, indent: int | None) -> None:
    text = escape_control_characters(json.dumps({"v": value}, ensure_ascii=False, indent=indent))
    assert not [
        c for c in text if c != "\n" and unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp")
    ]
    assert json.loads(text) == {"v": value}
    assert "\U0001f600" in text or "\U0001f600" not in value  # visible astral characters stay


def test_report_evidence_keeps_lines_and_shows_the_rest() -> None:
    shown = show_invisible("line one\u202e\n\tline\x1b two \U000e0041\\x1b")
    assert shown == "line one\\u202e\n\tline\\x1b two \\U000e0041\\\\x1b"
    assert _unescape(shown) == "line one\u202e\n\tline\x1b two \U000e0041\\x1b"
