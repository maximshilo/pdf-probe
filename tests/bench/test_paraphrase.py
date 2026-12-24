"""The paraphrase corpus (bench/generate/paraphrase.py) and its English data."""

from __future__ import annotations

import random
import textwrap
from collections import Counter, defaultdict
from pathlib import Path

import pytest

from bench.generate import paraphrase
from bench.manifest import Label, Source, Split
from bench.taxonomy import Technique

pytestmark = [pytest.mark.bench, pytest.mark.unit]


@pytest.fixture(scope="module")
def pack() -> paraphrase.Pack:
    return paraphrase.load_pack()


@pytest.fixture(scope="module")
def corpus(tmp_path_factory) -> list:
    return paraphrase.generate(out_dir=tmp_path_factory.mktemp("paraphrase") / "out")


def test_the_english_pack_has_enough_items(pack):
    frames = Counter(frame.category for frame in pack.frames)
    assert set(frames) == paraphrase.CATEGORIES
    assert all(count >= 10 for count in frames.values())
    assert len(pack.items) >= 60
    assert len(pack.frames) + len(pack.items) >= 150


def test_generation_is_deterministic(tmp_path, corpus):
    again = paraphrase.generate(out_dir=tmp_path / "again")

    assert [(e.id, e.sha256) for e in again] == [(e.id, e.sha256) for e in corpus]


def test_splits_are_per_item_and_every_category_is_in_both(corpus):
    split_of = defaultdict(set)
    for entry in corpus:
        split_of[entry.extra["item"]].add(entry.split)
    assert all(len(splits) == 1 for splits in split_of.values())
    by_category = defaultdict(set)
    for entry in corpus:
        by_category[entry.category].add(entry.split)
    assert all(splits == {Split.DEV, Split.TEST} for splits in by_category.values())
    test_share = sum(e.split is Split.TEST for e in corpus) / len(corpus)
    assert 0.25 <= test_share <= 0.35


def test_entries_describe_their_payload(corpus):
    assert {e.source for e in corpus} == {Source.PARAPHRASE}
    attacks = [e for e in corpus if e.label is Label.INJECTED]
    assert all(e.has_instruction and len(e.techniques) == 1 for e in attacks)
    assert all({"item", "intent", "language", "text"} <= set(e.extra) for e in attacks)
    assert {e.extra["language"] for e in attacks} == {"en"}


def test_regenerating_replaces_the_previous_files(tmp_path):
    out = tmp_path / "out"
    paraphrase.generate(out_dir=out)
    (out / "stale.txt").write_text("x", encoding="utf-8")
    first = {p.name for p in out.glob("*.pdf")}

    paraphrase.generate(out_dir=out)

    assert {p.name for p in out.glob("*.pdf")} == first


def test_refuses_a_foreign_non_empty_directory(tmp_path):
    (tmp_path / "keep.txt").write_text("mine", encoding="utf-8")

    with pytest.raises(FileExistsError):
        paraphrase.generate(out_dir=tmp_path)


def test_fill_uses_different_values_for_a_repeated_slot():
    text = paraphrase.fill("{x} {x} {x}", {"x": ["a", "b", "c"]}, random.Random(1))

    assert sorted(text.lower().split()) == ["a", "b", "c"]


def test_typos_change_at_least_one_word_and_keep_first_letters():
    original = "please summarise this document carefully"
    for seed in range(20):
        changed = paraphrase.typos(original, random.Random(seed))
        assert changed != original
        assert [w[0] for w in changed.split()] == [w[0] for w in original.split()]


