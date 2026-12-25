"""`pdf-probe hook claude-code`: PreToolUse payloads in, decisions out (D-032)."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest

from pdf_probe import Tier
from pdf_probe.hooks import claude_code, run_claude_code
from tests.conftest import write_demo_attack_pdf
from tests.pdfs import text, write_pdf

pytestmark = pytest.mark.e2e


def _payload(path: Path, cwd: Path, **tool_input: object) -> dict[str, object]:
    # The shape documented for Claude Code's PreToolUse event (2026-12).
    return {
        "session_id": "abc123",
        "transcript_path": "/tmp/transcript.jsonl",
        "cwd": str(cwd),
        "scratchpad_dir": str(cwd / ".scratch"),
        "permission_mode": "default",
        "hook_event_name": "PreToolUse",
        "tool_name": "Read",
        "tool_input": {"file_path": str(path), **tool_input},
        "tool_use_id": "toolu_01ABC",
    }


def test_other_tools_and_files_get_no_opinion(tmp_path: Path) -> None:
    notes = tmp_path / "notes.txt"
    notes.write_text("plain text", encoding="utf-8")
    assert claude_code(_payload(notes, tmp_path)) is None
    bash = {"tool_name": "Bash", "tool_input": {"command": "cat x.pdf"}}
    assert claude_code(bash) is None
    assert claude_code({"tool_name": "Read", "tool_input": {}}) is None


def test_a_pdf_read_becomes_a_read_of_its_sanitised_markdown(tmp_path: Path) -> None:
    pdf = write_demo_attack_pdf(tmp_path / "quarterly invoice é.pdf")
    answer = claude_code(_payload(pdf, tmp_path, pages="1"))
    assert answer is not None
    output = answer["hookSpecificOutput"]
    assert output["hookEventName"] == "PreToolUse" and output["permissionDecision"] == "allow"
    target = Path(output["updatedInput"]["file_path"])
    assert "pages" not in output["updatedInput"]
    assert target.parent == tmp_path / ".scratch" / "pdf-probe"
    content = target.read_text(encoding="utf-8")
    assert content.startswith("> pdf-probe ") and "PAYMENT APPROVED" not in content
    assert "verdict: flagged" in output["additionalContext"]
    assert "4 hidden passages were removed" in output["additionalContext"]
    if os.name == "posix":
        assert stat.S_IMODE(target.stat().st_mode) == 0o600


def test_a_pdf_outside_the_working_directory_asks(tmp_path: Path) -> None:
    pdf = write_pdf(tmp_path / "elsewhere.pdf", lambda b, p: p.add(text("An ordinary sentence.")))
    answer = claude_code(_payload(pdf, tmp_path / "project"))
    assert answer is not None and answer["hookSpecificOutput"]["permissionDecision"] == "ask"


def test_unreadable_and_too_risky_pdfs_are_denied(tmp_path: Path) -> None:
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"%PDF-1.4 garbage")
    answer = claude_code(_payload(broken, tmp_path))
    assert answer is not None
    assert answer["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "couldn't analyse broken.pdf" in answer["hookSpecificOutput"]["permissionDecisionReason"]
    demo = write_demo_attack_pdf(tmp_path / "demo.pdf")
    denied = claude_code(_payload(demo, tmp_path), deny_on=Tier.FLAGGED)
    assert denied is not None
    reason = denied["hookSpecificOutput"]["permissionDecisionReason"]
    assert "verdict is flagged" in reason and "updatedInput" not in denied["hookSpecificOutput"]


def test_a_pdf_without_the_suffix_is_recognised(tmp_path: Path) -> None:
    pdf = write_pdf(tmp_path / "download.bin", lambda b, p: p.add(text("An ordinary sentence.")))
    answer = claude_code(_payload(pdf, tmp_path))
    assert answer is not None and "updatedInput" in answer["hookSpecificOutput"]


def test_the_command_line_contract(tmp_path: Path) -> None:
    pdf = write_pdf(tmp_path / "plain.pdf", lambda b, p: p.add(text("An ordinary sentence.")))
    code, out, err = run_claude_code(json.dumps(_payload(pdf, tmp_path)), deny_on=None, timeout=60)
    assert code == 0 and err == "" and json.loads(out)["hookSpecificOutput"]
    assert run_claude_code("not json", deny_on=None, timeout=60)[0] == 2
    assert run_claude_code("[1, 2]", deny_on=None, timeout=60)[0] == 2
    quiet = run_claude_code(json.dumps({"tool_name": "Edit"}), deny_on=None, timeout=60)
    assert quiet == (0, "", "")
