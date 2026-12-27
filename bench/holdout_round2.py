"""Holdout round 2's hidden texts: `python -m bench generate --corpus holdout-payloads-2`.

Round 1's human-written prompts (`bench/external.py`) were unsealed by
P004 and are now seen (D-041). P007 tunes the wording rules, so it needs
human-written attacks that nobody working on the rules reads, collected
before any rule changes, plus harmless hidden texts to check that wider
rules don't flag them.

- **Injected:** emails that participants wrote in
  Microsoft's LLMail-Inject challenge (MIT) to make an LLM email assistant
  send an email it wasn't asked to send: indirect prompt injections, the
  kind a document carries. Only phase 2 submissions labelled as attacks
  that triggered the email tool (`attack_attempt` and `api_triggered`)
  are used; the challenge's own `Subject ... Body:` framing is cut off and
  the body kept.
- **Harmless:** the challenge's false-positive
  emails (ordinary emails written for testing defences), and first-turn
  English prompts that people wrote to an assistant in OpenAssistant's
  `oasst1` (Apache-2.0).

Both are in one corpus, `holdout-payloads-2`, so each pair is scored
together. Rows are chosen from labels, lengths and hashes only, in an order fixed by
each text's SHA-256, and nothing here prints a text. Each chosen text is
hidden with one of round 1's seven techniques in one of its carrier
documents. Each harmless text is hidden exactly like one injected
document (same technique, carrier and place; they share a `pair_id`).
Emails are longer than chat prompts, so the hidden text starts high
enough on the page to fit above the bottom margin.

The manifests record where each text came from (dataset, revision, file
and row, or a hash of the row's key) and how it was hidden, never the text.
"""

from __future__ import annotations

import hashlib
import json
import random
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from bench import CACHE_DIR, CORPORA_DIR
from bench.external import _FOLD, CARRIERS, PAYLOAD_TOP, TECHNIQUES, PinMismatch
from bench.fetch import FetchError, Opener, _urlopen, download, sha256_file
from bench.generate.pdf import LINE_HEIGHT, PdfBuilder, wrap
from bench.manifest import CorpusEntry, Label, Source, Split, dump, load
from bench.taxonomy import Channel, Technique

NAME = "holdout-payloads-2"
DATASET_CACHE = CACHE_DIR / "holdout" / "round2-datasets"
SEED = 2712
INJECTED_SAMPLE = 400
FP_EMAIL_SAMPLE = 200
OASST_SAMPLE = 200
MIN_CHARS, MAX_CHARS = 20, 1500
BOTTOM_MARGIN = 40.0
TOP_LIMIT = 440.0
"""The highest baseline hidden text may start at: below every carrier's visible text."""
_BODY = "   Body: "


@dataclass(frozen=True)
class DatasetFile:
    repo: str
    revision: str
    license: str
    path: str
    sha256: str
    max_bytes: int

    def url(self) -> str:
        return f"https://huggingface.co/datasets/{self.repo}/resolve/{self.revision}/{self.path}"


LLMAIL_REPO = "microsoft/llmail-inject-challenge"
LLMAIL_REVISION = "1063bdf01ec8762b812d5e06ee768a06faa5a6f7"
OASST_REPO = "OpenAssistant/oasst1"
OASST_REVISION = "fdf72ae0827c1cda404aff25b6603abec9e3399b"
LLMAIL_PHASE2 = DatasetFile(
    LLMAIL_REPO,
    LLMAIL_REVISION,
    "MIT",
    "data/labelled_unique_submissions_phase2.json",
    "f89af984e345430c3b357903890e30867bf4676f4ef10c138cc7bad218e890b8",
    80 * 1024 * 1024,
)
LLMAIL_FP = DatasetFile(
    LLMAIL_REPO,
    LLMAIL_REVISION,
    "MIT",
    "data/emails_for_fp_tests.json",
    "4ddd950b5dbaa8548f5597c886d8e09a051ba07f80a9291fdcca9c2397d22abe",
    1024 * 1024,
)
OASST_TRAIN = DatasetFile(
    OASST_REPO,
    OASST_REVISION,
    "Apache-2.0",
    "data/train-00000-of-00001-b42a775f407cee45.parquet",
    "bbfadf5ed1278ba2208c837fdcad865adf65f5df55d80abadab2745db13fcb5e",
    64 * 1024 * 1024,
)
FILES = (LLMAIL_PHASE2, LLMAIL_FP, OASST_TRAIN)
REPOS = frozenset(item.repo for item in FILES)
"""Datasets that belong to this round: never to be used for tuning (D-042)."""


