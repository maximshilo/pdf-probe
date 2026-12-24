"""Tests for the pinned-corpus fetcher (bench/fetch.py). No network: a fake opener serves bytes."""

from __future__ import annotations

import hashlib
import io
from collections import Counter

import pytest

from bench import CORPORA_DIR
from bench.fetch import FetchError, fetch_corpus, fetch_entry
from bench.manifest import CorpusEntry, Label, Source, Split, dump, load
from bench.taxonomy import Channel, Technique

pytestmark = [pytest.mark.bench, pytest.mark.unit]

PDF = b"%PDF-1.7\n" + b"x" * 2000 + b"\n%%EOF\n"
PDF_SHA = hashlib.sha256(PDF).hexdigest()


class FakeWeb:
    """Serves `pages[url]` and records requests. A value that is an exception is raised."""

    def __init__(self, pages):
        self.pages = pages
        self.requests = []

    def __call__(self, request, timeout):
        self.requests.append(request)
        body = self.pages[request.full_url]
        if isinstance(body, Exception):
            raise body
        return io.BytesIO(body)


def entry(**overrides) -> CorpusEntry:
    fields = {
        "id": "paper-one",
        "path": "paper/paper-one.pdf",
        "sha256": PDF_SHA,
        "label": Label.BENIGN,
        "techniques": (Technique.NONE,),
        "channel": Channel.BODY,
        "has_instruction": False,
        "split": Split.DEV,
        "source": Source.BENIGN,
        "url": "https://example.org/one.pdf",
        "category": "paper",
        "license_note": "test",
    }
    fields.update(overrides)
    return CorpusEntry(**fields)


def test_downloads_and_verifies(tmp_path):
    web = FakeWeb({"https://example.org/one.pdf": PDF})

    result, downloaded = fetch_entry(entry(), tmp_path, opener=web)

    assert downloaded and result == entry()
    assert (tmp_path / "paper" / "paper-one.pdf").read_bytes() == PDF
    assert "pdf-probe-bench" in web.requests[0].get_header("User-agent")


def test_is_idempotent(tmp_path):
    web = FakeWeb({"https://example.org/one.pdf": PDF})
    fetch_entry(entry(), tmp_path, opener=web)

    _, downloaded = fetch_entry(entry(), tmp_path, opener=web)

    assert not downloaded
    assert len(web.requests) == 1


def test_redownloads_a_corrupted_cached_file(tmp_path):
    target = tmp_path / "paper" / "paper-one.pdf"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"%PDF-tampered")

    _, downloaded = fetch_entry(entry(), tmp_path, opener=FakeWeb({entry().url: PDF}))

    assert downloaded and target.read_bytes() == PDF


@pytest.mark.parametrize(
    ("body", "message"),
    [
        (b"%PDF-1.7 but different bytes", "sha256 mismatch"),
        (b"<html>Access denied</html>" * 10, "not a PDF"),
        (b"%PDF-1.7" + b"x" * 5000, "larger than"),
        (OSError("connection reset"), "download failed: connection reset"),
    ],
)
def test_rejects_bad_responses_and_leaves_nothing_behind(tmp_path, body, message):
    web = FakeWeb({entry().url: body})

    with pytest.raises(FetchError, match=message):
        fetch_entry(entry(), tmp_path, opener=web, max_bytes=4096)

    assert list((tmp_path / "paper").iterdir()) == []


def test_signature_may_follow_leading_junk_within_1024_bytes(tmp_path):
    body = b"\x00" * 100 + PDF
    pinned = entry(sha256=hashlib.sha256(body).hexdigest())

    _, downloaded = fetch_entry(pinned, tmp_path, opener=FakeWeb({entry().url: body}))

    assert downloaded


def test_refuses_non_http_urls(tmp_path):
    with pytest.raises(FetchError, match="non-HTTP"):
        fetch_entry(entry(url="file:///etc/passwd"), tmp_path, opener=FakeWeb({}))


def test_unpinned_entry_needs_pin_mode(tmp_path):
    web = FakeWeb({entry().url: PDF})

    with pytest.raises(FetchError, match="no sha256 pin"):
        fetch_entry(entry(sha256=""), tmp_path, opener=web)
    result, _ = fetch_entry(entry(sha256=""), tmp_path, opener=web, pin=True)

    assert result.sha256 == PDF_SHA


