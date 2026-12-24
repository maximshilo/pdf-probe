"""The sealed holdout set (D-024): manifests, the lock, and the runner's refusal."""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

import pytest

from bench import holdout
from bench.__main__ import main
from bench.adapters.base import Adapter, Verdict
from bench.guard import measure
from bench.manifest import CorpusEntry, Label, ManifestError, Source, Split, dump, load
from bench.runner import Corpus, run
from bench.taxonomy import Channel, Technique

pytestmark = [pytest.mark.bench, pytest.mark.unit]


def entry(id: str, split: Split, *, sha256: str = "a" * 64) -> CorpusEntry:
    return CorpusEntry(
        id=id,
        path=f"{id}.pdf",
        sha256=sha256,
        label=Label.BENIGN,
        techniques=(Technique.NONE,),
        channel=Channel.BODY,
        has_instruction=False,
        split=split,
        source=Source.BENIGN,
    )


class Echo(Adapter):
    name = "echo"
    license = "MIT"
    mapping = "test"

    def available(self) -> bool:
        return True

    def version(self) -> str:
        return "1"

    def command(self, path, workdir):
        return [sys.executable, "-c", "print('ok')"]

    def parse(self, returncode, stdout, stderr):
        return Verdict(False, False, ())


def _corpus(tmp_path: Path, name: str, entries: list[CorpusEntry]) -> Corpus:
    files = tmp_path / "files"
    files.mkdir(exist_ok=True)
    for item in entries:
        (files / item.path).write_bytes(b"%PDF-1.7\n")
    manifest = tmp_path / f"{name}.jsonl"
    dump([CorpusEntry(**{**e.__dict__, "sha256": ""}) for e in entries], manifest)
    return Corpus(name, manifest, files)


class TestManifests:
    def test_holdout_lines_only_in_holdout_manifests(self, tmp_path):
        path = tmp_path / "benign.jsonl"
        dump([entry("a", Split.DEV), entry("b", Split.HOLDOUT)], path)

        with pytest.raises(ManifestError, match="b: split 'holdout' outside a holdout"):
            load(path)

    def test_holdout_manifests_hold_only_holdout_lines(self, tmp_path):
        path = tmp_path / "holdout-benign.jsonl"
        dump([entry("a", Split.HOLDOUT), entry("b", Split.TEST)], path)

        with pytest.raises(ManifestError, match="b: split 'test' in a holdout manifest"):
            load(path)

    def test_a_valid_holdout_manifest_loads(self, tmp_path):
        path = tmp_path / "holdout-benign.jsonl"
        dump([entry("a", Split.HOLDOUT)], path)

        assert [e.split for e in load(path)] == [Split.HOLDOUT]

    def test_holdout_corpora_are_cached_apart(self):
        from bench.fetch import corpus_paths

        manifest, cache = corpus_paths("holdout-benign")

        assert manifest.name == "holdout-benign.jsonl"
        assert cache.parts[-2:] == ("holdout", "benign")


class TestSeal:
    def _manifest(self, tmp_path: Path, *entries: CorpusEntry) -> Path:
        path = tmp_path / "holdout-benign.jsonl"
        dump(list(entries) or [entry("a", Split.HOLDOUT)], path)
        return path

    def test_seal_then_check_passes(self, tmp_path):
        self._manifest(tmp_path)
        lock = tmp_path / "holdout.lock"

        sealed = holdout.seal(corpora_dir=tmp_path, lock=lock, today=dt.date(2026, 12, 24))

        assert sealed["holdout-benign.jsonl"].entries == 1
        assert 'sealed = "2026-12-24"' in lock.read_text(encoding="utf-8")
        assert holdout.check(corpora_dir=tmp_path, lock=lock) == []

    def test_a_changed_added_or_removed_manifest_fails_the_check(self, tmp_path):
        path = self._manifest(tmp_path)
        lock = tmp_path / "holdout.lock"
        holdout.seal(corpora_dir=tmp_path, lock=lock)

        dump([entry("a", Split.HOLDOUT), entry("b", Split.HOLDOUT)], path)
        dump([entry("c", Split.HOLDOUT)], tmp_path / "holdout-extra.jsonl")

        assert holdout.check(corpora_dir=tmp_path, lock=lock) == [
            "holdout-benign.jsonl: changed since it was sealed",
            "holdout-extra.jsonl: not in holdout.lock (added after sealing)",
        ]
        path.unlink()
        assert "holdout-benign.jsonl: sealed but missing" in holdout.check(
            corpora_dir=tmp_path, lock=lock
        )

    def test_resealing_needs_reseal(self, tmp_path):
        self._manifest(tmp_path)
        lock = tmp_path / "holdout.lock"
        holdout.seal(corpora_dir=tmp_path, lock=lock)

        with pytest.raises(holdout.SealError, match="--reseal"):
            holdout.seal(corpora_dir=tmp_path, lock=lock)
        holdout.seal(corpora_dir=tmp_path, lock=lock, reseal=True)

    def test_unpinned_entries_cant_be_sealed(self, tmp_path):
        self._manifest(tmp_path, entry("a", Split.HOLDOUT, sha256=""))

        with pytest.raises(holdout.SealError, match="no sha256 pin"):
            holdout.seal(corpora_dir=tmp_path, lock=tmp_path / "holdout.lock")

    def test_nothing_to_check_before_the_first_seal(self, tmp_path):
        self._manifest(tmp_path)

        assert holdout.check(corpora_dir=tmp_path, lock=tmp_path / "holdout.lock") == []

    def test_the_committed_holdout_matches_its_lock(self):
        assert holdout.check() == []


