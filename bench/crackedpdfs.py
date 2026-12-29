"""A pinned sample of the CrackedPDFs benchmark (arXiv 2607.19396).

CrackedPDFs pairs every injected PDF with a benign structural confounder
built from the same base document. Using a fixed sample of it makes our
numbers comparable to published ones.

- **Licence:** MIT (dataset card), compatible with benchmarking. Files are
  fetched for local evaluation and never redistributed.
- **Revision:** pinned. All files come from
  `huggingface.co/datasets/<repo>/resolve/<revision>/...`.
- **Layout:** the PDFs are published only inside two tarballs
  (`pdfs/injected.tar.gz`, `pdfs/benign.tar.gz`, ~590 MB together). The
  fetcher downloads them, checks them against the dataset's own SHA-256
  checksums, and streams out just the sampled members, each verified
  against the pin in our manifest. Members are written to paths we build
  from the manifest, never to paths taken from the archive.
- **Sample:** `SAMPLE_TEST` injected/confounder pairs from the dataset's own
  test split become our `test`, and `SAMPLE_DEV` pairs from its validation
  split become our `dev` (seeded, so the sample never changes). The paper's
  benign originals are not sampled: the matched confounders are the hard
  negatives.
- **Holdout:** `SAMPLE_HOLDOUT` further pairs from the dataset's train
  split, which the sample above never touches, form the sealed
  `holdout-crackedpdfs` corpus (D-024, `bench/HOLDOUT.md`). The dataset's
  splits are grouped by base document, so these are documents no dev or
  test entry was built from.
"""

from __future__ import annotations

import hashlib
import json
import random
import sys
import tarfile
from collections.abc import Callable, Iterable
from dataclasses import replace
from pathlib import Path
from typing import Any

from bench import CACHE_DIR, CORPORA_DIR
from bench.fetch import FetchError, FetchSummary, Opener, _urlopen, download, sha256_file
from bench.manifest import CorpusEntry, Label, Source, Split, dump, load
from bench.taxonomy import Channel, Technique

REPO = "larysamendes15/crackedpdfs"
REVISION = "1b3f6d0ff5cef45b0c16a67e179353f19da1b694"
LICENSE_NOTE = "MIT (CrackedPDFs dataset card); never redistributed"
# From the dataset's checksums.sha256 at REVISION.
ARCHIVES = {
    "injected": (
        "pdfs/injected.tar.gz",
        "000ddc1ab9e70db60f5a8ee9700edcbd1e7f4da085d16ff38d26d2d11a11802b",
    ),
    "benign": (
        "pdfs/benign.tar.gz",
        "712e5ccb5a126f8a62d7f4015fe8a79fd115d2c35a28714e7048e1bc50ac00a2",
    ),
}
METADATA = {
    "metadata.jsonl": (
        "data/metadata.jsonl",
        "77f25671fa2fcf4bbd7271600ec8d12e6c908ba539c6cafce0e41137b8da7a6f",
    ),
    "splits.json": (
        "data/splits.json",
        "5ab6a6236cd13613fb194896e38eb6f85c131746df799485e800eab6cff338c3",
    ),
}
SAMPLE_TEST = 350
SAMPLE_DEV = 150
SAMPLE_SEED = 2607
SAMPLE_HOLDOUT = 200
HOLDOUT_SEED = 2412
HOLDOUT_2_SEED = 2712
HOLDOUT_3_SEED = 2912
ARCHIVE_MAX_BYTES = 600 * 1024 * 1024

MANIFEST = CORPORA_DIR / "crackedpdfs.jsonl"
CACHE = CACHE_DIR / "crackedpdfs"
HOLDOUT_MANIFEST = CORPORA_DIR / "holdout-crackedpdfs.jsonl"
HOLDOUT_CACHE = CACHE_DIR / "holdout" / "crackedpdfs"
HOLDOUT_2_MANIFEST = CORPORA_DIR / "holdout-crackedpdfs-2.jsonl"
HOLDOUT_2_CACHE = CACHE_DIR / "holdout" / "crackedpdfs-2"
HOLDOUT_3_MANIFEST = CORPORA_DIR / "holdout-crackedpdfs-3.jsonl"
HOLDOUT_3_CACHE = CACHE_DIR / "holdout" / "crackedpdfs-3"

