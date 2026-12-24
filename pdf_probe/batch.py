"""Scanning many files: collecting PDFs from directories and scanning in parallel.

Each file still gets its own isolated analysis process (`scan()`), so a
batch is a pool of threads that each wait on one child at a time. Results
come back in input order, whatever order the scans finish in, so output is
reproducible and diffable.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pdf_probe.api import scan
from pdf_probe.model import ScanResult


@dataclass(frozen=True)
class Input:
    """A file to scan and the directory it was found under (None if named directly)."""

    path: Path
    root: Path | None = None

    @property
    def relative(self) -> Path:
        """The path below its root directory, or just the file name."""
        return self.path.relative_to(self.root) if self.root is not None else Path(self.path.name)


@dataclass(frozen=True)
class Collected:
    inputs: tuple[Input, ...]
    skipped_symlinks: int = 0


def default_jobs() -> int:
    return max(1, min(4, os.cpu_count() or 1))


def collect(paths: Sequence[Path]) -> Collected:
    """Files as given, and every `*.pdf` (any case) under the directories, sorted.

    Symbolic links inside directories are not followed (a link could point
    anywhere, including back up the tree); they are counted instead. A
    file named directly is always scanned, whatever its extension.
    """
    inputs: list[Input] = []
    skipped = 0
    for path in paths:
        if not path.is_dir():
            inputs.append(Input(path))
            continue
        found: list[Path] = []
        for directory, subdirectories, files in os.walk(path, followlinks=False):
            base = Path(directory)
            for name in list(subdirectories):
                if (base / name).is_symlink():
                    skipped += 1
                    subdirectories.remove(name)
            for name in files:
                candidate = base / name
                if not name.lower().endswith(".pdf"):
                    continue
                if candidate.is_symlink():
                    skipped += 1
                    continue
                found.append(candidate)
        inputs += [Input(file, path) for file in sorted(found)]
    return Collected(tuple(inputs), skipped)


def scan_many(
    inputs: Sequence[Input],
    *,
    jobs: int = 1,
    on_start: Callable[[int, Input], None] | None = None,
    **options: Any,
) -> Iterator[tuple[Input, ScanResult]]:
    """Scan every input with `scan(path, **options)`, yielding results in input order."""

    def run(index: int, item: Input) -> ScanResult:
        if on_start is not None:
            on_start(index, item)
        return scan(item.path, **options)

    with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        futures = [pool.submit(run, index, item) for index, item in enumerate(inputs)]
        for item, future in zip(inputs, futures, strict=True):
            yield item, future.result()
