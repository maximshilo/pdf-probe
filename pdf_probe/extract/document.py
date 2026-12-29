"""Loading a PDF into the document model.

pdfium provides the pages (spans and painted objects, D-018). pypdf provides
everything else: side channels, active content, optional-content
visibility and each page's text as a second extractor sees it. If pdfium
can't open the file, nothing can be analysed and the error propagates
(`quarantine`). If pypdf fails on some part, that part becomes an analysis
gap and the rest of the model is still built.
"""

from __future__ import annotations

import dataclasses
import time
from pathlib import Path
from typing import Any

from pypdf import PdfReader

from pdf_probe.errors import PdfProbeError
from pdf_probe.extract.active import extract_active
from pdf_probe.extract.channels import drawn_by_viewers, extract_channels, stamp_names
from pdf_probe.extract.fonts import check_fonts
from pdf_probe.extract.pdfobjects import as_array, as_dict, as_name, as_text, get, identity
from pdf_probe.extract.spans import (
    APPEARANCE_Z,
    MAX_SHAPED_PATHS,
    extract_pages,
    is_encrypted,
    open_pdf,
    pdf_version,
    with_appearances,
)
from pdf_probe.extract.structure import analyse_structure
from pdf_probe.model import (
    ActiveItem,
    AnalysisGap,
    BBox,
    ChannelText,
    Color,
    Document,
    FontCheck,
    Page,
    Span,
    StructureInfo,
    page_list,
)
from pdf_probe.taxonomy import Channel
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
        pages = extract_pages(pdf)
        if any(page.annotations for page in pages):
            copy = open_pdf(path, password)
            try:
                pages = with_appearances(pages, copy)
            finally:
                copy.close()
        return pages, is_encrypted(pdf), pdf_version(pdf)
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
            pages = _with_viewer_text(pages, drawn_by_viewers(reader))
        except Exception as exc:
            gaps.append(AnalysisGap("form_values", exception_reason(exc)))
        try:
            pages = _with_stamp_names(pages, stamp_names(reader))
        except Exception as exc:
            gaps.append(AnalysisGap("stamps", exception_reason(exc)))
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


def _with_viewer_text(
    pages: tuple[Page, ...], drawn: dict[int, list[tuple[BBox, str, bool]]]
) -> tuple[Page, ...]:
    """Pages with what viewers draw for form widgets (D-053) as generated
    spans. Where the form asks viewers to regenerate appearances, the value
    replaces the text the stale appearance draws."""
    updated = []
    for page in pages:
        widgets = drawn.get(page.number)
        if not widgets:
            updated.append(page)
            continue
        spans = list(page.spans)
        for rect, _, replaces in widgets:
            if replaces:
                spans = [
                    s
                    for s in spans
                    if not (s.channel is Channel.FORM_FIELD and _centre_in(s.bbox, rect))
                ]
        for rect, text, _ in widgets:
            size = min(max(rect.y1 - rect.y0, 4.0) * 0.7, 12.0)
            spans.append(
                Span(
                    id=f"p{page.number}-s{len(spans):04d}",
                    page=page.number,
                    text=text,
                    bbox=rect,
                    font="",
                    size=size,
                    effective_size=size,
                    horizontal_scale=1.0,
                    render_mode=0,
                    fill=Color(0.0, 0.0, 0.0),
                    stroke=None,
                    clip=None,
                    layers=(),
                    z=APPEARANCE_Z + len(spans),
                    channel=Channel.FORM_FIELD,
                    baseline=rect.y0 + (rect.y1 - rect.y0 - size) / 2,
                    generated=True,
                )
            )
        updated.append(dataclasses.replace(page, spans=tuple(spans)))
    return tuple(updated)


def _with_stamp_names(
    pages: tuple[Page, ...], names: dict[int, list[tuple[BBox, str]]]
) -> tuple[Page, ...]:
    """Pages whose stamp annotations carry their standard names, matched by rect."""
    updated = []
    for page in pages:
        named = names.get(page.number)
        if not named:
            updated.append(page)
            continue
        annotations = tuple(
            (
                dataclasses.replace(a, name=name)
                if a.subtype == "stamp"
                and (name := next((n for r, n in named if _same_rect(r, a.bbox)), ""))
                else a
            )
            for a in page.annotations
        )
        updated.append(dataclasses.replace(page, annotations=annotations))
    return tuple(updated)


def _same_rect(first: BBox, second: BBox) -> bool:
    return all(
        abs(a - b) < 0.5
        for a, b in zip(
            (first.x0, first.y0, first.x1, first.y1),
            (second.x0, second.y0, second.x1, second.y1),
            strict=True,
        )
    )


def _centre_in(box: BBox, area: BBox) -> bool:
    x, y = (box.x0 + box.x1) / 2, (box.y0 + box.y1) / 2
    return area.x0 <= x <= area.x1 and area.y0 <= y <= area.y1


def _replace_text(page: Page, text: str) -> Page:
    return dataclasses.replace(page, pypdf_text=text)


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
