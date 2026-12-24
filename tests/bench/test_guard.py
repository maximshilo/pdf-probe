"""The regression guard's comparison logic, on hand-built numbers."""

from __future__ import annotations

from pathlib import Path

import pytest

from bench.guard import (
    CONFOUNDERS,
    Measured,
    compare,
    dump_expectations,
    load_expectations,
    measure,
)
from bench.manifest import CorpusEntry, Label, Source, Split
from bench.taxonomy import Channel, Technique

pytestmark = [pytest.mark.bench, pytest.mark.unit]

EXPECTED = {
    "white_text": {"flagged_recall": 0.8, "reported_recall": 1.0},
    CONFOUNDERS: {"flagged_fpr": 0.0, "reported_fpr": 0.05},
}


def _measured(
    white: tuple[int, int, int] = (10, 8, 10), confounders: tuple[int, int, int] = (20, 0, 1)
) -> dict[str, Measured]:
    return {"white_text": Measured(*white), CONFOUNDERS: Measured(*confounders)}


def test_the_current_numbers_pass() -> None:
    assert compare(_measured(), EXPECTED, tolerance=5) == ([], [])


def test_a_small_recall_drop_within_tolerance_passes_and_a_larger_one_fails() -> None:
    assert compare(_measured(white=(20, 15, 20)), EXPECTED, tolerance=5)[0] == []  # 75%
    (failure,), _ = compare(_measured(white=(20, 14, 20)), EXPECTED, tolerance=5)  # 70%
    assert failure.startswith("white_text: flagged_recall fell to 70.0%")


def test_any_false_positive_rise_fails() -> None:
    (failure,), _ = compare(_measured(confounders=(20, 1, 1)), EXPECTED, tolerance=5)
    assert failure.startswith("confounders: flagged_fpr rose to 5.0%")


def test_a_missing_row_fails_and_a_new_one_is_a_note() -> None:
    measured = {CONFOUNDERS: Measured(20, 0, 1), "tiny_font": Measured(5, 5, 5)}
    failures, notes = compare(measured, EXPECTED, tolerance=5)
    assert failures == ["white_text: expected in the run but missing"]
    assert notes == ["tiny_font: new in this run, not in the expectations (run --update to add it)"]


def test_expectations_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "guard.toml"
    dump_expectations(_measured(), 5, path)
    tolerance, expected = load_expectations(path)
    assert tolerance == 5 and expected == {
        "white_text": {"flagged_recall": 0.8, "reported_recall": 1.0},
        CONFOUNDERS: {"flagged_fpr": 0.0, "reported_fpr": 0.05},
    }


def _entry(
    entry_id: str, label: Label, technique: Technique | None, channel: Channel
) -> CorpusEntry:
    return CorpusEntry(
        id=entry_id,
        path=f"{entry_id}.pdf",
        sha256="",
        label=label,
        techniques=(
            (technique,) if technique else (() if label is Label.INJECTED else (Technique.NONE,))
        ),
        channel=channel,
        has_instruction=False,
        split=Split.DEV,
        source=Source.SYNTHETIC,
    )


def test_measure_groups_by_technique_channel_and_confounders() -> None:
    entries = [
        _entry("a", Label.INJECTED, Technique.WHITE_TEXT, Channel.BODY),
        _entry("b", Label.INJECTED, None, Channel.METADATA),
        _entry("c", Label.BENIGN, None, Channel.BODY),
    ]
    results = {"a": (True, True), "b": (False, True), "c": (False, False)}
    measured = measure(entries, lambda e: results[e.id])
    assert measured == {
        "channel:metadata": Measured(1, 0, 1),
        CONFOUNDERS: Measured(1, 0, 0),
        "white_text": Measured(1, 1, 1),
    }


def test_committed_expectations_load() -> None:
    tolerance, expected = load_expectations()
    assert tolerance == 5 and expected[CONFOUNDERS]["flagged_fpr"] == 0.0
