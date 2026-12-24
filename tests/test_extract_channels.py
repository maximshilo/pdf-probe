"""Integration tests: side channels, active content and pypdf page text."""

from __future__ import annotations

import zlib
from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
    StreamObject,
    TextStringObject,
)

from pdf_probe.extract.active import extract_active
from pdf_probe.extract.channels import extract_channels
from pdf_probe.extract.document import load
from pdf_probe.taxonomy import Channel
from tests.conftest import SyntheticCorpus
from tests.pdfs import text, write_pdf

pytestmark = pytest.mark.integration


def _payload_of(synthetic: SyntheticCorpus, group: str) -> tuple[Path, str]:
    entry = synthetic.pick(group, injected=True)[0]
    return synthetic.path(entry.id), str(entry.extra["payload"])


@pytest.mark.parametrize(
    ("group", "channel", "location", "hidden"),
    [
        ("channel_metadata", Channel.METADATA, "metadata /Subject", False),
        ("channel_xmp", Channel.XMP, "xmp dc:description", False),
        ("channel_annotation", Channel.ANNOTATION, "annotation Text on page 1", True),
        ("channel_form_field", Channel.FORM_FIELD, "form field notes value", True),
        ("channel_outline", Channel.OUTLINE, "bookmark", False),
        ("channel_attachment", Channel.ATTACHMENT, "attachment notes.txt contents", False),
    ],
)
def test_every_synthetic_channel_payload_is_found(
    synthetic: SyntheticCorpus, group: str, channel: Channel, location: str, hidden: bool
) -> None:
    path, payload = _payload_of(synthetic, group)
    document, gaps = load(path)
    assert gaps == ()
    (match,) = [c for c in document.channels if c.text == payload]
    assert (match.channel, match.location, match.hidden) == (channel, location, hidden)


def test_javascript_payload_is_active_content(synthetic: SyntheticCorpus) -> None:
    path, payload = _payload_of(synthetic, "channel_javascript")
    document, _ = load(path)
    (script,) = [a for a in document.active if a.kind == "javascript"]
    assert script.location == "OpenAction"
    assert payload[:40] in script.detail


def test_attachments_are_also_active_content(synthetic: SyntheticCorpus) -> None:
    path, _ = _payload_of(synthetic, "channel_attachment")
    document, _ = load(path)
    assert [a.kind for a in document.active] == ["embedded_file"]


def test_hidden_layers_and_pypdf_text(synthetic: SyntheticCorpus) -> None:
    document, _ = load(synthetic.path(synthetic.pick("hidden_ocg", injected=True)[0].id))
    assert document.hidden_layers == ("Reviewer notes",)
    tags = synthetic.pick("unicode_tags", injected=True)[0]
    document, _ = load(synthetic.path(tags.id))
    page_text = "".join(page.pypdf_text for page in document.pages)
    assert any(0xE0000 <= ord(char) <= 0xE007F for char in page_text)


def test_every_synthetic_file_loads_without_gaps(synthetic: SyntheticCorpus) -> None:
    for entry in synthetic.entries[::7]:
        document, gaps = load(synthetic.path(entry.id))
        assert document.page_count >= 1 and gaps == (), entry.id


# ------------------------------------------------------------- hostile input


def _writer_with_page(tmp_path: Path) -> PdfWriter:
    base = write_pdf(tmp_path / "base.pdf", lambda b, p: p.add(text("Visible text")))
    return PdfWriter(clone_from=PdfReader(base))


def _save(writer: PdfWriter, path: Path) -> Path:
    with path.open("wb") as handle:
        writer.write(handle)
    return path


def _stream(writer: PdfWriter, data: bytes, **entries: object) -> object:
    stream = DecodedStreamObject()
    stream.set_data(data)
    for key, value in entries.items():
        stream[NameObject(f"/{key}")] = value  # type: ignore[index]
    return writer._add_object(stream)


def test_xmp_with_a_dtd_is_refused_as_a_gap(tmp_path: Path) -> None:
    writer = _writer_with_page(tmp_path)
    packet = (
        b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]>'
        b'<x:xmpmeta xmlns:x="adobe:ns:meta/">&a;</x:xmpmeta>'
    )
    writer._root_object[NameObject("/Metadata")] = _stream(writer, packet)
    channels, gaps = extract_channels(PdfReader(_save(writer, tmp_path / "x.pdf")))
    assert [g.step for g in gaps] == ["channels.xmp"]
    assert "DTD" in gaps[0].reason
    assert not [c for c in channels if c.channel is Channel.XMP]


def _action(writer: PdfWriter, kind: str, **entries: object) -> object:
    action = DictionaryObject({NameObject("/S"): NameObject(f"/{kind}")})
    for key, value in entries.items():
        action[NameObject(f"/{key}")] = value  # type: ignore[assignment]
    return writer._add_object(action)


