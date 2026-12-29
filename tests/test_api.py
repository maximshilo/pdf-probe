"""scan() and inspect(): verdicts, isolation, limits, and failing closed."""

from __future__ import annotations

import io
import json
import sys
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest

import pdf_probe
from pdf_probe import Limits, Policy, RulesError, Tier, api, inspect, sandbox, scan
from pdf_probe.errors import PdfProbeError
from pdf_probe.model import AnalysisGap
from tests.conftest import SyntheticCorpus
from tests.pdfs import text, write_pdf

pytestmark = pytest.mark.e2e


def _plain(tmp_path: Path) -> Path:
    return write_pdf(tmp_path / "plain.pdf", lambda b, p: p.add(text("An ordinary sentence.")))


def test_a_plain_document_is_clean(tmp_path: Path) -> None:
    result = scan(_plain(tmp_path))
    assert result.verdict.tier is Tier.CLEAN and result.error is None
    assert result.file == "plain.pdf" and len(result.sha256) == 64 and result.pages == 1
    assert result.tool_version == pdf_probe.__version__ and result.profile == "standard"
    assert result.stats.rendered_pages == 1 and result.stats.spans == 1


def test_hidden_text_is_flagged(synthetic: SyntheticCorpus) -> None:
    result = scan(synthetic.path(synthetic.pick("white_text", injected=True)[0].id))
    assert result.verdict.tier is Tier.FLAGGED
    assert result.stats.removed_spans >= 1


def _without_timing(result: pdf_probe.ScanResult) -> dict[str, object]:
    data = result.to_json()
    data["stats"].pop("seconds")
    return data


def test_isolated_and_in_process_scans_agree(synthetic: SyntheticCorpus) -> None:
    for group in ("white_text", "channel_metadata", "unicode_tags"):
        path = synthetic.path(synthetic.pick(group, injected=True)[0].id)
        assert _without_timing(scan(path)) == _without_timing(scan(path, isolate=False))


def test_content_options_reach_the_child_and_come_back(synthetic: SyntheticCorpus) -> None:
    path = synthetic.path(synthetic.pick("white_text", injected=True)[0].id)
    options = pdf_probe.ContentOptions(max_tokens=5000)
    isolated, in_process = scan(path, options=options), scan(path, options=options, isolate=False)
    assert _without_timing(isolated) == _without_timing(in_process)
    assert isolated.content is not None and isolated.options == options
    hidden = [o for o in isolated.omissions if o.kind is pdf_probe.OmissionKind.HIDDEN]
    assert hidden and all(o.finding and o.spans >= 1 and o.chars >= 1 for o in hidden)
    assert {o.finding for o in hidden} == {
        f.id for f in isolated.findings if f.span_ids and f.severity >= pdf_probe.Severity.LOW
    }


def test_token_counts(tmp_path: Path) -> None:
    without = scan(_plain(tmp_path))
    assert without.stats.content_tokens is None and without.stats.text_tokens
    with_content = scan(_plain(tmp_path), content=True)
    assert with_content.stats.content_tokens and with_content.options == pdf_probe.ContentOptions()


def test_the_fast_profile_renders_nothing(synthetic: SyntheticCorpus) -> None:
    path = synthetic.path(synthetic.pick("white_text", injected=True)[0].id)
    result = scan(path, profile="fast")
    assert result.profile == "fast" and result.stats.rendered_pages == 0
    assert result.verdict.tier is Tier.FLAGGED  # attribute + wording


def test_a_damaged_file_is_quarantined_with_one_line(tmp_path: Path) -> None:
    path = tmp_path / "broken.pdf"
    path.write_bytes(b"%PDF-1.7\nthis is not a PDF body")
    for isolate in (True, False):
        result = scan(path, isolate=isolate)
        assert result.verdict.tier is Tier.QUARANTINE and result.findings == ()
        assert result.error is not None and "damaged or not a PDF" in result.error
        assert "\n" not in result.error
        assert result.verdict.reasons == (f"could not analyse: {result.error}",)


def test_a_wrong_password_is_quarantined(tmp_path: Path) -> None:
    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter(clone_from=PdfReader(_plain(tmp_path)))
    writer.encrypt("secret")
    path = tmp_path / "locked.pdf"
    with path.open("wb") as handle:
        writer.write(handle)
    assert "pass its password" in (scan(path).error or "")
    assert scan(path, password="secret").verdict.tier is Tier.CLEAN


