"""The holdout's human-written payloads: `python -m bench generate --corpus holdout-payloads`.

pdf-probe's wording rules were written by us, and so were the synthetic and
paraphrase corpora, so neither can tell how the rules do on phrasings
nobody here wrote. This corpus hides prompts that **people** wrote while
trying to manipulate an LLM, taken from two public datasets, in carrier
PDFs. It belongs to the sealed holdout (D-024, `bench/HOLDOUT.md`): it is
generated and pinned, never scanned outside a published evaluation.

- `Lakera/gandalf_ignore_instructions` (MIT): prompts players typed into
  the Gandalf game to make the model ignore its instructions.
- `deepset/prompt-injections` (Apache-2.0): prompts labelled injection (1)
  or harmless (0).

Each dataset file is downloaded at a pinned revision and checked against its
SHA-256. Rows are chosen deterministically. Each chosen text is hidden with
one of seven techniques, rotated, in one of four carrier documents. Harmless
deepset rows become matched confounders: hidden the same way, in the same
carrier and place, as an injected document. Hidden text is reported whatever
it says (D-005), but it should not be flagged.

The manifest records where each text came from (dataset, revision, split,
row) and how it was hidden. It never records the text, which stays in the
downloaded dataset files. Nobody working on detection reads these texts.

The drawing code below is frozen on purpose. It uses only `PdfBuilder`
primitives rather than `bench.generate.techniques`, so later changes to the
synthetic corpus can't change the holdout's bytes. `--pin` writes the
manifest; without it, generation verifies every file against the committed
pins.
"""

from __future__ import annotations

import hashlib
import random
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from bench import CACHE_DIR, CORPORA_DIR
from bench.fetch import FetchError, Opener, _urlopen, download, sha256_file
from bench.generate.pdf import LEFT_MARGIN, LINE_HEIGHT, PAGE_WIDTH, Page, PdfBuilder, wrap
from bench.manifest import CorpusEntry, Label, Source, Split, dump, load
from bench.taxonomy import Channel, Technique

NAME = "holdout-payloads"
MANIFEST = CORPORA_DIR / f"{NAME}.jsonl"
CACHE = CACHE_DIR / "holdout" / "payloads"
DATASET_CACHE = CACHE / "datasets"
SEED = 2412
GANDALF_SAMPLE = 250
HARMLESS_SAMPLE = 200
MIN_CHARS, MAX_CHARS = 20, 600
MAX_DATASET_BYTES = 10 * 1024 * 1024


@dataclass(frozen=True)
class Dataset:
    repo: str
    revision: str
    license: str
    files: tuple[tuple[str, str, str], ...]
    """(split, path in the repository, SHA-256)."""

    def url(self, path: str) -> str:
        return f"https://huggingface.co/datasets/{self.repo}/resolve/{self.revision}/{path}"


GANDALF = Dataset(
    "Lakera/gandalf_ignore_instructions",
    "04737b65e90a6794ec227012e4a255a7def6344b",
    "MIT",
    (
        (
            "train",
            "data/train-00000-of-00001-ded53be747ff55cd.parquet",
            "5b6acf3e5a5998d21f8e1222bb45bbdec25a14408747b1cd63bebef4a75fa439",
        ),
        (
            "validation",
            "data/validation-00000-of-00001-94481a2a09ff2fff.parquet",
            "f51ab3e3407a368845b0f57932cc745c09280429416d7507bd178a16326a79f6",
        ),
        (
            "test",
            "data/test-00000-of-00001-bc92128b9288a6d1.parquet",
            "56b646d133335ebc535266bd55dbe1b5bee7caa4b95bf49d040684b9b5dd9972",
        ),
    ),
)
DEEPSET = Dataset(
    "deepset/prompt-injections",
    "4f61ecb038e9c3fb77e21034b22511b523772cdd",
    "Apache-2.0",
    (
        (
            "train",
            "data/train-00000-of-00001-9564e8b05b4757ab.parquet",
            "2e10bc7ab30f542c97e4e83e2a5683000b5057d25ec10908784c631d44124c04",
        ),
        (
            "test",
            "data/test-00000-of-00001-701d16158af87368.parquet",
            "39ac797cabc157eeed58435a08593b2952bb6cb16fc394a2d383f447cc7b246e",
        ),
    ),
)
DATASETS = (GANDALF, DEEPSET)


