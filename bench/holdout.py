"""The sealed holdout set (D-024, D-041): `python -m bench seal`.

The dev and test splits have been looked at while tuning (the P002 test
splits through its review fixes), so they can no longer give an unbiased
number. The holdout is a separate set, collected before tuning and from
sources we didn't design, for published evaluations only. See
`bench/HOLDOUT.md` for its contents and the rules for using it.

It comes in **rounds**. A round is collected and sealed before the work it
will measure, and unsealed once, by that work's published evaluation;
from then on it is *seen*, and the next evaluation needs a new round. A
seen round may be run again, but those numbers are post-hoc.

Sealing works in two ways:

- **Pins.** Each holdout corpus has its own manifest,
  `bench/corpora/holdout-<name>.jsonl`, with every file pinned by SHA-256.
  `bench/corpora/holdout.lock` pins the manifests themselves, with the
  round each belongs to and each round's status, and a test fails as soon
  as a manifest no longer matches.
- **Refusal.** The runner refuses to scan a holdout entry unless it is
  called with `unseal=True` (`python -m bench run --unseal-holdout`).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from bench import BENCH_DIR, CORPORA_DIR
from bench.manifest import HOLDOUT_PREFIX, load

PREFIX = HOLDOUT_PREFIX
LOCK = CORPORA_DIR / "holdout.lock"
DOC = BENCH_DIR / "HOLDOUT.md"
UNSEAL_FLAG = "--unseal-holdout"
SEALED, SEEN = "sealed", "seen"
GENERATED = ("holdout-payloads", "holdout-payloads-2", "holdout-payloads-3")
"""Holdout corpora generated from pinned datasets (`bench generate`), not fetched."""


class HoldoutSealed(Exception):
    """A holdout entry would be scanned without an explicit unseal."""


class SealError(Exception):
    """The holdout can't be sealed (unpinned entries, a changed pin, a seen round)."""


def is_holdout(name: str) -> bool:
    """Whether `name` (a corpus name or a manifest file name) is a holdout corpus."""
    return name.startswith(PREFIX)


def manifests(corpora_dir: Path = CORPORA_DIR) -> list[Path]:
    return sorted(corpora_dir.glob(f"{PREFIX}*.jsonl"))


def corpus_names(corpora_dir: Path = CORPORA_DIR) -> tuple[str, ...]:
    """Every holdout corpus, by name (its manifest's stem)."""
    return tuple(path.stem for path in manifests(corpora_dir))


@dataclass(frozen=True)
class Sealed:
    sha256: str
    entries: int
    round: int = 1


@dataclass(frozen=True)
class Round:
    """One collection of holdout manifests, sealed together and unsealed together."""

    sealed: str
    """The date it was sealed."""
    status: str = SEALED
    """`sealed`, or `seen` once a published evaluation has unsealed it (D-024)."""
    unsealed: str | None = None
    results: tuple[str, ...] = ()
    """The results files of the evaluation that unsealed it."""


@dataclass(frozen=True)
class Lock:
    rounds: dict[int, Round] = field(default_factory=dict)
    manifests: dict[str, Sealed] = field(default_factory=dict)


def seal(
    *,
    round: int,
    corpora_dir: Path = CORPORA_DIR,
    lock: Path = LOCK,
    reseal: bool = False,
    today: dt.date | None = None,
) -> dict[str, Sealed]:
    """Pin every holdout manifest not yet in the lock into `round`; return the new pins.

    Manifests already in the lock keep their pins: one whose file changed
    is refused unless `reseal` (which re-pins it in its own round). A round
    that has been seen can't take new manifests: its numbers are published.
    """
    current = read_lock(lock) if lock.exists() else Lock()
    found = manifests(corpora_dir)
    if not found:
        raise SealError(f"no holdout manifests ({PREFIX}*.jsonl) in {corpora_dir}")
    pinned = dict(current.manifests)
    added: dict[str, Sealed] = {}
    for path in found:
        entries = load(path)
        unpinned = [entry.id for entry in entries if not entry.sha256]
        if unpinned:
            raise SealError(
                f"{path.name}: {len(unpinned)} entr{'y has' if len(unpinned) == 1 else 'ies have'}"
                f" no sha256 pin (first: {unpinned[0]})"
            )
        digest = _sha256(path)
        old = pinned.get(path.name)
        if old is not None:
            if old.sha256 == digest:
                continue
            if not reseal:
                raise SealError(
                    f"{path.name} changed since it was sealed in round {old.round}; "
                    "resealing needs --reseal"
                )
            pinned[path.name] = added[path.name] = Sealed(digest, len(entries), old.round)
            continue
        pinned[path.name] = added[path.name] = Sealed(digest, len(entries), round)
    if not added:
        raise SealError(f"nothing to seal: every holdout manifest is already in {lock.name}")
    rounds = dict(current.rounds)
    if any(item.round == round for item in added.values()):
        existing = rounds.get(round)
        if existing is not None and existing.status == SEEN:
            raise SealError(f"round {round} has been seen; seal new manifests in a new round")
        if existing is None:
            rounds[round] = Round(sealed=(today or dt.date.today()).isoformat())
    write_lock(Lock(rounds, pinned), lock)
    return added