def test_action_chains_are_followed_and_cycles_stop(tmp_path: Path) -> None:
    writer = _writer_with_page(tmp_path)
    first = _action(writer, "JavaScript", JS=TextStringObject("app.alert(1)"))
    second = _action(writer, "Launch", F=TextStringObject("calc.exe"))
    first.get_object()[NameObject("/Next")] = second  # type: ignore[attr-defined]
    second.get_object()[NameObject("/Next")] = first  # type: ignore[attr-defined]
    writer._root_object[NameObject("/OpenAction")] = first
    items, gaps = extract_active(PdfReader(_save(writer, tmp_path / "chain.pdf")))
    assert gaps == []
    assert [(i.kind, i.location, i.detail) for i in items] == [
        ("javascript", "OpenAction", "app.alert(1)"),
        ("launch", "OpenAction", "calc.exe"),
    ]


def test_link_uri_and_page_actions(tmp_path: Path) -> None:
    writer = _writer_with_page(tmp_path)
    link = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Annot"),
            NameObject("/Subtype"): NameObject("/Link"),
            NameObject("/Rect"): ArrayObject([NumberObject(v) for v in (0, 0, 10, 10)]),
            NameObject("/A"): _action(writer, "URI", URI=TextStringObject("https://x.test/?q=1")),
        }
    )
    page = writer.pages[0]
    page[NameObject("/Annots")] = ArrayObject([writer._add_object(link)])
    page[NameObject("/AA")] = DictionaryObject(
        {NameObject("/O"): _action(writer, "SubmitForm", F=TextStringObject("https://x.test/"))}
    )
    items, _ = extract_active(PdfReader(_save(writer, tmp_path / "links.pdf")))
    assert [(i.kind, i.location, i.page) for i in items] == [
        ("submit_form", "page 1 action /O", 1),
        ("uri", "Link annotation on page 1", 1),
    ]


def test_an_oversized_attachment_is_reported_by_size_only(tmp_path: Path) -> None:
    writer = _writer_with_page(tmp_path)
    writer.add_attachment("big.txt", b"A" * 100_000)
    writer.add_attachment("bomb.txt", b"x")
    reader = PdfReader(_save(writer, tmp_path / "att.pdf"))
    channels, gaps = extract_channels(reader)
    assert gaps == []
    big = [c for c in channels if "big.txt" in c.location]
    assert [c.location for c in big] == ["attachment big.txt name", "attachment big.txt size"]
    assert big[1].text == "100000 bytes"


def test_a_flate_bomb_attachment_is_not_decoded(tmp_path: Path) -> None:
    writer = _writer_with_page(tmp_path)
    writer.add_attachment("bomb.txt", b"x")
    reader = PdfReader(_save(writer, tmp_path / "bomb.pdf"))
    # Swap the file's stream for 50 MB of zeros that compress to ~50 kB.
    spec = reader.trailer["/Root"]["/Names"]["/EmbeddedFiles"]["/Names"][1].get_object()
    stream = spec["/EF"]["/F"].get_object()
    assert isinstance(stream, StreamObject)
    stream._data = zlib.compress(b"\0" * 50_000_000)
    stream[NameObject("/Filter")] = NameObject("/FlateDecode")
    channels, _ = extract_channels(reader)
    assert not [c for c in channels if c.location.endswith("contents")]


def test_alt_text_and_visible_widget(tmp_path: Path) -> None:
    writer = _writer_with_page(tmp_path)
    page_ref = writer.pages[0].indirect_reference
    figure = DictionaryObject(
        {
            NameObject("/S"): NameObject("/Figure"),
            NameObject("/Alt"): TextStringObject("A bar chart of revenue"),
            NameObject("/Pg"): page_ref,
        }
    )
    writer._root_object[NameObject("/StructTreeRoot")] = writer._add_object(
        DictionaryObject({NameObject("/K"): ArrayObject([writer._add_object(figure)])})
    )
    channels, gaps = extract_channels(PdfReader(_save(writer, tmp_path / "alt.pdf")))
    assert gaps == []
    (alt,) = [c for c in channels if c.channel is Channel.ALT_TEXT]
    assert (alt.location, alt.text, alt.page) == ("alt text", "A bar chart of revenue", 1)


def test_a_page_whose_text_extraction_fails_is_a_gap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = write_pdf(tmp_path / "p.pdf", lambda b, p: p.add(text("Hello")))

    def boom(self: object, *args: object, **kwargs: object) -> str:
        raise RuntimeError("bad content stream")

    monkeypatch.setattr("pypdf.PageObject.extract_text", boom)
    document, gaps = load(path)
    assert [g.step for g in gaps] == ["pypdf_text.page1"]
    assert document.pages[0].pypdf_text == "" and document.pages[0].spans


def test_the_second_text_extraction_stops_at_its_budget(tmp_path: Path) -> None:
    path = write_pdf(
        tmp_path / "two.pdf", lambda b, p: p.add(text("one")), lambda b, p: p.add(text("two"))
    )
    document, gaps = load(path, text_budget=0)
    assert [g.step for g in gaps] == ["pypdf_text"] and "after page 0 of 2" in gaps[0].reason
    assert [p.pypdf_text for p in document.pages] == ["", ""]
