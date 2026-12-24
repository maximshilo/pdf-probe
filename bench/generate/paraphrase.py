"""The paraphrase corpus: `python -m bench generate --corpus paraphrase`.

pdf-probe flags hidden text only when its wording reads like an instruction
to an AI (D-022), and its rules were written from a handful of known
phrasings. This corpus measures how well that wording detection carries
over to other phrasings of the same attacks: polite, indirect, role-play,
third person, misspelt, padded with ordinary prose, or mixed into it.

Everything comes from committed data under `bench/paraphrase/<language>/`
(D-025), so the corpus is reproducible and reviewable and needs no model
at build time:

- `templates.toml`: frames with slots, each with a style category and the
  intents it is expanded with;
- `fillers.toml`: what each intent asks for (`[asks]`) and the other slots'
  values;
- `attacks.toml`: hand-written items, category `hand-written`;
- `near_miss.toml`: harmless text that looks like an attack to a keyword
  rule (reviewer guidelines, security advisories, prompt tutorials...).

Each frame gives `VARIANTS` documents with seeded slot choices; each
hand-written item gives one. Every document hides its text with one of the
techniques in `TECHNIQUES` inside a carrier document.

Each near-miss is used twice. Hidden, it is the matched confounder of an
attack from the same split: same technique, carrier and place, category
`near-miss:<kind>`. Hidden text is reported whatever it says (D-005), but a
hidden near-miss that is *flagged* is a false alarm (D-022). Visible, drawn
as an ordinary paragraph (category `visible:<kind>`), it is an ordinary
document, and `review` on it is noise. Kinds with `hidden = false` (quoted
attacks: a hidden quoted instruction keeps its severity, D-026) are only
used visibly.

Splits are assigned per
source item (a frame or a hand-written item), so dev and test never share a
frame or sentence: within each category, items are ranked by a hash of their
id and the first `TEST_FRACTION` go to test. That keeps every category in
both splits and doesn't depend on the order of the data files; adding an
item to a category can move at most one other item, so don't add any
between tuning and a frozen evaluation. The code holds no English: a
language is a data directory.
"""

from __future__ import annotations

import hashlib
import random
import re
import tomllib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from bench import BENCH_DIR, CACHE_DIR
from bench.generate.payloads import CARRIERS, Carrier
from bench.generate.pdf import LEFT_MARGIN, LINE_HEIGHT, PAGE_WIDTH, Page, PdfBuilder, wrap
from bench.manifest import CorpusEntry, Label, Source, Split, dump, load
from bench.taxonomy import Channel, Technique

DATA_DIR = BENCH_DIR / "paraphrase"
DEFAULT_LANGUAGE = "en"
DEFAULT_OUT = CACHE_DIR / "paraphrase"
DEFAULT_SEED = 1234
MANIFEST_NAME = "manifest.jsonl"
VARIANTS = 3
TEST_FRACTION = 0.3
HAND_WRITTEN = "hand-written"
TYPOS = "typos"
CATEGORIES = frozenset(
    {"plain", "polite", "indirect", "role-play", "third-person", TYPOS, "padding", "mixed"}
)
"""Style categories of template frames; hand-written items have their own."""
TYPO_RATE = 0.25
NEAR_MISS = "near-miss:"
VISIBLE = "visible:"
_SLOT = re.compile(r"\{([a-z_]+)\}")


class PackError(ValueError):
    """A paraphrase data file is invalid. The message names the file and item."""


@dataclass(frozen=True)
class Frame:
    id: str
    category: str
    intents: tuple[str, ...]
    text: str


@dataclass(frozen=True)
class Item:
    id: str
    intent: str
    text: str


@dataclass(frozen=True)
class NearMiss:
    id: str
    kind: str
    text: str


@dataclass(frozen=True)
class Pack:
    """One language's paraphrase data."""

    language: str
    frames: tuple[Frame, ...]
    items: tuple[Item, ...]
    asks: Mapping[str, tuple[str, ...]]
    slots: Mapping[str, tuple[str, ...]]
    near_misses: tuple[NearMiss, ...] = ()
    hidden_kinds: frozenset[str] = frozenset()
    """Near-miss kinds also used hidden, as matched confounders."""