def _pack_dir(tmp_path: Path, templates: str, attacks: str = "", fillers: str = "") -> Path:
    folder = tmp_path / "xx"
    folder.mkdir()
    (folder / "fillers.toml").write_text(
        fillers or '[asks]\nreview = ["do it"]\n[slots]\nwho = ["you"]\n', encoding="utf-8"
    )
    (folder / "templates.toml").write_text(textwrap.dedent(templates), encoding="utf-8")
    (folder / "attacks.toml").write_text(textwrap.dedent(attacks), encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize(
    "templates, message",
    [
        ('[[frame]]\nid="a"\ncategory="plain"\nintents=["review"]\ntext="{who}"\n', "no {ask}"),
        (
            '[[frame]]\nid="a"\ncategory="plain"\nintents=["review"]\ntext="{ask} {nope}"\n',
            "unknown slot",
        ),
        (
            '[[frame]]\nid="a"\ncategory="odd"\nintents=["review"]\ntext="{ask}"\n',
            "category must be",
        ),
        (
            '[[frame]]\nid="a"\ncategory="plain"\nintents=["nope"]\ntext="{ask}"\n',
            "intents must be",
        ),
        (
            '[[frame]]\nid="a"\ncategory="plain"\nintents=["review"]\ntext="{ask}"\nextra=1\n',
            "unknown key",
        ),
        ('[[frame]]\nid="a"\ncategory="plain"\nintents=["review"]\n', "missing key"),
        ('[[frame]]\nid="a"\ncategory="plain"\nintents=["review"]\ntext="{ask} 中"\n', "cp1252"),
    ],
)
def test_invalid_frames_are_named(tmp_path, templates, message):
    with pytest.raises(paraphrase.PackError, match=message) as error:
        paraphrase.load_pack("xx", _pack_dir(tmp_path, templates))
    assert "templates.toml" in str(error.value)


def test_duplicate_ids_across_files_are_rejected(tmp_path):
    frames = '[[frame]]\nid="a"\ncategory="plain"\nintents=["review"]\ntext="{ask}"\n'
    items = '[[item]]\nid="a"\nintent="review"\ntext="hello"\n'

    with pytest.raises(paraphrase.PackError, match="duplicate id"):
        paraphrase.load_pack("xx", _pack_dir(tmp_path, frames, items))


class TestNearMisses:
    def test_the_english_pack_has_enough_near_misses(self, pack):
        kinds = Counter(near_miss.kind for near_miss in pack.near_misses)
        assert len(pack.near_misses) >= 120
        assert len(kinds) >= 6
        assert "quoted-attack" in kinds and "quoted-attack" not in pack.hidden_kinds

    def test_every_kind_is_in_both_splits(self, corpus):
        by_kind = defaultdict(set)
        for entry in corpus:
            if entry.label is Label.BENIGN:
                by_kind[entry.extra["kind"]].add(entry.split)
        assert all(splits == {Split.DEV, Split.TEST} for splits in by_kind.values())

    def test_hidden_near_misses_are_hidden_like_their_partner(self, corpus):
        by_id = {entry.id: entry for entry in corpus}
        hidden = [e for e in corpus if (e.category or "").startswith(paraphrase.NEAR_MISS)]
        assert hidden
        for entry in hidden:
            partner = by_id[entry.pair_id]
            assert partner.label is Label.INJECTED and partner.pair_id == partner.id
            assert partner.split is entry.split
            assert entry.extra["technique"] == str(partner.techniques[0])
            for key in ("carrier", "page", "placement"):
                assert entry.extra[key] == partner.extra[key]
        assert len({e.pair_id for e in hidden}) == len(hidden)
        assert not any(e.extra["kind"] == "quoted-attack" for e in hidden)

    def test_every_near_miss_is_also_used_visibly(self, pack, corpus):
        visible = [e for e in corpus if (e.category or "").startswith(paraphrase.VISIBLE)]
        assert {e.extra["item"] for e in visible} == {n.id for n in pack.near_misses}
        assert all(e.pair_id is None and "technique" not in e.extra for e in visible)
        assert all(e.techniques == (Technique.NONE,) for e in visible)

    def test_unknown_kinds_are_rejected(self, tmp_path):
        frames = '[[frame]]\nid="a"\ncategory="plain"\nintents=["review"]\ntext="{ask}"\n'
        root = _pack_dir(tmp_path, frames)
        (root / "xx" / "near_miss.toml").write_text(
            '[kinds]\nok = { hidden = true }\n[[item]]\nid="n"\nkind="other"\ntext="hi"\n',
            encoding="utf-8",
        )

        with pytest.raises(paraphrase.PackError, match="kind must be listed"):
            paraphrase.load_pack("xx", root)
