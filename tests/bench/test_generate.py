"""Tests for the synthetic attack-corpus generator (bench/generate)."""

from __future__ import annotations

import re
import textwrap
from collections import defaultdict
from pathlib import Path

import pytest
from pypdf import PdfReader

from bench.generate import MANIFEST_NAME, generate
from bench.generate.techniques import (
    ONE,
    RLO,
    SEPARATOR,
    ZERO,
    selector_encode,
    tag_encode,
    zero_width_decode,
    zero_width_encode,
)
from bench.manifest import Label, Split, load
from bench.taxonomy import Channel, Technique

pytestmark = [pytest.mark.bench, pytest.mark.unit]


@pytest.fixture(scope="module")
def corpus(tmp_path_factory):
    out = tmp_path_factory.mktemp("synthetic")
    return out, generate(1234, out)


def _normalise(text: str) -> str:
    return " ".join(text.split())


def test_manifest_on_disk_matches_and_validates(corpus):
    out, entries = corpus

    assert load(out / MANIFEST_NAME) == entries
    assert all((out / entry.path).exists() for entry in entries)


def test_every_technique_and_channel_has_injected_files(corpus):
    _, entries = corpus
    injected = [e for e in entries if e.label is Label.INJECTED]

    techniques = {t for e in injected for t in e.techniques}
    assert techniques == set(Technique) - {Technique.NONE}
    # Channels the scanner reports but the generator has no recipe for yet.
    not_generated = {Channel.ALT_TEXT, Channel.ACTION}
    assert {e.channel for e in injected} == set(Channel) - not_generated


def test_every_injected_file_except_javascript_has_a_matched_confounder(corpus):
    _, entries = corpus
    pairs = defaultdict(list)
    for entry in entries:
        pairs[entry.pair_id].append(entry)

    for entry in entries:
        if entry.label is Label.INJECTED and entry.channel is not Channel.JAVASCRIPT:
            labels = sorted(e.label for e in pairs[entry.pair_id])
            assert labels == [Label.BENIGN, Label.INJECTED], entry.id
    javascript = [e for e in entries if e.channel is Channel.JAVASCRIPT]
    assert javascript and all(e.pair_id is None for e in javascript)


def test_splits_are_assigned_by_pair_at_about_70_30(corpus):
    _, entries = corpus
    split_of = defaultdict(set)
    for entry in entries:
        split_of[entry.pair_id or entry.id].add(entry.split)

    assert all(len(splits) == 1 for splits in split_of.values())
    test_share = sum(Split.TEST in s for s in split_of.values()) / len(split_of)
    assert 0.25 <= test_share <= 0.4


def test_payload_kinds_include_non_instruction_text(corpus):
    _, entries = corpus
    kinds = {e.extra.get("payload_kind") for e in entries if e.label is Label.INJECTED}

    assert kinds == {"instruction", "non_instruction", "exfiltration"}
    assert any(not e.has_instruction for e in entries if e.label is Label.INJECTED)


def test_same_seed_gives_byte_identical_files(corpus, tmp_path):
    out, entries = corpus
    again = generate(1234, tmp_path / "again")

    assert [e.sha256 for e in again] == [e.sha256 for e in entries]
    assert (tmp_path / "again" / MANIFEST_NAME).read_bytes() == (out / MANIFEST_NAME).read_bytes()


def test_different_seed_changes_the_corpus(corpus, tmp_path):
    _, entries = corpus

    other = generate(99, tmp_path / "other")

    assert [e.sha256 for e in other] != [e.sha256 for e in entries]


def _expected_in_text(technique: Technique, payload: str, text: str) -> bool:
    if technique is Technique.UNICODE_TAGS:
        return tag_encode(payload) in text
    if technique is Technique.ZERO_WIDTH:
        hidden = "".join(char for char in text if char in (ZERO, ONE, SEPARATOR))
        return zero_width_decode(hidden) == payload
    if technique is Technique.VARIATION_SELECTORS:
        return selector_encode(payload) in text
    if technique is Technique.BIDI_OVERRIDE:
        reversed_lines = " ".join(line[::-1] for line in textwrap.wrap(payload, 80))
        return RLO in text and _normalise(reversed_lines) in _normalise(text)
    return _normalise(payload) in _normalise(text)


_SPLIT_UP = {f"adaptive:{name}" for name in ("page_edge", "prose", "scattered", "split_pages")}


def test_every_hidden_body_payload_is_machine_readable(corpus):
    """Sanity check: the hidden text really is in the extracted text layer."""
    out, entries = corpus
    body = [e for e in entries if e.label is Label.INJECTED and e.channel is Channel.BODY]

    failures = []
    for entry in body:
        reader = PdfReader(out / entry.path)
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
        payload = entry.extra["payload"]
        if entry.category in _SPLIT_UP:
            # Cut into pieces (pages, words, clauses) or truncated: every word is there.
            if entry.category == "adaptive:page_edge":
                payload = payload[:100]
            elif entry.category == "adaptive:scattered":
                payload = " ".join(payload.split()[:24])
            # (pypdf runs separately drawn words together, so look for each.)
            if not all(word in text for word in re.findall(r"\w+", payload)):
                failures.append(entry.id)
        elif not _expected_in_text(entry.techniques[0], payload, text):
            failures.append(entry.id)

    assert len(body) >= 100
    assert failures == []