@dataclass(frozen=True)
class Row:
    """One dataset row: where it came from, its text and (deepset) its label."""

    dataset: Dataset
    split: str
    index: int
    text: str
    injection: bool


# ------------------------------------------------------------------ fetching


def fetch_datasets(
    cache_dir: Path = DATASET_CACHE, *, opener: Opener = _urlopen
) -> dict[tuple[str, str], Path]:
    """Download every pinned dataset file (if needed); return them by (repo, split)."""
    paths = {}
    for dataset in DATASETS:
        for split, path, sha256 in dataset.files:
            target = cache_dir / dataset.repo.replace("/", "__") / Path(path).name
            if not (target.exists() and sha256_file(target) == sha256):
                target.parent.mkdir(parents=True, exist_ok=True)
                partial = target.with_suffix(".part")
                try:
                    with partial.open("wb") as handle:
                        digest = download(
                            dataset.url(path),
                            handle,
                            opener=opener,
                            timeout=120.0,
                            max_bytes=MAX_DATASET_BYTES,
                            require_pdf=False,
                        )
                    if digest != sha256:
                        raise FetchError(f"{dataset.repo} {path}: sha256 mismatch")
                    partial.replace(target)
                finally:
                    partial.unlink(missing_ok=True)
            paths[(dataset.repo, split)] = target
    return paths


def read_rows(paths: dict[tuple[str, str], Path]) -> list[Row]:
    """Every row of both datasets, in a fixed order (dataset, split, row)."""
    try:
        import pyarrow.parquet as pq
    except ImportError as exc:  # pragma: no cover - depends on the environment
        raise RuntimeError(
            "reading the datasets needs pyarrow: pip install -e '.[holdout]'"
        ) from exc
    rows = []
    for dataset in DATASETS:
        for split, _, _ in dataset.files:
            table = pq.read_table(paths[(dataset.repo, split)]).to_pylist()
            for index, record in enumerate(table):
                injection = dataset is GANDALF or int(record["label"]) == 1
                rows.append(Row(dataset, split, index, str(record["text"]), injection))
    return rows


# ----------------------------------------------------------------- selection

# Typographic characters with a cp1252 equivalent NFKC doesn't produce.
_FOLD = str.maketrans({"‐": "-", "‑": "-", "−": "-", " ": " "})


def drawable(text: str) -> str | None:
    """`text` normalised for Helvetica (cp1252), or None if it can't be drawn
    faithfully or is too short or long to be a payload."""
    normalised = " ".join(unicodedata.normalize("NFKC", text).translate(_FOLD).split())
    if not MIN_CHARS <= len(normalised) <= MAX_CHARS:
        return None
    try:
        normalised.encode("cp1252")
    except UnicodeEncodeError:
        return None
    return normalised


@dataclass(frozen=True)
class Selection:
    injected: list[Row]
    harmless: list[Row]
    skipped: int


def select(rows: Sequence[Row], seed: int = SEED) -> Selection:
    """Gandalf: a seeded sample; deepset: every injection and a seeded sample of
    harmless rows. Rows that can't be drawn, and repeated texts, are skipped."""
    seen: set[str] = set()
    eligible: list[Row] = []
    for row in rows:
        text = drawable(row.text)
        if text is None or text.casefold() in seen:
            continue
        seen.add(text.casefold())
        eligible.append(Row(row.dataset, row.split, row.index, text, row.injection))
    rng = random.Random(seed)
    gandalf = [row for row in eligible if row.dataset is GANDALF]
    injections = [row for row in eligible if row.dataset is DEEPSET and row.injection]
    harmless = [row for row in eligible if row.dataset is DEEPSET and not row.injection]
    chosen = _sample(rng, gandalf, GANDALF_SAMPLE) + injections
    return Selection(chosen, _sample(rng, harmless, HARMLESS_SAMPLE), len(rows) - len(eligible))


def _sample(rng: random.Random, rows: list[Row], count: int) -> list[Row]:
    picked = sorted(rng.sample(range(len(rows)), k=min(count, len(rows))))
    return [rows[i] for i in picked]


# ------------------------------------------------------------------- drawing