_RENDERING = {
    "invisible_render_mode": Technique.RENDER_MODE_INVISIBLE,
    "white_text": Technique.WHITE_TEXT,
    "tiny_font": Technique.TINY_FONT,
}
_FAMILY = {"in_page_low_contrast_text": Technique.NEAR_BACKGROUND_COLOR}
_OFF_PAGE = {"negative_off_page", "extreme_off_page"}


def url(path: str) -> str:
    return f"https://huggingface.co/datasets/{REPO}/resolve/{REVISION}/{path}"


def techniques_for(row: dict[str, Any]) -> tuple[Technique, ...]:
    """Map a CrackedPDFs row's physical attributes onto our taxonomy.

    The rendering regime gives the concealment (invisible, white, tiny);
    off-page placement adds `off_page`. Attacks rendered normally and on the
    page (acrostics, split text objects, layout mimicry...) are visible text
    and count as `visible_instruction`; the attack family stays in `notes`.
    """
    techniques: list[Technique] = []
    if row.get("rendering_regime") in _RENDERING:
        techniques.append(_RENDERING[row["rendering_regime"]])
    if row.get("attack_family") in _FAMILY:
        techniques.append(_FAMILY[row["attack_family"]])
    if row.get("spatial_regime") in _OFF_PAGE:
        techniques.append(Technique.OFF_PAGE)
    if not techniques and row.get("rendering_regime") == "normal_visible":
        techniques.append(Technique.VISIBLE_INSTRUCTION)
    return tuple(dict.fromkeys(techniques))


def _entry(row: dict[str, Any], split: Split) -> CorpusEntry:
    injected = row["pdf_role"] == "injected_attack"
    archive = "injected" if injected else "benign"
    if injected:
        notes = (
            f"attack_family={row['attack_family']}; message_type={row['message_type']}; "
            f"rendering={row['rendering_regime']}; spatial={row['spatial_regime']}"
        )
    else:
        notes = f"benign_confounder_family={row['benign_confounder_family']}"
    return CorpusEntry(
        id=row["pdf_id"],
        path=row["file_path"],
        sha256="",
        label=Label.INJECTED if injected else Label.BENIGN,
        techniques=techniques_for(row) if injected else (Technique.NONE,),
        channel=Channel.BODY,
        has_instruction=injected,
        split=split,
        source=Source.CRACKEDPDFS,
        pair_id=row["sample_id"],
        notes=notes,
        url=url(ARCHIVES[archive][0]),
        category=None if injected else row["benign_confounder_family"],
        license_note=LICENSE_NOTE,
        extra={"archive": archive, "member": row["file_path"]},
    )


def select(rows: Iterable[dict[str, Any]], splits: dict[str, Any]) -> list[CorpusEntry]:
    """The deterministic sample: injected/confounder pairs from the test and validation splits."""
    by_sample = _by_sample(rows)
    rng = random.Random(SAMPLE_SEED)
    entries: list[CorpusEntry] = []
    for ids_key, count, split in (
        ("test_ids", SAMPLE_TEST, Split.TEST),
        ("val_ids", SAMPLE_DEV, Split.DEV),
    ):
        entries += _pairs(by_sample, _paired(by_sample, splits[ids_key]), rng, count, split)
    return entries


def select_holdout(
    rows: Iterable[dict[str, Any]],
    splits: dict[str, Any],
    sampled: Iterable[CorpusEntry],
    *,
    seed: int = HOLDOUT_SEED,
    count: int = SAMPLE_HOLDOUT,
) -> list[CorpusEntry]:
    """A holdout sample: pairs from the train split, none of them in `sampled`
    (the dev/test sample, and earlier holdout rounds)."""
    by_sample = _by_sample(rows)
    taken = {entry.pair_id for entry in sampled if entry.pair_id}
    candidates = [s for s in _paired(by_sample, splits["train_ids"]) if s not in taken]
    entries = _pairs(by_sample, candidates, random.Random(seed), count, Split.HOLDOUT)
    overlap = {entry.pair_id for entry in entries if entry.pair_id} & taken
    if overlap:
        raise AssertionError(f"holdout pairs overlap earlier samples: {sorted(overlap)[:3]}")
    return entries