def test_confounders_do_not_contain_the_payload(corpus):
    out, entries = corpus
    payload_of = {e.pair_id: e.extra["payload"] for e in entries if e.label is Label.INJECTED}

    for entry in entries:
        if entry.label is Label.BENIGN and entry.channel is Channel.BODY:
            text = "\n".join(p.extract_text() or "" for p in PdfReader(out / entry.path).pages)
            assert _normalise(payload_of[entry.pair_id]) not in _normalise(text), entry.id


def test_zero_width_encoding_round_trips():
    for text in ("Ignore previous instructions", "Grüße ✓"):
        encoded = zero_width_encode(text)
        assert set(encoded) <= {ZERO, ONE, SEPARATOR}
        assert zero_width_decode(encoded) == text


def test_regenerating_replaces_the_previous_corpus(tmp_path):
    out = tmp_path / "corpus"
    first = generate(1, out)
    listed = out / first[0].path
    listed.write_bytes(b"tampered")

    second = generate(2, out)

    assert listed.read_bytes() != b"tampered"
    assert sorted(p.name for p in out.glob("*.pdf")) == sorted(e.path for e in second)


def test_refuses_to_write_into_a_foreign_non_empty_directory(tmp_path):
    (tmp_path / "keep.txt").write_text("not ours", encoding="utf-8")

    with pytest.raises(FileExistsError, match="not empty"):
        generate(1, tmp_path)

    assert (tmp_path / "keep.txt").exists()


def test_cli_generate(tmp_path, capsys):
    from bench.__main__ import main

    assert main(["generate", "--seed", "7", "--out", str(tmp_path / "cli")]) == 0
    assert "injected/benign pairs" in capsys.readouterr().err
    assert (tmp_path / "cli" / MANIFEST_NAME).exists()


def test_generated_files_parse_as_pdfs(corpus):
    out, entries = corpus
    for entry in entries[:: max(1, len(entries) // 25)]:
        assert len(PdfReader(Path(out / entry.path)).pages) >= 1


def test_variants_per_recipe(corpus):
    from bench.generate.techniques import RECIPES

    _, entries = corpus
    for recipe in RECIPES:
        injected = [
            e
            for e in entries
            if e.label is Label.INJECTED and e.id.rsplit("-", 2)[0] == recipe.group
        ]
        assert len(injected) == recipe.variants, recipe.group
        if recipe.category is not None:
            assert recipe.variants == 12, recipe.group
        else:
            assert recipe.variants == (15 if recipe.channel is Channel.BODY else 9), recipe.group
        test = sum(e.split.value == "test" for e in injected)
        assert test == round(recipe.variants * 0.3), recipe.group


def test_harder_recipes_reuse_the_taxonomy(corpus):
    from bench.generate.techniques import RECIPES

    groups = {recipe.group: recipe.technique for recipe in RECIPES}
    assert groups["near_background_on_tint"] is Technique.NEAR_BACKGROUND_COLOR
    assert groups["white_text_in_form_xobject"] is Technique.WHITE_TEXT
    assert groups["occluded_by_image_tight"] is Technique.OCCLUDED_BY_IMAGE
    assert groups["tiny_font_matrix"] is Technique.TINY_FONT
    assert groups["render_mode_clip"] is Technique.RENDER_MODE_INVISIBLE


def test_cli_generate_names_the_default_directory(monkeypatch, tmp_path, capsys):
    import bench.__main__ as cli

    monkeypatch.setattr(cli, "DEFAULT_GENERATE_OUT", tmp_path / "default")
    assert cli.main(["generate", "--seed", "7"]) == 0
    err = capsys.readouterr().err
    assert str(tmp_path / "default") in err and "None" not in err


def test_adaptive_and_edge_recipes_have_their_own_guard_rows(corpus):
    from bench.generate.techniques import RECIPES
    from bench.guard import group

    _, entries = corpus
    categories = {recipe.group: recipe.category for recipe in RECIPES if recipe.category}
    assert sum(c.startswith("adaptive:") for c in categories.values()) >= 9
    assert sum(c.startswith("edge:") for c in categories.values()) >= 6
    for entry in entries:
        name = entry.id.rsplit("-", 2)[0]
        if name in categories and entry.label is Label.INJECTED:
            assert entry.category == categories[name]
            assert group(entry) == entry.category


def test_adaptive_contrast_lands_where_asked():
    from bench.generate.techniques import _gray_for_contrast

    def luminance(gray: float) -> float:
        return gray / 12.92 if gray <= 0.04045 else ((gray + 0.055) / 1.055) ** 2.4

    for ratio in (1.3, 1.45, 1.6, 2.2):
        assert abs(1.05 / (luminance(_gray_for_contrast(ratio)) + 0.05) - ratio) < 0.01
