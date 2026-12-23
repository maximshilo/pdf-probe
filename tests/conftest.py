"""Shared fixtures: real, on-disk PDFs built with pypdf, and pipeline contexts."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from pdf_probe.config import Config
from pdf_probe.context import ExecutionContext


class SamplePdfFactory:
    """Builds the real, on-disk PDF fixtures used across the test suites.

    Kept as one class (rather than free functions) so the fixture PDF's shape
    - its pages, bookmark, and attachment - is defined in exactly one place
    with a clear interface, instead of being reconstructed ad hoc per test.
    """

    PAGE_TEXTS = ["Page one content.", "Page two content."]
    BOOKMARK_TITLE = "Chapter 1"
    ATTACHMENT_NAME = "notes.txt"
    ATTACHMENT_DATA = b"Sample attachment content for e2e tests."
    ENCRYPTED_PASSWORD = "secret123"

    def build(self) -> PdfWriter:
        writer = PdfWriter()

        font = DictionaryObject()
        font.update(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        font_ref = writer._add_object(font)

        for text in self.PAGE_TEXTS:
            self._add_text_page(writer, font_ref, text)

        writer.add_metadata(
            {
                "/Title": "E2E Sample PDF",
                "/Author": "pdf-probe test suite",
                "/Subject": "End-to-end fixture",
                "/Keywords": "test, pdf-probe, e2e",
            }
        )
        writer.add_outline_item(title=self.BOOKMARK_TITLE, page_number=0)
        writer.add_attachment(self.ATTACHMENT_NAME, self.ATTACHMENT_DATA)
        return writer

    def write(self, path: Path) -> Path:
        self.build().write(path)
        return path

    def write_encrypted(self, path: Path, password: str = ENCRYPTED_PASSWORD) -> Path:
        writer = self.build()
        writer.encrypt(password)
        writer.write(path)
        return path

    @staticmethod
    def _add_text_page(writer: PdfWriter, font_ref: object, text: str) -> None:
        page = writer.add_blank_page(width=200, height=100)

        font_dict = DictionaryObject()
        font_dict[NameObject("/F1")] = font_ref
        resources = DictionaryObject()
        resources[NameObject("/Font")] = font_dict
        page[NameObject("/Resources")] = resources

        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 14 Tf 10 50 Td ({text}) Tj ET".encode("latin-1"))
        page[NameObject("/Contents")] = writer._add_object(stream)


@pytest.fixture
def pdf_factory() -> SamplePdfFactory:
    return SamplePdfFactory()


@pytest.fixture
def sample_pdf(tmp_path: Path, pdf_factory: SamplePdfFactory) -> Path:
    return pdf_factory.write(tmp_path / "sample.pdf")


@pytest.fixture
def encrypted_pdf(tmp_path: Path, pdf_factory: SamplePdfFactory) -> Path:
    return pdf_factory.write_encrypted(tmp_path / "encrypted.pdf")


MakeContext = Callable[..., ExecutionContext]


@pytest.fixture
def make_context() -> MakeContext:
    """Build an `ExecutionContext` for `pdf_path`, as the CLI would.

    Lets integration tests run one stage, or a short explicit chain of
    stages, without going through `Application` or argument parsing.
    """

    def _make(
        pdf_path: Path, *, password: str = "", full: bool = False, verbose: bool = False
    ) -> ExecutionContext:
        config = Config(
            pdf_path=pdf_path,
            output_path=pdf_path.with_suffix(".md"),
            password=password,
            full=full,
            verbose=verbose,
        )
        return ExecutionContext.create(config)

    return _make


def load_reader(pdf_path: Path, *, password: str = "") -> PdfReader:
    """Open `pdf_path` the way `LoadDocumentStage` does, decrypting if needed."""
    reader = PdfReader(str(pdf_path), strict=False)
    if reader.is_encrypted:
        reader.decrypt(password)
    return reader