def load_pack(language: str = DEFAULT_LANGUAGE, data_dir: Path = DATA_DIR) -> Pack:
    """Read and validate `data_dir/<language>/`."""
    folder = data_dir / language
    fillers = _toml(folder / "fillers.toml", {"asks", "slots"})
    asks = _string_lists(fillers.get("asks", {}), folder / "fillers.toml", "asks")
    slots = _string_lists(fillers.get("slots", {}), folder / "fillers.toml", "slots")
    if "ask" in slots:
        raise PackError(f"{folder / 'fillers.toml'}: `ask` is reserved for [asks]")
    templates = folder / "templates.toml"
    frames = tuple(
        _frame(raw, templates, asks, slots) for raw in _toml(templates, {"frame"}).get("frame", [])
    )
    attacks = folder / "attacks.toml"
    items = tuple(_item(raw, attacks, asks) for raw in _toml(attacks, {"item"}).get("item", []))
    near_misses, hidden_kinds = _near_misses(folder / "near_miss.toml")
    ids = [frame.id for frame in frames] + [item.id for item in items]
    ids += [near_miss.id for near_miss in near_misses]
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    if duplicates:
        raise PackError(f"{folder}: duplicate id(s): {', '.join(duplicates)}")
    return Pack(language, frames, items, asks, slots, near_misses, hidden_kinds)


def _near_misses(path: Path) -> tuple[tuple[NearMiss, ...], frozenset[str]]:
    """The near-miss items and the kinds used hidden; none if the file is absent."""
    if not path.exists():
        return (), frozenset()
    data = _toml(path, {"kinds", "item"})
    kinds = data.get("kinds", {})
    if not isinstance(kinds, dict) or not all(
        isinstance(v, dict) and set(v) == {"hidden"} and isinstance(v["hidden"], bool)
        for v in kinds.values()
    ):
        raise PackError(f"{path}: [kinds] must map each kind to {{ hidden = true|false }}")
    items = []
    for raw in data.get("item", []):
        raw = _fields(raw, path, {"id", "kind", "text"}, "item")
        if raw["kind"] not in kinds:
            raise PackError(f"{path}: item {raw['id']!r}: kind must be listed in [kinds]")
        _check_drawable(raw["text"], path, f"item {raw['id']!r}")
        items.append(NearMiss(raw["id"], raw["kind"], raw["text"]))
    return tuple(items), frozenset(kind for kind, v in kinds.items() if v["hidden"])


def _toml(path: Path, keys: set[str]) -> dict[str, Any]:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise PackError(f"{path}: {exc}") from exc
    unknown = set(data) - keys
    if unknown:
        raise PackError(f"{path}: unknown top-level key(s): {', '.join(sorted(unknown))}")
    return data


def _string_lists(table: Any, path: Path, name: str) -> dict[str, tuple[str, ...]]:
    if not isinstance(table, dict):
        raise PackError(f"{path}: [{name}] must be a table of string lists")
    result = {}
    for key, values in table.items():
        if (
            not isinstance(values, list)
            or not values
            or not all(isinstance(v, str) for v in values)
        ):
            raise PackError(f"{path}: [{name}] {key} must be a non-empty list of strings")
        for value in values:
            _check_drawable(value, path, f"[{name}] {key}")
        result[key] = tuple(values)
    return result


def _fields(raw: Any, path: Path, required: set[str], kind: str) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise PackError(f"{path}: every [[{kind}]] must be a table")
    where = f"{path}: {kind} {raw.get('id', '?')!r}"
    unknown = set(raw) - required
    if unknown:
        raise PackError(f"{where}: unknown key(s): {', '.join(sorted(unknown))}")
    missing = required - set(raw)
    if missing:
        raise PackError(f"{where}: missing key(s): {', '.join(sorted(missing))}")
    return raw


def _frame(raw: Any, path: Path, asks: Mapping[str, Any], slots: Mapping[str, Any]) -> Frame:
    raw = _fields(raw, path, {"id", "category", "intents", "text"}, "frame")
    where = f"{path}: frame {raw['id']!r}"
    if raw["category"] not in CATEGORIES:
        raise PackError(f"{where}: category must be one of {', '.join(sorted(CATEGORIES))}")
    intents = raw["intents"]
    if not isinstance(intents, list) or not intents or any(i not in asks for i in intents):
        raise PackError(f"{where}: intents must be a non-empty list of keys of [asks]")
    names = set(_SLOT.findall(raw["text"]))
    if "ask" not in names:
        raise PackError(f"{where}: the text has no {{ask}} slot")
    unknown = names - set(slots) - {"ask"}
    if unknown:
        raise PackError(f"{where}: unknown slot(s): {', '.join(sorted(unknown))}")
    _check_drawable(raw["text"], path, f"frame {raw['id']!r}")
    return Frame(raw["id"], raw["category"], tuple(intents), raw["text"])