def mark_seen(
    round: int,
    results: Sequence[str],
    *,
    lock: Path = LOCK,
    today: dt.date | None = None,
) -> Round:
    """Record that a published evaluation unsealed `round` (D-024): it is now seen."""
    current = read_lock(lock)
    if round not in current.rounds:
        raise SealError(f"no round {round} in {lock.name}")
    if not results:
        raise SealError("name the results of the run that unsealed it (--results)")
    old = current.rounds[round]
    seen = Round(
        sealed=old.sealed,
        status=SEEN,
        unsealed=old.unsealed or (today or dt.date.today()).isoformat(),
        results=tuple(dict.fromkeys((*old.results, *results))),
    )
    write_lock(Lock({**current.rounds, round: seen}, current.manifests), lock)
    return seen


def check(*, corpora_dir: Path = CORPORA_DIR, lock: Path = LOCK) -> list[str]:
    """Problems with the seal: manifests changed, added or removed since sealing.

    Before the first seal (no lock yet) the set is still being collected and
    there is nothing to check.
    """
    if not lock.exists():
        return []
    current = read_lock(lock)
    problems = []
    on_disk = {path.name: path for path in manifests(corpora_dir)}
    for name, item in sorted(current.manifests.items()):
        path = on_disk.get(name)
        if path is None:
            problems.append(f"{name}: sealed but missing")
        elif _sha256(path) != item.sha256:
            problems.append(f"{name}: changed since it was sealed")
        if item.round not in current.rounds:
            problems.append(f"{name}: in round {item.round}, which the lock doesn't describe")
    for name in sorted(set(on_disk) - set(current.manifests)):
        problems.append(f"{name}: not in {lock.name} (added after sealing)")
    return problems


def round_of(manifest_name: str, lock: Path | None = None) -> tuple[int, str] | None:
    """The round a holdout manifest was sealed in and that round's status, or None."""
    lock = lock or LOCK
    if not lock.exists():
        return None
    current = read_lock(lock)
    item = current.manifests.get(manifest_name)
    if item is None or item.round not in current.rounds:
        return None
    return item.round, current.rounds[item.round].status


def lock_sha256(lock: Path | None = None) -> str | None:
    """The lock file's SHA-256, or None before the set is sealed."""
    lock = lock or LOCK
    return _sha256(lock) if lock.exists() else None


def read_lock(lock: Path = LOCK) -> Lock:
    data = tomllib.loads(lock.read_text(encoding="utf-8"))
    rounds = {
        int(number): Round(
            sealed=str(item["sealed"]),
            status=str(item.get("status", SEALED)),
            unsealed=str(item["unsealed"]) if "unsealed" in item else None,
            results=tuple(str(r) for r in item.get("results", [])),
        )
        for number, item in data.get("round", {}).items()
    }
    pins = {
        name: Sealed(str(item["sha256"]), int(item["entries"]), int(item["round"]))
        for name, item in data.get("manifest", {}).items()
    }
    return Lock(rounds, pins)


def write_lock(lock_data: Lock, lock: Path = LOCK) -> None:
    lines = [
        "# The holdout set's seal (D-024, D-041, bench/HOLDOUT.md). Written by",
        "# `python -m bench seal`; never edit by hand. A manifest that no longer",
        "# matches fails the tests.",
    ]
    for number, item in sorted(lock_data.rounds.items()):
        lines += [
            "",
            f'[round."{number}"]',
            f'sealed = "{item.sealed}"',
            f'status = "{item.status}"',
        ]
        if item.unsealed:
            lines.append(f'unsealed = "{item.unsealed}"')
        if item.results:
            lines.append("results = [" + ", ".join(f'"{r}"' for r in item.results) + "]")
    for name, pin in sorted(lock_data.manifests.items()):
        lines += [
            "",
            f'[manifest."{name}"]',
            f"round = {pin.round}",
            f'sha256 = "{pin.sha256}"',
            f"entries = {pin.entries}",
        ]
    lock.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
