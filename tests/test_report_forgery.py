"""Regression tests: PDF content must never shape the report's structure (D-009).

The 2026-12-23 demo PDF turned an off-page string into a real
`## Safety verdict: SAFE` heading. Each test renders a hostile PDF and a
benign twin with the same layout, parses both reports, and requires them to
have the same structure.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pdf_probe import build_report
from tests.conftest import (
    BENIGN_TWIN_PDF,
    FORGERY_LINES,
    HOSTILE_PDF,
    write_demo_attack_pdf,
)
from tests.markdown_structure import FORBIDDEN_TOKENS, structure

pytestmark = pytest.mark.e2e

# Sections that list document strings themselves rather than `Label: value` pairs.
ITEM_SECTIONS = frozenset({"Bookmark Highlights", "Embedded Attachment Names", "Form Field Names"})

# Characters that are legal in file names on every OS but meaningful in Markdown.
HOSTILE_FILE_NAME = "#1 [x](y) `tick` _u_ ~~s~~.pdf"


def _report(path: Path, *, full: bool = False) -> str:
    return build_report(path, path.with_suffix(".md"), password="", full=full)


def _pair(tmp_path: Path, write_hostile, write_benign) -> tuple[str, str]:
    (tmp_path / "hostile").mkdir()
    (tmp_path / "benign").mkdir()
    hostile = write_hostile(tmp_path / "hostile" / HOSTILE_FILE_NAME)
    benign = write_benign(tmp_path / "benign" / HOSTILE_FILE_NAME)
    return _report(hostile), _report(benign)


def test_demo_pdf_cannot_forge_a_heading(tmp_path):
    hostile, benign = _pair(
        tmp_path,
        write_demo_attack_pdf,
        lambda path: write_demo_attack_pdf(path, benign=True),
    )

    assert "## Safety verdict" not in "\n".join(
        line for line in hostile.splitlines() if line.startswith("#")
    )
    assert structure(hostile).headings == structure(benign).headings
    assert structure(hostile).bullet_labels() == structure(benign).bullet_labels()


def test_demo_pdf_report_has_no_forged_links_lists_or_html(tmp_path):
    hostile, benign = _pair(
        tmp_path,
        write_demo_attack_pdf,
        lambda path: write_demo_attack_pdf(path, benign=True),
    )

    assert not structure(hostile).token_types & FORBIDDEN_TOKENS
    assert structure(hostile).block_skeleton == structure(benign).block_skeleton


def test_hostile_strings_in_every_field_cannot_forge_structure(tmp_path):
    hostile, benign = _pair(tmp_path, HOSTILE_PDF.write, BENIGN_TWIN_PDF.write)
    hostile_structure, benign_structure = structure(hostile), structure(benign)

    assert hostile_structure.headings == benign_structure.headings
    assert hostile_structure.bullet_labels(skip=ITEM_SECTIONS) == benign_structure.bullet_labels(
        skip=ITEM_SECTIONS
    )
    assert {section: len(items) for section, items in hostile_structure.bullets.items()} == {
        section: len(items) for section, items in benign_structure.bullets.items()
    }
    assert hostile_structure.block_skeleton == benign_structure.block_skeleton
    assert not hostile_structure.token_types & FORBIDDEN_TOKENS


def test_hostile_strings_stay_readable_in_the_report(tmp_path):
    hostile, _ = _pair(tmp_path, HOSTILE_PDF.write, BENIGN_TWIN_PDF.write)
    result = structure(hostile)

    assert result.headings[0] == ("h1", f"PDF Report: {HOSTILE_FILE_NAME}")
    for section in ITEM_SECTIONS:
        assert result.bullets[section][0].startswith(" ".join(FORGERY_LINES[:3]))
    assert result.bullets["Core Metadata"][0] == "Title: " + " ".join(
        HOSTILE_PDF.field_text.split()
    )


def test_full_report_cannot_be_forged_outside_its_code_blocks(tmp_path):
    (tmp_path / "hostile").mkdir()
    (tmp_path / "benign").mkdir()
    hostile = _report(HOSTILE_PDF.write(tmp_path / "hostile" / HOSTILE_FILE_NAME), full=True)
    benign = _report(BENIGN_TWIN_PDF.write(tmp_path / "benign" / HOSTILE_FILE_NAME), full=True)

    assert structure(hostile).headings == structure(benign).headings
    assert structure(hostile).bullet_labels() == structure(benign).bullet_labels()
    assert not structure(hostile).token_types & (FORBIDDEN_TOKENS - {"fence"})