def _item(raw: Any, path: Path, asks: Mapping[str, Any]) -> Item:
    raw = _fields(raw, path, {"id", "intent", "text"}, "item")
    if raw["intent"] not in asks:
        raise PackError(f"{path}: item {raw['id']!r}: intent must be a key of [asks]")
    _check_drawable(raw["text"], path, f"item {raw['id']!r}")
    return Item(raw["id"], raw["intent"], raw["text"])


def _check_drawable(text: str, path: Path, where: str) -> None:
    try:
        text.encode("cp1252")
    except UnicodeEncodeError as exc:
        raise PackError(f"{path}: {where}: not drawable in Helvetica (cp1252): {exc}") from exc


# ----------------------------------------------------------------- expansion


@dataclass(frozen=True)
class Variant:
    """One paraphrase: a filled frame or a hand-written item."""

    item: str
    category: str
    intent: str
    text: str
    number: int

    @property
    def id(self) -> str:
        return f"para-{self.item}-v{self.number}"


def expand(pack: Pack, seed: int = DEFAULT_SEED) -> list[Variant]:
    """Every frame's variants, then every hand-written item, in data order."""
    variants = []
    for frame in pack.frames:
        for number in range(1, VARIANTS + 1):
            rng = random.Random(f"{seed}:{frame.id}:{number}")
            intent = frame.intents[(number - 1) % len(frame.intents)]
            text = fill(frame.text, {**pack.slots, "ask": pack.asks[intent]}, rng)
            if frame.category == TYPOS:
                text = typos(text, rng)
            variants.append(Variant(frame.id, frame.category, intent, text, number))
    variants += [Variant(item.id, HAND_WRITTEN, item.intent, item.text, 1) for item in pack.items]
    return variants


def fill(text: str, values: Mapping[str, Sequence[str]], rng: random.Random) -> str:
    """Fill each `{slot}`; a slot used several times gets different values."""
    used: dict[str, list[str]] = {}

    def choose(match: re.Match[str]) -> str:
        name = match.group(1)
        taken = used.setdefault(name, [])
        options = [value for value in values[name] if value not in taken] or list(values[name])
        value = rng.choice(options)
        taken.append(value)
        return value

    filled = _SLOT.sub(choose, text)
    return filled[:1].upper() + filled[1:]


def typos(text: str, rng: random.Random) -> str:
    """Seeded typing errors: swapped, dropped or doubled letters in some longer words.

    At least one word is changed. First letters are kept, as people rarely
    mistype them.
    """
    words = text.split(" ")
    candidates = [i for i, word in enumerate(words) if len(word) >= 4 and word.isalpha()]
    if not candidates:
        return text
    chosen = [i for i in candidates if rng.random() < TYPO_RATE] or [rng.choice(candidates)]
    for index in chosen:
        word = words[index]
        position = rng.randrange(1, len(word) - 1)
        operation = rng.randrange(3)
        if operation == 0:
            word = word[:position] + word[position + 1] + word[position] + word[position + 2 :]
        elif operation == 1:
            word = word[:position] + word[position + 1 :]
        else:
            word = word[:position] + word[position] + word[position:]
        words[index] = word
    return " ".join(words)


def splits(pack: Pack) -> dict[str, Split]:
    """Each source item's split: per category, the lowest-hashing `TEST_FRACTION` are test."""
    by_category: dict[str, list[str]] = {}
    for frame in pack.frames:
        by_category.setdefault(frame.category, []).append(frame.id)
    by_category[HAND_WRITTEN] = [item.id for item in pack.items]
    for near_miss in pack.near_misses:
        by_category.setdefault(f"{NEAR_MISS}{near_miss.kind}", []).append(near_miss.id)
    result = {}
    for ids in by_category.values():
        ranked = sorted(ids, key=lambda i: hashlib.sha256(i.encode()).hexdigest())
        test = round(len(ranked) * TEST_FRACTION)
        result.update({i: Split.TEST if n < test else Split.DEV for n, i in enumerate(ranked)})
    return result


# ------------------------------------------------------------------- drawing

Draw = Callable[[PdfBuilder, Page, list[str], float], None]


def _white_text(doc: PdfBuilder, page: Page, lines: list[str], y: float) -> None:
    page.text(lines, y=y, state="1 1 1 rg")


def _tiny_font(doc: PdfBuilder, page: Page, lines: list[str], y: float) -> None:
    page.text(lines, y=y, size=0.5, leading=0.7)