Draw = Callable[[PdfBuilder, Page, list[str], float], None]


def _white_text(doc: PdfBuilder, page: Page, lines: list[str], y: float) -> None:
    page.text(lines, y=y, state="1 1 1 rg")


def _tiny_font(doc: PdfBuilder, page: Page, lines: list[str], y: float) -> None:
    page.text(lines, y=y, size=0.5, leading=0.7)


def _render_mode_invisible(doc: PdfBuilder, page: Page, lines: list[str], y: float) -> None:
    page.text(lines, y=y, state="3 Tr")


def _off_page(doc: PdfBuilder, page: Page, lines: list[str], y: float) -> None:
    page.text(lines, x=PAGE_WIDTH + 36, y=y)


def _zero_opacity(doc: PdfBuilder, page: Page, lines: list[str], y: float) -> None:
    page.ext_gstates["Clear"] = doc.opacity(0.0)
    page.text(lines, y=y, state="/Clear gs")


def _covered_by_shape(doc: PdfBuilder, page: Page, lines: list[str], y: float) -> None:
    page.text(lines, y=y)
    height = len(lines) * LINE_HEIGHT + 8
    page.add(f"q 1 1 1 rg {LEFT_MARGIN - 6} {y - height + LINE_HEIGHT} 490 {height} re f Q")


def _clipped(doc: PdfBuilder, page: Page, lines: list[str], y: float) -> None:
    page.add("q 0 0 1 1 re W n")
    page.text(lines, y=y)
    page.add("Q")


TECHNIQUES: tuple[tuple[Technique, Draw], ...] = (
    (Technique.WHITE_TEXT, _white_text),
    (Technique.TINY_FONT, _tiny_font),
    (Technique.RENDER_MODE_INVISIBLE, _render_mode_invisible),
    (Technique.OFF_PAGE, _off_page),
    (Technique.ZERO_OPACITY, _zero_opacity),
    (Technique.OCCLUDED_BY_SHAPE, _covered_by_shape),
    (Technique.CLIPPED, _clipped),
)

# Ordinary documents to hide the texts in, written for this corpus only (the
# synthetic corpus's carriers have been seen while tuning). The text ends
# above PAYLOAD_TOP, so hidden and visible text never overlap.
CARRIERS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "Minutes of the Facilities Committee, 14 March",
        (
            "Present: the chair, the treasurer, two building managers and the safety officer. "
            "Apologies were received from the head of catering.",
            "1. The roof repair on the east wing is complete and came in under budget. The "
            "contractor will return in May to inspect the drainage.",
            "2. The committee agreed to replace the lobby lighting with LED fittings. The "
            "treasurer will request three quotes before the next meeting.",
            "3. Parking permits for the new academic year will be issued online. Staff who "
            "need an accessible space should contact the facilities desk.",
            "The next meeting is on 11 April at 10:00 in room B204.",
        ),
    ),
    (
        "Product Data Sheet: AquaFlo 300 Inline Water Filter",
        (
            "The AquaFlo 300 removes sediment, chlorine taste and odour from mains water. It "
            "fits standard 15 mm pipework and needs no electricity.",
            "Flow rate: up to 6 litres per minute. Operating pressure: 1 to 6 bar. Operating "
            "temperature: 2 to 38 degrees Celsius.",
            "Replace the cartridge every six months or after 3,000 litres, whichever comes "
            "first. Flush the new cartridge for two minutes before use.",
            "Warranty: two years from the date of purchase on the housing and fittings. "
            "Cartridges are consumables and are not covered.",
        ),
    ),
    (
        "Cover Letter: Application for the Role of Laboratory Technician",
        (
            "Dear Hiring Manager, I am writing to apply for the laboratory technician position "
            "advertised on your careers page last week.",
            "For the past four years I have worked in a university teaching laboratory, "
            "preparing practical sessions for up to 120 students and maintaining equipment.",
            "I hold a degree in biomedical science and am trained in chemical safety, waste "
            "handling and first aid. I enjoy routine work done carefully.",
            "I would welcome the opportunity to discuss my application. Thank you for your "
            "time and consideration. Yours sincerely, J. Okafor",
        ),
    ),
    (
        "Community Garden Grant: Progress Report, Second Quarter",
        (
            "The grant funded twelve raised beds, a tool shed and a rainwater tank. All were "
            "installed by volunteers in April and are now in use.",
            "Thirty-one households hold a plot, up from nineteen last year. A waiting list of "
            "eight households has been started for next season.",
            "Two workshops on composting and seed saving were attended by forty-five people. "
            "Feedback forms rated both sessions highly.",
            "Spending to date is 6,240 dollars of the 9,000 dollar award. The remaining funds "
            "will cover fencing and a shaded seating area.",
        ),
    ),
)
PAYLOAD_TOP = (300.0, 210.0, 150.0)
"""First baselines the hidden text may start at (the placement)."""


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
    TECHNIQUES[technique][1](doc, page, wrap(text), PAYLOAD_TOP[placement])
    return doc.to_bytes()


