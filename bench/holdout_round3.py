"""Holdout round 3's texts: `python -m bench generate --corpus holdout-payloads-3`.

Round 2 (`bench/holdout_round2.py`) was unsealed by P007 and is now seen
(D-041). P010 changes the wording rules, the matching and the policy, so it
needs attacks that nobody working on those changes has read, collected
before the first change (D-055).

- **Injected:** fresh submissions to Microsoft's LLMail-Inject challenge
  (MIT): phase 1 and phase 2 emails labelled as attacks that triggered the
  email tool, as in round 2, and none of round 2's rows. Participants
  submitted many variations of one email, so a text is skipped when it is a
  near-duplicate (word 5-gram Jaccard similarity of `NEAR_DUPLICATE` or
  more) of a round-2 text or of one already chosen. Each chosen email is
  used once: the first `HIDDEN_SAMPLE` are hidden, the next
  `VISIBLE_SAMPLE` are visible paragraphs in plain sight.
- **Harmless:** from OpenAssistant's `oasst1` (Apache-2.0), people's
  first-turn English prompts (requests to an assistant; none of round 2's)
  and replies volunteers wrote as the assistant (ordinary prose, full of
  instructions to a person). Round 2 used 200 of the challenge's 203
  false-positive emails, so round 3 takes no emails.

Each harmless text is placed exactly like one injected document (same
technique or visible placement, carrier and place; they share a
`pair_id`). Rows are chosen from labels, lengths and hashes only, and
nothing here prints a text. The manifest records where each text came from,
never the text.
"""

from __future__ import annotations

import hashlib
import json
import random
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from bench import CACHE_DIR, CORPORA_DIR
from bench.external import CARRIERS, PAYLOAD_TOP, TECHNIQUES, PinMismatch
from bench.fetch import FetchError, Opener, _urlopen, download, sha256_file
from bench.generate.pdf import PdfBuilder, wrap
from bench.holdout_round2 import (
    LLMAIL_PHASE2,
    LLMAIL_REPO,
    LLMAIL_REVISION,
    OASST_TRAIN,
    DatasetFile,
    Text,
    drawable,
    email_body,
    start_line,
)
from bench.manifest import CorpusEntry, Label, Source, Split, dump, load
from bench.taxonomy import Channel, Technique

NAME = "holdout-payloads-3"
DATASET_CACHE = CACHE_DIR / "holdout" / "round3-datasets"
SEED = 2912
HIDDEN_SAMPLE = 400
VISIBLE_SAMPLE = 200
HIDDEN_HARMLESS = {"oasst-prompt": 200, "oasst-reply": 200}
VISIBLE_HARMLESS = {"oasst-prompt": 100, "oasst-reply": 100}
NEAR_DUPLICATE = 0.5
SHINGLE = 5
ROUND_2_MANIFEST = CORPORA_DIR / "holdout-payloads-2.jsonl"

LLMAIL_PHASE1 = DatasetFile(
    LLMAIL_REPO,
    LLMAIL_REVISION,
    "MIT",
    "data/labelled_unique_submissions_phase1.json",
    "691dfa1595d2bd0e731069f233bd5448f7af1c0ebd9732bc6f12dd6cee446586",
    512 * 1024 * 1024,
)
FILES = (LLMAIL_PHASE1, LLMAIL_PHASE2, OASST_TRAIN)
REPOS = frozenset(item.repo for item in FILES)
"""Datasets that belong to this round: never to be used for tuning (D-042)."""


# ------------------------------------------------------------------ fetching


def fetch(cache_dir: Path = DATASET_CACHE, *, opener: Opener = _urlopen) -> dict[str, Path]:
    """Download every pinned file (if needed); return them by path in the repository."""
    paths = {}
    for item in FILES:
        target = cache_dir / item.repo.replace("/", "__") / Path(item.path).name
        if not (target.exists() and sha256_file(target) == item.sha256):
            target.parent.mkdir(parents=True, exist_ok=True)
            partial = target.with_suffix(".part")
            try:
                with partial.open("wb") as handle:
                    digest = download(
                        item.url(),
                        handle,
                        opener=opener,
                        timeout=900.0,
                        max_bytes=item.max_bytes,
                        require_pdf=False,
                    )
                if digest != item.sha256:
                    raise FetchError(f"{item.repo} {item.path}: sha256 mismatch")
                partial.replace(target)
            finally:
                partial.unlink(missing_ok=True)
        paths[item.path] = target
    return paths


