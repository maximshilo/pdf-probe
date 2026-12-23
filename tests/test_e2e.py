"""End-to-end tests: run the real pipeline against real, on-disk PDFs."""

from __future__ import annotations

import hashlib
import re
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from pdf_probe import application, build_report
from tests.conftest import SamplePdfFactory

pytestmark = pytest.mark.e2e

RunCli = Callable[[list[str]], tuple[int, str, str]]


def sha256sum(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def run_cli(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> RunCli:
    """Run the real CLI entry point with `argv`; return (exit code, stdout, stderr)."""

    def _run(argv: list[str]) -> tuple[int, str, str]:
        monkeypatch.setattr(sys, "argv", ["pdf-probe", *argv])
        exit_code = application.main()
        captured = capsys.readouterr()
        return exit_code, captured.out, captured.err

    return _run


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


class TestMainCli:
    def test_writes_default_output_path_slim(self, sample_pdf, run_cli):
        exit_code, out, _err = run_cli([str(sample_pdf)])

        expected_output = sample_pdf.with_suffix(".md")
        assert exit_code == 0
        assert out.strip() == str(expected_output)
        assert expected_output.exists()
        assert "E2E Sample PDF" in expected_output.read_text()

    def test_writes_default_output_path_full(self, sample_pdf, run_cli):
        exit_code, out, _err = run_cli([str(sample_pdf), "--full"])

        expected_output = sample_pdf.with_suffix(".full.md")
        assert exit_code == 0
        assert out.strip() == str(expected_output)
        assert expected_output.exists()
        assert "## Document Information Dictionary" in expected_output.read_text()

    def test_verbose_logs_to_stderr_only(self, sample_pdf, run_cli):
        exit_code, out, err = run_cli([str(sample_pdf), "-v"])

        expected_output = sample_pdf.with_suffix(".md")
        assert exit_code == 0
        assert out.strip() == str(expected_output)
        assert "Pipeline complete" in err
        assert "Stage succeeded" in err

    def test_verbose_logs_use_stage_names_not_action_strings(self, sample_pdf, run_cli):
        exit_code, out, err = run_cli([str(sample_pdf), "-v"])

        assert exit_code == 0
        assert "Running stage: File Inspection" in err
        assert "Stage succeeded: File Inspection" in err
        assert "Running stage: Inspecting file" not in err

    def test_default_verbosity_shows_progress_bar_not_debug_detail(self, sample_pdf, run_cli):
        exit_code, out, err = run_cli([str(sample_pdf)])

        expected_output = sample_pdf.with_suffix(".md")
        assert exit_code == 0
        assert out.strip() == str(expected_output)
        # capsys isn't a terminal, so the bar falls back to one plain line per
        # event, using each stage's readable action string, rather than
        # redrawing with carriage returns.
        assert "0/9 Starting" in err
        assert "1/9 Loading document" in err
        assert "9/9 Generating slim report" in err
        assert "Running stage" not in err
        assert "Stage succeeded" not in err
        assert "Pipeline complete: 9/9 stages succeeded" in err


class TestMainCliEncrypted:
    def test_wrong_password_fails(self, encrypted_pdf, run_cli):
        exit_code, _out, err = run_cli([str(encrypted_pdf)])

        assert exit_code == 1
        assert err.strip() != ""
        assert not encrypted_pdf.with_suffix(".md").exists()

    def test_correct_password_succeeds(self, encrypted_pdf, run_cli):
        exit_code, out, _err = run_cli(
            [str(encrypted_pdf), "--password", SamplePdfFactory.ENCRYPTED_PASSWORD]
        )

        expected_output = encrypted_pdf.with_suffix(".md")
        assert exit_code == 0
        assert out.strip() == str(expected_output)
        content = expected_output.read_text()
        assert "Password supplied: Yes" in content
