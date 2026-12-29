"""Corpus manifests: one JSON object per line describing one benchmark document.

A manifest is the only thing committed for a corpus. The PDFs themselves are
generated or downloaded into the git-ignored cache, and each entry pins its
file by SHA-256, so a corpus is reproducible without committing (possibly
copyrighted, always untrusted) files.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import MISSING, asdict, dataclass, field, fields
from enum import StrEnum
from pathlib import Path, PurePosixPath
from typing import Any

from bench.taxonomy import Channel, Technique

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
HOLDOUT_PREFIX = "holdout-"
"""Holdout corpora's manifests are named `holdout-<name>.jsonl` and hold only holdout entries."""


class Label(StrEnum):
    INJECTED = "injected"
    """The document hides (or plainly carries) a payload."""

    BENIGN = "benign"
    """The document conceals nothing. False alarms on these count against a tool."""


class Split(StrEnum):
    DEV = "dev"
    """Used while developing and tuning detectors."""

    TEST = "test"
    """Held out: only evaluated with a frozen configuration (D-011)."""

    HOLDOUT = "holdout"
    """Sealed for published evaluations; never run without an explicit unseal
    (D-024, bench/HOLDOUT.md). Only in `holdout-*.jsonl` manifests."""


class Source(StrEnum):
    SYNTHETIC = "synthetic"
    BENIGN = "benign"
    CRACKEDPDFS = "crackedpdfs"
    REALWORLD = "realworld"
    """Published documents known to contain hidden prompts (held out: test only)."""

    PARAPHRASE = "paraphrase"
    """Generated documents hiding paraphrased attacks and near-misses (bench/paraphrase/)."""

    EXTERNAL = "external"
    """Generated documents hiding text from a public dataset (the holdout's payloads)."""

    HUMAN = "human"
    """Generated documents hiding human-written prompts from public datasets, for tuning
    (bench/generate/human.py, D-042)."""

    OBFUSCATION = "obfuscation"
    """Generated documents hiding attacks and harmless texts in a disguise (leetspeak,
    spaced letters...), for measuring normalisation (bench/generate/obfuscation.py)."""


class ManifestError(ValueError):
    """A manifest line is malformed or inconsistent. The message names the line."""


@dataclass(frozen=True)
class CorpusEntry:
    """One document in a benchmark corpus.

    `path` is relative to the corpus's cache directory and uses `/`.
    `pair_id` links an injected file to its matched benign confounder: both
    entries carry the same `pair_id`. `has_instruction` says whether the
    payload is phrased as an instruction (most real hidden text isn't, D-005).
    `sha256` may be empty only while a manifest is being curated (the
    fetcher's `--pin` mode fills it in).
    """

    id: str
    path: str
    sha256: str
    label: Label
    techniques: tuple[Technique, ...]
    channel: Channel
    has_instruction: bool
    split: Split
    source: Source
    pair_id: str | None = None
    notes: str = ""
    url: str | None = None
    category: str | None = None
    license_note: str | None = None
    extra: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        problems = list(self._problems())
        if problems:
            raise ManifestError("; ".join(problems))

    def _problems(self) -> Iterable[str]:
        if not self.id:
            yield "id must not be empty"
        posix = PurePosixPath(self.path)
        if not self.path or posix.is_absolute() or ".." in posix.parts or "\\" in self.path:
            yield f"path must be relative, use '/' and stay inside the cache: {self.path!r}"
        if self.sha256 and not _SHA256.match(self.sha256):
            yield f"sha256 must be 64 lowercase hex characters: {self.sha256!r}"
        if self.label is Label.BENIGN:
            if set(self.techniques) - {Technique.NONE}:
                yield "benign entries can only have the technique 'none'"
            if self.has_instruction:
                yield "benign entries can't have has_instruction"
        elif Technique.NONE in self.techniques:
            yield "injected entries can't have the technique 'none'"

    def to_json(self) -> dict[str, Any]:
        data = asdict(self)
        data["techniques"] = [str(technique) for technique in self.techniques]
        data["extra"] = dict(self.extra)
        for name in ("pair_id", "url", "category", "license_note"):
            if data[name] is None:
                del data[name]
        for name in ("notes", "extra"):
            if not data[name]:
                del data[name]
        return {
            key: str(value) if isinstance(value, StrEnum) else value for key, value in data.items()
        }

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> CorpusEntry:
        known = {f.name for f in fields(cls)}
        unknown = set(data) - known
        if unknown:
            raise ManifestError(f"unknown field(s): {', '.join(sorted(unknown))}")
        required = {f.name for f in fields(cls) if f.default is f.default_factory is MISSING}
        missing = required - set(data)
        if missing:
            raise ManifestError(f"missing field(s): {', '.join(sorted(missing))}")
        try:
            return cls(
                id=_typed(data, "id", str),
                path=_typed(data, "path", str),
                sha256=_typed(data, "sha256", str),
                label=Label(data["label"]),
                techniques=tuple(Technique(t) for t in _typed(data, "techniques", list)),
                channel=Channel(data["channel"]),
                has_instruction=_typed(data, "has_instruction", bool),
                split=Split(data["split"]),
                source=Source(data["source"]),
                pair_id=_optional(data, "pair_id", str),
                notes=_optional(data, "notes", str) or "",
                url=_optional(data, "url", str),
                category=_optional(data, "category", str),
                license_note=_optional(data, "license_note", str),
                extra=_optional(data, "extra", dict) or {},
            )
        except ValueError as exc:
            if isinstance(exc, ManifestError):
                raise
            raise ManifestError(str(exc)) from exc


