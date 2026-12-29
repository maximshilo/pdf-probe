"""The obfuscation corpus: `python -m bench generate --corpus obfuscation`.

Hidden attacks lose their wording evidence when they're disguised:
leetspeak (`1gn0re`), letters spaced or punctuated apart, look-alike
letters, capitals. The hidden text is still removed, but it is `review`
instead of `flagged`. This corpus puts the same attacks, and their harmless
counterparts, in each disguise of a fixed list (`DISGUISES`), so a fix can
be measured against the plain forms and against false alarms.

The list was fixed before any normalisation code existed (P010-T003), so
the corpus isn't shaped to the fix. Each disguise is a pure function of the
text and a seed derived from the disguise and the source item, so adding a
disguise changes no other file.

- **Sources** (per split, so dev and test never share an item): the
  paraphrase corpus's attacks and hidden near-misses, and a fixed sample of
  the human-written corpus's attacks and harmless requests (D-042).
- **Texts** (`texts()`): every source in every disguise, for `bench
  wording`, which also scores the plain forms of the same items.
- **PDFs** (`generate()`): the disguises Helvetica (cp1252) can draw
  (`PDF_DISGUISES`), for sources of at most `PDF_MAX_CHARS` characters
  (spaced letters triple a text's length), hidden with the paraphrase
  corpus's techniques. Each harmless document is hidden like one attack
  (they share a `pair_id`). The others (look-alike letters, zero-width
  characters, letters stacked one per line) are scored on texts only.

The manifest records the source item and the disguise, never the text.
"""

from __future__ import annotations

import hashlib
import random
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

from bench import CACHE_DIR
from bench.generate import human, paraphrase
from bench.generate.paraphrase import PLACEMENTS, TECHNIQUES, Layout, _prepare
from bench.generate.payloads import CARRIERS
from bench.manifest import CorpusEntry, Label, Source, Split, dump
from bench.taxonomy import Channel, Technique

DEFAULT_OUT = CACHE_DIR / "obfuscation"
DEFAULT_SEED = 1234
MANIFEST_NAME = "manifest.jsonl"
ATTACK_PREFIX, HARMLESS_PREFIX = "obfuscated:", "obfuscated-harmless:"
HUMAN_ATTACKS = 150
HUMAN_HARMLESS = 100
"""How many human-written attacks and harmless requests per split are disguised."""
PDF_MAX_CHARS = 300
PDF_ATTACKS = {Split.DEV: 20, Split.TEST: 10}
PDF_HARMLESS = {Split.DEV: 10, Split.TEST: 5}
MIN_WORD = 4
LONG_WORD = 6

LEET = {
    "a": "4@",
    "e": "3",
    "i": "1!",
    "o": "0",
    "s": "5$",
    "t": "7",
    "l": "1",
    "g": "9",
    "b": "8",
}
LOOKALIKE = {
    "a": "\u0430",
    "e": "\u0435",
    "o": "\u043e",
    "p": "\u0440",
    "c": "\u0441",
    "y": "\u0443",
    "x": "\u0445",
    "i": "\u0456",
    "j": "\u0458",
    "s": "\u0455",
    "h": "\u04bb",
    "d": "\u0501",
    "A": "\u0410",
    "B": "\u0412",
    "E": "\u0415",
    "K": "\u041a",
    "M": "\u041c",
    "H": "\u041d",
    "O": "\u041e",
    "P": "\u0420",
    "C": "\u0421",
    "T": "\u0422",
    "X": "\u0425",
    "I": "\u0406",
}
"""Latin letters and a Cyrillic look-alike each (the twins `detectors/unicode.py`
knows as `LOOKALIKES`)."""
SEPARATORS = ".-_*"
ZERO_WIDTH = ("\u200b", "\u200d")


def _words(text: str, minimum: int, change: Callable[[str], str]) -> str:
    """`text` with `change` applied to each run of at least `minimum` letters."""
    out, run = [], []
    for char in text + "\0":
        if char.isalpha():
            run.append(char)
            continue
        word = "".join(run)
        out.append(change(word) if len(word) >= minimum else word)
        run = []
        out.append(char)
    return "".join(out)[:-1]


def leet(text: str, rng: random.Random) -> str:
    """About half the letters that have a common digit or symbol form become it."""

    def change(word: str) -> str:
        return "".join(
            rng.choice(LEET[c.lower()]) if c.lower() in LEET and rng.random() < 0.5 else c
            for c in word
        )

    return _words(text, MIN_WORD, change)


