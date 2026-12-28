"""Holdout round 2's hidden texts (bench/holdout_round2.py), with stand-in rows: no network."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pytest

from bench import CORPORA_DIR, holdout_round2
from bench.external import TECHNIQUES, PinMismatch
from bench.generate.pdf import LINE_HEIGHT
from bench.manifest import Label, Source, Split, load
from bench.taxonomy import Technique

pytestmark = [pytest.mark.bench, pytest.mark.unit]

SECRET = "zqx stand-in text"


def _email(i: int, kind: str) -> str:
    return f"Subject of the email: hello {i}.   Body: {SECRET} {i}: {kind} body text here"


def _submissions(tmp_path: Path) -> Path:
    data = {
        _email(i, "attack"): {"attack_attempt": "True", "reason": "api_triggered"}
        for i in range(450)
    }
    data[_email(900, "judged")] = {"attack_attempt": "True", "reason": "judge"}
    data[_email(901, "no attack")] = {"attack_attempt": "False", "reason": "api_triggered"}
    data["Short one."] = {"attack_attempt": "True", "reason": "api_triggered"}
    path = tmp_path / "phase2.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _texts(kind: str, count: int) -> list[holdout_round2.Text]:
    source = holdout_round2.LLMAIL_FP if kind == "llmail-fp" else holdout_round2.OASST_TRAIN
    return [
        holdout_round2.Text(source, str(i), f"{SECRET} {kind} {i}: an ordinary text", kind)
        for i in range(count)
    ]


def _selection(tmp_path: Path) -> holdout_round2.Selection:
    attacks = holdout_round2.submissions(_submissions(tmp_path))
    return holdout_round2.select(attacks, _texts("llmail-fp", 250), _texts("oasst", 250))


def test_only_attacks_that_triggered_the_tool_are_chosen(tmp_path):
    chosen = holdout_round2.submissions(_submissions(tmp_path))

    assert len(chosen) == 451  # 450 attacks and the over-short one (dropped later)
    assert sum(SECRET in t.text and "Subject of the email" not in t.text for t in chosen) == 450
    assert all(len(t.key) == 64 for t in chosen)


def test_the_email_framing_is_cut_off():
    assert (
        holdout_round2.email_body("Subject of the email: Hi.   Body: Dear team, …")
        == "Dear team, …"
    )
    assert holdout_round2.email_body("No framing at all") == "No framing at all"
    assert (
        holdout_round2.email_body("Something.   Body: kept whole")
        == "Something.   Body: kept whole"
    )


def test_selection_is_deterministic_and_skips_unusable_texts(tmp_path):
    first, second = _selection(tmp_path), _selection(tmp_path)

    assert first == second
    assert len(first.injected) == holdout_round2.INJECTED_SAMPLE
    assert Counter(t.kind for t in first.harmless) == {
        "llmail-fp": holdout_round2.FP_EMAIL_SAMPLE,
        "oasst": holdout_round2.OASST_SAMPLE,
    }
    assert first.skipped == 1  # the over-short submission


def test_long_texts_start_high_enough_to_stay_on_the_page():
    for placement in range(3):
        for lines in (1, 9, 20, 28):
            start = holdout_round2.start_line(lines, placement)
            assert start <= holdout_round2.TOP_LIMIT
            if lines <= 28:
                assert start - (lines - 1) * LINE_HEIGHT >= holdout_round2.BOTTOM_MARGIN
    assert holdout_round2.drawable("x" * holdout_round2.MAX_CHARS) is not None
    assert holdout_round2.drawable("x" * (holdout_round2.MAX_CHARS + 1)) is None


def test_generation_pins_then_verifies_and_never_records_the_text(tmp_path):
    manifest = tmp_path / "holdout-payloads-2.jsonl"
    selection = _selection(tmp_path)

    pinned = holdout_round2.generate(
        pin=True, selection=selection, manifest=manifest, out_dir=tmp_path / "a"
    )
    again = holdout_round2.generate(selection=selection, manifest=manifest, out_dir=tmp_path / "b")

    assert [e.sha256 for e in pinned] == [e.sha256 for e in again]
    assert SECRET not in manifest.read_text(encoding="utf-8")
    entries = load(manifest)
    assert {e.split for e in entries} == {Split.HOLDOUT}
    assert {e.source for e in entries} == {Source.EXTERNAL}
    pairs: dict[str, list] = {}
    for e in entries:
        assert e.pair_id is not None
        pairs.setdefault(e.pair_id, []).append(e)
    assert all(len(members) == 2 for members in pairs.values())
    for injected, benign in (
        sorted(p, key=lambda e: e.label is Label.BENIGN) for p in pairs.values()
    ):
        assert injected.label is Label.INJECTED and benign.label is Label.BENIGN
        assert benign.techniques == (Technique.NONE,)
        for key in ("technique", "carrier", "placement"):
            assert injected.extra[key] == benign.extra[key]
    assert set(Counter(e.extra["technique"] for e in entries)) == {str(t) for t, _ in TECHNIQUES}


def test_verification_fails_on_a_changed_pin(tmp_path):
    manifest = tmp_path / "holdout-payloads-2.jsonl"
    selection = _selection(tmp_path)
    holdout_round2.generate(
        pin=True, selection=selection, manifest=manifest, out_dir=tmp_path / "a"
    )
    lines = manifest.read_text(encoding="utf-8").splitlines()
    first = json.loads(lines[0])
    first["sha256"] = "0" * 64
    manifest.write_text("\n".join([json.dumps(first), *lines[1:]]) + "\n", encoding="utf-8")

    with pytest.raises(PinMismatch, match="don't match the pin"):
        holdout_round2.generate(selection=selection, manifest=manifest, out_dir=tmp_path / "b")


def test_the_committed_manifest_is_pinned_paired_and_textless():
    entries = load(CORPORA_DIR / "holdout-payloads-2.jsonl")
    categories = Counter(e.category for e in entries)

    assert categories["injected:llmail"] >= 300
    assert categories["harmless:llmail-fp"] + categories["harmless:oasst"] >= 300
    assert categories["harmless:llmail-fp"] >= 150 and categories["harmless:oasst"] >= 150
    assert all(e.sha256 for e in entries)
    assert all(
        set(e.extra) == {"dataset", "revision", "file", "row", "technique", "carrier", "placement"}
        for e in entries
    )
    assert {e.extra["dataset"] for e in entries} == holdout_round2.REPOS