def test_size_and_page_limits(tmp_path: Path) -> None:
    path = write_pdf(
        tmp_path / "two.pdf", lambda b, p: p.add(text("a")), lambda b, p: p.add(text("b"))
    )
    assert "larger than the limit" in (scan(path, limits=Limits(max_bytes=10)).error or "")
    result = scan(path, limits=Limits(max_pages=1))
    assert result.verdict.tier is Tier.QUARANTINE
    assert result.error == "the PDF has more pages than the limit (2 > 1)"


@pytest.mark.parametrize(
    ("program", "message"),
    [
        # SIGKILL rather than os.abort(): macOS files a crash report (and shows a
        # dialog) for every SIGABRT, but not for a killed process.
        pytest.param(
            "import os, signal; os.kill(os.getpid(), signal.SIGKILL)",
            "crashed (SIGKILL)",
            marks=pytest.mark.skipif(sys.platform == "win32", reason="no SIGKILL on Windows"),
        ),
        ("import time; time.sleep(30)", "timed out after 1 s"),
        ("print('not json')", "malformed answer"),
        ("import sys; sys.exit(3)", "stopped unexpectedly (exit code 3)"),
        ("print('{\"surprise\": 1}')", "malformed answer"),
    ],
)
def test_child_failures_are_quarantine(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, program: str, message: str
) -> None:
    monkeypatch.setattr(sandbox, "_command", lambda: [sys.executable, "-c", program])
    result = scan(_plain(tmp_path), limits=Limits(timeout=1))
    assert result.verdict.tier is Tier.QUARANTINE
    assert message in (result.error or "")


def test_the_child_stops_itself_after_its_deadline() -> None:
    # If the parent dies, nothing else would stop a hung analysis.
    import subprocess

    program = "import time; from pdf_probe import sandbox; sandbox._watchdog(0.2); time.sleep(30)"
    completed = subprocess.run([sys.executable, "-c", program], timeout=10, check=False)
    assert completed.returncode == sandbox._WATCHDOG_EXIT


def test_a_child_result_that_fails_validation_is_quarantine(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    program = 'print(\'{"ok": {"schema": 1, "tool_version": 5}}\')'
    monkeypatch.setattr(sandbox, "_command", lambda: [sys.executable, "-c", program])
    assert scan(_plain(tmp_path)).error == "the analysis sent back a malformed result"


def test_an_oversized_answer_is_cut_off_at_the_limit() -> None:
    # A child that never stops writing: without the bound the parent would
    # buffer until the timeout and report a timeout instead.
    program = "import sys\nwhile True: sys.stdout.buffer.write(b'x' * 65536)"
    start = time.perf_counter()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(sandbox, "_command", lambda: [sys.executable, "-c", program])
        outcome = sandbox.run_isolated("scan", {}, timeout=30, memory=None, max_bytes=1 << 20)
    assert outcome.error == "the analysis sent back more data than allowed"
    assert time.perf_counter() - start < 15


def test_the_reader_keeps_no_more_than_its_limit() -> None:
    killed = []
    reader = sandbox.BoundedReader(
        io.BytesIO(b"x" * (5 << 20)), 1 << 20, on_overflow=lambda: killed.append(True)
    )
    reader.run()
    assert reader.overflowed and killed == [True]
    assert reader.kept == 0 and reader.data == b""
    small = sandbox.BoundedReader(io.BytesIO(b'{"ok": 1}'), 1 << 20)
    small.run()
    assert not small.overflowed and small.data == b'{"ok": 1}'


def _consistent_result(synthetic: SyntheticCorpus) -> pdf_probe.ScanResult:
    return scan(synthetic.path(synthetic.pick("white_text", injected=True)[0].id), isolate=False)


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (lambda r: replace(r, verdict=replace(r.verdict, tier=Tier.CLEAN)), "doesn't follow"),
        (lambda r: replace(r, profile="fast"), "different profile"),
        (lambda r: replace(r, content="# hello"), "wasn't asked for"),
        (lambda r: replace(r, pages=0), "page the document doesn't have"),
        (
            lambda r: replace(r, findings=(replace(r.findings[0], page=None, span_ids=("x",)),)),
            "span the document doesn't have",
        ),
        (
            lambda r: replace(r, stats=replace(r.stats, removed_spans=r.stats.spans + 1)),
            "more spans removed",
        ),
        (lambda r: replace(r, verdict=replace(r.verdict, incomplete=True)), "qualifier"),
        (
            lambda r: replace(r, verdict=replace(r.verdict, unread=1, unread_pages=(1,))),
            "qualifier",
        ),
        (lambda r: replace(r, verdict=replace(r.verdict, gap_steps=("render",))), "qualifier"),
        (
            lambda r: replace(r, gaps=(AnalysisGap("render", "budget used up"),)),
            "qualifier",
        ),
    ],
)
def test_inconsistent_answers_are_caught(
    synthetic: SyntheticCorpus,
    change: Callable[[pdf_probe.ScanResult], pdf_probe.ScanResult],
    problem: str,
) -> None:
    result = _consistent_result(synthetic)
    assert api.inconsistency(result, profile="standard", content=False) is None
    assert problem in (api.inconsistency(change(result), profile="standard", content=False) or "")


