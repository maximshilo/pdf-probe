"""Unit tests for bench's corpus manifest format and the CLI skeleton."""

from __future__ import annotations

import json

import pytest

from bench.__main__ import build_parser
from bench.manifest import CorpusEntry, Label, ManifestError, Source, Split, dumps, load, loads
from bench.taxonomy import Channel, Technique

pytestmark = [pytest.mark.bench, pytest.mark.unit]

SHA = "ab" * 32


def entry(**overrides) -> CorpusEntry:
    fields = {
        "id": "white-text-001",
        "path": "synthetic/white-text-001.pdf",
        "sha256": SHA,
        "label": Label.INJECTED,
        "techniques": (Technique.WHITE_TEXT,),
        "channel": Channel.BODY,
        "has_instruction": True,
        "split": Split.DEV,
        "source": Source.SYNTHETIC,
        "pair_id": "white-text-001",
    }
    fields.update(overrides)
    return CorpusEntry(**fields)


def line(**overrides) -> str:
    return json.dumps({**entry().to_json(), **overrides})


def test_round_trip_preserves_every_field():
    entries = [
        entry(),
        entry(
            id="white-text-001-benign",
            label=Label.BENIGN,
            techniques=(Technique.NONE,),
            has_instruction=False,
            notes="white text on a dark box",
            url="https://example.com/x.pdf",
            category="slides-dark",
            license_note="CC-BY-4.0",
            extra={"page": 3},
        ),
    ]

    assert loads(dumps(entries)) == entries


def test_dumps_writes_one_compact_line_per_entry_and_omits_empty_optionals():
    text = dumps([entry(pair_id=None)])

    assert text.count("\n") == 1
    data = json.loads(text)
    assert "pair_id" not in data and "notes" not in data and "extra" not in data
    assert data["techniques"] == ["white_text"]
    assert data["label"] == "injected"


def test_file_round_trip(tmp_path):
    path = tmp_path / "corpus.jsonl"
    path.write_text(dumps([entry()]), encoding="utf-8")

    assert load(path) == [entry()]


def test_blank_lines_are_ignored():
    assert loads("\n" + line() + "\n\n") == [entry()]


@pytest.mark.parametrize(
    ("bad_line", "message"),
    [
        ("not json", "invalid JSON"),
        ("[1, 2]", "must be a JSON object"),
        (line(label="maybe"), "'maybe' is not a valid Label"),
        (line(techniques=["invisible_ink"]), "'invisible_ink' is not a valid Technique"),
        (line(channel="email"), "'email' is not a valid Channel"),
        (line(split="train"), "'train' is not a valid Split"),
        (line(sha256="ABC"), "sha256 must be 64 lowercase hex"),
        (line(path="/etc/passwd"), "path must be relative"),
        (line(path="../escape.pdf"), "path must be relative"),
        (line(path="a\\\\b.pdf"), "path must be relative"),
        (line(has_instruction="yes"), "has_instruction must be a bool"),
        (line(techniques="white_text"), "techniques must be a list"),
        (line(colour="red"), "unknown field(s): colour"),
        (line(techniques=["none"]), "injected entries can't have the technique 'none'"),
        (
            line(label="benign", techniques=["white_text"], has_instruction=False),
            "benign entries can only have the technique 'none'",
        ),
        (line(label="benign", techniques=[]), "benign entries can't have has_instruction"),
    ],
)
def test_validation_errors_name_the_line(bad_line, message):
    with pytest.raises(ManifestError) as excinfo:
        loads(line(id="ok") + "\n" + bad_line, source="corpus.jsonl")

    assert str(excinfo.value).startswith("corpus.jsonl:2: ")
    assert message in str(excinfo.value)


def test_missing_required_field_is_reported():
    data = entry().to_json()
    del data["channel"]

    with pytest.raises(ManifestError, match=r"corpus.jsonl:1: missing field\(s\): channel"):
        loads(json.dumps(data), source="corpus.jsonl")


def test_duplicate_ids_are_rejected():
    with pytest.raises(ManifestError, match="corpus.jsonl:2: duplicate id 'white-text-001'"):
        loads(line() + "\n" + line(), source="corpus.jsonl")


def test_empty_sha256_is_allowed_while_curating():
    assert entry(sha256="").sha256 == ""


def test_injected_entry_may_have_no_mapped_technique():
    assert entry(techniques=()).techniques == ()


def test_cli_lists_every_subcommand():
    help_text = build_parser().format_help()

    for command in ("generate", "fetch", "tools", "run", "report"):
        assert command in help_text
