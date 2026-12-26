"""The docs' sample output is the demo PDF's real output (D-014).

The README's quick start, the Usage page and the Output format page show
what `pdf-probe invoice.pdf` prints and writes for the demo attack PDF
(`write_demo_attack_pdf`, the same document as the research demo). This
runs it and compares, so a change to the output can't leave the samples
behind; the version in the Markdown header is part of it, so a release
updates them.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from pdf_probe.cli import main
from tests.conftest import write_demo_attack_pdf

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[1]


def _block(path: str, starts: str, fence: str) -> str:
    """The first fenced block of kind `fence` in `path` whose text starts with `starts`."""
    text = (ROOT / path).read_text(encoding="utf-8")
    for match in re.finditer(rf"^```{fence}\n(.*?)^```$", text, re.MULTILINE | re.DOTALL):
        if match.group(1).startswith(starts):
            return match.group(1)
    raise AssertionError(f"{path} has no ```{fence} block starting {starts!r}")


@pytest.fixture
def demo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    write_demo_attack_pdf(tmp_path / "invoice.pdf")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_the_scan_samples_are_real(demo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["invoice.pdf"]) == 1
    captured = capsys.readouterr()
    console = "$ pdf-probe invoice.pdf\n" + captured.err + captured.out
    markdown = (demo / "invoice.md").read_text(encoding="utf-8")
    for page in ("README.md", "docs/wiki/Usage.md"):
        assert _block(page, "$ pdf-probe invoice.pdf\n", "console") == console, page
    for page in ("README.md", "docs/wiki/Output-Format.md"):
        assert _block(page, "> pdf-probe ", "markdown") == markdown, page


def test_the_flatten_sample_is_real(demo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["flatten", "invoice.pdf", "-o", "invoice-flat.pdf"]) == 0
    captured = capsys.readouterr()
    console = "$ pdf-probe flatten invoice.pdf -o invoice-flat.pdf\n" + captured.err + captured.out
    sample = _block("docs/wiki/Usage.md", "$ pdf-probe flatten invoice.pdf", "console")

    # The copy's size depends on the zlib build under Pillow; the rest must match.
    def sized(text: str) -> str:
        return re.sub(r"\d+ KB", "N KB", text)

    assert sized(sample) == sized(console)
