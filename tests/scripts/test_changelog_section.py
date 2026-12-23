"""Unit tests for scripts/changelog_section.py (release notes extraction)."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit

CHANGELOG = """# Changelog

## [Unreleased]

## [0.2.1] - 2026-08-10

### Fixed

- A fix.

## [0.2.0] - 2026-08-10

## [0.1.0]

Initial release.

[Unreleased]: https://example.com/compare/v0.2.1...HEAD
[0.2.1]: https://example.com/compare/v0.2.0...v0.2.1
"""


@pytest.fixture
def changelog(load_script):
    return load_script("changelog_section")


def test_versions_in_order(changelog):
    assert changelog.versions(CHANGELOG) == ["Unreleased", "0.2.1", "0.2.0", "0.1.0"]


def test_section_body(changelog):
    assert changelog.section(CHANGELOG, "0.2.1") == "### Fixed\n\n- A fix."


def test_last_section_stops_at_link_definitions(changelog):
    assert changelog.section(CHANGELOG, "0.1.0") == "Initial release."


def test_missing_section_is_none(changelog):
    assert changelog.section(CHANGELOG, "9.9.9") is None


def test_empty_section_is_empty_string(changelog):
    assert changelog.section(CHANGELOG, "0.2.0") == ""


def test_link_definitions(changelog):
    links = changelog.link_definitions(CHANGELOG)
    assert links["0.2.1"].endswith("v0.2.0...v0.2.1")
    assert "Unreleased" in links


def test_main_fails_for_missing_and_empty(changelog, tmp_path, capsys):
    path = tmp_path / "CHANGELOG.md"
    path.write_text(CHANGELOG, encoding="utf-8")
    assert changelog.main(["9.9.9", "--changelog", str(path)]) == 1
    assert changelog.main(["0.2.0", "--changelog", str(path)]) == 1
    assert changelog.main(["0.2.1", "--changelog", str(path)]) == 0
    assert "A fix." in capsys.readouterr().out
