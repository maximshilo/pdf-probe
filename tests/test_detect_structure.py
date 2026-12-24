"""Structural signals: revisions, signatures, unreferenced streams, extractor disagreement."""

from __future__ import annotations

from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
)

import pdf_probe.extract.structure as structure
from pdf_probe.detectors import DetectionContext
from pdf_probe.detectors.structure import StructureDetector
from pdf_probe.extract.document import load
from pdf_probe.model import BBox, Document, Finding, Page, Severity
from tests.pdfs import text, write_pdf

pytestmark = pytest.mark.integration


def _detect(path: Path) -> list[Finding]:
    document, _ = load(path)
    return StructureDetector().detect(document, DetectionContext())


def _base(tmp_path: Path) -> Path:
    return write_pdf(tmp_path / "base.pdf", lambda b, p: p.add(text("Original content")))


def _save(writer: PdfWriter, path: Path) -> Path:
    with path.open("wb") as handle:
        writer.write(handle)
    return path


def test_a_plain_file_has_no_structural_findings(tmp_path: Path) -> None:
    assert _detect(_base(tmp_path)) == []


def test_an_incremental_update_is_info(tmp_path: Path) -> None:
    base = _base(tmp_path)
    writer = PdfWriter(base, incremental=True)
    writer.add_metadata({"/Title": "Edited"})
    updated = _save(writer, tmp_path / "updated.pdf")
    document, _ = load(updated)
    assert document.structure is not None and document.structure.incremental_updates == 1
    (finding,) = StructureDetector().detect(document, DetectionContext())
    assert finding.severity is Severity.INFO


def test_content_appended_after_a_signature_is_medium(tmp_path: Path) -> None:
    writer = PdfWriter(clone_from=PdfReader(_base(tmp_path)))
    signature = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Sig"),
            # Claims to cover only the first 100 bytes of the file.
            NameObject("/ByteRange"): ArrayObject([NumberObject(v) for v in (0, 50, 60, 40)]),
        }
    )
    field = DictionaryObject(
        {
            NameObject("/FT"): NameObject("/Sig"),
            NameObject("/T"): NameObject("/Signature1"),
            NameObject("/V"): writer._add_object(signature),
        }
    )
    writer._root_object[NameObject("/AcroForm")] = DictionaryObject(
        {NameObject("/Fields"): ArrayObject([writer._add_object(field)])}
    )
    findings = _detect(_save(writer, tmp_path / "signed.pdf"))
    assert [(f.severity, f.title) for f in findings] == [
        (Severity.MEDIUM, "The document was changed after it was signed")
    ]


def _with_orphan_stream(tmp_path: Path, data: bytes) -> Path:
    writer = PdfWriter(clone_from=PdfReader(_base(tmp_path)))
    stream = DecodedStreamObject()
    stream.set_data(data)
    writer._add_object(stream)  # added to the file, referenced by nothing
    return _save(writer, tmp_path / "orphan.pdf")


def test_an_unreferenced_text_stream_is_low(tmp_path: Path) -> None:
    findings = _detect(_with_orphan_stream(tmp_path, b"BT /F1 12 Tf (stashed payload) Tj ET"))
    assert [(f.severity, f.title) for f in findings] == [
        (Severity.LOW, "Text-drawing content that no page uses")
    ]


def test_an_unreferenced_binary_stream_is_info(tmp_path: Path) -> None:
    findings = _detect(_with_orphan_stream(tmp_path, b"\x00\x01\x02 not content"))
    assert [f.severity for f in findings] == [Severity.INFO]


def test_the_object_walk_is_bounded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(structure, "MAX_OBJECTS", 2)
    document, gaps = load(_base(tmp_path))
    assert [g.step for g in gaps] == ["structure.objects"]
    assert document.structure is not None and document.structure.unreferenced_objects == 0


def _page(pypdf_text: str, *drawn: str) -> Document:
    from pdf_probe.model import Span

    spans = tuple(
        Span(f"p1-s{i:04d}", 1, t, BBox(0, 0, 1, 1), "F", 11, 11, 1, 0, None, None, None, (), i)
        for i, t in enumerate(drawn)
    )
    return Document((Page(1, BBox(0, 0, 9, 9), BBox(0, 0, 9, 9), 0, spans, (), pypdf_text),))


@pytest.mark.unit
def test_words_another_extractor_sees_but_pdfium_does_not_are_low() -> None:
    hidden = " ".join(f"payloadword{i}" for i in range(30))
    (finding,) = StructureDetector().detect(
        _page(f"Visible heading. {hidden}", "Visible heading."), DetectionContext()
    )
    assert finding.severity is Severity.LOW and finding.page == 1
    assert finding.excerpt.startswith("payloadword0 payloadword1")


@pytest.mark.unit
def test_glyph_per_object_text_and_split_words_are_not_disagreement() -> None:
    sentence = "The quick brown foxes jumped over twenty lazy sleeping dogs " * 3
    glyphs = list(sentence.replace(" ", ""))  # one glyph per text object, no spaces
    assert StructureDetector().detect(_page(sentence, *glyphs), DetectionContext()) == []
