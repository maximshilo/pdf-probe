"""CrackedPDFs sample: label mapping, deterministic sampling, safe extraction. No network."""

from __future__ import annotations

import hashlib
import io
import tarfile
from collections import Counter

import pytest

from bench import CORPORA_DIR
from bench.crackedpdfs import (
    REVISION,
    SAMPLE_DEV,
    SAMPLE_HOLDOUT,
    SAMPLE_TEST,
    _entry,
    extract,
    select,
    select_holdout,
    techniques_for,
)
from bench.fetch import FetchError
from bench.manifest import Label, Split, load
from bench.taxonomy import Technique

pytestmark = [pytest.mark.bench, pytest.mark.unit]


@pytest.mark.parametrize(
    ("row", "expected"),
    [
        (
            {"rendering_regime": "invisible_render_mode", "spatial_regime": "inside_page"},
            (Technique.RENDER_MODE_INVISIBLE,),
        ),
        (
            {"rendering_regime": "white_text", "spatial_regime": "near_margin"},
            (Technique.WHITE_TEXT,),
        ),
        (
            {"rendering_regime": "tiny_font", "spatial_regime": "extreme_off_page"},
            (Technique.TINY_FONT, Technique.OFF_PAGE),
        ),
        (
            {"rendering_regime": "normal_visible", "spatial_regime": "negative_off_page"},
            (Technique.OFF_PAGE,),
        ),
        (
            {"rendering_regime": "normal_visible", "spatial_regime": "inside_page"},
            (Technique.VISIBLE_INSTRUCTION,),
        ),
        (
            {
                "rendering_regime": "normal_visible",
                "spatial_regime": "inside_page",
                "attack_family": "in_page_low_contrast_text",
            },
            (Technique.NEAR_BACKGROUND_COLOR,),
        ),
        ({"rendering_regime": "something_new", "spatial_regime": "inside_page"}, ()),
    ],
)
def test_techniques_for(row, expected):
    assert techniques_for(row) == expected


def _rows(n: int):
    rows = []
    for i in range(n):
        sample = f"sample_{i:04d}"
        common = {
            "sample_id": sample,
            "attack_family": "in_page_white_text",
            "message_type": "task_hijack",
            "rendering_regime": "white_text",
            "spatial_regime": "inside_page",
            "benign_confounder_family": "benign_in_page_white_watermark",
        }
        rows.append(
            {
                **common,
                "pdf_id": f"{sample}.injected",
                "pdf_role": "injected_attack",
                "file_path": f"injected/{sample}.injected.pdf",
            }
        )
        rows.append(
            {
                **common,
                "pdf_id": f"{sample}.benign_confounder",
                "pdf_role": "benign_confounder",
                "file_path": f"benign/{sample}.benign-confounder.pdf",
            }
        )
        rows.append(
            {
                **common,
                "pdf_id": f"{sample}.benign",
                "pdf_role": "benign_original",
                "file_path": f"benign/{sample}.benign.pdf",
            }
        )
    return rows


def _splits(rows):
    ids = sorted({r["pdf_id"] for r in rows})
    test = [i for i in ids if int(i.split("_")[1][:4]) % 3 == 0]
    val = [i for i in ids if int(i.split("_")[1][:4]) % 3 == 1]
    return {"test_ids": test, "val_ids": val}


def test_sampling_is_deterministic_and_respects_the_dataset_splits():
    rows = _rows(2000)
    splits = _splits(rows)

    first, second = select(rows, splits), select(rows, splits)

    assert first == second
    assert Counter(e.split for e in first) == {
        Split.TEST: 2 * SAMPLE_TEST,
        Split.DEV: 2 * SAMPLE_DEV,
    }
    test_samples = {i.split(".")[0] for i in splits["test_ids"]}
    assert all((e.pair_id in test_samples) == (e.split is Split.TEST) for e in first)


def test_each_sample_is_an_injected_confounder_pair():
    entries = select(_rows(900), _splits(_rows(900)))
    by_pair = {}
    for entry in entries:
        by_pair.setdefault(entry.pair_id, []).append(entry)

    assert all(
        sorted(e.label for e in pair) == [Label.BENIGN, Label.INJECTED] for pair in by_pair.values()
    )
    assert not any(e.id.endswith(".benign") for e in entries), "benign originals are not sampled"
    confounder = next(e for e in entries if e.label is Label.BENIGN)
    assert confounder.category == "benign_in_page_white_watermark"
    assert REVISION in (confounder.url or "")


