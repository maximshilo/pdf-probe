"""Loading a PDF into the document model.

pdfium provides the pages (spans and painted objects, D-018). pypdf provides
everything else: side channels, active content, optional-content
visibility and each page's text as a second extractor sees it. If pdfium
can't open the file, nothing can be analysed and the error propagates
(`quarantine`). If pypdf fails on some part, that part becomes an analysis
gap and the rest of the model is still built.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from pypdf import PdfReader

from pdf_probe.errors import PdfProbeError
from pdf_probe.extract.active import extract_active
from pdf_probe.extract.channels import extract_channels
from pdf_probe.extract.fonts import check_fonts
from pdf_probe.extract.pdfobjects import as_array, as_dict, as_name, as_text, get, identity
from pdf_probe.extract.spans import (
    MAX_SHAPED_PATHS,
    extract_pages,
    is_encrypted,
    open_pdf,
    pdf_version,
)
from pdf_probe.extract.structure import analyse_structure
from pdf_probe.model import (
    ActiveItem,
    AnalysisGap,
    ChannelText,
    Document,
    FontCheck,
    Page,
    StructureInfo,
    page_list,
)
from pdf_probe.text import exception_reason, without_surrogates


def load(
    path: Path,
    password: str = "",
    *,
    max_pages: int | None = None,
    text_budget: float | None = None,
) -> tuple[Document, tuple[AnalysisGap, ...]]:
    """The document model of `path`, and the analysis steps that failed."""
    pages, encrypted, version = load_pages(path, password, max_pages=max_pages)
    document, gaps = load_structure(
        path, password, pages, encrypted, version, text_budget=text_budget
    )
    capped = [page for page in pages if page.unshaped_paths]
    if capped:
        count = sum(page.unshaped_paths for page in capped)
        gaps += (
            AnalysisGap(
                "unread",
                f"{page_list(page.number for page in capped)} "
                f"{'has' if len(capped) == 1 else 'have'} more than "
                f"{MAX_SHAPED_PATHS:,} vector paths; drawn text wasn't looked for among the "
                f"other {count:,}",
            ),
        )
    return document, gaps


def load_pages(
    path: Path, password: str = "", *, max_pages: int | None = None
) -> tuple[tuple[Page, ...], bool, str | None]:
    """pdfium's part of the model: the pages with their spans and objects,
    whether the file is encrypted, and its PDF version."""
    pdf = open_pdf(path, password)
    try:
        if max_pages is not None and len(pdf) > max_pages:
            raise PdfProbeError(
                f"the PDF has more pages than the limit ({len(pdf):,} > {max_pages:,})"
            )
        return extract_pages(pdf), is_encrypted(pdf), pdf_version(pdf)
    finally:
        pdf.close()


def load_structure(
    path: Path,
    password: str,
    pages: tuple[Page, ...],
    encrypted: bool,
    version: str | None,
    *,
    text_budget: float | None = None,
) -> tuple[Document, tuple[AnalysisGap, ...]]:
    """pypdf's part of the model (side channels, active content, each page's
    text as a second extractor reads it, layers, fonts, structure) added to
    pdfium's `pages`. It touches nothing pdfium uses, so it can run on a
    thread while pdfium renders."""
    gaps: list[AnalysisGap] = []
    channels: list[ChannelText] = []
    active: list[ActiveItem] = []
    hidden_layers: tuple[str, ...] = ()
    fonts: list[FontCheck] = []
    structure: StructureInfo | None = None
    try:
        reader = _open_reader(path, password)
    except Exception as exc:
        reason = f"pypdf couldn't read the document structure ({exception_reason(exc)})"
        gaps.append(AnalysisGap("structure", reason))
    else:
        channels, channel_gaps = extract_channels(reader)
        active, active_gaps = extract_active(reader)
        gaps += channel_gaps + active_gaps
        pages, text_gaps = _with_pypdf_text(pages, reader, text_budget)
        gaps += text_gaps
        try:
            hidden_layers = _hidden_layers(reader)
        except Exception as exc:
            gaps.append(AnalysisGap("layers", exception_reason(exc)))
        fonts, font_gaps = check_fonts(reader)
        gaps += font_gaps
        try:
            structure, structure_gaps = analyse_structure(path, reader)
            gaps += structure_gaps
        except Exception as exc:
            gaps.append(AnalysisGap("structure", exception_reason(exc)))

    document = Document(
        pages=pages,
        channels=tuple(channels),
        active=tuple(active),
        encrypted=encrypted,
        pdf_version=version,
        hidden_layers=hidden_layers,
        fonts=tuple(fonts),
        structure=structure,
    )
    return document, tuple(gaps)


def _open_reader(path: Path, password: str) -> PdfReader:
    reader = PdfReader(path, strict=False)
    if reader.is_encrypted and not reader.decrypt(password):
        raise ValueError("pypdf couldn't decrypt the file with the password pdfium accepted")
    return reader


def _with_pypdf_text(
    pages: tuple[Page, ...], reader: PdfReader, budget: float | None = None
) -> tuple[tuple[Page, ...], list[AnalysisGap]]:
    """Each page's text as pypdf extracts it, within `budget` seconds.

    pypdf re-reads a page's fonts for every page, which on some scans costs
    a third of a second per page; pages past the budget keep empty pypdf
    text and are recorded as a gap.
    """
    gaps: list[AnalysisGap] = []
    start = time.perf_counter()
    try:
        pypdf_pages = len(reader.pages)
    except Exception as exc:
        # pypdf can't read the page tree (a loop, no root): no second reading.
        return pages, [
            AnalysisGap("pypdf_text", f"pypdf couldn't read the pages: {exception_reason(exc)}")
        ]
    if pypdf_pages != len(pages):
        gaps.append(
            AnalysisGap(
                "pypdf_text",
                f"pypdf sees {pypdf_pages} pages and pdfium {len(pages)}; text compared"
                " for the pages both see",
            )
        )
    updated = []
    stopped = False
    for index, page in enumerate(pages):
        text = ""
        if not stopped and budget is not None and time.perf_counter() - start >= budget:
            stopped = True
            gaps.append(
                AnalysisGap(
                    "pypdf_text",
                    f"second text extraction stopped after page {index} of {len(pages)} "
                    f"(budget {budget:g} s); invisible Unicode wasn't checked on later pages",
                )
            )
        if not stopped and index < pypdf_pages:
            try:
                text = reader.pages[index].extract_text() or ""
            except Exception as exc:
                gaps.append(AnalysisGap(f"pypdf_text.page{page.number}", exception_reason(exc)))
        text = without_surrogates(text.replace("\r\n", "\n").replace("\r", "\n"))
        updated.append(_replace_text(page, text))
    return tuple(updated), gaps


def _replace_text(page: Page, text: str) -> Page:
    return Page(
        number=page.number,
        media_box=page.media_box,
        crop_box=page.crop_box,
        rotation=page.rotation,
        spans=page.spans,
        objects=page.objects,
        pypdf_text=text,
    )


def _hidden_layers(reader: PdfReader) -> tuple[str, ...]:
    """Names of optional-content groups that are off in the default configuration."""
    properties = get(get(reader.trailer, "/Root"), "/OCProperties")
    default = get(properties, "/D")
    if default is None:
        return ()
    groups: list[Any] = list(as_array(get(properties, "/OCGs")) or [])
    on = {identity(ref) for ref in as_array(get(default, "/ON")) or []}
    off = {identity(ref) for ref in as_array(get(default, "/OFF")) or []}
    base_off = as_name(get(default, "/BaseState")) == "/OFF"
    names = []
    for ref in groups:
        key = identity(ref)
        if key in off or (base_off and key not in on):
            name = as_text(get(as_dict(ref), "/Name"))
            if name and name not in names:
                names.append(name)
    return tuple(names)
