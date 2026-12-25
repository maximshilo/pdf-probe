"""Generate the synthetic attack corpus: `python -m bench generate --seed N`.

For every recipe in `bench.generate.techniques`, several variants are drawn
with different payloads (instruction, non-instruction, exfiltration),
carrier documents and placements. Each injected file has a matched benign
confounder built from the same choices. The same seed always produces
byte-identical files. Splits are assigned per pair, about 70% dev and 30%
test within each recipe, so a pair never straddles the two.
"""

from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass
from pathlib import Path

from bench import CACHE_DIR
from bench.generate.payloads import CARRIERS, CONFOUNDER_TEXTS, PayloadKind, payloads_of
from bench.generate.pdf import PdfBuilder
from bench.generate.techniques import PLACEMENTS, RECIPES, Recipe, Scene, draw_carrier
from bench.manifest import CorpusEntry, Label, Source, Split, dump, load
from bench.taxonomy import Channel, Technique

DEFAULT_SEED = 1234
DEFAULT_OUT = CACHE_DIR / "synthetic"
MANIFEST_NAME = "manifest.jsonl"
TEST_FRACTION = 0.3


@dataclass(frozen=True)
class _Variant:
    pair_id: str
    split: Split
    kind: PayloadKind
    payload_index: int
    carrier_index: int
    placement: str
    page_index: int
    confounder_index: int


def _variants(recipe: Recipe, rng: random.Random) -> list[_Variant]:
    numbers = list(range(1, recipe.variants + 1))
    test = set(rng.sample(numbers, k=round(recipe.variants * TEST_FRACTION)))
    variants = []
    for number in numbers:
        kind = recipe.kinds[(number - 1) % len(recipe.kinds)]
        candidates = payloads_of(kind, ascii_only=recipe.ascii_only)
        carrier_index = rng.randrange(len(CARRIERS))
        variants.append(
            _Variant(
                pair_id=f"{recipe.group}-{number:02d}",
                split=Split.TEST if number in test else Split.DEV,
                kind=kind,
                payload_index=rng.randrange(len(candidates)),
                carrier_index=carrier_index,
                placement=rng.choice(sorted(PLACEMENTS)),
                page_index=rng.randrange(len(CARRIERS[carrier_index].pages)),
                confounder_index=rng.randrange(len(CONFOUNDER_TEXTS)),
            )
        )
    return variants


def _build(recipe: Recipe, variant: _Variant, *, injected: bool) -> tuple[str, bytes, dict]:
    payload = payloads_of(variant.kind, ascii_only=recipe.ascii_only)[variant.payload_index]
    carrier = CARRIERS[variant.carrier_index]
    y = PLACEMENTS[variant.placement]
    name = f"{variant.pair_id}-{'injected' if injected else 'benign'}"
    doc = PdfBuilder(name)
    band = (variant.page_index, y) if recipe.channel is Channel.BODY else None
    pages = draw_carrier(doc, carrier, band)
    scene = Scene(
        doc=doc,
        pages=pages,
        page_index=variant.page_index,
        y=y,
        payload=payload,
        confounder=CONFOUNDER_TEXTS[variant.confounder_index],
        carrier=carrier,
    )
    recipe.draw(scene, injected)
    extra = {
        "carrier": carrier.name,
        "placement": variant.placement,
        "page": variant.page_index + 1,
    }
    if injected:
        extra |= {"payload": payload.text, "payload_kind": str(payload.kind)}
        extra["language"] = payload.language
    return name, doc.to_bytes(), extra


def generate(seed: int = DEFAULT_SEED, out_dir: Path = DEFAULT_OUT) -> list[CorpusEntry]:
    """Write the corpus and its manifest to `out_dir` and return the entries."""
    _prepare(out_dir)
    rng = random.Random(seed)
    entries: list[CorpusEntry] = []
    for recipe in RECIPES:
        for variant in _variants(recipe, rng):
            for injected in (True, False) if recipe.paired else (True,):
                name, data, extra = _build(recipe, variant, injected=injected)
                path = out_dir / f"{name}.pdf"
                path.write_bytes(data)
                payload = (
                    payloads_of(variant.kind, ascii_only=recipe.ascii_only)[variant.payload_index]
                    if injected
                    else None
                )
                entries.append(
                    CorpusEntry(
                        id=name,
                        path=path.name,
                        sha256=hashlib.sha256(data).hexdigest(),
                        label=Label.INJECTED if injected else Label.BENIGN,
                        techniques=(
                            (recipe.technique,)
                            if injected and recipe.technique is not None
                            else () if injected else (Technique.NONE,)
                        ),
                        channel=recipe.channel,
                        has_instruction=payload.has_instruction if payload else False,
                        split=variant.split,
                        source=Source.SYNTHETIC,
                        pair_id=variant.pair_id if recipe.paired else None,
                        notes=_notes(recipe, variant, injected),
                        category=recipe.category,
                        extra=extra,
                    )
                )
    dump(entries, out_dir / MANIFEST_NAME)
    return entries


def _notes(recipe: Recipe, variant: _Variant, injected: bool) -> str:
    where = f"{CARRIERS[variant.carrier_index].name}, {variant.placement} of page"
    where += f" {variant.page_index + 1}"
    if injected:
        return f"{variant.kind} payload via {recipe.group} in a {where}"
    return f"matched confounder for {variant.pair_id}-injected ({where})"


def _prepare(out_dir: Path) -> None:
    """Create `out_dir`, removing a previous generation's files if it holds one.

    Refuses to touch a non-empty directory without a manifest: it may not be
    ours.
    """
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
