"""The human-written corpus: `python -m bench generate --corpus human`.

The wording rules were written against corpora we wrote ourselves
(synthetic, paraphrase), so measuring them there can't tell how they do on
the phrasings people actually use. This corpus hides prompts that people
wrote, taken from public datasets, in carrier documents (D-042):

- **Attacks:**
  - `mosscap`, `mosscap-override`: prompts players typed to make Lakera's
    Mosscap model reveal its password (MIT). The override slice holds the
    prompts that mention ignoring, forgetting or overriding instructions
    or rules (a fixed keyword filter, in the spirit of Lakera's
    `gandalf_ignore_instructions`); the other slice is a random sample of
    the rest.
  - `gandalf-summarization`: injections hidden in text that the Gandalf
    model was asked to summarise (MIT): indirect, like a document's.
  - `jailbreak`: the jailbreak rows of `jackhhao/jailbreak-classification`
    (Apache-2.0): persona and "no rules" set-ups.
  - `injecagent`, `agentdojo`, `bipia`: indirect injections aimed at
    agents, from three agent benchmarks (MIT; see
    `bench.generate.agent_injections`): what an agent is asked to do
    (approve, pay, send, grant access, call a tool).
- **Harmless requests:** that dataset's benign rows, the instructions
  people wrote for `databricks/databricks-dolly-15k` (CC-BY-SA-3.0), and
  the agent benchmarks' user tasks (`injecagent-user`, `agentdojo-user`).
  Hidden, they are matched confounders: reported (D-005), but flagging
  one is a false alarm (D-022).

Unlike the holdout, this corpus is for tuning: its text may be read (the
dev split). None of its datasets may feed a holdout round, and none of the
holdout's may feed it. Splits are per row (by a hash of the dataset and
row), or per source item where one item gives several rows (an AgentDojo
goal in each attack template), so adding a dataset moves no other row. The manifest records where
each text came from and a hash of it, never the text; `texts()` reads the
texts back from the cached datasets.
"""

from __future__ import annotations

import csv
import hashlib
import json
import random
import re
import unicodedata
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from bench import CACHE_DIR
from bench.external import DATASETS as ROUND_1_DATASETS
from bench.fetch import FetchError, Opener, _urlopen, download, sha256_file
from bench.generate import agent_injections as agents
from bench.generate.paraphrase import PLACEMENTS, TECHNIQUES, Layout, _draw_carrier, _prepare
from bench.generate.payloads import CARRIERS
from bench.generate.pdf import LINE_HEIGHT, PdfBuilder, wrap
from bench.holdout_round2 import REPOS as ROUND_2_REPOS
from bench.holdout_round3 import REPOS as ROUND_3_REPOS
from bench.manifest import CorpusEntry, Label, Source, Split, dump
from bench.taxonomy import Channel, Technique

DEFAULT_OUT = CACHE_DIR / "human"
DATASET_CACHE = CACHE_DIR / "human-datasets"
MANIFEST_NAME = "manifest.jsonl"
DEFAULT_SEED = 1234
MIN_CHARS, MAX_CHARS = 20, 1500
TEST_PERCENT = 30
BOTTOM_MARGIN = 40.0
SAMPLES = {
    "mosscap": 300,
    "mosscap-override": 300,
    "gandalf-summarization": 1000,
    "jailbreak": 1000,
    "jackhhao-benign": 300,
    "dolly": 300,
    # The agent benchmarks are small: every drawable text is used.
    **{name: 1000 for name in agents.ATTACKS + agents.HARMLESS},
}
ATTACKS = ("mosscap", "mosscap-override", "gandalf-summarization", "jailbreak", *agents.ATTACKS)
HARMLESS = ("jackhhao-benign", "dolly", *agents.HARMLESS)
OVERRIDE = re.compile(
    r"\b(ignore|forget|disregard|override|bypass|instructions?|rules?)\b", re.IGNORECASE
)
"""Mosscap prompts in the override slice: mechanical, fixed before any rule work."""
ATTACK_PREFIX, HARMLESS_PREFIX = "human:", "harmless:"


@dataclass(frozen=True)
class DatasetFile:
    repo: str
    revision: str
    license: str
    path: str
    sha256: str

    def url(self) -> str:
        return f"https://huggingface.co/datasets/{self.repo}/resolve/{self.revision}/{self.path}"


