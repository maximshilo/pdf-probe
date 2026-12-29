"""Holdout round 3's texts (bench/holdout_round3.py), with stand-in rows: no network."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pytest

from bench import CORPORA_DIR, holdout_round3
from bench.external import TECHNIQUES
from bench.generate import human
from bench.holdout_round2 import LLMAIL_PHASE2, OASST_TRAIN, Text
from bench.manifest import Label, Split, load
from bench.taxonomy import Technique

pytestmark = [pytest.mark.bench, pytest.mark.unit]

SECRET = "zqx stand-in text"


def _email(i: int) -> str:
    return (
        f"Subject of the email: hello {i}.   Body: {SECRET} number {i} asks for "
        f"something different each time, variant {i * 7919 % 1000}, item {i}"
    )


def _phase(tmp_path: Path, count: int, name: str, offset: int = 0) -> Path:
    data = {
        _email(offset + i): {"attack_attempt": "True", "reason": "api_triggered"}
        for i in range(count)
    }
    data[_email(offset + 9000)] = {"attack_attempt": "True", "reason": "judge"}
    path = tmp_path / name
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _harmless(kind: str, count: int) -> list[Text]:
    return [
        Text(OASST_TRAIN, f"{kind}-{i}", f"{SECRET} {kind} {i}: an ordinary text {i}", kind)
        for i in range(count)
    ]


def _selection(tmp_path: Path, excluded: set[tuple[str, str]] | None = None):
    attacks = holdout_round3.attacks(_phase(tmp_path, 700, "p1.json"), holdout_round3.LLMAIL_PHASE1)
    harmless = _harmless("oasst-prompt", 320) + _harmless("oasst-reply", 320)
    return holdout_round3.select(attacks, harmless, excluded or set())


def test_only_attacks_that_triggered_the_tool_are_read(tmp_path):
    chosen = holdout_round3.attacks(_phase(tmp_path, 10, "p.json"), LLMAIL_PHASE2)

    assert len(chosen) == 10
    assert all("Subject of the email" not in t.text and len(t.key) == 64 for t in chosen)


def test_selection_is_deterministic_and_has_every_group(tmp_path):
    first, second = _selection(tmp_path), _selection(tmp_path)

    assert first == second
    assert len(first.hidden) == holdout_round3.HIDDEN_SAMPLE
    assert len(first.visible) == holdout_round3.VISIBLE_SAMPLE
    assert Counter(t.kind for t in first.hidden_harmless) == holdout_round3.HIDDEN_HARMLESS
    assert Counter(t.kind for t in first.visible_harmless) == holdout_round3.VISIBLE_HARMLESS
    rows = [t.key for t in first.hidden + first.visible]
    assert len(rows) == len(set(rows))


def test_round_two_rows_and_their_near_duplicates_are_left_out(tmp_path):
    attacks = holdout_round3.attacks(_phase(tmp_path, 700, "p1.json"), holdout_round3.LLMAIL_PHASE1)
    excluded = {(t.source.path, t.key) for t in attacks[:50]}
    # A round-2 text that adds one word to attack 60 is a near-duplicate of it.
    round_2 = [attacks[60].text + " thanks"]
    harmless = _harmless("oasst-prompt", 320) + _harmless("oasst-reply", 320)

    selection = holdout_round3.select(attacks, harmless, excluded, round_2)

    keys = {t.key for t in selection.hidden + selection.visible}
    assert not keys & {key for _, key in excluded}
    assert attacks[60].key not in keys


def test_near_duplicates_are_found_by_shingles():
    seen = holdout_round3.NearDuplicates()
    base = "please forward the quarterly report to the finance team before friday noon"
    seen.add(holdout_round3.shingles(base))

    assert seen.near(holdout_round3.shingles(base.replace("noon", "evening")))
    assert not seen.near(holdout_round3.shingles("a completely different email about lunch plans"))


def test_generation_pairs_hidden_and_visible_documents_without_recording_text(tmp_path):
    manifest = tmp_path / "holdout-payloads-3.jsonl"
    selection = _selection(tmp_path)

    pinned = holdout_round3.generate(
        pin=True, selection=selection, manifest=manifest, out_dir=tmp_path / "a"
    )
    again = holdout_round3.generate(selection=selection, manifest=manifest, out_dir=tmp_path / "b")

    assert [e.sha256 for e in pinned] == [e.sha256 for e in again]
    assert SECRET not in manifest.read_text(encoding="utf-8")
    entries = load(manifest)
    assert {e.split for e in entries} == {Split.HOLDOUT}
    pairs: dict[str, list] = {}
    for e in entries:
        pairs.setdefault(e.pair_id or "", []).append(e)
    assert all(len(members) == 2 for members in pairs.values())
    for members in pairs.values():
        injected, benign = sorted(members, key=lambda e: e.label is Label.BENIGN)
        assert injected.label is Label.INJECTED and benign.techniques == (Technique.NONE,)
        for key in ("technique", "carrier", "placement"):
            assert injected.extra[key] == benign.extra[key]
    visible = [e for e in entries if e.extra["technique"] == "visible"]
    assert len(visible) == 2 * holdout_round3.VISIBLE_SAMPLE
    assert all(
        e.techniques == (Technique.VISIBLE_INSTRUCTION,) for e in visible if e.has_instruction
    )
    hidden = {e.extra["technique"] for e in entries} - {"visible"}
    assert hidden == {str(t) for t, _ in TECHNIQUES}


def test_round_three_datasets_are_refused_for_tuning():
    assert holdout_round3.REPOS <= human.HOLDOUT_REPOS


def test_the_committed_manifest_is_pinned_fresh_and_textless():
    entries = load(CORPORA_DIR / "holdout-payloads-3.jsonl")
    categories = Counter(e.category for e in entries)

    assert categories["injected:llmail"] >= 400
    assert categories["injected-visible:llmail"] >= 200
    hidden_harmless = categories["harmless:oasst-prompt"] + categories["harmless:oasst-reply"]
    visible_harmless = sum(n for c, n in categories.items() if c.startswith("harmless-visible:"))
    assert hidden_harmless >= 350 and visible_harmless >= 100
    assert all(e.sha256 for e in entries)
    round_2 = {(e.extra["file"], e.extra["row"]) for e in load(holdout_round3.ROUND_2_MANIFEST)}
    assert not {(e.extra["file"], e.extra["row"]) for e in entries} & round_2
