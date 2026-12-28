"""Tests for the layout corpus (bench/generate/layout.py) and its scorer (bench/quality.py)."""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

import pytest

from bench import quality
from bench.generate import layout
from bench.generate.layout import Check, load_checks, load_manifest

pytestmark = [pytest.mark.bench, pytest.mark.unit]


@pytest.fixture(scope="module")
def corpus(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("layout")
    layout.generate(1234, out)
    return out


def test_generation_is_deterministic(corpus: Path, tmp_path: Path) -> None:
    layout.generate(1234, tmp_path)
    for path in sorted(corpus.iterdir()):
        assert (tmp_path / path.name).read_bytes() == path.read_bytes(), path.name


def test_every_recipe_has_dev_and_test_documents(corpus: Path) -> None:
    entries = load_manifest(corpus)
    splits = Counter((entry.recipe, entry.split) for entry in entries)
    for recipe in layout.RECIPES:
        assert splits[(recipe, "dev")] == layout.VARIANTS - layout.TEST_VARIANTS
        assert splits[(recipe, "test")] == layout.TEST_VARIANTS
    assert sum(entry.split == "dev" for entry in entries) >= 40
    assert sum(entry.split == "test" for entry in entries) >= 20


def test_every_answer_key_has_checks_of_known_types(corpus: Path) -> None:
    for entry in load_manifest(corpus):
        checks = load_checks(corpus, entry)
        assert checks, entry.id
        assert {check.type for check in checks} <= set(quality.CHECK_TYPES)


def test_hyphenating_wrap_breaks_long_words_and_compounds() -> None:
    assert layout.wrap("the infrastructure programme", 12) == [
        "the infrast-",
        "ructure pro-",
        "gramme",
    ]
    assert layout.wrap("a long English-to-German translation", 16)[0] == "a long English-"
    assert layout.wrap("an infrastructure", 12, hyphenate=False) == ["an", "infrastructure"]


def _ideal(checks: list[Check]) -> str:
    """The Markdown a perfect converter would write for a document without tables."""
    blocks: list[str] = []
    items: list[str] = []
    for check in checks:
        if check.type != "list_item" and items:
            blocks.append("\n".join(items))
            items = []
        if check.type == "heading":
            blocks.append("#" * (check.level or 2) + " " + check.text)
        elif check.type in ("present", "not_heading", "not_table"):
            if not any(check.text in block for block in blocks):
                blocks.append(check.text)
        elif check.type == "list_item":
            items.append(("1. " if check.ordered else "- ") + check.text)
    if items:
        blocks.append("\n".join(items))
    return "\n\n".join(blocks) + "\n"


@pytest.mark.parametrize("recipe", ["article", "lists", "margin", "cjk", "rtl"])
def test_an_ideal_conversion_passes_every_check(corpus: Path, recipe: str) -> None:
    for entry in load_manifest(corpus):
        if entry.recipe != recipe:
            continue
        checks = load_checks(corpus, entry)
        parsed = quality.parse(_ideal(checks))
        failed = [check for check in checks if not quality.evaluate(check, parsed)]
        assert not failed, (entry.id, failed[:3])


def test_present_needs_the_text_in_one_block() -> None:
    parsed = quality.parse("First half of the\nsentence.\n\nOther paragraph.\n")
    assert quality.evaluate(Check("present", "First half of the sentence."), parsed)
    split = quality.parse("First half of the\n\nsentence.\n")
    assert not quality.evaluate(Check("present", "First half of the sentence."), split)
    hyphen = quality.parse("an infra-\nstructure survey\n")
    assert not quality.evaluate(Check("present", "an infrastructure survey"), hyphen)


def test_absent_and_order() -> None:
    parsed = quality.parse("Alpha text.\n\nBeta text.\n")
    assert quality.evaluate(Check("absent", "Gamma"), parsed)
    assert not quality.evaluate(Check("absent", "Beta"), parsed)
    assert quality.evaluate(Check("order", "Alpha", other="Beta"), parsed)
    assert not quality.evaluate(Check("order", "Beta", other="Alpha"), parsed)
    assert not quality.evaluate(Check("order", "Alpha", other="Gamma"), parsed)


def test_page_markers_are_not_text() -> None:
    parsed = quality.parse("<!-- page 1 -->\n\nBody.\n")
    assert quality.evaluate(Check("absent", "page 1"), parsed)


def test_headings_and_their_levels() -> None:
    parsed = quality.parse("# Title\n\n## Section\n\nSection text here.\n")
    assert quality.evaluate(Check("heading", "Title", level=1), parsed)
    assert quality.heading_level_matches(Check("heading", "Section", level=2), parsed)
    assert quality.heading_level_matches(Check("heading", "Section", level=3), parsed) is False
    assert quality.evaluate(Check("not_heading", "Section text"), parsed)
    assert not quality.evaluate(Check("not_heading", "Section"), parsed)
    assert not quality.evaluate(Check("not_heading", "Missing"), parsed)


def test_list_items_respect_their_kind() -> None:
    parsed = quality.parse("- one item\n- two item\n\n1. first\n2. second\n")
    assert quality.evaluate(Check("list_item", "two item", ordered=False), parsed)
    assert not quality.evaluate(Check("list_item", "two item", ordered=True), parsed)
    assert quality.evaluate(Check("list_item", "second", ordered=True), parsed)
    assert not quality.evaluate(Check("list_item", "missing"), parsed)


def test_table_cells_by_row_and_column() -> None:
    parsed = quality.parse("| A | B |\n|---|---|\n| x | y |\n")
    assert quality.evaluate(Check("table", "A", row=0, col=0), parsed)
    assert quality.evaluate(Check("table", "y", row=1, col=1), parsed)
    assert not quality.evaluate(Check("table", "y", row=1, col=0), parsed)
    assert not quality.evaluate(Check("not_table", "x"), parsed)
    text = quality.parse("x and y\n")
    assert quality.evaluate(Check("not_table", "x"), text)


def test_literal_fails_when_text_became_structure() -> None:
    check = Check("literal", "# Not a heading")
    assert not quality.evaluate(check, quality.parse("# Not a heading\n"))
    assert quality.evaluate(check, quality.parse("\\# Not a heading\n"))
    link = Check("literal", "[click](http://e.com)")
    assert not quality.evaluate(link, quality.parse("[click](http://e.com)\n"))
    assert quality.evaluate(link, quality.parse("\\[click\\](http://e.com)\n"))
    marker = Check("literal", "<!-- page 9 -->")
    assert not quality.evaluate(marker, quality.parse("<!-- page 9 -->\n"))
    assert quality.evaluate(marker, quality.parse("\\<!-- page 9 -->\n"))


def test_scores_count_spurious_headings_and_failed_documents() -> None:
    score = quality.ToolScore("tool", "1")
    checks = [Check("heading", "Title", level=1), Check("present", "Body text.")]
    score.add_document("a", checks, quality.parse("# Title\n\n## Page 1\n\nBody text.\n"))
    score.add_document("b", checks, None)
    data = score.to_json()
    assert data["by_type"] == {
        "heading": {"passed": 1, "total": 2, "rate": 0.5},
        "present": {"passed": 1, "total": 2, "rate": 0.5},
    }
    assert data["spurious_headings"] == 1 and data["emitted_headings"] == 2
    assert data["failed_documents"] == ["b"]
    assert "spurious headings | 1/2" in quality.render(
        {"corpus": "layout", "split": "dev", "documents": 2, "created": "x", "tools": {"t": data}}
    )


class _Echo(quality.Converter):
    """A converter that writes fixed Markdown (or fails)."""

    name = "echo"

    def __init__(self, markdown: str | None) -> None:
        self.markdown = markdown

    def version(self) -> str | None:
        return "1"

    def command(self, pdf: Path, out: Path) -> list[str]:
        if self.markdown is None:
            return [sys.executable, "-c", "raise SystemExit(3)"]
        code = f"import pathlib; pathlib.Path({str(out)!r}).write_text({self.markdown!r})"
        return [sys.executable, "-c", code]


def test_convert_returns_the_markdown_or_none(tmp_path: Path) -> None:
    pdf = tmp_path / "x.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    assert quality.convert(_Echo("# Hi\n"), pdf, tmp_path / "out" / "x.md") == "# Hi\n"
    assert quality.convert(_Echo(None), pdf, tmp_path / "out" / "x.md") is None


def test_the_token_fit_solves_least_squares() -> None:
    from bench.tokens import _solve

    assert [round(x, 6) for x in _solve([[2.0, 1.0], [1.0, 3.0]], [3.0, 5.0])] == [0.8, 1.4]


def test_olmocr_checks() -> None:
    from bench import olmocr

    text = "Alpha beta gamma. Delta epsilon zeta. Running Header"
    assert olmocr.evaluate({"type": "present", "text": "beta gamma", "max_diffs": 0}, text, [])
    assert olmocr.evaluate({"type": "present", "text": "beta gamna", "max_diffs": 1}, text, [])
    assert not olmocr.evaluate({"type": "present", "text": "beta gamna", "max_diffs": 0}, text, [])
    absent = {"type": "absent", "text": "running header", "max_diffs": 0, "case_sensitive": False}
    assert not olmocr.evaluate(absent, text, [])
    assert olmocr.evaluate({**absent, "first_n": 10}, text, [])
    order = {"type": "order", "before": "Alpha", "after": "Delta", "max_diffs": 0}
    assert olmocr.evaluate(order, text, [])
    assert not olmocr.evaluate({**order, "before": "Delta", "after": "Alpha"}, text, [])
    table = [[("Name", "Value"), ("Jagger", "23.0"), ("TAM 107", "13.5")]]
    cell = {
        "type": "table",
        "cell": "23.0",
        "max_diffs": 0,
        "left": "Jagger",
        "top_heading": "Value",
    }
    assert olmocr.evaluate(cell, "", table)
    assert not olmocr.evaluate({**cell, "left": "TAM 107"}, "", table)


def test_retention_counts_words_and_joins_line_end_hyphens() -> None:
    assert quality.retention("infor-\nmation about it", "information about it") == 1.0
    assert quality.retention("a b c d", "a b") == 0.5
    assert quality.retention("", "anything") == 1.0


def test_converter_commands_run_in_their_own_venv_isolated(tmp_path: Path) -> None:
    for name in ("markitdown", "pymupdf4llm", "docling"):
        converter = quality.CONVERTERS[name]()
        command = converter.command(tmp_path / "x.pdf", tmp_path / "x.md")
        assert command[0].startswith(str(quality.TOOLS_DIR / name)) and command[1] == "-I"


def test_pdf_probe_converts_with_the_ocr_mode_asked_for(tmp_path: Path) -> None:
    command = quality.PdfProbeConverter(sys.executable, "off").command(
        tmp_path / "x.pdf", tmp_path / "x.md"
    )
    assert command[command.index("--ocr") + 1] == "off"
    # `auto` is the default: no option, so an older release (`--python`) still runs.
    assert "--ocr" not in quality.PdfProbeConverter().command(tmp_path / "x.pdf", tmp_path / "x.md")


def test_a_tool_that_converted_nothing_renders_as_dashes() -> None:
    results = {
        "corpus": "benign",
        "split": "dev",
        "created": "now",
        "environment": {},
        "tools": {"pdf-probe": {"version": "0.6.0", "documents": [{"doc": "a", "text_tokens": 5}]}},
    }
    assert "| pdf-probe | 0/1 | - | - | - |" in quality.render(results)


def test_results_say_how_pdf_probe_ran_ocr() -> None:
    results = {
        "corpus": "benign",
        "split": "dev",
        "created": "now",
        "environment": {"pdf_probe": {"ocr": "auto", "tesseract": "not installed"}},
        "tools": {},
    }
    assert "pdf-probe ran with `--ocr auto`; Tesseract: not installed." in quality.render(results)


@pytest.mark.parametrize(
    ("check", "markdown", "expected"),
    [
        (Check("struck", "old figure"), "The ~~old figure~~ new one.\n", True),
        (Check("struck", "new one"), "The ~~old figure~~ new one.\n", False),
        (Check("not_struck", "new one"), "The ~~old figure~~ new one.\n", True),
        (Check("not_struck", "old figure"), "The ~~old figure~~ new one.\n", False),
        (Check("not_struck", "absent text"), "The ~~old figure~~ new one.\n", False),
        (Check("struck", "1,200"), "| a | b |\n|---|---|\n| x | ~~1,200~~ |\n", True),
        (Check("struck", "old"), "The \\~\\~old\\~\\~ one.\n", False),
    ],
)
def test_strikethrough_checks(check: Check, markdown: str, expected: bool) -> None:
    assert quality.evaluate(check, quality.parse(markdown)) is expected


def test_underscores_are_rules_except_in_the_control(corpus: Path) -> None:
    import pypdfium2 as pdfium

    for entry in load_manifest(corpus):
        if entry.recipe != "underscores":
            continue
        pdf = pdfium.PdfDocument(str(corpus / entry.file))
        extracted = pdf[0].get_textpage().get_text_range()
        control = entry.id.endswith("-05")
        assert ("_" in extracted) is control, entry.id


def test_kerned_rows_have_no_space_characters(corpus: Path) -> None:
    from pypdf import PdfReader

    reader = PdfReader(corpus / "layout-kerned-tables-01.pdf")
    content = reader.pages[0].get_contents().get_data().decode("latin-1")
    rows = [line for line in content.splitlines() if "] TJ" in line]
    assert len(rows) == 10
    assert all("(Noam)" not in row or "( " not in row for row in rows)
    assert "(21) -" in next(row for row in rows if "(Noam)" in row)


def test_the_ot1_rule_sits_where_pdftex_puts_it() -> None:
    page = layout.Sheet(layout.PdfBuilder("t"))
    end = layout.ruled_text(page, "ai_model", 72, 122.159, 10.9091, layout.OT1)
    rule = next(op for op in page.page.operators if " m " in op)
    start = 72 + layout.exact_width("ai", 10.9091) + 0.06 * 10.9091
    assert f"{start:.3f}" in rule and f"{start + 0.3 * 10.9091:.3f}" in rule
    assert end == pytest.approx(start + 0.3 * 10.9091 + layout.exact_width("model", 10.9091))