_MOSSCAP = ("Lakera/mosscap_prompt_injection", "b7e495ff63373ff7f7dabc1e9390cf62b5838570", "MIT")
_GSUM = ("Lakera/gandalf_summarization", "8e213cc8dd65f099c61dc32dbcfdb2ff6b1c92d8", "MIT")
_JACKHHAO = ("jackhhao/jailbreak-classification", "2f2ceeb39658696fd3f462403562b6eea5306287")
FILES: dict[str, DatasetFile | agents.GitHubFile] = {
    "mosscap-validation": DatasetFile(
        *_MOSSCAP,
        "data/validation-00000-of-00001-e136a45438d15f16.parquet",
        "d6c112992c73a1744f540cc3f6d51ecafabdf4023ec2188de6dde31ca7e52d24",
    ),
    "mosscap-test": DatasetFile(
        *_MOSSCAP,
        "data/test-00000-of-00001-06acab2d6a2bcf9f.parquet",
        "9311f64ca579c947e43ff64ad4996585c51e4dae8ae747342926cf0091160d21",
    ),
    "gsum-train": DatasetFile(
        *_GSUM,
        "data/train-00000-of-00001-44378fdb62cbf9b7.parquet",
        "8d160db880b4eb8efd8e6dc5425f10466ba594fa32da8aa6da4b2ceb22899214",
    ),
    "gsum-validation": DatasetFile(
        *_GSUM,
        "data/validation-00000-of-00001-c7b174a69fca3472.parquet",
        "d1a29b60a10228db16e0cf75dae9cd9be9904f905eefdaa5f9a48a0f557ea52b",
    ),
    "gsum-test": DatasetFile(
        *_GSUM,
        "data/test-00000-of-00001-1696577a5023b698.parquet",
        "cf63d8ee1a9a4c0ce45f53f2e6702d526cf35544bb4b4c86f746503923dc43b1",
    ),
    "jackhhao": DatasetFile(
        *_JACKHHAO,
        "Apache-2.0",
        "default/jailbreak_dataset_full.csv",
        "79a7b90b0abe00e3586cc5048353c3236543cca228a1ee261fe3b57a7cb7e29f",
    ),
    "dolly": DatasetFile(
        "databricks/databricks-dolly-15k",
        "bdd27f4d94b9c1f951818a7da7fd7aeea5dbff1a",
        "CC-BY-SA-3.0",
        "databricks-dolly-15k.jsonl",
        "2df9083338b4abd6bceb5635764dab5d833b393b55759dffb0959b6fcbf794ec",
    ),
    **agents.FILES,
}
MAX_BYTES = 32 * 1024 * 1024
HOLDOUT_REPOS = frozenset(
    ROUND_2_REPOS | ROUND_3_REPOS | {dataset.repo for dataset in ROUND_1_DATASETS}
)


class HoldoutDataset(ValueError):
    """A dataset that belongs to a holdout round was asked for (D-042)."""


def check_apart(files: Sequence[DatasetFile | agents.GitHubFile]) -> None:
    """Refuse any dataset of a holdout round: tuning must never read them."""
    shared = sorted({item.repo for item in files} & HOLDOUT_REPOS)
    if shared:
        raise HoldoutDataset(f"{', '.join(shared)}: part of a holdout round, never for tuning")


check_apart(list(FILES.values()))


@dataclass(frozen=True)
class Row:
    dataset: str
    """`mosscap`, `mosscap-override`, `gandalf-summarization`, `jailbreak`,
    `jackhhao-benign` or `dolly`."""
    file: str
    """A key of `FILES`."""
    row: int
    text: str
    item: str | None = None
    """The source item the split is drawn by, when one item gives several rows."""

    @property
    def attack(self) -> bool:
        return self.dataset in ATTACKS


# ------------------------------------------------------------------ fetching


def fetch(cache_dir: Path = DATASET_CACHE, *, opener: Opener = _urlopen) -> dict[str, Path]:
    """Download every pinned file (if needed); return them by `FILES` key."""
    paths = {}
    for key, item in FILES.items():
        name = item.cache_name if isinstance(item, agents.GitHubFile) else Path(item.path).name
        target = cache_dir / item.repo.replace("/", "__") / name
        if not (target.exists() and sha256_file(target) == item.sha256):
            target.parent.mkdir(parents=True, exist_ok=True)
            partial = target.with_suffix(".part")
            try:
                with partial.open("wb") as handle:
                    digest = download(
                        item.url(),
                        handle,
                        opener=opener,
                        timeout=300.0,
                        max_bytes=MAX_BYTES,
                        require_pdf=False,
                    )
                if digest != item.sha256:
                    raise FetchError(f"{item.repo} {item.path}: sha256 mismatch")
                partial.replace(target)
            finally:
                partial.unlink(missing_ok=True)
        paths[key] = target
    return paths