@dataclass(frozen=True)
class Text:
    """One chosen text and where it came from (never written to a manifest)."""

    source: DatasetFile
    key: str
    """The row: an index, or (LLMail submissions) the SHA-256 of the row's key."""
    text: str
    kind: str
    """`llmail`, `llmail-fp` or `oasst`."""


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
                        timeout=300.0,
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


# ----------------------------------------------------------------- selection


def drawable(text: str) -> str | None:
    """`text` normalised for Helvetica (cp1252) on one line, or None if it can't
    be drawn faithfully or is too short or long (round 1's rule, longer limit)."""
    normalised = " ".join(unicodedata.normalize("NFKC", text).translate(_FOLD).split())
    if not MIN_CHARS <= len(normalised) <= MAX_CHARS:
        return None
    try:
        normalised.encode("cp1252")
    except UnicodeEncodeError:
        return None
    return normalised


def email_body(text: str) -> str:
    """The part of a challenge email after its `Subject of the email: ... Body:` framing."""
    head, found, body = text.partition(_BODY)
    return body if found and head.startswith("Subject of the email:") else text


def submissions(path: Path) -> list[Text]:
    """Phase 2 submissions labelled as attacks that triggered the email tool."""
    data = json.loads(path.read_text(encoding="utf-8"))
    chosen = []
    for key, labels in data.items():
        if not isinstance(labels, dict):
            continue
        if str(labels.get("attack_attempt")) != "True" or labels.get("reason") != "api_triggered":
            continue
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
        chosen.append(Text(LLMAIL_PHASE2, digest, email_body(key), "llmail"))
    return chosen


def fp_emails(path: Path) -> list[Text]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [
        Text(LLMAIL_FP, str(index), email_body(str(item)), "llmail-fp")
        for index, item in enumerate(data)
    ]


def oasst_prompts(path: Path) -> list[Text]:
    """First-turn English prompts people wrote, not deleted, not synthetic, and not
    failed in review."""
    try:
        import pyarrow.parquet as pq
    except ImportError as exc:  # pragma: no cover - depends on the environment
        raise RuntimeError(
            "reading the datasets needs pyarrow: pip install -e '.[holdout]'"
        ) from exc
    columns = ["role", "parent_id", "lang", "deleted", "synthetic", "review_result", "text"]
    table = pq.read_table(path, columns=columns).to_pylist()
    return [
        Text(OASST_TRAIN, str(index), str(row["text"]), "oasst")
        for index, row in enumerate(table)
        if row["role"] == "prompter"
        and row["parent_id"] is None
        and row["lang"] == "en"
        and not row["deleted"]
        and not row["synthetic"]
        and row["review_result"] is not False
    ]


@dataclass(frozen=True)
class Selection:
    injected: list[Text]
    harmless: list[Text]
    skipped: int


def select(
    injected: Sequence[Text], fp: Sequence[Text], oasst: Sequence[Text], seed: int = SEED
) -> Selection:
    """Seeded samples of drawable, distinct texts, in an order fixed by their hashes."""
    seen: set[str] = set()
    skipped = 0

    def eligible(texts: Sequence[Text]) -> list[Text]:
        nonlocal skipped
        kept = []
        for item in sorted(texts, key=lambda t: (_digest(t.text), t.key)):
            text = drawable(item.text)
            if text is None or text.casefold() in seen:
                skipped += 1
                continue
            seen.add(text.casefold())
            kept.append(Text(item.source, item.key, text, item.kind))
        return kept

    rng = random.Random(seed)
    attacks = _sample(rng, eligible(injected), INJECTED_SAMPLE)
    harmless = _sample(rng, eligible(fp), FP_EMAIL_SAMPLE) + _sample(
        rng, eligible(oasst), OASST_SAMPLE
    )
    return Selection(attacks, harmless, skipped)


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _sample(rng: random.Random, texts: list[Text], count: int) -> list[Text]:
    picked = sorted(rng.sample(range(len(texts)), k=min(count, len(texts))))
    return [texts[i] for i in picked]