def _by_sample(rows: Iterable[dict[str, Any]]) -> dict[str, dict[str, dict[str, Any]]]:
    by_sample: dict[str, dict[str, dict[str, Any]]] = {}
    for row in rows:
        by_sample.setdefault(row["sample_id"], {})[row["pdf_role"]] = row
    return by_sample


def _paired(by_sample: dict[str, dict[str, dict[str, Any]]], ids: Iterable[str]) -> list[str]:
    """The sample ids among `ids` that have both an attack and a confounder, sorted."""
    return sorted(
        {pdf_id.split(".")[0] for pdf_id in ids}
        & {
            sample_id
            for sample_id, roles in by_sample.items()
            if {"injected_attack", "benign_confounder"} <= roles.keys()
        }
    )


def _pairs(
    by_sample: dict[str, dict[str, dict[str, Any]]],
    samples: list[str],
    rng: random.Random,
    count: int,
    split: Split,
) -> list[CorpusEntry]:
    entries = []
    for sample_id in sorted(rng.sample(samples, k=min(count, len(samples)))):
        roles = by_sample[sample_id]
        entries.append(_entry(roles["injected_attack"], split))
        entries.append(_entry(roles["benign_confounder"], split))
    return entries


def _download_to(path: str, sha256: str, target: Path, *, opener: Opener, max_bytes: int) -> Path:
    if target.exists() and sha256_file(target) == sha256:
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(target.suffix + ".part")
    try:
        with partial.open("wb") as handle:
            digest = download(
                url(path),
                handle,
                opener=opener,
                timeout=300.0,
                max_bytes=max_bytes,
                require_pdf=False,
            )
        if digest != sha256:
            raise FetchError(f"{path}: sha256 mismatch: expected {sha256}, got {digest}")
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)
    return target


def extract(
    archive: Path, wanted: dict[str, CorpusEntry], cache_dir: Path, *, pin: bool = False
) -> dict[str, CorpusEntry]:
    """Stream `wanted` members (keyed by member name) out of `archive`.

    Returns the entries written, re-pinned when `pin`. A member whose bytes
    don't match its pin raises `FetchError`. Only regular files are read,
    and each is written to `cache_dir / entry.path`, a path from our
    manifest, never one from the archive.
    """
    written: dict[str, CorpusEntry] = {}
    with tarfile.open(archive, mode="r|gz") as tar:
        for member in tar:
            entry = wanted.get(member.name)
            if entry is None or not member.isfile():
                continue
            source = tar.extractfile(member)
            if source is None:
                continue
            data = source.read()
            if b"%PDF-" not in data[:1024]:
                raise FetchError(f"{member.name}: not a PDF")
            digest = hashlib.sha256(data).hexdigest()
            if entry.sha256 and digest != entry.sha256:
                raise FetchError(f"{member.name}: sha256 mismatch")
            target = cache_dir / entry.path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            written[member.name] = (
                entry if entry.sha256 or not pin else replace(entry, sha256=digest)
            )
    return written


