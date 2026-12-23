"""The version is defined once, in pyproject.toml (D-015)."""

from __future__ import annotations

import tomllib
from importlib.metadata import version
from pathlib import Path

import pytest

import pdf_probe

pytestmark = pytest.mark.unit


def test_version_comes_from_the_installed_metadata():
    assert pdf_probe.__version__ == version("pdf-probe")


def test_installed_metadata_matches_pyproject():
    pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
    declared = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["version"]
    assert version("pdf-probe") == declared