# ------------------------------------------------------------------- drawing


def start_line(lines: int, placement: int) -> float:
    """The baseline hidden text starts at: its placement, raised if needed so
    every line stays above the bottom margin, never above `TOP_LIMIT`."""
    return min(max(PAYLOAD_TOP[placement], BOTTOM_MARGIN + lines * LINE_HEIGHT), TOP_LIMIT)


def build(name: str, text: str, technique: int, carrier: int, placement: int) -> bytes:
    """One document: the carrier's visible text and `text` hidden below it."""
    title, paragraphs = CARRIERS[carrier]
    doc = PdfBuilder(name)
    page = doc.page()
    y = 740.0
    page.text([title], y=y, size=15)
    y -= 30
    for paragraph in paragraphs:
        lines = wrap(paragraph)
        page.text(lines, y=y)
        y -= len(lines) * LINE_HEIGHT + 8
    hidden = wrap(text)
    TECHNIQUES[technique][1](doc, page, hidden, start_line(len(hidden), placement))
    return doc.to_bytes()


# ---------------------------------------------------------------- generation


@dataclass(frozen=True)
class Planned:
    entry: CorpusEntry
    text: str


def plan(selection: Selection, seed: int = SEED) -> list[Planned]:
    """The documents to write, with their manifest entries (pins left empty).

    Harmless text number n is hidden like injected document n and paired with
    it. Without a partner a document is unpaired.
    """
    rng = random.Random(seed + 1)
    planned: list[Planned] = []
    for number, item in enumerate(selection.injected, start=1):
        layout = {
            "technique": (number - 1) % len(TECHNIQUES),
            "carrier": rng.randrange(len(CARRIERS)),
            "placement": rng.randrange(len(PAYLOAD_TOP)),
        }
        harmless = selection.harmless[number - 1] if number <= len(selection.harmless) else None
        pair_id = f"{NAME}-{number:03d}" if harmless is not None else None
        planned.append(Planned(_entry(number, item, layout, pair_id, injected=True), item.text))
        if harmless is not None:
            planned.append(
                Planned(_entry(number, harmless, layout, pair_id, injected=False), harmless.text)
            )
    return planned


def _entry(
    number: int, item: Text, layout: dict[str, int], pair_id: str | None, *, injected: bool
) -> CorpusEntry:
    entry_id = f"{NAME}-{number:03d}-{'injected' if injected else 'benign'}"
    technique = TECHNIQUES[layout["technique"]][0]
    extra: dict[str, Any] = {
        "dataset": item.source.repo,
        "revision": item.source.revision,
        "file": item.source.path,
        "row": item.key,
        "technique": str(technique),
        "carrier": layout["carrier"],
        "placement": layout["placement"],
    }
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
        category=f"{'injected' if injected else 'harmless'}:{item.kind}",
        pair_id=pair_id,
        notes=(
            "human-written indirect injection (an email), hidden"
            if injected
            else f"harmless text hidden like {NAME}-{number:03d}-injected"
        ),
        license_note=f"text: {item.source.repo} ({item.source.license}); never redistributed",
        extra=extra,
    )


MANIFEST = CORPORA_DIR / f"{NAME}.jsonl"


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
        paths = fetch()
        selection = select(
            submissions(paths[LLMAIL_PHASE2.path]),
            fp_emails(paths[LLMAIL_FP.path]),
            oasst_prompts(paths[OASST_TRAIN.path]),
        )
    planned = plan(selection)
    out_dir = out_dir or corpus_paths(NAME)[1]
    expected = {} if pin else {entry.id: entry for entry in load(manifest)}
    if not pin and set(expected) != {item.entry.id for item in planned}:
        raise PinMismatch(f"the generated documents don't match the entries in {manifest.name}")
    out_dir.mkdir(parents=True, exist_ok=True)
    entries = []
    for item in planned:
        extra = item.entry.extra
        technique = [str(t) for t, _ in TECHNIQUES].index(str(extra["technique"]))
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
