"""Unit tests for escaping untrusted PDF text into Markdown (D-009)."""

from __future__ import annotations

import pytest

from pdf_probe.markdown import Markdown, MarkdownReport, escape_block, escape_inline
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


@pytest.mark.parametrize(
    ("value", "rendered"),
    [
        ("plain", "`plain`"),
        ("has `one` tick", "``has `one` tick``"),
        ("``double``", "``` ``double`` ```"),
        ("multi\nline", "`multi line`"),
        ("", ""),
    ],
)
def test_code_span_fence_outlasts_backticks_in_the_value(value, rendered):
    assert MarkdownReport.code(value) == rendered


@pytest.mark.parametrize("value", HOSTILE_VALUES)
def test_code_span_content_round_trips(value):
    tokens = parse(f"- Label: {MarkdownReport.code(value)}")
    inline = tokens[3]

    assert [child.type for child in inline.children] == ["text", "code_inline"]
    assert inline.children[1].content == " ".join(value.split())


@pytest.mark.parametrize("value", HOSTILE_VALUES)
def test_hostile_bullet_value_and_label_cannot_break_bullet_structure(value):
    report = MarkdownReport()
    report.bullets("Section", [("Before", "1"), (value, value), ("After", "2")], "empty")

    result = structure(report.render())

    assert result.headings == [("h2", "Section")]
    labels = result.bullet_labels()
    assert len(labels) == 3
    assert labels[0] == "Before" and labels[2] == "After"
    assert not result.token_types & FORBIDDEN_TOKENS


@pytest.mark.parametrize("value", ["[ ] task", "[x] done", "[X] done"])
def test_list_item_cannot_become_a_task_list_checkbox(value):
    report = MarkdownReport()
    report.list_section("Items", [value], "empty")

    rendered = report.render()
    tokens = parse(rendered)

    # GitHub renders `- [ ] x` as a checkbox; the CommonMark parser doesn't
    # know task lists, so check the escape on the raw line as well.
    assert f"- \\{value}" in rendered.splitlines()
    inline = tokens[6]
    assert plain_text(inline) == value
    assert all(child.type == "text" for child in inline.children)


@pytest.mark.parametrize("value", HOSTILE_VALUES)
def test_hostile_list_item_and_title_cannot_add_structure(value):
    report = MarkdownReport()
    report.title(f"Report: {value}")
    report.list_section("Items", [value, "second"], "empty")

    result = structure(report.render())

    assert [level for level, _ in result.headings] == ["h1", "h2"]
    assert len(result.bullets["Items"]) == 2
    assert not result.token_types & FORBIDDEN_TOKENS


@pytest.mark.parametrize("escape", [escape_inline, escape_block])
def test_control_characters_never_reach_the_output(escape):
    result = escape("title\x1b[2J\x00\x7f\x9b end")

    assert not any(ord(char) < 32 and char not in "\n\t" for char in result)
    assert "\x7f" not in result and "\x9b" not in result
    assert "\ufffd[2J" in result


def test_code_spans_and_blocks_neutralise_control_characters():
    assert "\x1b" not in MarkdownReport.code("a\x1bb")
    assert "\x1b" not in MarkdownReport.format_code_block("Title: x\x1b[31m")


@pytest.mark.parametrize("text", ["draft #", "draft ##", "a # b #", "#", "# Part #", "- Item ##"])
def test_trailing_hashes_survive_in_headings(text):
    report = MarkdownReport()
    report.title(f"Report: {text}")

    assert structure(report.render()).headings == [("h1", f"Report: {text}")]


@pytest.mark.parametrize("text", ["# Part #", "- Item ##", "> Quote #", "1. Step #"])
def test_trailing_hashes_survive_when_untrusted_text_starts_the_heading(text):
    report = MarkdownReport()
    report.heading(text)

    assert structure(report.render()).headings == [("h2", text)]


def test_markdown_values_pass_through_unescaped():
    report = MarkdownReport()
    report.bullets("Section", [("Count", Markdown("`2`"))], "empty")

    assert "- Count: `2`" in report.render()
