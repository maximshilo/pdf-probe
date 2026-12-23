"""Unit tests for command-line parsing and help text."""

from __future__ import annotations

from pathlib import Path

import pytest

from pdf_probe.cli import build_parser, parse_args

pytestmark = pytest.mark.unit


def _help() -> str:
    return " ".join(build_parser().format_help().split())


def test_output_help_states_both_defaults():
    assert "defaults to <pdf>.md, or <pdf>.full.md with --full" in _help()


def test_help_lists_exit_codes():
    text = _help()
    assert "Exit codes: 0 success" in text
    assert "2 usage error" in text
    assert "3 the file couldn't be analysed" in text


@pytest.mark.parametrize(
    ("argv", "suffix"),
    [(["doc.pdf"], ".md"), (["doc.pdf", "--full"], ".full.md")],
)
def test_default_output_path_matches_the_help(tmp_path, argv, suffix):
    argv = [str(tmp_path / argv[0]), *argv[1:]]

    config = parse_args(argv)

    assert config.output_path == Path(tmp_path / f"doc{suffix}").resolve()
