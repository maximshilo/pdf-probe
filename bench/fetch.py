"""Download a pinned corpus into the cache: `python -m bench fetch <corpus>`.

A corpus's committed manifest lists each document's URL and SHA-256. The
fetcher downloads what is missing, verifies every file against its pin, and
rejects anything that doesn't match or isn't a PDF. It never parses the
files (they are untrusted, CLAUDE.md "Handling untrusted PDFs"): the only
check besides the hash is the `%PDF-` signature.

`--pin` is for curators adding entries: it fills in the SHA-256 of entries
that have none (trust on first use) and rewrites the manifest.
"""

from __future__ import annotations

import hashlib
import os
import sys
import tempfile
import time
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import IO, Protocol

from bench import CACHE_DIR, CORPORA_DIR
from bench.manifest import HOLDOUT_PREFIX, CorpusEntry, dump, load

DEFAULT_DELAY = 1.0
DEFAULT_TIMEOUT = 60.0
DEFAULT_MAX_BYTES = 50 * 1024 * 1024
USER_AGENT = "pdf-probe-bench/0.3 (+https://github.com/maximshilo/pdf-probe)"
# The PDF specification lets the header appear anywhere in the first 1024 bytes.
_HEADER_WINDOW = 1024
_CHUNK = 64 * 1024


class Response(Protocol):
    def read(self, size: int = -1) -> bytes: ...

    def __enter__(self) -> Response: ...

    def __exit__(self, *args: object) -> None: ...


Opener = Callable[[urllib.request.Request, float], Response]


def _urlopen(request: urllib.request.Request, timeout: float) -> Response:
    response: Response = urllib.request.urlopen(request, timeout=timeout)
    return response


class FetchError(Exception):
    """One entry couldn't be fetched or verified."""


@dataclass
class FetchSummary:
    downloaded: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    pinned: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.failed


def corpus_paths(name: str) -> tuple[Path, Path]:
    """The committed manifest and the cache directory of corpus `name`.

    Holdout corpora (`holdout-<name>`, D-024) are cached under
    `bench/.cache/holdout/<name>/`, apart from everything that may be scanned.
    """
    if name.startswith(HOLDOUT_PREFIX):
        return CORPORA_DIR / f"{name}.jsonl", CACHE_DIR / "holdout" / name.removeprefix(
            HOLDOUT_PREFIX
        )
    return CORPORA_DIR / f"{name}.jsonl", CACHE_DIR / name


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(_CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download(
    url: str,
    handle: IO[bytes],
    *,
    opener: Opener,
    timeout: float,
    max_bytes: int,
    require_pdf: bool = True,
) -> str:
    """Stream `url` into `handle`; return its SHA-256. Enforces the size limit
    and, with `require_pdf`, the PDF signature."""
    if not url.startswith(("https://", "http://")):
        raise FetchError(f"refusing non-HTTP URL: {url}")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    digest = hashlib.sha256()
    size = 0
    head = b""
    try:
        with opener(request, timeout) as response:
            while chunk := response.read(_CHUNK):
                size += len(chunk)
                if size > max_bytes:
                    raise FetchError(f"larger than the {max_bytes // (1024 * 1024)} MB limit")
                if len(head) < _HEADER_WINDOW:
                    head += chunk[: _HEADER_WINDOW - len(head)]
                digest.update(chunk)
                handle.write(chunk)
    except FetchError:
        raise
    except Exception as exc:  # network errors of every kind: report, don't crash the run
        raise FetchError(f"download failed: {exc}") from exc
    if require_pdf and b"%PDF-" not in head:
        raise FetchError("not a PDF (no %PDF- signature in the first 1024 bytes)")
    return digest.hexdigest()


def fetch_entry(
    entry: CorpusEntry,
    cache_dir: Path,
    *,
    pin: bool = False,
    opener: Opener = _urlopen,
    timeout: float = DEFAULT_TIMEOUT,
    max_bytes: int = DEFAULT_MAX_BYTES,
) -> tuple[CorpusEntry, bool]:
    """Make sure `entry`'s file is in `cache_dir` and matches its pin.

    Returns the (possibly newly pinned) entry and whether it was downloaded.
    """
    target = cache_dir / entry.path
    if entry.sha256 and target.exists() and sha256_file(target) == entry.sha256:
        return entry, False
    if not entry.url:
        raise FetchError("no url to download from")
    if not entry.sha256 and not pin:
        raise FetchError("no sha256 pin (curators: run with --pin)")

    target.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(dir=target.parent, suffix=".part", delete=False)
    try:
        with handle:
            digest = download(
                entry.url, handle, opener=opener, timeout=timeout, max_bytes=max_bytes
            )
        if entry.sha256 and digest != entry.sha256:
            raise FetchError(f"sha256 mismatch: expected {entry.sha256}, got {digest}")
        os.replace(handle.name, target)
    except BaseException:
        Path(handle.name).unlink(missing_ok=True)
        raise
    return (entry if entry.sha256 else replace(entry, sha256=digest)), True


def fetch_corpus(
    manifest_path: Path,
    cache_dir: Path,
    *,
    pin: bool = False,
    delay: float = DEFAULT_DELAY,
    opener: Opener = _urlopen,
    timeout: float = DEFAULT_TIMEOUT,
    max_bytes: int = DEFAULT_MAX_BYTES,
    sleep: Callable[[float], None] = time.sleep,
    log: Callable[[str], None] = lambda message: print(message, file=sys.stderr),
) -> FetchSummary:
    """Fetch every entry of a manifest, sequentially and politely.

    A failing entry is reported and skipped; the rest still download. With
    `pin`, newly pinned hashes are written back to the manifest.
    """
    entries = load(manifest_path)
    summary = FetchSummary()
    updated: list[CorpusEntry] = []
    requested = False
    for index, entry in enumerate(entries, start=1):
        prefix = f"[{index}/{len(entries)}] {entry.id}"
        target = cache_dir / entry.path
        if entry.sha256 and target.exists() and sha256_file(target) == entry.sha256:
            summary.skipped.append(entry.id)
            updated.append(entry)
            continue
        if requested:
            sleep(delay)
        requested = True
        try:
            result, _ = fetch_entry(
                entry, cache_dir, pin=pin, opener=opener, timeout=timeout, max_bytes=max_bytes
            )
        except FetchError as exc:
            summary.failed[entry.id] = str(exc)
            log(f"{prefix}: FAILED: {exc}")
            updated.append(entry)
            continue
        summary.downloaded.append(entry.id)
        log(f"{prefix}: downloaded")
        if result.sha256 != entry.sha256:
            summary.pinned.append(entry.id)
        updated.append(result)
    if summary.pinned:
        dump(updated, manifest_path)
        log(f"Pinned {len(summary.pinned)} new entr{'y' if len(summary.pinned) == 1 else 'ies'}")
    return summary
