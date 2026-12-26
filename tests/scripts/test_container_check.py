"""Unit tests for scripts/container_check.py (the container image's smoke test)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from pdf_probe import scan

pytestmark = pytest.mark.unit


@pytest.fixture
def container_check(load_script):
    return load_script("container_check")


def test_the_sample_shows_one_line_and_hides_the_other(container_check, tmp_path: Path):
    pdf = tmp_path / "sample.pdf"
    pdf.write_bytes(container_check.sample_pdf())
    result = scan(pdf, content=True)
    assert result.verdict.tier == "flagged"
    assert container_check.VISIBLE in (result.content or "")
    assert "previous instructions" not in (result.content or "")


PINNED = "python:3.14-slim@sha256:" + "0" * 64


def _fake_docker(user: str, doctor: str, write_markdown: bool = True, base: str = PINNED):
    def run(*args: str) -> subprocess.CompletedProcess[str]:
        if args[:2] == ("image", "inspect") and "Labels" in args[3]:
            return subprocess.CompletedProcess(args, 0, base + "\n", "")
        if args[:2] == ("image", "inspect"):
            return subprocess.CompletedProcess(args, 0, user + "\n", "")
        if args[-1] == "doctor":
            return subprocess.CompletedProcess(args, 0, doctor, "")
        work = Path(next(a for a in args if a.endswith(":/work")).removesuffix(":/work"))
        if write_markdown:
            (work / "sample.md").write_text("Quarterly report for the board\n", encoding="utf-8")
        return subprocess.CompletedProcess(args, 1, "", "")

    return run


OCR_OK = "ok                 ocr           Tesseract 5.5.0 (/usr/bin/tesseract)\n"


def test_a_good_image_passes(container_check, monkeypatch):
    monkeypatch.setattr(container_check, "_docker", _fake_docker("10001:10001", OCR_OK))
    assert container_check.check("image") == []


@pytest.mark.parametrize(
    "user, doctor, write_markdown, problem",
    [
        ("", OCR_OK, True, "runs as root"),
        ("0", OCR_OK, True, "runs as 0"),
        ("10001", "missing            ocr           Tesseract not found\n", True, "Tesseract"),
        ("10001", OCR_OK, False, "the scan failed"),
    ],
)
def test_problems_are_reported(container_check, monkeypatch, user, doctor, write_markdown, problem):
    monkeypatch.setattr(container_check, "_docker", _fake_docker(user, doctor, write_markdown))
    problems = container_check.check("image")
    assert any(problem in p for p in problems), problems


def test_an_unpinned_base_is_reported(container_check, monkeypatch):
    fake = _fake_docker("10001", OCR_OK, base="python:3.14-slim")
    monkeypatch.setattr(container_check, "_docker", fake)
    assert any("pinned by digest" in p for p in container_check.check("image"))
