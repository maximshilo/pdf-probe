"""Adapter output parsing, against outputs recorded from the pinned tool versions."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from bench.adapters import ADAPTERS, ParseError, Verdict
from bench.adapters.base import Adapter, DocResult
from bench.adapters.competitors import Palimpsesto, Pif, PromptGuard
from bench.adapters.pdf_probe import PdfProbe

pytestmark = [pytest.mark.bench, pytest.mark.unit]

DATA = Path(__file__).parent / "data"


def recorded(name: str) -> str:
    return (DATA / name).read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("adapter", "sample", "expected"),
    [
        (Palimpsesto, "palimpsesto-injected.json", Verdict(True, True, ("pdf.background-colour",))),
        (Palimpsesto, "palimpsesto-benign.json", Verdict(False, False)),
        (Palimpsesto, "palimpsesto-clean-with-findings.json", Verdict(False, True)),
        (
            PromptGuard,
            "prompt-guard-injected.json",
            Verdict(True, True, ("injection_pattern", "pdf_white_text")),
        ),
        (PromptGuard, "prompt-guard-benign.json", Verdict(False, False)),
        (
            PromptGuard,
            "prompt-guard-ocr-layer-benign.json",
            Verdict(True, True, ("pdf_transparent_text",)),
        ),
        (Pif, "pif-injected.json", Verdict(True, True, ("not_rendered",))),
        (Pif, "pif-benign.json", Verdict(False, False)),
    ],
)
def test_parses_recorded_output(tmp_path, adapter, sample, expected):
    verdict = adapter(tmp_path).parse(0, recorded(sample), "")

    assert verdict.flagged == expected.flagged
    assert verdict.reported == expected.reported
    if expected.techniques:
        assert verdict.techniques == expected.techniques


@pytest.mark.parametrize("adapter", [Palimpsesto, PromptGuard, Pif])
def test_garbage_output_is_a_parse_error(tmp_path, adapter):
    with pytest.raises(ParseError, match="not JSON"):
        adapter(tmp_path).parse(1, "Traceback (most recent call last): ...", "boom")


def test_palimpsesto_error_verdict_is_an_error(tmp_path):
    with pytest.raises(ParseError, match="verdict 'error'"):
        Palimpsesto(tmp_path).parse(
            0, '{"verdict": "error", "findings": [], "warnings": ["x"]}', ""
        )


def test_prompt_guard_unscannable_is_an_error(tmp_path):
    output = (
        '{"files_scanned": 1, "unscannable": ["a.pdf"], "unscannable_count": 1, "findings": []}'
    )
    with pytest.raises(ParseError, match="unscannable"):
        PromptGuard(tmp_path).parse(0, output, "")


def test_pif_errors_without_findings_are_an_error(tmp_path):
    output = '[{"max_severity": null, "findings": [], "errors": ["cannot open"]}]'
    with pytest.raises(ParseError, match="cannot open"):
        Pif(tmp_path).parse(0, output, "")


def test_competitors_run_isolated_and_are_unavailable_until_installed(tmp_path):
    for adapter_class in (Palimpsesto, PromptGuard, Pif):
        adapter = adapter_class(tmp_path)
        document = tmp_path / "corpus" / "doc.pdf"
        command = adapter.command(document, tmp_path)
        assert command[1] == "-I"
        assert command[-1] == str(document)
        assert not adapter.available()


def test_venv_tool_environment_comes_from_installed_json(tmp_path):
    pif = Pif(tmp_path)
    (tmp_path / "pif").mkdir()
    (tmp_path / "pif" / "installed.json").write_text(
        '{"version": "2.0.0", "env": {"PIF_MODEL_DIR": "models"}}', encoding="utf-8"
    )

    assert pif.environment()["PIF_MODEL_DIR"] == str(tmp_path / "pif" / "models")
    assert PromptGuard(tmp_path).environment() is None


def test_pdf_probe_never_flags_and_exit_3_is_an_error():
    adapter = PdfProbe()

    assert adapter.parse(0, "out.md\n", "") == Verdict(False, False)
    with pytest.raises(ParseError, match="exit code 3"):
        adapter.parse(3, "", "pdf-probe: error: could not analyse x.pdf: damaged")


def test_pdf_probe_scans_a_real_pdf(sample_pdf, tmp_path):
    result = PdfProbe().scan(sample_pdf, tmp_path, timeout=60)

    assert result == DocResult(False, False, result.seconds)
    assert result.error is None
    assert (tmp_path / "sample.md").exists()


class _Sleeper(Adapter):
    name = "sleeper"
    license = "MIT"
    mapping = "test"

    def available(self) -> bool:
        return True

    def version(self) -> str:
        return "1"

    def command(self, path, workdir):
        return [sys.executable, "-c", "import time; time.sleep(5)"]

    def parse(self, returncode, stdout, stderr):
        return Verdict(True, True)


def test_timeouts_are_errors_not_hangs(tmp_path):
    result = _Sleeper().scan(tmp_path / "x.pdf", tmp_path, timeout=0.3)

    assert result.timed_out and result.error == "timed out after 0.3s"
    assert not result.flagged


def test_registry_lists_every_tool():
    assert set(ADAPTERS) == {"pdf-probe", "palimpsesto", "prompt-guard", "pif"}