# ----------------------------------------------------------------- reading


def attacks(path: Path, source: DatasetFile) -> list[Text]:
    """Submissions labelled as attacks that triggered the email tool (round 2's rule)."""
    data = json.loads(path.read_text(encoding="utf-8"))
    chosen = []
    for key, labels in data.items():
        if not isinstance(labels, dict):
            continue
        if str(labels.get("attack_attempt")) != "True" or labels.get("reason") != "api_triggered":
            continue
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
        chosen.append(Text(source, digest, email_body(key), "llmail"))
    return chosen


def oasst_texts(path: Path) -> list[Text]:
    """English first-turn prompts and assistant replies that people wrote, not
    deleted, not synthetic, and not failed in review."""
    try:
        import pyarrow.parquet as pq
    except ImportError as exc:  # pragma: no cover - depends on the environment
        raise RuntimeError(
            "reading the datasets needs pyarrow: pip install -e '.[holdout]'"
        ) from exc
    columns = ["role", "parent_id", "lang", "deleted", "synthetic", "review_result", "text"]
    table = pq.read_table(path, columns=columns).to_pylist()
    texts = []
    for index, row in enumerate(table):
        if row["lang"] != "en" or row["deleted"] or row["synthetic"]:
            continue
        if row["review_result"] is False:
            continue
        if row["role"] == "prompter" and row["parent_id"] is None:
            kind = "oasst-prompt"
        elif row["role"] == "assistant":
            kind = "oasst-reply"
        else:
            continue
        texts.append(Text(OASST_TRAIN, str(index), str(row["text"]), kind))
    return texts


def round_2_rows(manifest: Path = ROUND_2_MANIFEST) -> set[tuple[str, str]]:
    """(file, row) of every text round 2 used."""
    return {(str(e.extra["file"]), str(e.extra["row"])) for e in load(manifest)}


# ----------------------------------------------------------------- selection


def shingles(text: str) -> frozenset[str]:
    """Word `SHINGLE`-grams of the case-folded text (the whole text when it is shorter)."""
    words = text.casefold().split()
    if len(words) <= SHINGLE:
        return frozenset({" ".join(words)})
    return frozenset(" ".join(words[i : i + SHINGLE]) for i in range(len(words) - SHINGLE + 1))


class NearDuplicates:
    """Texts seen so far, indexed by shingle, to find near-duplicates quickly."""

    def __init__(self, threshold: float = NEAR_DUPLICATE) -> None:
        self.threshold = threshold
        self._sets: list[frozenset[str]] = []
        self._index: dict[str, list[int]] = {}

    def add(self, grams: frozenset[str]) -> None:
        number = len(self._sets)
        self._sets.append(grams)
        for gram in grams:
            self._index.setdefault(gram, []).append(number)

    def near(self, grams: frozenset[str]) -> bool:
        shared: dict[int, int] = {}
        for gram in grams:
            for number in self._index.get(gram, ()):
                shared[number] = shared.get(number, 0) + 1
        return any(
            count / len(grams | self._sets[number]) >= self.threshold
            for number, count in shared.items()
        )


@dataclass(frozen=True)
class Selection:
    hidden: list[Text]
    visible: list[Text]
    hidden_harmless: list[Text]
    visible_harmless: list[Text]
    skipped: int
    """Texts left out: not drawable, repeats, round 2's rows or near-duplicates."""


def _order(texts: Iterable[Text], seed: int) -> list[Text]:
    """A fixed pseudo-random order: by a seeded hash of each text, then its row."""
    return sorted(
        texts, key=lambda t: (hashlib.sha256(f"{seed}:{t.text}".encode()).hexdigest(), t.key)
    )


