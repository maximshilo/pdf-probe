"""Unit tests for neutralising control characters in untrusted text."""

from __future__ import annotations

import pytest

from pdf_probe.text import REPLACEMENT, for_terminal, neutralise_controls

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