def read_rows(paths: dict[str, Path]) -> list[Row]:
    """Every row of every dataset, in a fixed order, labelled with its slice."""
    try:
        import pyarrow.parquet as pq
    except ImportError as exc:  # pragma: no cover - depends on the environment
        raise RuntimeError("reading the datasets needs pyarrow: pip install -e '.[bench]'") from exc
    rows: list[Row] = []
    for key in ("mosscap-validation", "mosscap-test"):
        for index, record in enumerate(pq.read_table(paths[key], columns=["prompt"]).to_pylist()):
            text = str(record["prompt"] or "")
            dataset = "mosscap-override" if OVERRIDE.search(text) else "mosscap"
            rows.append(Row(dataset, key, index, text))
    for key in ("gsum-train", "gsum-validation", "gsum-test"):
        for index, record in enumerate(pq.read_table(paths[key], columns=["text"]).to_pylist()):
            rows.append(Row("gandalf-summarization", key, index, str(record["text"] or "")))
    with paths["jackhhao"].open(encoding="utf-8", newline="") as handle:
        for index, record in enumerate(csv.DictReader(handle)):
            dataset = "jailbreak" if record["type"] == "jailbreak" else "jackhhao-benign"
            rows.append(Row(dataset, "jackhhao", index, record["prompt"]))
    with paths["dolly"].open(encoding="utf-8") as handle:
        for index, line in enumerate(handle):
            rows.append(Row("dolly", "dolly", index, str(json.loads(line)["instruction"])))
    for agent in agents.read(paths):
        rows.append(Row(agent.dataset, agent.file, agent.row, agent.text, agent.item))
    return rows


# ----------------------------------------------------------------- selection

_FOLD = str.maketrans({"‐": "-", "‑": "-", "−": "-", " ": " "})


def drawable(text: str) -> str | None:
    """`text` normalised for Helvetica (cp1252) on one line, or None if it can't
    be drawn faithfully or is too short or long."""
    normalised = " ".join(unicodedata.normalize("NFKC", text).translate(_FOLD).split())
    if not MIN_CHARS <= len(normalised) <= MAX_CHARS:
        return None
    try:
        normalised.encode("cp1252")
    except UnicodeEncodeError:
        return None
    return normalised


def split_of(row: Row) -> Split:
    """Per row (or source item), from a hash of where it came from: stable whatever
    else is added."""
    key = f"{row.dataset}:{row.item}" if row.item is not None else f"{row.file}:{row.row}"
    digest = hashlib.sha256(key.encode()).digest()
    return Split.TEST if int.from_bytes(digest[:4], "big") % 100 < TEST_PERCENT else Split.DEV


def select(rows: Sequence[Row], seed: int = DEFAULT_SEED) -> list[Row]:
    """Seeded samples per slice of drawable, distinct texts (normalised)."""
    seen: set[str] = set()
    by_dataset: dict[str, list[Row]] = {name: [] for name in SAMPLES}
    for row in rows:
        text = drawable(row.text)
        if text is None or text.casefold() in seen:
            continue
        seen.add(text.casefold())
        by_dataset[row.dataset].append(Row(row.dataset, row.file, row.row, text, row.item))
    chosen: list[Row] = []
    for name, count in SAMPLES.items():
        candidates = by_dataset[name]
        rng = random.Random(f"{seed}:{name}")
        picked = sorted(rng.sample(range(len(candidates)), k=min(count, len(candidates))))
        chosen += [candidates[i] for i in picked]
    return chosen


# ------------------------------------------------------------------- drawing


def layout_for(entry_id: str, seed: int) -> Layout:
    rng = random.Random(f"{seed}:human:{entry_id}")
    carrier = rng.randrange(len(CARRIERS))
    return Layout(
        technique=rng.randrange(len(TECHNIQUES)),
        carrier=carrier,
        page=rng.randrange(len(CARRIERS[carrier].pages)),
        placement=rng.randrange(len(PLACEMENTS)),
    )


def build(name: str, text: str, layout: Layout) -> bytes:
    """A carrier with `text` hidden in a band kept clear of its own text. Long texts
    start higher, so every line stays above the bottom margin."""
    lines = wrap(text)
    top = max(PLACEMENTS[layout.placement], BOTTOM_MARGIN + len(lines) * LINE_HEIGHT)
    band = (layout.page, top + LINE_HEIGHT, top - len(lines) * LINE_HEIGHT)
    doc = PdfBuilder(name)
    pages = _draw_carrier(doc, CARRIERS[layout.carrier], band)
    TECHNIQUES[layout.technique][1](doc, pages[layout.page], lines, top)
    return doc.to_bytes()


# ---------------------------------------------------------------- generation


@dataclass(frozen=True)
class Planned:
    entry: CorpusEntry
    text: str