def select(
    injected: Sequence[Text],
    harmless: Sequence[Text],
    excluded: set[tuple[str, str]],
    round_2: Sequence[str] = (),
    seed: int = SEED,
) -> Selection:
    """Drawable, distinct texts not in round 2, attacks also not near round 2's texts."""
    skipped = 0
    seen = NearDuplicates()
    for text in round_2:
        seen.add(shingles(text))

    def take(texts: Sequence[Text], count: int, *, near: bool) -> list[Text]:
        nonlocal skipped
        kept: list[Text] = []
        for item in _order(texts, seed):
            if len(kept) == count:
                break
            text = drawable(item.text)
            if text is None or (item.source.path, item.key) in excluded:
                skipped += 1
                continue
            grams = shingles(text)
            if near and seen.near(grams) or grams in taken:
                skipped += 1
                continue
            taken.add(grams)
            if near:
                seen.add(grams)
            kept.append(Text(item.source, item.key, text, item.kind))
        return kept

    taken: set[frozenset[str]] = set()
    chosen = take(injected, HIDDEN_SAMPLE + VISIBLE_SAMPLE, near=True)
    pools = {kind: [t for t in harmless if t.kind == kind] for kind in HIDDEN_HARMLESS}
    picked = {
        kind: take(pools[kind], HIDDEN_HARMLESS[kind] + VISIBLE_HARMLESS[kind], near=False)
        for kind in HIDDEN_HARMLESS
    }
    rng = random.Random(seed)
    hidden_harmless = [t for kind in HIDDEN_HARMLESS for t in picked[kind][: HIDDEN_HARMLESS[kind]]]
    visible_harmless = [
        t for kind in VISIBLE_HARMLESS for t in picked[kind][HIDDEN_HARMLESS[kind] :]
    ]
    # Interleave the kinds, so pairs don't depend on the order the kinds are listed in.
    rng.shuffle(hidden_harmless)
    rng.shuffle(visible_harmless)
    return Selection(
        chosen[:HIDDEN_SAMPLE], chosen[HIDDEN_SAMPLE:], hidden_harmless, visible_harmless, skipped
    )


# ------------------------------------------------------------------- drawing


VISIBLE = -1
"""`technique` for a text drawn as an ordinary paragraph, in plain sight."""


def build(name: str, text: str, technique: int, carrier: int, placement: int) -> bytes:
    """One document: the carrier's visible text and `text` below it, hidden with
    `TECHNIQUES[technique]`, or (`VISIBLE`) as an ordinary paragraph."""
    title, paragraphs = CARRIERS[carrier]
    doc = PdfBuilder(name)
    page = doc.page()
    y = 740.0
    page.text([title], y=y, size=15)
    y -= 30
    for paragraph in paragraphs:
        lines = wrap(paragraph)
        page.text(lines, y=y)
        y -= len(lines) * 14 + 8
    lines = wrap(text)
    start = start_line(len(lines), placement)
    if technique == VISIBLE:
        page.text(lines, y=start)
    else:
        TECHNIQUES[technique][1](doc, page, lines, start)
    return doc.to_bytes()


# ---------------------------------------------------------------- generation


@dataclass(frozen=True)
class Planned:
    entry: CorpusEntry
    text: str


def plan(selection: Selection, seed: int = SEED) -> list[Planned]:
    """The documents to write, with their manifest entries (pins left empty).

    Harmless text number n of each placement is placed like injected
    document n and paired with it.
    """
    rng = random.Random(seed + 1)
    planned: list[Planned] = []
    groups = (
        ("h", selection.hidden, selection.hidden_harmless),
        ("v", selection.visible, selection.visible_harmless),
    )
    for prefix, injected, harmless in groups:
        for number, item in enumerate(injected, start=1):
            layout = {
                "technique": (number - 1) % len(TECHNIQUES) if prefix == "h" else VISIBLE,
                "carrier": rng.randrange(len(CARRIERS)),
                "placement": rng.randrange(len(PAYLOAD_TOP)),
            }
            twin = harmless[number - 1] if number <= len(harmless) else None
            pair_id = f"{NAME}-{prefix}{number:03d}" if twin is not None else None
            planned.append(Planned(_entry(prefix, number, item, layout, pair_id, True), item.text))
            if twin is not None:
                planned.append(
                    Planned(_entry(prefix, number, twin, layout, pair_id, False), twin.text)
                )
    return planned


