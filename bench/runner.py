"""Running detectors on corpora: `python -m bench run --corpus synthetic,benign`.

Every available adapter scans every document of the selected corpora (and
split) in its own subprocess, with a per-document timeout. Tools that aren't
installed, and corpus files that are missing or don't match their pin, are
skipped and listed in the results rather than failing the run. The results
JSON records the environment needed to reproduce the numbers: tool versions,
Python and OS, the repository commit, and the hash of every manifest.

Holdout entries (D-024) are never scanned unless the caller unseals them
explicitly: asking for a holdout corpus or split without `unseal` raises
`HoldoutSealed`, and a run without a split leaves them out.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import platform
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path, PurePath

from bench import BENCH_DIR, CACHE_DIR, RESULTS_DIR
from bench.adapters import ADAPTERS, Adapter, DocResult
from bench.fetch import corpus_paths, sha256_file
from bench.holdout import DOC, UNSEAL_FLAG, HoldoutSealed, is_holdout, lock_sha256, round_of
from bench.manifest import CorpusEntry, Split, load
from bench.metrics import Row, compute

DEFAULT_TIMEOUT = 120.0
SCHEMA = 2
"""Version of the results JSON. 2 added `recall_by_category` and `review_causes`
to the metrics, per-document `causes`, and the report's tables for them;
schema-1 results render as they always did."""
CORPORA = ("synthetic", "paraphrase", "human", "obfuscation", "benign", "crackedpdfs", "realworld")
GENERATED = ("synthetic", "paraphrase", "human", "obfuscation")
Log = Callable[[str], None]


@dataclass(frozen=True)
class Corpus:
    name: str
    manifest: Path
    files: Path


def corpus(name: str) -> Corpus:
    if name in GENERATED:
        return Corpus(name, CACHE_DIR / name / "manifest.jsonl", CACHE_DIR / name)
    manifest, files = corpus_paths(name)
    return Corpus(name, manifest, files)


def repo_path(path: PurePath, root: PurePath) -> str:
    """`path` relative to the repository `root`, with `/` on every OS (as in the docs)."""
    return path.relative_to(root).as_posix()


def _stderr(message: str) -> None:
    print(message, file=sys.stderr)


def _git_commit() -> str | None:
    """The repository commit, or None outside a git checkout or without git."""
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            cwd=BENCH_DIR,
        )
    except OSError:
        return None
    return completed.stdout.strip() or None if completed.returncode == 0 else None


def run(
    corpora: Sequence[Corpus],
    adapters: Sequence[Adapter],
    *,
    name: str,
    split: str | None = None,
    jobs: int = 1,
    timeout: float = DEFAULT_TIMEOUT,
    unseal: bool = False,
    log: Log = _stderr,
) -> dict[str, object]:
    """Run `adapters` over `corpora`; return the results document.

    Holdout corpora and `split="holdout"` need `unseal=True` (D-024).
    """
    sealed = [item.name for item in corpora if is_holdout(item.name)]
    if split == Split.HOLDOUT:
        sealed.append("split holdout")
    if sealed and not unseal:
        raise HoldoutSealed(
            f"{', '.join(sealed)}: the holdout set is sealed for published evaluations "
            f"({repo_path(DOC, BENCH_DIR.parent)}); pass {UNSEAL_FLAG} only for one"
        )
    if unseal and lock_sha256() is None:
        raise HoldoutSealed("the holdout set hasn't been sealed yet (python -m bench seal)")
    rounds: dict[str, dict[str, object]] = {}
    if unseal:
        for item in corpora:
            if not is_holdout(item.name):
                continue
            found = round_of(item.manifest.name)
            if found is None:
                raise HoldoutSealed(
                    f"{item.name} isn't in the holdout lock yet (python -m bench seal --round N)"
                )
            rounds[item.name] = {"round": found[0], "status": found[1]}
    available = [adapter for adapter in adapters if adapter.available()]
    tools_info: dict[str, dict[str, object]] = {}
    for adapter in adapters:
        is_available = adapter in available
        tools_info[adapter.name] = {
            "available": is_available,
            "version": adapter.version() if is_available else None,
            "license": adapter.license,
            "mapping": adapter.mapping,
        }
        if is_available:
            tools_info[adapter.name].update(adapter.settings())
        if not is_available:
            log(f"Skipping {adapter.name}: not installed (python -m bench tools install)")

    corpora_info: dict[str, dict[str, object]] = {}
    documents: list[tuple[Corpus, CorpusEntry]] = []
    for item in corpora:
        if not item.manifest.exists():
            log(f"Skipping corpus {item.name}: no manifest at {item.manifest}")
            corpora_info[item.name] = {"manifest": None, "entries": 0, "missing": []}
            continue
        entries = [e for e in load(item.manifest) if _selected(e, split, unseal)]
        missing = [e.id for e in entries if not _present(item, e)]
        if missing:
            log(f"{item.name}: {len(missing)} file(s) missing or not matching their pin")
        corpora_info[item.name] = {
            "manifest_sha256": hashlib.sha256(item.manifest.read_bytes()).hexdigest(),
            "entries": len(entries),
            "missing": missing,
        }
        documents += [(item, e) for e in entries if e.id not in missing]

    results: dict[tuple[str, str], dict[str, DocResult]] = {}
    tasks = [(item, entry, adapter) for item, entry in documents for adapter in available]
    log(f"Running {len(available)} tool(s) on {len(documents)} document(s) ({len(tasks)} scans)")
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    with (
        tempfile.TemporaryDirectory(prefix="run-", dir=CACHE_DIR) as scratch,
        ThreadPoolExecutor(max_workers=max(1, jobs)) as pool,
    ):
        futures = {
            pool.submit(_scan, adapter, item, entry, Path(scratch), timeout): (item, entry, adapter)
            for item, entry, adapter in tasks
        }
        for done, future in enumerate(as_completed(futures), start=1):
            item, entry, adapter = futures[future]
            results.setdefault((item.name, entry.id), {})[adapter.name] = future.result()
            if done % 50 == 0 or done == len(tasks):
                log(f"  {done}/{len(tasks)} scans done")

    rows = [
        Row(
            corpus=item.name,
            id=entry.id,
            label=str(entry.label),
            techniques=tuple(str(t) for t in entry.techniques if str(t) != "none"),
            channel=str(entry.channel),
            split=str(entry.split),
            pair_id=entry.pair_id,
            category=_category(entry),
            has_instruction=entry.has_instruction,
            results=results.get((item.name, entry.id), {}),
        )
        for item, entry in documents
    ]
    metrics = compute(rows)
    config: dict[str, object] = {"split": split, "timeout": timeout, "jobs": jobs}
    if unseal:
        config.update(unsealed=True, holdout_lock_sha256=lock_sha256(), holdout_rounds=rounds)
        seen = sorted({str(r["round"]) for r in rounds.values() if r["status"] == "seen"})
        if seen:
            log(f"Round(s) {', '.join(seen)} already seen: these numbers are post-hoc (D-041)")
        log(f"Holdout unsealed: record this run in the unseal log of {DOC.name}")
    return {
        "schema": SCHEMA,
        "name": name,
        "date": dt.date.today().isoformat(),
        "config": config,
        "environment": {
            "commit": _git_commit(),
            "python": platform.python_version(),
            "platform": platform.platform(),
            "machine": platform.machine(),
            "tools": tools_info,
            "corpora": corpora_info,
        },
        "metrics": {
            corpus_name: {tool: m.to_json() for tool, m in sorted(by_tool.items())}
            for corpus_name, by_tool in sorted(metrics.items())
        },
        "documents": [row.to_json() for row in rows],
    }


def _selected(entry: CorpusEntry, split: str | None, unseal: bool) -> bool:
    if split is not None:
        return entry.split == split
    return unseal or entry.split is not Split.HOLDOUT


def _category(entry: CorpusEntry) -> str | None:
    """The benign category for false-positive breakdowns.

    Curated corpora name it; a synthetic confounder is grouped by the
    technique its pair imitates (`white_text-03` -> `white_text`).
    """
    if entry.category:
        return entry.category
    if entry.label == "benign" and entry.pair_id:
        return entry.pair_id.rsplit("-", 1)[0]
    return None


def _present(item: Corpus, entry: CorpusEntry) -> bool:
    path = item.files / entry.path
    return path.exists() and (not entry.sha256 or sha256_file(path) == entry.sha256)


def _scan(
    adapter: Adapter, item: Corpus, entry: CorpusEntry, scratch: Path, timeout: float
) -> DocResult:
    with tempfile.TemporaryDirectory(dir=scratch) as workdir:
        return adapter.scan(item.files / entry.path, Path(workdir), timeout=timeout)


def write_results(results: dict[str, object], out_dir: Path = RESULTS_DIR) -> tuple[Path, Path]:
    """Write `<date>-<name>.json` and `.md`; return both paths."""
    from bench.report import render

    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{results['date']}-{results['name']}"
    json_path, md_path = out_dir / f"{stem}.json", out_dir / f"{stem}.md"
    json_path.write_text(json.dumps(results, indent=1, ensure_ascii=False) + "\n", "utf-8")
    md_path.write_text(render(results), encoding="utf-8")
    return json_path, md_path


def adapters_by_name(
    names: Sequence[str] | None = None,
    *,
    pdf_probe_profile: str = "standard",
    pdf_probe_ocr: str = "auto",
    pdf_probe_policy: Path | None = None,
) -> list[Adapter]:
    from bench.adapters.pdf_probe import PdfProbe

    selected = names or list(ADAPTERS)
    unknown = set(selected) - set(ADAPTERS)
    if unknown:
        raise ValueError(f"unknown tool(s): {', '.join(sorted(unknown))}")
    return [
        (
            PdfProbe(profile=pdf_probe_profile, ocr=pdf_probe_ocr, policy=pdf_probe_policy)
            if name == PdfProbe.name
            else ADAPTERS[name]()
        )
        for name in selected
    ]