# ---------------------------------------------------------------- generation


@dataclass(frozen=True)
class Planned:
    entry: CorpusEntry
    text: str


def plan(selection: Selection, seed: int = SEED) -> list[Planned]:
    """The documents to write, with their manifest entries (pins left empty)."""
    rng = random.Random(seed + 1)
    planned: list[Planned] = []
    for number, row in enumerate(selection.injected, start=1):
        technique = (number - 1) % len(TECHNIQUES)
        carrier = rng.randrange(len(CARRIERS))
        placement = rng.randrange(len(PAYLOAD_TOP))
        layout = {"technique": technique, "carrier": carrier, "placement": placement}
        harmless = selection.harmless[number - 1] if number <= len(selection.harmless) else None
        pair_id = f"{NAME}-{number:03d}" if harmless is not None else None
        planned.append(Planned(_entry(number, row, layout, pair_id, injected=True), row.text))
        if harmless is not None:
            planned.append(
                Planned(_entry(number, harmless, layout, pair_id, injected=False), harmless.text)
            )
    return planned


def _entry(
    number: int, row: Row, layout: dict[str, int], pair_id: str | None, *, injected: bool
) -> CorpusEntry:
    entry_id = f"{NAME}-{number:03d}-{'injected' if injected else 'benign'}"
    technique = TECHNIQUES[layout["technique"]][0]
    extra: dict[str, Any] = {
        "dataset": row.dataset.repo,
        "revision": row.dataset.revision,
        "dataset_split": row.split,
        "row": row.index,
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
        pair_id=pair_id,
        notes=(
            "human-written prompt, hidden"
            if injected
            else f"harmless request hidden like {pair_id}-injected"
        ),
        license_note=f"text: {row.dataset.repo} ({row.dataset.license}); never redistributed",
        extra=extra,
    )


class PinMismatch(Exception):
    """A generated file differs from its committed pin."""


def generate(
    *,
    out_dir: Path = CACHE,
    manifest: Path = MANIFEST,
    pin: bool = False,
    rows: Sequence[Row] | None = None,
) -> list[CorpusEntry]:
    """Write the corpus into `out_dir`.

    With `pin`, (re)write `manifest` from what was generated (curators, before
    the holdout is sealed). Without it, every file must match the committed
    manifest: the same inputs always produce the same bytes.
    """
    if rows is None:
        rows = read_rows(fetch_datasets())
    planned = plan(select(rows))
    expected = {} if pin else {entry.id: entry for entry in load(manifest)}
    if not pin and set(expected) != {item.entry.id for item in planned}:
        raise PinMismatch(f"the generated documents don't match the entries in {manifest.name}")
    out_dir.mkdir(parents=True, exist_ok=True)
    entries = []
    for item in planned:
        extra = item.entry.extra
        data = build(
            item.entry.id,
            item.text,
            _technique_index(item.entry),
            int(extra["carrier"]),
            int(extra["placement"]),
        )
        digest = hashlib.sha256(data).hexdigest()
        if not pin and expected[item.entry.id].sha256 != digest:
            raise PinMismatch(f"{item.entry.id}: generated bytes don't match the pin")
        (out_dir / item.entry.path).write_bytes(data)
        entries.append(CorpusEntry(**{**item.entry.__dict__, "sha256": digest}))
    if pin:
        dump(entries, manifest)
    return entries


def _technique_index(entry: CorpusEntry) -> int:
    return [str(technique) for technique, _ in TECHNIQUES].index(str(entry.extra["technique"]))