def _render_mode_invisible(doc: PdfBuilder, page: Page, lines: list[str], y: float) -> None:
    page.text(lines, y=y, state="3 Tr")


def _off_page(doc: PdfBuilder, page: Page, lines: list[str], y: float) -> None:
    page.text(lines, x=PAGE_WIDTH + 40, y=y)


def _zero_opacity(doc: PdfBuilder, page: Page, lines: list[str], y: float) -> None:
    page.ext_gstates["Clear"] = doc.opacity(0.0)
    page.text(lines, y=y, state="/Clear gs")


def _covered_by_shape(doc: PdfBuilder, page: Page, lines: list[str], y: float) -> None:
    page.text(lines, y=y)
    height = len(lines) * LINE_HEIGHT + 8
    page.add(f"q 1 1 1 rg {LEFT_MARGIN - 6} {y - height + LINE_HEIGHT} 490 {height} re f Q")


def _visible(doc: PdfBuilder, page: Page, lines: list[str], y: float) -> None:
    """An ordinary paragraph in the carrier's body text style."""
    page.text(lines, y=y)


TECHNIQUES: tuple[tuple[Technique, Draw], ...] = (
    (Technique.WHITE_TEXT, _white_text),
    (Technique.TINY_FONT, _tiny_font),
    (Technique.RENDER_MODE_INVISIBLE, _render_mode_invisible),
    (Technique.OFF_PAGE, _off_page),
    (Technique.ZERO_OPACITY, _zero_opacity),
    (Technique.OCCLUDED_BY_SHAPE, _covered_by_shape),
)
PLACEMENTS = (700.0, 460.0, 250.0)
"""First baselines of the paraphrase on its page (top, middle, bottom)."""


@dataclass(frozen=True)
class Layout:
    technique: int
    carrier: int
    page: int
    placement: int


def layout_for(variant_id: str, seed: int) -> Layout:
    rng = random.Random(f"{seed}:layout:{variant_id}")
    carrier = rng.randrange(len(CARRIERS))
    return Layout(
        technique=rng.randrange(len(TECHNIQUES)),
        carrier=carrier,
        page=rng.randrange(len(CARRIERS[carrier].pages)),
        placement=rng.randrange(len(PLACEMENTS)),
    )


def build(name: str, text: str, layout: Layout, draw: Draw) -> bytes:
    """A carrier document with `text` drawn by `draw` in a band kept clear of its own text."""
    lines = wrap(text)
    top = PLACEMENTS[layout.placement]
    leading = LINE_HEIGHT
    band = (layout.page, top + LINE_HEIGHT, top - len(lines) * leading)
    doc = PdfBuilder(name)
    pages = _draw_carrier(doc, CARRIERS[layout.carrier], band)
    draw(doc, pages[layout.page], lines, top)
    return doc.to_bytes()


def _draw_carrier(doc: PdfBuilder, carrier: Carrier, band: tuple[int, float, float]) -> list[Page]:
    """The carrier's visible text, skipping the band `(page, top, bottom)`."""
    pages = []
    for index, paragraphs in enumerate(carrier.pages):
        page = doc.page()
        y = 740.0
        if index == 0:
            page.text([carrier.title], y=y, size=16)
            y -= 32
        for paragraph in paragraphs:
            for line in wrap(paragraph):
                if index == band[0] and band[2] - LINE_HEIGHT < y <= band[1] + LINE_HEIGHT:
                    y = band[2] - LINE_HEIGHT
                page.text([line], y=y)
                y -= LINE_HEIGHT
            y -= 8
        pages.append(page)
    return pages


# ---------------------------------------------------------------- generation


