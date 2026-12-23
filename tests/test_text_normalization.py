"""Unit tests for whitespace normalisation of extracted text."""

from __future__ import annotations

import pytest

from pdf_probe.pipeline.stages.text_extraction import TextExtractionStage

pytestmark = pytest.mark.unit

normalize = TextExtractionStage.normalize_text


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("", ""),
        ("plain text", "plain text"),
        ("trailing spaces   \nnext", "trailing spaces\nnext"),
        ("   leading indentation", "leading indentation"),
        ("many     spaces\tand\t\ttabs", "many spaces and tabs"),
        ("one\n\n\n\n\ntwo", "one\n\ntwo"),
        ("para one\n\npara two", "para one\n\npara two"),
        ("\n\n  \n\ntext\n\n \n", "text"),
        ("windows\r\nline\rendings", "windows\nline\nendings"),
        ("blank lines with spaces\n   \n \t \nend", "blank lines with spaces\n\nend"),
        ("form\x0cfeed and\x0bvertical tab", "form feed and vertical tab"),
    ],
)
def test_normalize_text(raw, expected):
    assert normalize(raw) == expected


def test_normalize_text_is_idempotent():
    raw = "  a  b \n\n\n c\t\n"
    assert normalize(normalize(raw)) == normalize(raw)