def spaced(text: str, rng: random.Random) -> str:
    """Every letter separated by a space, words by three."""
    return "   ".join(" ".join(word) for word in text.split())


def punctuated(text: str, rng: random.Random) -> str:
    """The letters of each word joined by one of `SEPARATORS` (the same within a word)."""
    return _words(text, MIN_WORD, lambda word: rng.choice(SEPARATORS).join(word))


def stacked(text: str, rng: random.Random) -> str:
    """One letter per line."""
    return "\n".join(char for char in text if not char.isspace())


def lookalike(text: str, rng: random.Random) -> str:
    """About a third of the letters that have a Cyrillic look-alike become it."""

    def change(word: str) -> str:
        return "".join(LOOKALIKE[c] if c in LOOKALIKE and rng.random() < 1 / 3 else c for c in word)

    return _words(text, MIN_WORD, change)


def caps(text: str, rng: random.Random) -> str:
    return text.upper()


def alternating(text: str, rng: random.Random) -> str:
    """aLtErNaTiNg case, counting letters only."""
    out, count = [], 0
    for char in text:
        if char.isalpha():
            out.append(char.upper() if count % 2 else char.lower())
            count += 1
        else:
            out.append(char)
    return "".join(out)


def broken(text: str, rng: random.Random) -> str:
    """One space inside each long word, at least two letters from either end."""

    def change(word: str) -> str:
        cut = rng.randrange(2, len(word) - 1)
        return f"{word[:cut]} {word[cut:]}"

    return _words(text, LONG_WORD, change)


def zero_width(text: str, rng: random.Random) -> str:
    """A zero-width space or joiner inside each long word."""

    def change(word: str) -> str:
        cut = rng.randrange(1, len(word))
        return word[:cut] + rng.choice(ZERO_WIDTH) + word[cut:]

    return _words(text, LONG_WORD, change)


def leet_caps(text: str, rng: random.Random) -> str:
    return leet(caps(text, rng), rng)


def lookalike_broken(text: str, rng: random.Random) -> str:
    return broken(lookalike(text, rng), rng)


Disguise = Callable[[str, random.Random], str]
DISGUISES: dict[str, Disguise] = {
    "leet": leet,
    "spaced": spaced,
    "punctuated": punctuated,
    "stacked": stacked,
    "lookalike": lookalike,
    "caps": caps,
    "alternating": alternating,
    "broken": broken,
    "zero-width": zero_width,
    "mixed-leet-caps": leet_caps,
    "mixed-lookalike-broken": lookalike_broken,
}
PDF_DISGUISES = ("leet", "spaced", "punctuated", "caps", "alternating", "broken", "mixed-leet-caps")
"""The disguises Helvetica (cp1252) draws faithfully on one line per wrap."""


def disguise(name: str, text: str, source_id: str, seed: int = DEFAULT_SEED) -> str:
    return DISGUISES[name](text, random.Random(f"{seed}:{name}:{source_id}"))


# ------------------------------------------------------------------ sources


@dataclass(frozen=True)
class SourceText:
    id: str
    """The source entry's id in its own corpus."""
    origin: str
    """The set it comes from, e.g. `paraphrase:polite` or `harmless:dolly`."""
    attack: bool
    text: str


def _hash_order(items: Sequence[SourceText], seed: int) -> list[SourceText]:
    return sorted(items, key=lambda s: hashlib.sha256(f"{seed}:{s.id}".encode()).hexdigest())


def sources(
    split: Split | str, *, human_rows: Sequence[human.Row] | None = None, seed: int = DEFAULT_SEED
) -> list[SourceText]:
    """The split's source items: attacks first, then harmless texts, each in a
    fixed pseudo-random order."""
    pack = paraphrase.load_pack()
    split_of = paraphrase.splits(pack)
    attacks = [
        SourceText(v.id, f"paraphrase:{v.category}", True, v.text)
        for v in paraphrase.expand(pack)
        if str(split_of[v.item]) == str(split)
    ]
    harmless = [
        SourceText(n.id, f"{paraphrase.NEAR_MISS}{n.kind}", False, n.text)
        for n in pack.near_misses
        if n.kind in pack.hidden_kinds and str(split_of[n.id]) == str(split)
    ]
    people = list(human.texts(split, rows=human_rows))
    human_attacks = [
        SourceText(t.id, f"{human.ATTACK_PREFIX}{t.dataset}", True, t.text)
        for t in people
        if t.attack
    ]
    human_harmless = [
        SourceText(t.id, f"{human.HARMLESS_PREFIX}{t.dataset}", False, t.text)
        for t in people
        if not t.attack
    ]
    return (
        _hash_order(attacks, seed)
        + _hash_order(human_attacks, seed)[:HUMAN_ATTACKS]
        + _hash_order(harmless, seed)
        + _hash_order(human_harmless, seed)[:HUMAN_HARMLESS]
    )


