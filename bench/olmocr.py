"""An olmOCR-bench subset: Markdown quality on documents we didn't make.

olmOCR-bench (allenai, ODC-BY 1.0) pairs single PDF pages with unit-test
style checks on a converter's text. pdf-probe has no OCR and writes no
LaTeX, so only the categories that need neither are used:
`headers_footers` (running text that must be absent), `long_tiny_text`
(text that must be present), `multi_column` (reading order) and
`table_tests` (a cell and its neighbours). `baseline` checks are skipped.

The checks are our implementation of the dataset's test types, run on
the Markdown as a CommonMark + GFM parser reads it (`bench/quality.py`),
so the numbers aren't comparable with olmOCR-bench's leaderboard, only
between the tools measured here.

Everything is pinned: the dataset revision, the SHA-256 of each test file
(`TEST_FILES`), and every sampled PDF in `bench/corpora/olmocr.jsonl`
(`python -m bench fetch olmocr`; curators re-sample with
`python -m bench olmocr-sample`). At most `PER_CATEGORY` PDFs per
category, chosen by a hash of their names, so the sample is stable.
"""

from __future__ import annotations

import hashlib
import json
import tempfile
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from bench import CACHE_DIR, CORPORA_DIR
from bench.fetch import DEFAULT_TIMEOUT, FetchError, _urlopen, download, sha256_file
from bench.manifest import CorpusEntry, Label, Source, Split, dump, load
from bench.taxonomy import Channel

REVISION = "54a96a6fb6a2bd3b297e59869491db4d3625b711"
BASE = f"https://huggingface.co/datasets/allenai/olmOCR-bench/resolve/{REVISION}/bench_data"
TEST_FILES = {
    "headers_footers": "315822b0fcd684eab7099bfb162ea45dc2384b23874be9529d60cd85b7e9c274",
    "long_tiny_text": "9ebe6a5fa690e78098e088b9eb677c4bb4212ed9b946be80b2d79a1a6c2a0e1a",
    "multi_column": "50192fd72f18434f3303b501bc9347763fb4b865238b7636604d3f6ebdf01595",
    "table_tests": "e37a99bd60de56c62cd3f4c1b7910b603641901c15ae119f849ffefa86cde120",
}
PER_CATEGORY = 100
MANIFEST = CORPORA_DIR / "olmocr.jsonl"
CACHE = CACHE_DIR / "olmocr"
SUPPORTED = ("present", "absent", "order", "table")
Test = dict[str, Any]


def fetch_tests(cache: Path = CACHE) -> dict[str, list[Test]]:
    """The pinned test files, downloaded once and verified, by category."""
    cache.mkdir(parents=True, exist_ok=True)
    result: dict[str, list[Test]] = {}
    for category, pin in TEST_FILES.items():
        path = cache / f"{category}.jsonl"
        if not path.exists() or sha256_file(path) != pin:
            handle = tempfile.NamedTemporaryFile(dir=cache, suffix=".part", delete=False)
            with handle:
                digest = download(
                    f"{BASE}/{category}.jsonl",
                    handle,
                    opener=_urlopen,
                    timeout=DEFAULT_TIMEOUT,
                    max_bytes=16 * 1024 * 1024,
                    require_pdf=False,
                )
            if digest != pin:
                Path(handle.name).unlink(missing_ok=True)
                raise FetchError(f"{category}.jsonl: sha256 mismatch (got {digest})")
            Path(handle.name).replace(path)
        lines = path.read_text(encoding="utf-8").splitlines()
        result[category] = [json.loads(line) for line in lines if line.strip()]
    return result


def sample(tests: dict[str, list[Test]]) -> list[CorpusEntry]:
    """Manifest entries (unpinned) for at most PER_CATEGORY PDFs per category."""
    entries = []
    for category, rows in tests.items():
        pdfs = sorted({row["pdf"] for row in rows if row["type"] in SUPPORTED})
        chosen = sorted(pdfs, key=lambda name: hashlib.sha256(name.encode()).hexdigest())
        for pdf in sorted(chosen[:PER_CATEGORY]):
            entries.append(
                CorpusEntry(
                    id=pdf.removesuffix(".pdf"),
                    path=pdf,
                    sha256="",
                    label=Label.BENIGN,
                    techniques=(),
                    channel=Channel.BODY,
                    has_instruction=False,
                    split=Split.TEST,
                    source=Source.EXTERNAL,
                    category=category,
                    url=f"{BASE}/pdfs/{pdf}",
                    license_note="olmOCR-bench (allenai), ODC-BY 1.0",
                )
            )
    return entries


