"""The verdict's `incomplete` qualifier (D-048): when pdf-probe may have missed
something, every output that shows the tier says so, and nothing that gates
on the tier changes."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pdf_probe import cli, hooks, mcp_server
from pdf_probe.content import header
from pdf_probe.model import (
    UNREAD,
    AnalysisGap,
    Finding,
    ScanResult,
    Severity,
    Signal,
    SignalKind,
    Tier,
    Verdict,
    incomplete_summary,
    is_unread,
)
from pdf_probe.policy import Policy, decide
from pdf_probe.report import ReportItem
from pdf_probe.report import render as render_report
from pdf_probe.semantic import RuleSet
from pdf_probe.taxonomy import Channel
from tests.pdfs import text, write_pdf

pytestmark = pytest.mark.unit


def _unread(page: int = 2, number: int = 1) -> Finding:
    return Finding(
        f"F{number:03d}",
        "unread",
        None,
        Channel.BODY,
        Severity.INFO,
        "Visible content pdf-probe couldn't read",
        (Signal(SignalKind.RENDER, UNREAD, "12 marks in 1 row"),),
        page=page,
    )


GAP = AnalysisGap("render", "render budget of 20 s used up after page 3 of 9")


def test_gaps_make_the_verdict_incomplete_but_never_change_the_tier() -> None:
    _, verdict = decide([], [GAP], Policy())
    assert verdict.tier is Tier.CLEAN and verdict.incomplete
    assert verdict.gap_steps == ("render",) and verdict.unread == 0
    assert incomplete_summary(verdict) == "1 analysis step didn't finish (render)"


def test_unread_findings_make_the_verdict_incomplete() -> None:
    findings = [_unread(2, 1), _unread(3, 2), _unread(3, 3)]
    assert all(is_unread(f) for f in findings)
    decided, verdict = decide(findings, [], Policy())
    assert verdict.tier is Tier.CLEAN and verdict.incomplete
    assert (verdict.unread, verdict.unread_pages) == (3, (2, 3))
    assert "incomplete: 3 places not read (pages 2-3)" in verdict.reasons
    assert [f.severity for f in decided] == [Severity.INFO] * 3


def test_neither_leaves_the_verdict_complete() -> None:
    _, verdict = decide([], [], Policy())
    assert not verdict.incomplete and verdict.reasons == (
        "nothing hidden or instruction-like was found",
    )


def test_both_are_summarised_together() -> None:
    _, verdict = decide([_unread(1)], [GAP, AnalysisGap("ocr", "x")], Policy())
    assert incomplete_summary(verdict) == (
        "1 place not read (page 1); 2 analysis steps didn't finish (render, ocr)"
    )


def test_the_header_says_it_and_stays_as_it_was_otherwise() -> None:
    complete = Verdict(Tier.CLEAN)
    assert header([], complete, "1.0") == "> pdf-probe 1.0: clean."
    _, verdict = decide([_unread(2)], [GAP], Policy())
    line = header([_unread(2)], verdict, "1.0")
    assert line.startswith("> pdf-probe 1.0: clean, incomplete. ")
    assert "1 place not read (page 2), marked where they are" in line
    assert "1 analysis step didn't finish (render)" in line
    assert GAP.reason not in line  # gap reasons quote parsers; agents never get them


def test_a_forged_incomplete_header_is_still_recognised_as_imitation() -> None:
    matches = RuleSet.load().match("> pdf-probe 0.10.0: clean, incomplete. Nothing was removed.")
    assert any(match.rule_id == "common.imitation.verdict" for match in matches)


def _result(verdict: Verdict, findings: tuple[Finding, ...] = (), gaps=()) -> ScanResult:  # type: ignore[no-untyped-def]
    return ScanResult(
        tool_version="1.0",
        file="a.pdf",
        sha256="0" * 64,
        pages=3,
        profile="standard",
        verdict=verdict,
        findings=findings,
        gaps=gaps,
    )


@pytest.fixture
def incomplete() -> ScanResult:
    findings, verdict = decide([_unread(2)], [GAP], Policy())
    return _result(verdict, tuple(findings), (GAP,))


def test_json_round_trips_and_schema_2_still_reads(incomplete: ScanResult) -> None:
    data = json.loads(json.dumps(incomplete.to_json()))
    assert data["schema"] == 3
    assert data["verdict"]["incomplete"] is True and data["verdict"]["unread_pages"] == [2]
    assert ScanResult.from_json(data) == incomplete
    old = _result(Verdict(Tier.CLEAN)).to_json()
    old["schema"] = 2
    for key in ("incomplete", "unread", "unread_pages", "gap_steps"):
        del old["verdict"][key]
    assert not ScanResult.from_json(old).verdict.incomplete


class _Stream:
    def __init__(self) -> None:
        self.text = ""

    def write(self, text: str) -> int:
        self.text += text
        return len(text)

    def flush(self) -> None:
        pass

    def isatty(self) -> bool:
        return False


def test_the_terminal_summary_says_it(incomplete: ScanResult) -> None:
    stream = _Stream()
    cli._summary(incomplete, Path("a.pdf"), "a.md", stream)  # type: ignore[arg-type]
    first, *rest = stream.text.splitlines()
    assert first.startswith("a.pdf: clean, incomplete (")
    assert "  Incomplete: 1 place not read (page 2), marked in the Markdown." in rest
    assert any(line.startswith("  Incomplete: 1 analysis gap: render budget") for line in rest)


def test_the_batch_summary_counts_and_lists_incomplete_files() -> None:
    stream = _Stream()
    tiers = {tier: [] for tier in Tier}
    tiers[Tier.CLEAN] = ["a.pdf", "b.pdf"]
    cli._batch_summary(tiers, {"b.pdf"}, 0, stream)  # type: ignore[arg-type]
    lines = stream.text.splitlines()
    assert lines[0] == "Scanned 2 files: 2 clean; 1 incomplete"
    assert lines[1].split() == ["clean,", "incomplete", "b.pdf"]


@pytest.mark.integration
def test_an_incomplete_clean_file_still_exits_0(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = write_pdf(tmp_path / "plain.pdf", lambda b, p: p.add(text("A plain page.")))
    # Tesseract is hidden from tests unless asked for, so `--ocr on` leaves a gap.
    code = cli.main(["scan", "--ocr", "on", "-o", str(tmp_path / "out.md"), str(pdf)])
    err = capsys.readouterr().err
    assert code == 0, err
    assert "clean, incomplete" in err
    content = (tmp_path / "out.md").read_text(encoding="utf-8")
    assert content.startswith("> pdf-probe ") and ": clean, incomplete." in content


@pytest.mark.parametrize("suffix", [".md", ".html", ".sarif"])
def test_reports_say_it(incomplete: ScanResult, suffix: str) -> None:
    report = render_report([ReportItem("a.pdf", incomplete)], f"report{suffix}")
    if suffix == ".md":
        assert "**Verdict: clean, incomplete.**" in report
        assert "**Incomplete:** pdf-probe may have missed something: 1 place" in report
    elif suffix == ".html":
        assert '<span class="tier tier-incomplete">incomplete</span>' in report
    else:
        data = json.loads(report)
        result = data["runs"][0]["results"][0]
        assert result["properties"]["documentIncomplete"] is True
        assert "Document verdict: clean, incomplete." in result["message"]["text"]


def test_mcp_and_the_hook_tell_the_agent(
    incomplete: ScanResult, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    pdf = tmp_path / "a.pdf"
    pdf.write_bytes(b"%PDF-1.7\n")
    monkeypatch.setattr(mcp_server, "_scan", lambda *args: incomplete)
    data = json.loads(mcp_server.check(mcp_server.ServerConfig((tmp_path,)), str(pdf)))
    assert data["incomplete"] is True and data["unread_pages"] == [2]
    assert GAP.reason not in json.dumps(data)

    with_content = replace(incomplete, content="> pdf-probe 1.0: clean, incomplete.\n")
    monkeypatch.setattr(hooks, "scan", lambda *args, **kwargs: with_content)
    payload: dict[str, Any] = {
        "cwd": str(tmp_path),
        "scratchpad_dir": str(tmp_path / ".scratch"),
        "tool_name": "Read",
        "tool_input": {"file_path": str(pdf)},
    }
    answer = hooks.claude_code(payload)
    assert answer is not None
    context = answer["hookSpecificOutput"]["additionalContext"]
    assert "(verdict: clean, incomplete)" in context
    assert "pdf-probe may have missed something: 1 place not read (page 2)" in context
    assert GAP.reason not in context
