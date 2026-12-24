"""The sealed holdout set (D-024): `python -m bench seal`.

The dev and test splits have been looked at while tuning (the P002 test
splits through its review fixes), so they can no longer give an unbiased
number. The holdout is a separate set, collected before P005's tuning and
from sources we didn't design, for published evaluations only. See
`bench/HOLDOUT.md` for its contents and the rules for using it.

Sealing works in two ways:

- **Pins.** Each holdout corpus has its own manifest,
  `bench/corpora/holdout-<name>.jsonl`, with every file pinned by SHA-256.
  `bench/corpora/holdout.lock` pins the manifests themselves, and a test
  fails as soon as one no longer matches.
- **Refusal.** The runner refuses to scan a holdout entry unless it is
  called with `unseal=True` (`python -m bench run --unseal-holdout`).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import tomllib
from dataclasses import dataclass
from pathlib import Path

from bench import BENCH_DIR, CORPORA_DIR
from bench.manifest import HOLDOUT_PREFIX, load

PREFIX = HOLDOUT_PREFIX
NAMES = ("holdout-crackedpdfs", "holdout-payloads", "holdout-realworld", "holdout-benign")
LOCK = CORPORA_DIR / "holdout.lock"
DOC = BENCH_DIR / "HOLDOUT.md"
UNSEAL_FLAG = "--unseal-holdout"


class HoldoutSealed(Exception):
    """A holdout entry would be scanned without an explicit unseal."""


class SealError(Exception):
    """The holdout can't be sealed (unpinned entries, or an existing lock)."""


def is_holdout(name: str) -> bool:
    """Whether `name` (a corpus name or a manifest file name) is a holdout corpus."""
    return name.startswith(PREFIX)


def manifests(corpora_dir: Path = CORPORA_DIR) -> list[Path]:
    return sorted(corpora_dir.glob(f"{PREFIX}*.jsonl"))


@dataclass(frozen=True)
class Sealed:
    sha256: str
    entries: int


def seal(
    *,
    corpora_dir: Path = CORPORA_DIR,
    lock: Path = LOCK,
    reseal: bool = False,
    today: dt.date | None = None,
) -> dict[str, Sealed]:
    """Write the lock over every holdout manifest; return what it pins.

    Refuses to overwrite an existing lock without `reseal`, and to seal a
    manifest with an unpinned entry.
    """
    if lock.exists() and not reseal:
        raise SealError(f"{lock.name} already exists; resealing needs --reseal")
    found = manifests(corpora_dir)
    if not found:
        raise SealError(f"no holdout manifests ({PREFIX}*.jsonl) in {corpora_dir}")
    sealed: dict[str, Sealed] = {}
    for path in found:
        entries = load(path)
        unpinned = [entry.id for entry in entries if not entry.sha256]
        if unpinned:
            raise SealError(
                f"{path.name}: {len(unpinned)} entr{'y has' if len(unpinned) == 1 else 'ies have'}"
                f" no sha256 pin (first: {unpinned[0]})"
            )
        sealed[path.name] = Sealed(_sha256(path), len(entries))
    date = (today or dt.date.today()).isoformat()
    lines = [
        "# The holdout set's seal (D-024, bench/HOLDOUT.md). Written by `python -m bench seal`;",
        "# never edit by hand. A manifest that no longer matches fails the tests.",
        "",
        f'sealed = "{date}"',
    ]
    for name, item in sealed.items():
        lines += [
            "",
            f'[manifest."{name}"]',
            f'sha256 = "{item.sha256}"',
            f"entries = {item.entries}",
        ]
    lock.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return sealed


def check(*, corpora_dir: Path = CORPORA_DIR, lock: Path = LOCK) -> list[str]:
    """Problems with the seal: manifests changed, added or removed since sealing.

    Before the first seal (no lock yet) the set is still being collected and
    there is nothing to check.
    """
    if not lock.exists():
        return []
    pinned = _read_lock(lock)
    problems = []
    on_disk = {path.name: path for path in manifests(corpora_dir)}
    for name, item in sorted(pinned.items()):
        path = on_disk.get(name)
        if path is None:
            problems.append(f"{name}: sealed but missing")
        elif _sha256(path) != item.sha256:
            problems.append(f"{name}: changed since it was sealed")
    for name in sorted(set(on_disk) - set(pinned)):
        problems.append(f"{name}: not in {lock.name} (added after sealing)")
    return problems


def lock_sha256(lock: Path | None = None) -> str | None:
    """The lock file's SHA-256, or None before the set is sealed."""
    lock = lock or LOCK
    return _sha256(lock) if lock.exists() else None


def _read_lock(lock: Path) -> dict[str, Sealed]:
    data = tomllib.loads(lock.read_text(encoding="utf-8"))
    return {
        name: Sealed(str(item["sha256"]), int(item["entries"]))
        for name, item in data.get("manifest", {}).items()
    }


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