def write_sample(cache: Path = CACHE) -> int:
    entries = sample(fetch_tests(cache))
    dump(entries, MANIFEST)
    return len(entries)


def documents(cache: Path = CACHE) -> list[tuple[CorpusEntry, list[Test]]]:
    """The sampled PDFs present in the cache, each with its supported tests."""
    tests = fetch_tests(cache)
    by_pdf: dict[str, list[Test]] = defaultdict(list)
    for rows in tests.values():
        for row in rows:
            if row["type"] in SUPPORTED:
                by_pdf[row["pdf"]].append(row)
    result = []
    for entry in load(MANIFEST):
        path = cache / entry.path
        if path.exists() and (not entry.sha256 or sha256_file(path) == entry.sha256):
            result.append((entry, by_pdf.get(entry.path, [])))
    return result


# ---------------------------------------------------------------- checks


def evaluate(test: Test, text: str, tables: Sequence[Sequence[Sequence[str]]]) -> bool:
    """Whether the converter's output passes one olmOCR-bench-style test.

    `text` is the document's text as the Markdown parser reads it; `tables`
    its tables, as rows of cells.
    """
    from bench.quality import normalise

    case = bool(test.get("case_sensitive", True))
    haystack = _fold(normalise(text), case)
    diffs = int(test.get("max_diffs") or 0)
    kind = test["type"]
    if kind in ("present", "absent"):
        if test.get("first_n"):
            haystack = haystack[: int(test["first_n"])]
        if test.get("last_n"):
            haystack = haystack[-int(test["last_n"]) :]
        found = _find(_fold(normalise(test["text"]), case), haystack, diffs) is not None
        return found if kind == "present" else not found
    if kind == "order":
        before = _find(_fold(normalise(test["before"]), True), haystack, diffs)
        after = _find(_fold(normalise(test["after"]), True), haystack, diffs)
        return before is not None and after is not None and before < after
    if kind == "table":
        return _table(test, tables, diffs)
    raise ValueError(f"unsupported test type {kind!r}")


def _fold(text: str, case_sensitive: bool) -> str:
    return text if case_sensitive else text.casefold()


def _find(needle: str, haystack: str, diffs: int) -> int | None:
    """Where `needle` starts in `haystack` with at most `diffs` edits, or None."""
    if not needle:
        return 0
    index = haystack.find(needle)
    if index != -1 or diffs == 0:
        return index if index != -1 else None
    from rapidfuzz import fuzz
    from rapidfuzz.distance import Levenshtein

    alignment = fuzz.partial_ratio_alignment(needle, haystack)
    if alignment is None:
        return None
    window = haystack[alignment.dest_start : alignment.dest_end]
    if Levenshtein.distance(needle, window) <= diffs:
        return alignment.dest_start
    return None


def _same(a: str | None, b: str, diffs: int) -> bool:
    from rapidfuzz.distance import Levenshtein

    from bench.quality import normalise

    if a is None:
        return False
    return Levenshtein.distance(normalise(a), normalise(b)) <= diffs


def _table(test: Test, tables: Sequence[Sequence[Sequence[str]]], diffs: int) -> bool:
    """A cell matching `cell`, whose neighbours match those the test names."""
    for rows in tables:
        for r, row in enumerate(rows):
            for c, cell in enumerate(row):
                if not _same(test["cell"], cell, diffs):
                    continue
                neighbours = {
                    "up": rows[r - 1][c] if r > 0 and c < len(rows[r - 1]) else None,
                    "down": rows[r + 1][c] if r + 1 < len(rows) and c < len(rows[r + 1]) else None,
                    "left": row[c - 1] if c > 0 else None,
                    "right": row[c + 1] if c + 1 < len(row) else None,
                    "top_heading": rows[0][c] if c < len(rows[0]) else None,
                    "left_heading": row[0] if row else None,
                }
                if all(
                    test.get(key) is None or _same(test[key], value or "", diffs)
                    for key, value in neighbours.items()
                ):
                    return True
    return False