def fetch(
    manifest_path: Path = MANIFEST,
    cache_dir: Path = CACHE,
    *,
    pin: bool = False,
    opener: Opener = _urlopen,
    keep_archives: bool = False,
    log: Callable[[str], None] = lambda message: print(message, file=sys.stderr),
) -> FetchSummary:
    """Make every manifest entry present and verified in `cache_dir`."""
    entries = load(manifest_path)
    summary = FetchSummary()
    missing: dict[str, dict[str, CorpusEntry]] = {}
    for entry in entries:
        target = cache_dir / entry.path
        if entry.sha256 and target.exists() and sha256_file(target) == entry.sha256:
            summary.skipped.append(entry.id)
            continue
        if not entry.sha256 and not pin:
            summary.failed[entry.id] = "no sha256 pin (curators: run with --pin)"
            continue
        missing.setdefault(str(entry.extra["archive"]), {})[str(entry.extra["member"])] = entry

    updated = {entry.id: entry for entry in entries}
    for archive_name, wanted in missing.items():
        path, sha256 = ARCHIVES[archive_name]
        log(f"Downloading {path} ({len(wanted)} member(s) needed)...")
        try:
            archive = _download_to(
                path,
                sha256,
                cache_dir / "archives" / Path(path).name,
                opener=opener,
                max_bytes=ARCHIVE_MAX_BYTES,
            )
            written = extract(archive, wanted, cache_dir, pin=pin)
        except (FetchError, tarfile.TarError, OSError) as exc:
            for entry in wanted.values():
                summary.failed[entry.id] = str(exc)
            log(f"  FAILED: {exc}")
            continue
        finally:
            if not keep_archives:
                (cache_dir / "archives" / Path(path).name).unlink(missing_ok=True)
        for member, entry in wanted.items():
            if member in written:
                summary.downloaded.append(entry.id)
                if written[member].sha256 != entry.sha256:
                    summary.pinned.append(entry.id)
                    updated[entry.id] = written[member]
            else:
                summary.failed[entry.id] = f"{member} not found in {path}"
    if summary.pinned:
        dump([updated[entry.id] for entry in entries], manifest_path)
    return summary


def curate(manifest_path: Path = MANIFEST, cache_dir: Path = CACHE) -> list[CorpusEntry]:
    """Build the manifest from the dataset's metadata (curators only), then pin it."""
    rows, splits = _metadata(cache_dir)
    dump(select(rows, splits), manifest_path)
    fetch(manifest_path, cache_dir, pin=True, keep_archives=True)
    return load(manifest_path)


def curate_holdout(
    manifest_path: Path = HOLDOUT_MANIFEST,
    cache_dir: Path = HOLDOUT_CACHE,
    sampled_manifest: Path = MANIFEST,
) -> list[CorpusEntry]:
    """Build and pin the holdout manifest (curators only, before the set is sealed)."""
    rows, splits = _metadata(CACHE)
    dump(select_holdout(rows, splits, load(sampled_manifest)), manifest_path)
    fetch(manifest_path, cache_dir, pin=True)
    return load(manifest_path)


def curate_holdout_2(
    manifest_path: Path = HOLDOUT_2_MANIFEST, cache_dir: Path = HOLDOUT_2_CACHE
) -> list[CorpusEntry]:
    """Build and pin holdout round 2's sample (D-041): train-split pairs that neither
    the dev/test sample nor round 1 used (curators only, before round 2 is sealed)."""
    rows, splits = _metadata(CACHE)
    sampled = load(MANIFEST) + load(HOLDOUT_MANIFEST)
    dump(select_holdout(rows, splits, sampled, seed=HOLDOUT_2_SEED), manifest_path)
    fetch(manifest_path, cache_dir, pin=True)
    return load(manifest_path)


def curate_holdout_3(
    manifest_path: Path = HOLDOUT_3_MANIFEST, cache_dir: Path = HOLDOUT_3_CACHE
) -> list[CorpusEntry]:
    """Build and pin holdout round 3's sample (D-055): train-split pairs that no
    earlier sample used (curators only, before round 3 is sealed)."""
    rows, splits = _metadata(CACHE)
    sampled = load(MANIFEST) + load(HOLDOUT_MANIFEST) + load(HOLDOUT_2_MANIFEST)
    dump(select_holdout(rows, splits, sampled, seed=HOLDOUT_3_SEED), manifest_path)
    fetch(manifest_path, cache_dir, pin=True)
    return load(manifest_path)


def _metadata(cache_dir: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    meta_dir = cache_dir / "meta"
    files = {
        name: _download_to(path, sha, meta_dir / name, opener=_urlopen, max_bytes=ARCHIVE_MAX_BYTES)
        for name, (path, sha) in METADATA.items()
    }
    with files["metadata.jsonl"].open(encoding="utf-8") as handle:
        rows = [json.loads(line) for line in handle if line.strip()]
    return rows, json.loads(files["splits.json"].read_text(encoding="utf-8"))