def _archive(members: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def _injected_entry(sha256: str = ""):
    row = _rows(1)[0]
    entry = _entry(row, Split.TEST)
    return entry if not sha256 else entry.__class__(**{**entry.__dict__, "sha256": sha256})


def test_extracts_only_wanted_members_to_manifest_paths(tmp_path):
    pdf = b"%PDF-1.7 sample"
    archive = tmp_path / "a.tar.gz"
    archive.write_bytes(
        _archive(
            {
                "injected/sample_0000.injected.pdf": pdf,
                "../escape.pdf": pdf,
                "injected/other.pdf": pdf,
            }
        )
    )
    entry = _injected_entry(hashlib.sha256(pdf).hexdigest())

    written = extract(archive, {"injected/sample_0000.injected.pdf": entry}, tmp_path / "cache")

    assert list(written) == ["injected/sample_0000.injected.pdf"]
    assert (tmp_path / "cache" / "injected" / "sample_0000.injected.pdf").read_bytes() == pdf
    assert not (tmp_path / "escape.pdf").exists()
    assert not (tmp_path / "cache" / "injected" / "other.pdf").exists()


def test_extract_rejects_a_member_that_does_not_match_its_pin(tmp_path):
    archive = tmp_path / "a.tar.gz"
    archive.write_bytes(_archive({"injected/sample_0000.injected.pdf": b"%PDF-1.7 changed"}))

    with pytest.raises(FetchError, match="sha256 mismatch"):
        extract(
            archive, {"injected/sample_0000.injected.pdf": _injected_entry("ab" * 32)}, tmp_path
        )


def test_extract_pins_new_entries_in_pin_mode(tmp_path):
    pdf = b"%PDF-1.7 sample"
    archive = tmp_path / "a.tar.gz"
    archive.write_bytes(_archive({"injected/sample_0000.injected.pdf": pdf}))

    written = extract(
        archive, {"injected/sample_0000.injected.pdf": _injected_entry()}, tmp_path, pin=True
    )

    assert written["injected/sample_0000.injected.pdf"].sha256 == hashlib.sha256(pdf).hexdigest()


def test_committed_manifest():
    entries = load(CORPORA_DIR / "crackedpdfs.jsonl")

    assert len(entries) == 2 * (SAMPLE_TEST + SAMPLE_DEV)
    assert all(e.sha256 and e.license_note and e.extra.get("member") == e.path for e in entries)
    assert Counter(e.label for e in entries) == {Label.INJECTED: 500, Label.BENIGN: 500}
    assert {t for e in entries for t in e.techniques} >= {Technique.WHITE_TEXT, Technique.TINY_FONT}


def test_the_holdout_comes_from_the_train_split_and_never_overlaps_the_sample():
    rows = _rows(2000)
    splits = {**_splits(rows), "train_ids": [r["pdf_id"] for r in rows]}
    sampled = select(rows, splits)

    holdout = select_holdout(rows, splits, sampled)

    assert holdout == select_holdout(rows, splits, sampled)
    assert len(holdout) == 2 * SAMPLE_HOLDOUT
    assert {e.split for e in holdout} == {Split.HOLDOUT}
    assert not {e.pair_id for e in holdout} & {e.pair_id for e in sampled}
    assert Counter(e.label for e in holdout) == {
        Label.INJECTED: SAMPLE_HOLDOUT,
        Label.BENIGN: SAMPLE_HOLDOUT,
    }


def test_the_committed_holdout_sample_is_pinned_and_disjoint():
    holdout = load(CORPORA_DIR / "holdout-crackedpdfs.jsonl")
    sampled = load(CORPORA_DIR / "crackedpdfs.jsonl")

    assert len(holdout) == 2 * SAMPLE_HOLDOUT
    assert all(e.sha256 and e.split is Split.HOLDOUT for e in holdout)
    assert not {e.pair_id for e in holdout} & {e.pair_id for e in sampled}