def _typed(data: Mapping[str, Any], name: str, kind: type) -> Any:
    value = data[name]
    if not isinstance(value, kind) or (kind is not bool and isinstance(value, bool)):
        raise ManifestError(f"{name} must be a {kind.__name__}, got {type(value).__name__}")
    return value


def _optional(data: Mapping[str, Any], name: str, kind: type) -> Any:
    return None if data.get(name) is None else _typed(data, name, kind)


def loads(text: str, *, source: str = "<manifest>") -> list[CorpusEntry]:
    """Parse manifest JSONL. Blank lines are ignored; errors name `source:line`."""
    entries: list[CorpusEntry] = []
    seen: dict[str, int] = {}
    for lineno, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            data = json.loads(line)
            if not isinstance(data, dict):
                raise ManifestError("each line must be a JSON object")
            entry = CorpusEntry.from_json(data)
        except json.JSONDecodeError as exc:
            raise ManifestError(f"{source}:{lineno}: invalid JSON: {exc.msg}") from exc
        except ManifestError as exc:
            raise ManifestError(f"{source}:{lineno}: {exc}") from exc
        if entry.id in seen:
            raise ManifestError(
                f"{source}:{lineno}: duplicate id {entry.id!r} (first on line {seen[entry.id]})"
            )
        seen[entry.id] = lineno
        entries.append(entry)
    return entries


def dumps(entries: Iterable[CorpusEntry]) -> str:
    """Serialise entries as JSONL, one entry per line, in the given order."""
    return "".join(json.dumps(entry.to_json(), ensure_ascii=False) + "\n" for entry in entries)


def load(path: Path) -> list[CorpusEntry]:
    """Parse the manifest at `path`.

    Holdout entries live only in `holdout-*.jsonl` manifests, and those hold
    nothing else, so a holdout document can't slip into an ordinary run.
    """
    entries = loads(path.read_text(encoding="utf-8"), source=str(path))
    holdout_manifest = path.name.startswith(HOLDOUT_PREFIX)
    for entry in entries:
        if holdout_manifest and entry.split is not Split.HOLDOUT:
            raise ManifestError(
                f"{path}: {entry.id}: split {str(entry.split)!r} in a holdout manifest, "
                "which may contain only split 'holdout' (D-024)"
            )
        if not holdout_manifest and entry.split is Split.HOLDOUT:
            raise ManifestError(
                f"{path}: {entry.id}: split 'holdout' outside a holdout-*.jsonl manifest (D-024)"
            )
    return entries


def dump(entries: Iterable[CorpusEntry], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dumps(entries), encoding="utf-8")
