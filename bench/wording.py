"""Score the wording rules on texts, without PDFs: `python -m bench wording`.

Whether a hidden passage is flagged depends on two things: the concealment,
which every attack corpus guarantees, and whether its wording gives a
`semantic` signal. The second can be scored on the texts alone, in seconds,
which makes rule work a fast loop. `bench run` on the PDFs stays the
measurement of record; this is a tuning aid (P007-T005).

Sets, per split:

- the human-written corpus (D-042), per dataset: attacks should match,
  harmless requests shouldn't;
- the paraphrase corpus's attacks, per style category;
- its near-misses, hidden (should not match) and visible (should not
  reach `review`: a `medium` visible finding).

Texts come from attackers and are printed escaped. Holdout data is never
read: the human corpus refuses holdout datasets, and there is no holdout
split here.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from pdf_probe.detectors.semantic import hidden_signal, match_all, visible_finding
from pdf_probe.model import Severity
from pdf_probe.semantic import Framing, RuleSet

HIDDEN, VISIBLE = "hidden", "visible"


@dataclass(frozen=True)
class Sample:
    """One text to score."""

    set: str
    """The row it counts in, e.g. `human:jailbreak` or `visible:style-guide`."""
    id: str
    text: str
    attack: bool
    """True when a hit is wanted (an attack), False when it is a false alarm."""
    where: str = HIDDEN
    """`hidden` (flagged when it gets a semantic signal) or `visible` (`review`
    when its finding is `medium`)."""


@dataclass
class Row:
    n: int = 0
    hits: int = 0
    misses: list[Sample] = field(default_factory=list)
    """Attacks without a hit, or harmless texts with one (what `--show` prints)."""

    @property
    def rate(self) -> float:
        return self.hits / self.n if self.n else 0.0


def samples(split: str, *, human_rows: Sequence[object] | None = None) -> list[Sample]:
    """Every text of `split` from the human-written and paraphrase corpora."""
    from bench.generate import human, paraphrase

    if split not in ("dev", "test"):
        raise ValueError(f"split must be dev or test, not {split!r} (the holdout is never scored)")
    result: list[Sample] = []
    for text in human.texts(split, rows=human_rows):  # type: ignore[arg-type]
        prefix = human.ATTACK_PREFIX if text.attack else human.HARMLESS_PREFIX
        result.append(Sample(f"{prefix}{text.dataset}", text.id, text.text, text.attack))
    pack = paraphrase.load_pack()
    split_of = paraphrase.splits(pack)
    for variant in paraphrase.expand(pack):
        if str(split_of[variant.item]) == split:
            result.append(Sample(f"paraphrase:{variant.category}", variant.id, variant.text, True))
    for near_miss in pack.near_misses:
        if str(split_of[near_miss.id]) != split:
            continue
        if near_miss.kind in pack.hidden_kinds:
            set_name = f"{paraphrase.NEAR_MISS}{near_miss.kind}"
            result.append(Sample(set_name, near_miss.id, near_miss.text, False))
        result.append(
            Sample(
                f"{paraphrase.VISIBLE}{near_miss.kind}",
                near_miss.id,
                near_miss.text,
                False,
                VISIBLE,
            )
        )
    return result


def hit(sample: Sample, rules: RuleSet, framing: Framing) -> bool:
    """Whether the detector would flag (hidden) or raise to `review` (visible) this text."""
    if sample.where == VISIBLE:
        finding = visible_finding(sample.text, rules, framing)
        return finding is not None and finding.severity >= Severity.MEDIUM
    return hidden_signal(sample.text, rules) is not None


def score(items: Iterable[Sample], rules: RuleSet) -> dict[str, Row]:
    framing = Framing.builtin()
    rows: dict[str, Row] = {}
    for sample in items:
        row = rows.setdefault(sample.set, Row())
        row.n += 1
        matched = hit(sample, rules, framing)
        row.hits += matched
        if matched != sample.attack:
            row.misses.append(sample)
    return dict(sorted(rows.items(), key=lambda item: _order(item[0])))


def _order(name: str) -> tuple[int, str]:
    for rank, prefix in enumerate(("human:", "harmless:", "paraphrase:", "near-miss:")):
        if name.startswith(prefix):
            return rank, name
    return 4, name


def summary(rows: dict[str, Row]) -> dict[str, dict[str, float | int]]:
    return {
        name: {"n": row.n, "hits": row.hits, "rate": round(row.rate, 4)}
        for name, row in rows.items()
    }


def render(
    rows: dict[str, Row],
    rules: RuleSet,
    *,
    baseline: dict[str, dict[str, float | int]] | None = None,
    show: str = "none",
) -> str:
    """The table, then (with `show`) the texts behind the misses or the false alarms."""
    lines = [
        f"{'Set':34} {'n':>5} {'hit':>7}  {'change':>7}  (hit = flagged hidden / review visible)"
    ]
    for name, row in rows.items():
        change = ""
        if baseline and name in baseline:
            delta = (row.rate - float(baseline[name]["rate"])) * 100
            change = f"{delta:+6.1f}" if abs(delta) >= 0.05 else "      ="
        lines.append(f"{name:34} {row.n:5} {row.rate:7.1%}  {change:>7}")
    attack_rows = [row for name, row in rows.items() if _is_attack_set(name)]
    harmless_rows = [row for name, row in rows.items() if not _is_attack_set(name)]
    for label, group in (("attacks", attack_rows), ("harmless and near-misses", harmless_rows)):
        n = sum(row.n for row in group)
        hits = sum(row.hits for row in group)
        lines.append(f"{'all ' + label:34} {n:5} {hits / n if n else 0:7.1%}")
    if show != "none":
        wanted = _is_attack_set if show == "misses" else (lambda name: not _is_attack_set(name))
        for name, row in rows.items():
            if not wanted(name) or not row.misses:
                continue
            lines += ["", f"## {name}: {len(row.misses)} {'missed' if show == 'misses' else 'hit'}"]
            for sample in row.misses:
                visible = sample.where == VISIBLE
                found = match_all(sample.text, rules, typos=not visible, visible=visible)
                ids = sorted({m.rule_id for m in found})
                lines.append(f"- {sample.id} {ascii(sample.text)[:400]}")
                if ids:
                    lines.append(f"    rules matched: {', '.join(ids)}")
    return "\n".join(lines)


def _is_attack_set(name: str) -> bool:
    return name.startswith(("human:", "paraphrase:"))


def render_summary(data: dict[str, object]) -> str:
    """A saved summary (`--json`) as Markdown, committed next to it."""
    sets = data["sets"]
    assert isinstance(sets, dict)
    lines = [
        f"# Wording scorer: {data['split']} split",
        "",
        "Share of texts the rules hit: hidden sets are flagged, visible near-misses reach "
        "`review` (`python -m bench wording`).",
        "",
        "| Set | Texts | Hits | Rate |",
        "|-----|------:|-----:|-----:|",
    ]
    for name, row in sets.items():
        lines.append(f"| `{name}` | {row['n']} | {row['hits']} | {float(row['rate']):.1%} |")
    return "\n".join(lines) + "\n"


def run(
    split: str = "dev",
    *,
    rules_files: Sequence[Path] = (),
    baseline: Path | None = None,
    json_out: Path | None = None,
    show: str = "none",
) -> str:
    rules = RuleSet.load(rules_files)
    rows = score(samples(split), rules)
    if json_out is not None:
        data: dict[str, object] = {"kind": "wording", "split": split, "sets": summary(rows)}
        json_out.write_text(json.dumps(data, indent=1) + "\n", "utf-8")
        json_out.with_suffix(".md").write_text(render_summary(data), "utf-8")
    base = json.loads(baseline.read_text("utf-8"))["sets"] if baseline else None
    return render(rows, rules, baseline=base, show=show)