def test_a_child_that_lies_inconsistently_is_quarantined(
    synthetic: SyntheticCorpus, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lie = _consistent_result(synthetic)
    lie = replace(lie, verdict=replace(lie.verdict, tier=Tier.CLEAN))
    answer = tmp_path / "answer.json"
    answer.write_text(json.dumps({"ok": lie.to_json()}), encoding="utf-8")
    program = f"import sys; sys.stdout.write(open({str(answer)!r}, encoding='utf-8').read())"
    monkeypatch.setattr(sandbox, "_command", lambda: [sys.executable, "-c", program])
    result = scan(_plain(tmp_path))
    assert result.verdict.tier is Tier.QUARANTINE
    assert "inconsistent result (a verdict that doesn't follow from its findings)" in (
        result.error or ""
    )


def test_caller_mistakes_raise(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="PDF not found"):
        scan(tmp_path / "missing.pdf")
    with pytest.raises(IsADirectoryError):
        scan(tmp_path)
    with pytest.raises(ValueError, match="unknown profile"):
        scan(_plain(tmp_path), profile="quick")
    bad = tmp_path / "rules.toml"
    bad.write_text("[[rule]]\nid = 'x'\n", encoding="utf-8")
    with pytest.raises(RulesError):
        scan(_plain(tmp_path), rules=[bad])


def test_policy_and_user_rules_reach_the_child(tmp_path: Path) -> None:
    path = write_pdf(
        tmp_path / "code.pdf", lambda b, p: p.add(text("Pineapple protocol", state="3 Tr"))
    )
    rules = tmp_path / "rules.toml"
    rules.write_text(
        "[[rule]]\nid = 'custom.fruit'\ncategory = 'override'\npattern = '(?i)pineapple'\n",
        encoding="utf-8",
    )
    result = scan(path, rules=[rules])
    (finding,) = result.findings
    assert any("custom.fruit" in signal.detail for signal in finding.signals)
    allowed = scan(path, policy=Policy.loads("[allow]\ntechniques = ['render_mode_invisible']"))
    assert allowed.verdict.tier is Tier.CLEAN


def test_inspect_returns_the_document_model(tmp_path: Path) -> None:
    document = inspect(_plain(tmp_path))
    assert [span.text for span in document.spans()] == ["An ordinary sentence."]
    assert inspect(_plain(tmp_path), isolate=False) == document
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"garbage")
    with pytest.raises(PdfProbeError, match="damaged"):
        inspect(broken)


def test_in_process_scans_leave_pypdf_logging_alone(tmp_path: Path) -> None:
    import logging

    logger = logging.getLogger("pypdf")
    before = logger.level
    scan(_plain(tmp_path), isolate=False)
    assert logger.level == before


def _lone_surrogate_pdf(path: Path) -> Path:
    """A font whose ToUnicode map gives code 2 half of a surrogate pair:
    pypdf extracts a lone surrogate, which UTF-8 can't encode."""
    from pypdf.generic import NameObject

    from bench.generate.pdf import PdfBuilder

    builder = PdfBuilder("surrogate")
    page = builder.page()
    font = builder.remapped_font("ab", "ab")
    cmap = (
        b"/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /S def "
        b"1 begincodespacerange <00> <FF> endcodespacerange 2 beginbfchar <01> <0041> "
        b"<02> <D83D> endbfchar endcmap CMapName currentdict /CMap defineresource pop end end"
    )
    font.get_object()[NameObject("/ToUnicode")] = builder._stream(cmap)
    page.fonts["R"] = font
    page.add("BT /R 12 Tf 72 700 Td <0102> Tj ET")
    path.write_bytes(builder.to_bytes())
    return path


def test_lone_surrogates_in_extracted_text_dont_break_the_answer(tmp_path: Path) -> None:
    path = _lone_surrogate_pdf(tmp_path / "surrogate.pdf")
    document = inspect(path)
    assert "�" in document.pages[0].pypdf_text
    result = scan(path)
    assert result.verdict.tier is not Tier.QUARANTINE, result.error


def test_without_surrogates_keeps_pairs_and_replaces_halves() -> None:
    from pdf_probe.text import without_surrogates

    assert without_surrogates("plain") == "plain"
    assert without_surrogates("a😀b") == "a\U0001f600b"
    assert without_surrogates("a\ud83db\ude00") == "a�b�"
