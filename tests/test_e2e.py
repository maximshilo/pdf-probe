"""End-to-end tests: run the real pipeline against real, on-disk PDFs."""

from __future__ import annotations

import hashlib
import re
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
from pypdf import PdfWriter

from pdf_probe import application, build_report
from pdf_probe.artifacts import ArtifactManager
from pdf_probe.pipeline.stages.external_tools import ExternalToolsStage
from pdf_probe.pipeline.stages.outline import OutlineStage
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
        assert "E2E Sample PDF" in expected_output.read_text(encoding="utf-8")

    def test_writes_default_output_path_full(self, sample_pdf, run_cli):
        exit_code, out, _err = run_cli([str(sample_pdf), "--full"])

        expected_output = sample_pdf.with_suffix(".full.md")
        assert exit_code == 0
        assert out.strip() == str(expected_output)
        assert expected_output.exists()
        assert "## Document Information Dictionary" in expected_output.read_text(encoding="utf-8")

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

    def test_default_non_tty_stderr_is_one_summary_line(self, sample_pdf, run_cli):
        exit_code, out, err = run_cli([str(sample_pdf)])

        expected_output = sample_pdf.with_suffix(".md")
        assert exit_code == 0
        assert out.strip() == str(expected_output)
        # capsys isn't a terminal: no progress bar lines, no per-stage detail,
        # just the outcome (T017).
        assert err.splitlines() == ["[INFO] pdf_probe: Pipeline complete: 9/9 stages succeeded"]


class TestMainCliEncrypted:
    def test_missing_password_fails_closed_with_a_hint(self, encrypted_pdf, run_cli):
        exit_code, _out, err = run_cli([str(encrypted_pdf)])

        assert exit_code == 3
        assert err.splitlines() == [
            "pdf-probe: error: could not analyse encrypted.pdf: "
            "the PDF is encrypted; pass its password with --password"
        ]
        assert not encrypted_pdf.with_suffix(".md").exists()

    def test_wrong_password_fails_closed(self, encrypted_pdf, run_cli):
        exit_code, _out, err = run_cli([str(encrypted_pdf), "--password", "wrong"])

        assert exit_code == 3
        assert "password given with --password is wrong" in err
        assert not encrypted_pdf.with_suffix(".md").exists()

    def test_correct_password_succeeds(self, encrypted_pdf, run_cli):
        exit_code, out, _err = run_cli(
            [str(encrypted_pdf), "--password", SamplePdfFactory.ENCRYPTED_PASSWORD]
        )

        expected_output = encrypted_pdf.with_suffix(".md")
        assert exit_code == 0
        assert out.strip() == str(expected_output)
        content = expected_output.read_text(encoding="utf-8")
        assert "Password supplied: Yes" in content


def error_lines(err: str) -> list[str]:
    """stderr lines other than progress-bar output."""
    return [line for line in err.splitlines() if not line.startswith("[")]


class TestExitCodes:
    """Exit codes and fail-closed behaviour (D-007, D-008)."""

    def test_success_exits_0(self, sample_pdf, run_cli):
        exit_code, _out, _err = run_cli([str(sample_pdf)])

        assert exit_code == 0

    def test_missing_file_is_a_usage_error(self, tmp_path, run_cli):
        missing = tmp_path / "missing.pdf"

        exit_code, out, err = run_cli([str(missing)])

        assert exit_code == 2
        assert out == ""
        assert error_lines(err) == [f"pdf-probe: error: PDF not found: {missing}"]

    def test_directory_is_a_usage_error(self, tmp_path, run_cli):
        exit_code, _out, err = run_cli([str(tmp_path)])

        assert exit_code == 2
        assert "not a file" in err

    def test_corrupt_pdf_exits_3_with_one_line_and_no_output(self, tmp_path, run_cli):
        corrupt = tmp_path / "corrupt.pdf"
        corrupt.write_bytes(bytes(range(256)) * 8)
        output = tmp_path / "corrupt.md"

        exit_code, out, err = run_cli([str(corrupt), "-o", str(output)])

        assert exit_code == 3
        assert out == ""
        assert not output.exists()
        lines = err.splitlines()
        assert len(lines) == 1
        assert lines[0].startswith("pdf-probe: error: could not analyse corrupt.pdf: ")
        assert "damaged or not a PDF" in lines[0]
        assert lines[0].endswith("(run with --verbose for details)")
        assert "Traceback" not in err

    def test_corrupt_pdf_traceback_only_with_verbose(self, tmp_path, run_cli):
        corrupt = tmp_path / "corrupt.pdf"
        corrupt.write_bytes(b"%PDF-1.4\nnot really a pdf")

        exit_code, _out, err = run_cli([str(corrupt), "-v"])

        assert exit_code == 3
        assert "Traceback (most recent call last):" in err.splitlines()
        assert err.rstrip().splitlines()[-1].startswith("pdf-probe: error: could not analyse")

    def test_write_failure_exits_3_and_leaves_no_file(self, sample_pdf, tmp_path, run_cli):
        output = tmp_path / "missing-dir" / "report.md"

        exit_code, out, err = run_cli([str(sample_pdf), "-o", str(output)])

        assert exit_code == 3
        assert out == ""
        assert not output.exists()
        assert error_lines(err)[0].startswith(
            f"pdf-probe: error: could not write the report to {output}"
        )

    def test_unexpected_write_error_exits_3(self, sample_pdf, tmp_path, run_cli, monkeypatch):
        def disk_full(self, content, path):
            raise OSError(28, "No space left on device")

        monkeypatch.setattr(ArtifactManager, "save_report", disk_full)

        exit_code, _out, err = run_cli([str(sample_pdf), "-o", str(tmp_path / "r.md")])

        assert exit_code == 3
        assert "No space left on device" in err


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

    def test_cli_exits_0_and_summary_reports_the_failure(self, sample_pdf, run_cli, broken_outline):
        exit_code, _out, err = run_cli([str(sample_pdf)])

        assert exit_code == 0
        assert "Pipeline complete: 8/9 stages succeeded" in err
        assert "optional stages failed: Outline and Destinations" in err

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
    def test_escape_sequences_in_a_file_name_are_neutralised_on_stderr(self, tmp_path, run_cli):
        hostile = tmp_path / "x\x1b[2J\x1b[31mFAKE.pdf"
        hostile.write_bytes(b"not a pdf")

        exit_code, out, err = run_cli([str(hostile), "-o", str(tmp_path / "out.md")])

        assert exit_code == 3
        assert "\x1b" not in err
        assert "\ufffd[2J\ufffd[31mFAKE.pdf" in err

    @pytest.mark.skipif(sys.platform == "win32", reason="Windows forbids newlines in names")
    def test_a_newline_in_a_file_name_cannot_forge_a_second_line(self, tmp_path, run_cli):
        hostile = tmp_path / "x\npdf-probe: error: fake.pdf"
        hostile.write_bytes(b"not a pdf")

        exit_code, _out, err = run_cli([str(hostile), "-o", str(tmp_path / "out.md")])

        assert exit_code == 3
        assert len(err.splitlines()) == 1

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