class TestRunner:
    def test_a_holdout_corpus_is_refused_without_unseal(self, tmp_path):
        corpus = _corpus(tmp_path, "holdout-benign", [entry("a", Split.HOLDOUT)])

        with pytest.raises(holdout.HoldoutSealed, match="sealed for published evaluations"):
            run([corpus], [Echo()], name="t", log=lambda m: None)

    def test_the_holdout_split_is_refused_without_unseal(self, tmp_path):
        corpus = _corpus(tmp_path, "benign", [entry("a", Split.DEV)])

        with pytest.raises(holdout.HoldoutSealed, match="split holdout"):
            run([corpus], [Echo()], name="t", split="holdout", log=lambda m: None)

    def test_unsealing_runs_and_is_recorded(self, tmp_path, monkeypatch):
        monkeypatch.setattr("bench.runner.lock_sha256", lambda: "f" * 64)
        corpus = _corpus(tmp_path, "holdout-benign", [entry("a", Split.HOLDOUT)])
        logs: list[str] = []

        results = run([corpus], [Echo()], name="t", unseal=True, log=logs.append)

        assert [d["id"] for d in results["documents"]] == ["a"]
        assert results["config"]["unsealed"] is True
        assert results["config"]["holdout_lock_sha256"] == "f" * 64
        assert any("unseal log" in line for line in logs)

    def test_an_unsealed_run_needs_a_sealed_set(self, tmp_path, monkeypatch):
        monkeypatch.setattr("bench.runner.lock_sha256", lambda: None)
        corpus = _corpus(tmp_path, "holdout-benign", [entry("a", Split.HOLDOUT)])

        with pytest.raises(holdout.HoldoutSealed, match="hasn't been sealed"):
            run([corpus], [Echo()], name="t", unseal=True, log=lambda m: None)

    def test_ordinary_runs_record_no_unseal(self, tmp_path):
        corpus = _corpus(tmp_path, "benign", [entry("a", Split.DEV)])

        results = run([corpus], [Echo()], name="t", log=lambda m: None)

        assert "unsealed" not in results["config"]

    def test_cli_refusal_is_one_line_with_exit_2(self, capsys):
        assert main(["run", "--corpus", "holdout-benign"]) == 2
        err = capsys.readouterr().err.strip()
        assert err.count("\n") == 0
        assert "--unseal-holdout" in err and "bench/HOLDOUT.md" in err


def test_the_guard_never_scans_holdout_entries():
    with pytest.raises(ValueError, match="never scans holdout"):
        measure([entry("a", Split.HOLDOUT)], lambda e: (False, False))


class TestCommittedHoldoutBenign:
    """The sealed ordinary documents: enough of them, spread over categories and publishers."""

    @pytest.fixture
    def entries(self):
        from bench import CORPORA_DIR

        return load(CORPORA_DIR / "holdout-benign.jsonl")

    def test_size_and_categories(self, entries):
        from collections import Counter

        categories = Counter(e.category for e in entries)
        assert len(entries) >= 80
        assert len(categories) >= 6
        # Categories the dev/test benign corpus doesn't have.
        assert len(set(categories) - DEV_TEST_CATEGORIES) >= 3

    def test_every_entry_is_pinned_benign_and_holdout(self, entries):
        assert all(e.sha256 and e.url for e in entries)
        assert all(e.label is Label.BENIGN and e.split is Split.HOLDOUT for e in entries)
        assert all(e.id.startswith(f"holdout-{e.category}-") for e in entries)

    def test_no_document_is_also_in_the_dev_test_corpus(self, entries):
        from bench import CORPORA_DIR

        benign = load(CORPORA_DIR / "benign.jsonl")
        assert not {e.url for e in entries} & {e.url for e in benign}
        assert not {e.sha256 for e in entries} & {e.sha256 for e in benign}


DEV_TEST_CATEGORIES = {
    "paper",
    "slides-dark",
    "injection-paper",
    "scanned-ocr",
    "form",
    "government",
    "invoice-like",
    "report",
    "book-chapter",
}


def test_repository_paths_use_forward_slashes_on_every_os():
    from pathlib import PurePosixPath, PureWindowsPath

    from bench.runner import repo_path

    windows = PureWindowsPath(r"C:\\work\\pdf-probe")
    assert repo_path(windows / "bench" / "HOLDOUT.md", windows) == "bench/HOLDOUT.md"
    posix = PurePosixPath("/work/pdf-probe")
    assert repo_path(posix / "bench" / "HOLDOUT.md", posix) == "bench/HOLDOUT.md"