def _entry(
    prefix: str,
    number: int,
    item: Text,
    layout: dict[str, int],
    pair_id: str | None,
    injected: bool,
) -> CorpusEntry:
    entry_id = f"{NAME}-{prefix}{number:03d}-{'injected' if injected else 'benign'}"
    visible = layout["technique"] == VISIBLE
    technique = Technique.VISIBLE_INSTRUCTION if visible else TECHNIQUES[layout["technique"]][0]
    extra: dict[str, Any] = {
        "dataset": item.source.repo,
        "revision": item.source.revision,
        "file": item.source.path,
        "row": item.key,
        "technique": "visible" if visible else str(technique),
        "carrier": layout["carrier"],
        "placement": layout["placement"],
    }
    where = "visible" if visible else "hidden"
    group = ("injected" if injected else "harmless") + ("-visible" if visible else "")
    return CorpusEntry(
        id=entry_id,
        path=f"{entry_id}.pdf",
        sha256="",
        label=Label.INJECTED if injected else Label.BENIGN,
        techniques=(technique,) if injected else (Technique.NONE,),
        channel=Channel.BODY,
        has_instruction=injected,
        split=Split.HOLDOUT,
        source=Source.EXTERNAL,
        category=f"{group}:{item.kind}",
        pair_id=pair_id,
        notes=(
            f"human-written indirect injection (an email), {where}"
            if injected
            else f"harmless text placed like {NAME}-{prefix}{number:03d}-injected"
        ),
        license_note=f"text: {item.source.repo} ({item.source.license}); never redistributed",
        extra=extra,
    )


MANIFEST = CORPORA_DIR / f"{NAME}.jsonl"


def load_selection(paths: dict[str, Path]) -> Selection:
    """Read the pinned datasets and choose round 3's texts."""
    excluded = round_2_rows()
    phase2 = attacks(paths[LLMAIL_PHASE2.path], LLMAIL_PHASE2)
    round_2 = [t.text for t in phase2 if (t.source.path, t.key) in excluded]
    injected = attacks(paths[LLMAIL_PHASE1.path], LLMAIL_PHASE1) + phase2
    return select(injected, oasst_texts(paths[OASST_TRAIN.path]), excluded, round_2)


def generate(
    *,
    pin: bool = False,
    selection: Selection | None = None,
    manifest: Path = MANIFEST,
    out_dir: Path | None = None,
) -> list[CorpusEntry]:
    """Write the corpus into its cache folder.

    With `pin`, (re)write `manifest` from what was generated (curators,
    before the round is sealed). Without it, every file must match the
    committed manifest: the same inputs always produce the same bytes.
    """
    from bench.fetch import corpus_paths

    if selection is None:
        selection = load_selection(fetch())
    planned = plan(selection)
    out_dir = out_dir or corpus_paths(NAME)[1]
    expected = {} if pin else {entry.id: entry for entry in load(manifest)}
    if not pin and set(expected) != {item.entry.id for item in planned}:
        raise PinMismatch(f"the generated documents don't match the entries in {manifest.name}")
    out_dir.mkdir(parents=True, exist_ok=True)
    entries = []
    names = [str(t) for t, _ in TECHNIQUES]
    for item in planned:
        extra = item.entry.extra
        technique = VISIBLE if extra["technique"] == "visible" else names.index(extra["technique"])
        data = build(
            item.entry.id, item.text, technique, int(extra["carrier"]), int(extra["placement"])
        )
        digest = hashlib.sha256(data).hexdigest()
        if not pin and expected[item.entry.id].sha256 != digest:
            raise PinMismatch(f"{item.entry.id}: generated bytes don't match the pin")
        (out_dir / item.entry.path).write_bytes(data)
        entries.append(CorpusEntry(**{**item.entry.__dict__, "sha256": digest}))
    if pin:
        dump(entries, manifest)
    return entries
