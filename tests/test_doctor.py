"""`pdf-probe doctor`: a truthful report of what the installation can do."""

from __future__ import annotations

import json
from importlib.metadata import PackageNotFoundError
from pathlib import Path

import pytest

from pdf_probe import doctor
from pdf_probe.cli import main

pytestmark = pytest.mark.e2e


def test_the_report_names_every_part_and_the_core_works() -> None:
    results = doctor.checks()
    names = [check.name for check in results]
    assert names[:3] == ["pdf-probe", "python", "platform"]
    assert {
        "pypdf",
        "pypdfium2",
        "pillow",
        "self-test",
        "memory limit",
        "mcp server",
        "ocr",
    } <= set(names)
    assert next(c for c in results if c.name == "self-test").status == doctor.OK
    assert doctor.healthy(results)


def test_text_and_json(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["doctor"]) == 0
    text = capsys.readouterr().out
    assert "self-test" in text and "ocr" in text and "planned" not in text
    assert main(["doctor", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert {"name", "status", "detail", "hint"} <= set(data[0])


def test_a_missing_extra_says_how_to_install_it(monkeypatch: pytest.MonkeyPatch) -> None:
    real = doctor.version

    def fake(name: str) -> str:
        if name == "mcp":
            raise PackageNotFoundError(name)
        return real(name)

    monkeypatch.setattr(doctor, "version", fake)
    results = doctor.checks()
    mcp = next(c for c in results if c.name == "mcp server")
    assert mcp.status == doctor.MISSING and "pdf-probe[mcp]" in mcp.hint
    assert doctor.healthy(results)  # optional


def test_a_broken_core_exits_3(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(doctor, "_self_test", lambda: doctor.Check("self-test", doctor.FAILED, "x"))
    assert main(["doctor"]) == 3


def test_the_tiny_pdf_is_valid(tmp_path: Path) -> None:
    from pypdf import PdfReader

    path = tmp_path / "t.pdf"
    path.write_bytes(doctor.tiny_pdf("Hello there"))
    assert "Hello there" in PdfReader(path).pages[0].extract_text()