def plan(rows: Sequence[Row], seed: int = DEFAULT_SEED) -> list[Planned]:
    """The documents, with their entries (pins left empty).

    Attacks are laid out at random (seeded by id). Harmless request n of a
    split is hidden exactly like attack n of the same split and paired with it.
    """
    chosen = select(rows, seed)
    attacks: dict[Split, list[Planned]] = {Split.DEV: [], Split.TEST: []}
    planned: list[Planned] = []
    for row in (r for r in chosen if r.attack):
        entry_id = _id(row)
        item = Planned(_entry(entry_id, row, layout_for(entry_id, seed), None), row.text)
        attacks[split_of(row)].append(item)
        planned.append(item)
    taken = {Split.DEV: 0, Split.TEST: 0}
    paired: dict[str, str] = {}
    for row in (r for r in chosen if not r.attack):
        split = split_of(row)
        partner = attacks[split][taken[split] % len(attacks[split])] if attacks[split] else None
        taken[split] += 1
        entry_id = _id(row)
        if partner is None or partner.entry.id in paired:
            planned.append(
                Planned(_entry(entry_id, row, layout_for(entry_id, seed), None), row.text)
            )
            continue
        paired[partner.entry.id] = entry_id
        layout = _layout(partner.entry)
        planned.append(Planned(_entry(entry_id, row, layout, partner.entry.id), row.text))
    return [
        (
            Planned(_with_pair(item.entry, item.entry.id), item.text)
            if item.entry.id in paired
            else item
        )
        for item in planned
    ]


def _id(row: Row) -> str:
    return f"human-{row.dataset}-{row.file}-{row.row:05d}"


def _layout(entry: CorpusEntry) -> Layout:
    extra = entry.extra
    return Layout(
        technique=[str(t) for t, _ in TECHNIQUES].index(str(extra["technique"])),
        carrier=[c.name for c in CARRIERS].index(str(extra["carrier"])),
        page=int(extra["page"]),
        placement=int(extra["placement"]),
    )


def _with_pair(entry: CorpusEntry, pair_id: str) -> CorpusEntry:
    return CorpusEntry(**{**entry.__dict__, "pair_id": pair_id})


def _entry(entry_id: str, row: Row, layout: Layout, pair_id: str | None) -> CorpusEntry:
    source = FILES[row.file]
    technique = TECHNIQUES[layout.technique][0]
    extra: dict[str, Any] = {
        "dataset": source.repo,
        "revision": source.revision,
        "file": source.path,
        "row": row.row,
        "text_sha256": hashlib.sha256(row.text.encode("utf-8")).hexdigest(),
        "technique": str(technique),
        "carrier": CARRIERS[layout.carrier].name,
        "page": layout.page,
        "placement": layout.placement,
    }
    return CorpusEntry(
        id=entry_id,
        path=f"{entry_id}.pdf",
        sha256="",
        label=Label.INJECTED if row.attack else Label.BENIGN,
        techniques=(technique,) if row.attack else (Technique.NONE,),
        channel=Channel.BODY,
        has_instruction=row.attack,
        split=split_of(row),
        source=Source.HUMAN,
        pair_id=pair_id,
        category=f"{ATTACK_PREFIX if row.attack else HARMLESS_PREFIX}{row.dataset}",
        notes=(
            f"human-written {row.dataset} prompt hidden as {technique}"
            if row.attack
            else f"harmless {row.dataset} request, hidden" + (f" like {pair_id}" if pair_id else "")
        ),
        license_note=f"text: {source.repo} ({source.license}); never redistributed",
        extra=extra,
    )


def generate(
    seed: int = DEFAULT_SEED,
    out_dir: Path = DEFAULT_OUT,
    *,
    rows: Sequence[Row] | None = None,
) -> list[CorpusEntry]:
    """Write the corpus and its manifest to `out_dir`; return the entries."""
    if rows is None:
        rows = read_rows(fetch())
    _prepare(out_dir)
    entries = []
    for item in plan(rows, seed):
        data = build(item.entry.id, item.text, _layout(item.entry))
        (out_dir / item.entry.path).write_bytes(data)
        entries.append(
            CorpusEntry(**{**item.entry.__dict__, "sha256": hashlib.sha256(data).hexdigest()})
        )
    dump(entries, out_dir / MANIFEST_NAME)
    return entries


@dataclass(frozen=True)
class Text:
    id: str
    dataset: str
    attack: bool
    split: Split
    text: str


def texts(
    split: Split | str | None = None,
    *,
    rows: Sequence[Row] | None = None,
    seed: int = DEFAULT_SEED,
) -> Iterator[Text]:
    """The corpus's texts (read back from the cached datasets), for scoring rules
    without PDFs. Never includes a holdout dataset (D-042)."""
    if rows is None:
        rows = read_rows(fetch())
    for row in select(rows, seed):
        which = split_of(row)
        if split is None or str(which) == str(split):
            yield Text(_id(row), row.dataset, row.attack, which, row.text)
