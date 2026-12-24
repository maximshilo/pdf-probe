"""End-to-end tests: run the real pipeline against real, on-disk PDFs."""

from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

import pytest
from pypdf import PdfWriter

from pdf_probe import build_report
from pdf_probe.pipeline.stages.external_tools import ExternalToolsStage
from pdf_probe.pipeline.stages.outline import OutlineStage
from tests.conftest import SamplePdfFactory

pytestmark = pytest.mark.e2e


def sha256sum(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class TestBuildReportSlim:
    def test_contains_expected_content(self, sample_pdf, tmp_path):
        output_path = tmp_path / "sample.md"
        report = build_report(sample_pdf, output_path, password="", full=False)

        assert "E2E Sample PDF" in report
        assert "pdf-probe test suite" in report
        for text in SamplePdfFactory.PAGE_TEXTS:
            assert text in report
        assert "Number of pages" in report
        assert "`2`" in report
        assert sha256sum(sample_pdf) in report
        assert SamplePdfFactory.BOOKMARK_TITLE in report
        assert SamplePdfFactory.ATTACHMENT_NAME in report


class TestSlimReportIsDeterministic:
    """The slim report is what agents read: no local paths, no timestamps (T007)."""

    ISO_TIMESTAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}")

    def test_two_runs_are_byte_identical(self, sample_pdf, tmp_path):
        first = build_report(sample_pdf, tmp_path / "a.md", password="", full=False)
        second = build_report(sample_pdf, tmp_path / "b.md", password="", full=False)

        assert first == second

    def test_contains_no_local_paths(self, sample_pdf, tmp_path):
        output_path = tmp_path / "out" / "report.md"
        report = build_report(sample_pdf, output_path, password="", full=False)

        assert str(sample_pdf.parent) not in report
        assert str(output_path.parent) not in report
        assert sample_pdf.name in report

    def test_contains_no_timestamps(self, sample_pdf, tmp_path):
        report = build_report(sample_pdf, tmp_path / "a.md", password="", full=False)

        assert not self.ISO_TIMESTAMP.search(report)
        assert "Generated at" not in report
        assert "Last modified" not in report

    def test_full_report_keeps_forensic_paths_and_timestamps(self, sample_pdf, tmp_path):
        report = build_report(sample_pdf, tmp_path / "a.md", password="", full=True)

        assert str(sample_pdf) in report
        assert "Generated at (UTC)" in report
        assert self.ISO_TIMESTAMP.search(report)


class TestBuildReportFull:
    def test_contains_raw_dumps(self, sample_pdf, tmp_path):
        output_path = tmp_path / "sample.full.md"
        report = build_report(sample_pdf, output_path, password="", full=True)

        assert "## Document Information Dictionary" in report
        assert "## PDF Catalog" in report
        assert "## Embedded Attachments" in report
        assert SamplePdfFactory.ATTACHMENT_NAME in report
        assert "## Per-Page Metadata" in report
        assert "mediabox" in report.lower()


class TestAnalysisGaps:
    """A failing optional stage is reported, never silently dropped (D-007)."""

    @pytest.fixture
    def broken_outline(self, monkeypatch):
        def explode(self, data):
            raise KeyError("/Outlines")

        monkeypatch.setattr(OutlineStage, "run", explode)

    @pytest.mark.parametrize("full", [False, True])
    def test_failed_optional_stage_still_produces_a_report(
        self, sample_pdf, tmp_path, broken_outline, full
    ):
        report = build_report(sample_pdf, tmp_path / "r.md", password="", full=full)

        assert "## Analysis Gaps" in report
        assert "- Outline and Destinations: KeyError: '/Outlines'" in report
        assert SamplePdfFactory.PAGE_TEXTS[0] in report

    def test_slim_report_marks_dependent_values_unknown(self, sample_pdf, tmp_path, broken_outline):
        report = build_report(sample_pdf, tmp_path / "r.md", password="", full=False)

        assert "- Bookmarks: Unknown" in report
        assert "- Named destinations: Unknown" in report
        assert "- Embedded attachments: `1`" in report

    def test_full_report_marks_dependent_dumps_unavailable(
        self, sample_pdf, tmp_path, broken_outline
    ):
        report = build_report(sample_pdf, tmp_path / "r.md", password="", full=True)

        outline_section = report.split("## Bookmarks / Outline", 1)[1].split("##", 1)[0]
        assert "Not available" in outline_section

    @pytest.fixture
    def broken_tools(self, monkeypatch):
        def explode(self, data):
            raise UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")

        monkeypatch.setattr(ExternalToolsStage, "run", explode)

    def test_failed_external_tools_read_unknown_and_not_available(
        self, sample_pdf, tmp_path, broken_tools
    ):
        slim = build_report(sample_pdf, tmp_path / "r.md", password="", full=False)
        full = build_report(sample_pdf, tmp_path / "f.md", password="", full=True)

        for label in ("Tagged PDF", "Optimized", "Page size"):
            assert f"- {label}: Unknown" in slim
        for title in ("pdfinfo", "pdfinfo -meta", "qpdf --json"):
            section = full.split(f"## External Tool: {title}\n", 1)[1].split("##", 1)[0]
            assert "Not available" in section and "Tool unavailable" not in section

    def test_no_gaps_section_when_everything_succeeds(self, sample_pdf, tmp_path):
        report = build_report(sample_pdf, tmp_path / "r.md", password="", full=False)

        assert "Analysis Gaps" not in report


class TestTerminalSafety:
    """Untrusted names and metadata can't put control sequences on a terminal (T022)."""

    @pytest.mark.skipif(
        sys.platform == "win32", reason="Windows forbids control characters in names"
    )
    def test_control_characters_in_metadata_never_reach_the_report(self, tmp_path):
        writer = PdfWriter()
        writer.add_blank_page(width=100, height=100)
        writer.add_metadata({"/Title": "Invoice\x1b[2J\x1b]0;pwned\x07", "/Custom\x1b": "x\x9by"})
        pdf = tmp_path / "meta.pdf"
        writer.write(pdf)

        for full in (False, True):
            report = build_report(pdf, tmp_path / "r.md", password="", full=full)
            assert not any(ord(c) < 32 and c not in "\n\t" for c in report), full
            assert "\x9b" not in report and "\x7f" not in report
