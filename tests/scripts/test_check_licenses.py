"""Unit tests for scripts/check_licenses.py (the D-003 dependency-licence gate)."""

from __future__ import annotations

from email.message import Message

import pytest

pytestmark = pytest.mark.unit

ALLOWED = {"Apache-2.0", "MIT", "BSD-3-Clause", "MPL-2.0"}


def make_metadata(**fields) -> Message:
    message = Message()
    for key, value in fields.items():
        header = key.replace("_", "-")
        for item in value if isinstance(value, list) else [value]:
            message[header] = item
    return message


@pytest.fixture
def gate(load_script):
    return load_script("check_licenses")


@pytest.mark.parametrize(
    "expression, expected",
    [
        ("MIT", True),
        ("Apache-2.0 OR BSD-2-Clause", True),
        ("(GPL-3.0-only OR MIT)", True),
        ("MIT AND BSD-3-Clause", True),
        ("MIT AND GPL-3.0-only", False),
        ("GPL-3.0-or-later", False),
        ("AGPL-3.0-only", False),
        ("Apache-2.0 WITH LLVM-exception", True),
    ],
)
def test_expression_allowed(gate, expression, expected):
    assert gate.expression_allowed(expression, ALLOWED) is expected


def test_resolve_prefers_license_expression(gate):
    meta = make_metadata(
        License_Expression="BSD-3-Clause",
        Classifier="License :: OSI Approved :: MIT License",
    )
    assert gate.resolve_licence(meta) == "BSD-3-Clause"


def test_resolve_falls_back_to_classifier_then_freeform(gate):
    assert (
        gate.resolve_licence(make_metadata(Classifier="License :: OSI Approved :: MIT License"))
        == "MIT"
    )
    assert gate.resolve_licence(make_metadata(License="BSD License")) == "BSD-3-Clause"


def test_gpl_dependency_fails(gate):
    meta = make_metadata(
        Classifier="License :: OSI Approved :: GNU General Public License v3 (GPLv3)"
    )
    verdict = gate.evaluate("evil-lib", meta, ALLOWED, {})
    assert not verdict.allowed
    assert verdict.licence == "GPL-3.0-only"


def test_unknown_licence_fails_closed(gate):
    verdict = gate.evaluate("mystery", make_metadata(License="Custom licence v1"), ALLOWED, {})
    assert not verdict.allowed
    assert "could not be determined" in verdict.reason


def test_exception_allows_with_justification(gate):
    meta = make_metadata(License_Expression="LGPL-3.0-only")
    verdict = gate.evaluate(
        "Some_Lib", meta, ALLOWED, {"some-lib": "dynamically linked, unmodified"}
    )
    assert verdict.allowed
    assert "exception" in verdict.reason
