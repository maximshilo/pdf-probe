"""Unit tests for MarkdownReport and the slim report's page-number formatting."""

import pytest

from pdf_probe.markdown import MarkdownReport
from pdf_probe.pipeline.stages.slim_report import SlimReportStage

pytestmark = pytest.mark.unit


class TestMarkdownEscape:
    def test_plain_text_is_unchanged(self):
        assert MarkdownReport.escape("hello") == "hello"

    def test_backtick_is_escaped(self):
        assert MarkdownReport.escape("test`backtick") == "test\\`backtick"

    def test_backslash_is_escaped(self):
        assert MarkdownReport.escape("test\\backslash") == "test\\\\backslash"


class TestMarkdownCodeBlock:
    def test_simple_block(self):
        result = MarkdownReport.format_code_block("print('hello')")
        assert result.startswith("```")
        assert result.endswith("```")
        assert "print('hello')" in result

    def test_block_with_language(self):
        result = MarkdownReport.format_code_block("print('hello')", "python")
        assert "```python" in result
        assert "print('hello')" in result

    def test_none_content(self):
        result = MarkdownReport.format_code_block(None, "text")
        assert "```text" in result

    def test_fence_lengthens_to_avoid_collision_with_content(self):
        result = MarkdownReport.format_code_block("has ``` inside")
        assert result.startswith("````")


class TestMarkdownReportAssembly:
    def test_bullets_renders_only_truthy_values(self):
        report = MarkdownReport()
        report.bullets("Title", [("A", "1"), ("B", None), ("C", "3")], "empty")
        rendered = report.render()
        assert "## Title" in rendered
        assert "- A: 1" in rendered
        assert "- C: 3" in rendered
        assert "- B:" not in rendered

    def test_bullets_falls_back_to_empty_message(self):
        report = MarkdownReport()
        report.bullets("Title", [("A", None)], "Nothing here.")
        assert "Nothing here." in report.render()

    def test_list_section_renders_items(self):
        report = MarkdownReport()
        report.list_section("Items", ["one", "two"], "empty")
        rendered = report.render()
        assert "- one" in rendered
        assert "- two" in rendered

    def test_render_ends_with_single_trailing_newline(self):
        report = MarkdownReport()
        report.title("T")
        rendered = report.render()
        assert rendered.endswith("\n")
        assert not rendered.endswith("\n\n")


class TestSlimReportPageNumberFormatting:
    """`_format_page_numbers` is presentation-only, so it lives on the stage
    that renders it rather than on `PdfValueFormatter`."""

    def test_empty_list_reads_none(self):
        assert SlimReportStage._format_page_numbers([]) == "None"

    def test_single_page(self):
        assert SlimReportStage._format_page_numbers([1]) == "1"

    def test_multiple_pages(self):
        assert SlimReportStage._format_page_numbers([1, 2, 3]) == "1, 2, 3"