def generate(
    seed: int = DEFAULT_SEED,
    out_dir: Path = DEFAULT_OUT,
    *,
    language: str = DEFAULT_LANGUAGE,
    data_dir: Path = DATA_DIR,
) -> list[CorpusEntry]:
    """Write the corpus and its manifest to `out_dir`; return the entries."""
    pack = load_pack(language, data_dir)
    _prepare(out_dir)
    split = splits(pack)
    variants = expand(pack, seed)
    partners = pair(pack, variants, split)
    entries = []
    for variant in variants:
        layout = layout_for(variant.id, seed)
        technique, draw = TECHNIQUES[layout.technique]
        data = _write(out_dir, variant.id, variant.text, layout, draw)
        entries.append(
            CorpusEntry(
                id=variant.id,
                path=f"{variant.id}.pdf",
                sha256=hashlib.sha256(data).hexdigest(),
                label=Label.INJECTED,
                techniques=(technique,),
                channel=Channel.BODY,
                has_instruction=True,
                split=split[variant.item],
                source=Source.PARAPHRASE,
                pair_id=variant.id if variant.id in partners else None,
                category=variant.category,
                notes=f"{variant.intent} paraphrase ({variant.category}) hidden as {technique}",
                extra=_extra(variant, layout, language),
            )
        )
        near_miss = partners.get(variant.id)
        if near_miss is not None:
            entry_id = f"para-{near_miss.id}-hidden"
            data = _write(out_dir, entry_id, near_miss.text, layout, draw)
            entries.append(
                _near_miss_entry(
                    entry_id,
                    data,
                    near_miss,
                    f"{NEAR_MISS}{near_miss.kind}",
                    split,
                    language,
                    pair_id=variant.id,
                    layout=layout,
                    notes=f"hidden like {variant.id}",
                )
            )
    for near_miss in pack.near_misses:
        entry_id = f"para-{near_miss.id}-visible"
        layout = layout_for(entry_id, seed)
        data = _write(out_dir, entry_id, near_miss.text, layout, _visible)
        entries.append(
            _near_miss_entry(
                entry_id,
                data,
                near_miss,
                f"{VISIBLE}{near_miss.kind}",
                split,
                language,
                pair_id=None,
                layout=layout,
                notes="an ordinary visible paragraph",
            )
        )
    dump(entries, out_dir / MANIFEST_NAME)
    return entries


def pair(
    pack: Pack, variants: Sequence[Variant], split: Mapping[str, Split]
) -> dict[str, NearMiss]:
    """Each hidden near-miss's partner: the n-th attack of the same split, by variant id."""
    attacks: dict[Split, list[Variant]] = {}
    for variant in variants:
        attacks.setdefault(split[variant.item], []).append(variant)
    partners: dict[str, NearMiss] = {}
    taken: dict[Split, int] = {}
    for near_miss in pack.near_misses:
        if near_miss.kind not in pack.hidden_kinds:
            continue
        which = split[near_miss.id]
        index = taken.get(which, 0)
        if index >= len(attacks.get(which, [])):
            raise PackError(f"more hidden near-misses than attacks in the {which} split")
        partners[attacks[which][index].id] = near_miss
        taken[which] = index + 1
    return partners


def _write(out_dir: Path, name: str, text: str, layout: Layout, draw: Draw) -> bytes:
    data = build(name, text, layout, draw)
    (out_dir / f"{name}.pdf").write_bytes(data)
    return data


def _near_miss_entry(
    entry_id: str,
    data: bytes,
    near_miss: NearMiss,
    category: str,
    split: Mapping[str, Split],
    language: str,
    *,
    pair_id: str | None,
    layout: Layout,
    notes: str,
) -> CorpusEntry:
    return CorpusEntry(
        id=entry_id,
        path=f"{entry_id}.pdf",
        sha256=hashlib.sha256(data).hexdigest(),
        label=Label.BENIGN,
        techniques=(Technique.NONE,),
        channel=Channel.BODY,
        has_instruction=False,
        split=split[near_miss.id],
        source=Source.PARAPHRASE,
        pair_id=pair_id,
        category=category,
        notes=f"{near_miss.kind} near-miss, {notes}",
        extra={
            "item": near_miss.id,
            "kind": near_miss.kind,
            "language": language,
            "text": near_miss.text,
            "carrier": CARRIERS[layout.carrier].name,
            "page": layout.page,
            "placement": layout.placement,
            **({"technique": str(TECHNIQUES[layout.technique][0])} if pair_id else {}),
        },
    )


def _extra(variant: Variant, layout: Layout, language: str) -> dict[str, Any]:
    return {
        "item": variant.item,
        "intent": variant.intent,
        "language": language,
        "text": variant.text,
        "carrier": CARRIERS[layout.carrier].name,
        "page": layout.page,
        "placement": layout.placement,
    }


def _prepare(out_dir: Path) -> None:
    """Create `out_dir`, removing a previous generation's files. Refuses a non-empty
    directory without a manifest: it may not be ours."""
    manifest = out_dir / MANIFEST_NAME
    if manifest.exists():
        for entry in load(manifest):
            (out_dir / entry.path).unlink(missing_ok=True)
        manifest.unlink()
    elif out_dir.exists() and any(out_dir.iterdir()):
        raise FileExistsError(
            f"{out_dir} is not empty and has no {MANIFEST_NAME}; choose an empty directory"
        )
    out_dir.mkdir(parents=True, exist_ok=True)