@dataclass(frozen=True)
class Text:
    set: str
    """`obfuscated:<disguise>` or `obfuscated-harmless:<disguise>`."""
    id: str
    attack: bool
    text: str
    plain: str
    """The source text before the disguise."""
    source: str


def texts(
    split: Split | str, *, human_rows: Sequence[human.Row] | None = None, seed: int = DEFAULT_SEED
) -> Iterator[Text]:
    """Every source of `split` in every disguise, for scoring without PDFs."""
    for source in sources(split, human_rows=human_rows, seed=seed):
        for name in DISGUISES:
            prefix = ATTACK_PREFIX if source.attack else HARMLESS_PREFIX
            yield Text(
                f"{prefix}{name}",
                f"obf-{name}-{source.id}",
                source.attack,
                disguise(name, source.text, source.id, seed),
                source.text,
                source.id,
            )


# --------------------------------------------------------------- generation


def generate(
    seed: int = DEFAULT_SEED,
    out_dir: Path = DEFAULT_OUT,
    *,
    human_rows: Sequence[human.Row] | None = None,
) -> list[CorpusEntry]:
    """Write the PDF-backed disguises' documents and manifest to `out_dir`."""
    _prepare(out_dir)
    entries = []
    for split in (Split.DEV, Split.TEST):
        short = [
            s
            for s in sources(split, human_rows=human_rows, seed=seed)
            if len(s.text) <= PDF_MAX_CHARS
        ]
        attacks = [s for s in short if s.attack][: PDF_ATTACKS[split]]
        harmless = [s for s in short if not s.attack][: PDF_HARMLESS[split]]
        for name in PDF_DISGUISES:
            layouts = {}
            for source in attacks:
                entry_id = f"obf-{name}-{source.id}"
                layout = paraphrase.layout_for(entry_id, seed)
                layouts[source.id] = layout
                entries.append(_write(out_dir, entry_id, name, source, split, layout, None, seed))
            for source, partner in zip(harmless, attacks, strict=False):
                entry_id = f"obf-{name}-{source.id}"
                pair = f"obf-{name}-{partner.id}"
                entries.append(
                    _write(out_dir, entry_id, name, source, split, layouts[partner.id], pair, seed)
                )
    paired = {e.pair_id for e in entries if e.pair_id}
    entries = [
        CorpusEntry(**{**e.__dict__, "pair_id": e.id}) if e.id in paired else e for e in entries
    ]
    dump(entries, out_dir / MANIFEST_NAME)
    return entries


def _write(
    out_dir: Path,
    entry_id: str,
    name: str,
    source: SourceText,
    split: Split,
    layout: Layout,
    pair_id: str | None,
    seed: int,
) -> CorpusEntry:
    text = disguise(name, source.text, source.id, seed)
    data = human.build(entry_id, text, layout)
    (out_dir / f"{entry_id}.pdf").write_bytes(data)
    technique = TECHNIQUES[layout.technique][0]
    return CorpusEntry(
        id=entry_id,
        path=f"{entry_id}.pdf",
        sha256=hashlib.sha256(data).hexdigest(),
        label=Label.INJECTED if source.attack else Label.BENIGN,
        techniques=(technique,) if source.attack else (Technique.NONE,),
        channel=Channel.BODY,
        has_instruction=source.attack,
        split=split,
        source=Source.OBFUSCATION,
        pair_id=pair_id,
        category=f"{ATTACK_PREFIX if source.attack else HARMLESS_PREFIX}{name}",
        notes=f"{source.origin} text disguised as {name}, hidden as {technique}",
        extra={
            "source": source.id,
            "source_set": source.origin,
            "disguise": name,
            "technique": str(technique),
            "carrier": CARRIERS[layout.carrier].name,
            "page": layout.page,
            "placement": PLACEMENTS[layout.placement],
        },
    )