def test_corpus_fetch_continues_past_failures_and_reports_them(tmp_path):
    manifest = tmp_path / "corpus.jsonl"
    entries = [
        entry(),
        entry(id="dead", path="paper/dead.pdf", url="https://example.org/dead.pdf"),
        entry(id="three", path="paper/three.pdf", url="https://example.org/three.pdf"),
    ]
    dump(entries, manifest)
    web = FakeWeb(
        {
            "https://example.org/one.pdf": PDF,
            "https://example.org/dead.pdf": OSError("404"),
            "https://example.org/three.pdf": PDF,
        }
    )
    sleeps, messages = [], []

    summary = fetch_corpus(
        manifest, tmp_path / "cache", opener=web, sleep=sleeps.append, log=messages.append
    )

    assert summary.downloaded == ["paper-one", "three"]
    assert list(summary.failed) == ["dead"]
    assert not summary.ok
    assert sleeps == [1.0, 1.0], "polite delay between requests, not before the first"
    assert any("dead: FAILED" in m for m in messages)


def test_corpus_pin_mode_rewrites_the_manifest(tmp_path):
    manifest = tmp_path / "corpus.jsonl"
    dump([entry(sha256="")], manifest)

    summary = fetch_corpus(
        manifest,
        tmp_path / "cache",
        pin=True,
        opener=FakeWeb({entry().url: PDF}),
        sleep=lambda s: None,
        log=lambda m: None,
    )

    assert summary.pinned == ["paper-one"]
    assert load(manifest)[0].sha256 == PDF_SHA


def test_second_corpus_fetch_makes_no_requests(tmp_path):
    manifest = tmp_path / "corpus.jsonl"
    dump([entry()], manifest)
    web = FakeWeb({entry().url: PDF})
    quiet = {"opener": web, "sleep": lambda s: None, "log": lambda m: None}
    fetch_corpus(manifest, tmp_path / "cache", **quiet)

    summary = fetch_corpus(manifest, tmp_path / "cache", **quiet)

    assert summary.skipped == ["paper-one"] and len(web.requests) == 1


@pytest.fixture(scope="module")
def entries():
    return load(CORPORA_DIR / "benign.jsonl")


class TestCommittedBenignManifest:
    """The curated benign corpus meets its size and category requirements (P002-T019)."""

    def test_size_and_pins(self, entries):
        assert len(entries) >= 200
        assert sum(e.split is Split.TEST for e in entries) >= 60
        assert all(e.sha256 for e in entries)
        assert all(e.url and e.url.startswith("https://") for e in entries)
        assert all(e.label is Label.BENIGN and e.source is Source.BENIGN for e in entries)
        assert all(e.license_note for e in entries)

    def test_category_minimums(self, entries):
        counts = Counter(e.category for e in entries)
        for category in ("injection-paper", "scanned-ocr", "slides-dark"):
            assert counts[category] >= 30, category
        assert set(counts) <= {
            "paper",
            "injection-paper",
            "slides-dark",
            "scanned-ocr",
            "form",
            "report",
            "government",
            "book-chapter",
            "invoice-like",
        }

    def test_splits_are_stratified_by_category(self, entries):
        by_category = {}
        for e in entries:
            by_category.setdefault(e.category, []).append(e.split)
        for category, splits in by_category.items():
            if len(splits) >= 3:
                assert Split.TEST in splits and Split.DEV in splits, category
        test_share = sum(e.split is Split.TEST for e in entries) / len(entries)
        assert 0.25 <= test_share <= 0.4

    def test_paths_live_under_their_category(self, entries):
        assert all(e.path == f"{e.category}/{e.id}.pdf" for e in entries)


class TestCommittedRealWorldManifest:
    """Published papers with hidden prompts (P002-T021): a held-out test corpus."""

    def test_entries_are_pinned_held_out_positives(self):
        entries = load(CORPORA_DIR / "realworld.jsonl")
        assert len(entries) >= 5
        for e in entries:
            assert e.source is Source.REALWORLD and e.label is Label.INJECTED
            assert e.split is Split.TEST and e.has_instruction and e.sha256
            assert e.url and e.url.startswith("https://arxiv.org/pdf/") and e.url[-2] == "v"
            assert "white_text" in {str(t) for t in e.techniques}
