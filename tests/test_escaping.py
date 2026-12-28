"""Unit tests for escaping untrusted PDF text into Markdown (D-009)."""

from __future__ import annotations

import re

import pytest

from pdf_probe.markdown import escape_block, escape_inline, escape_inline_links
from tests.conftest import FORGERY_LINES
from tests.markdown_structure import FORBIDDEN_TOKENS, parse, plain_text, structure

pytestmark = pytest.mark.unit

HOSTILE_VALUES = [
    *FORGERY_LINES,
    "multi\nline\n# value",
    "value with `backtick` and ``double``",
    "ends with backslash \\",
    "[x](y) <script>alert(1)</script> # not a heading",
    "&lt;b&gt; entity &#91;x&#93;(y)",
]


@pytest.mark.parametrize("value", HOSTILE_VALUES)
def test_escape_inline_renders_as_the_original_text(value):
    tokens = parse(escape_inline(value))

    assert [token.type for token in tokens] == ["paragraph_open", "inline", "paragraph_close"]
    assert plain_text(tokens[1]) == " ".join(value.split()).replace("&lt;", "<").replace(
        "&gt;", ">"
    ).replace("&#91;", "[").replace("&#93;", "]")
    assert not structure(escape_inline(value)).token_types & FORBIDDEN_TOKENS


def test_escape_block_keeps_every_line_as_plain_text():
    text = "\n".join(FORGERY_LINES)

    tokens = parse(escape_block(text))

    assert [token.type for token in tokens] == ["paragraph_open", "inline", "paragraph_close"]
    assert plain_text(tokens[1]).split("\n") == [line.strip() for line in FORGERY_LINES]


def test_reference_definition_after_a_blank_line_cannot_define_a_link():
    text = "Intro paragraph.\n\n[ref]: https://evil.example\n\nSee [ref] and [ref][]."

    result = structure(escape_block(text))

    assert not result.token_types & FORBIDDEN_TOKENS


def test_escape_block_keeps_paragraph_breaks():
    tokens = parse(escape_block("first\n\n# second"))

    paragraphs = [plain_text(t) for t in tokens if t.type == "inline"]
    assert paragraphs == ["first", "# second"]


@pytest.mark.parametrize(
    ("text", "escaped"),
    [
        ("plain sentence, with punctuation: (fine) & 'quotes'!", None),
        ("snake_case_name stays readable", None),
        ("3.14 is not a list marker", None),
        ("a > b and c - d", None),
        ("In 2024. A year", None),
        ("2024. starts an ordered list", "2024\\. starts an ordered list"),
        ("1. item", "1\\. item"),
        ("# heading", "\\# heading"),
        ("_emphasis_", "\\_emphasis\\_"),
        ("C# and F#", None),
        ("Issue #12 and #tag", None),
        ("[10]", None),
        ("see [3], [4] and [12, 13]", None),
        ("arrays like a[0] and b[i][j]", "arrays like a[0] and b[i\\][j]"),
        ("[link](https://x.example)", "[link\\](https://x.example)"),
        ("text [link](https://x.example)", "text [link\\](https://x.example)"),
        ("![img](https://x.example/i.png)", "![img\\](https://x.example/i.png)"),
        ("[a][b]", "[a\\][b]"),
        ("[10] A. Author, A paper title.", None),
        ("[ ] unchecked", "\\[ ] unchecked"),
        ("[x] checked", "\\[x] checked"),
        ("note[^1]", "note\\[^1]"),
    ],
)
def test_escape_inline_leaves_harmless_punctuation_alone(text, escaped):
    assert escape_inline(text) == (escaped if escaped is not None else text)


@pytest.mark.parametrize("escape", [escape_inline, escape_block])
def test_control_characters_never_reach_the_output(escape):
    result = escape("title\x1b[2J\x00\x7f\x9b end")

    assert not any(ord(char) < 32 and char not in "\n\t" for char in result)
    assert "\x7f" not in result and "\x9b" not in result
    assert "\ufffd[2J" in result


@pytest.mark.parametrize("value", ["- [ ] task", "- [x] done", "* [X] done", "[ ] task"])
def test_lines_cannot_become_task_list_checkboxes(value):
    # GitHub renders `- [ ] x` as a checkbox; the CommonMark parser doesn't
    # know task lists, so check the raw escape too.
    escaped = escape_block(value)
    assert not escaped.startswith(("- [", "* [", "[ ]"))
    assert not structure(escaped).token_types & FORBIDDEN_TOKENS
    assert plain_text(parse(escaped)[1]) == value


# ------------------------------------------------------------------ URLs (P008-T013)

MARKERS = ("\ufdd0", "\ufdd1", "\ufdd2")


@pytest.mark.parametrize("code", [*range(0x20), 0x7F, *range(0x80, 0xA0)], ids=hex)
def test_a_url_keeps_no_control_character(code: int) -> None:
    escaped = escape_inline_links(f"see https://evil.example/a{chr(code)}b now")
    assert chr(code) not in escaped.replace(" ", "") or chr(code) == " "
    assert "`https://evil.example/a" in escaped


@pytest.mark.parametrize("marker", MARKERS, ids=["open", "close", "end"])
@pytest.mark.parametrize("tail", ["", ")", ")."])
def test_a_url_never_swallows_a_hidden_marker(marker: str, tail: str) -> None:
    escaped = escape_inline_links(f"[click](http://evil.example{tail}{marker} after")
    span = re.search(r"`([^`]*)`", escaped)
    assert span is not None and marker not in span.group(1)
    assert marker in escaped
