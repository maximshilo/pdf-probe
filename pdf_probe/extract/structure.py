"""The file's structure: revisions, signatures and objects nothing uses.

- **Incremental updates** append changed objects after the original file.
  Editing tools do this legitimately, so on its own it is only context;
  but content appended after a digital signature's byte range means the
  signed document was changed afterwards.
- **Unreferenced objects** sit in the file without being reachable from the
  trailer. A stream among them that contains text operators is page
  content no page draws: a stash for text extractors that parse every
  stream.

Both checks are bounded by an object count and a time budget; when they are
cut short, the result says so and an analysis gap is recorded.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pypdf import PdfReader
from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject, StreamObject

from pdf_probe.extract.pdfobjects import (
    as_array,
    as_dict,
    as_int,
    as_name,
    bounded_stream_data,
    get,
)
from pdf_probe.model import AnalysisGap, StructureInfo
from pdf_probe.text import exception_reason

MAX_OBJECTS = 200_000
TIME_BUDGET = 2.0
MAX_STREAM_PEEK = 64 * 1024
# Bytes a signer may leave after the signed range (a final end-of-line).
_SIGNATURE_SLACK = 4
_TEXT_OPERATORS = re.compile(rb"BT[\s\S]{0,4096}?(Tj|TJ)[\s\S]{0,65536}?ET")


def analyse_structure(
    path: Path, reader: PdfReader, *, clock: Callable[[], float] = time.perf_counter
) -> tuple[StructureInfo, list[AnalysisGap]]:
    gaps: list[AnalysisGap] = []
    data = path.read_bytes()
    linearized = b"/Linearized" in data[:2048]
    eofs = data.count(b"%%EOF")
    updates = max(0, eofs - 1 - (1 if linearized and eofs > 1 else 0))
    try:
        after_signature = _modified_after_signing(reader, len(data))
    except Exception as exc:
        after_signature = 0
        gaps.append(AnalysisGap("structure.signatures", exception_reason(exc)))
    try:
        hints = _linearization(reader) if linearized else set()
        unreferenced, streams, text_streams, complete = _unreferenced(reader, clock, hints)
        if not complete:
            gaps.append(
                AnalysisGap(
                    "structure.objects",
                    f"the object walk stopped at its limit ({MAX_OBJECTS:,} objects or "
                    f"{TIME_BUDGET:g} s); unreferenced objects weren't counted",
                )
            )
    except Exception as exc:
        unreferenced = streams = text_streams = 0
        gaps.append(AnalysisGap("structure.objects", exception_reason(exc)))
    info = StructureInfo(
        incremental_updates=updates,
        linearized=linearized,
        modified_after_signing=after_signature,
        unreferenced_objects=unreferenced,
        unreferenced_streams=streams,
        unreferenced_text_streams=text_streams,
    )
    return info, gaps


def _modified_after_signing(reader: PdfReader, size: int) -> int:
    """How many signatures don't cover the file up to its end."""
    form = get(get(reader.trailer, "/Root"), "/AcroForm")
    count = 0
    pending = list(as_array(get(form, "/Fields")) or [])
    seen = 0
    while pending and seen < 10_000:
        seen += 1
        field = as_dict(pending.pop())
        if field is None:
            continue
        pending.extend(as_array(field.get("/Kids")) or [])
        if as_name(field.get("/FT")) != "/Sig":
            continue
        byte_range = as_array(get(field.get("/V"), "/ByteRange"))
        if byte_range is None or len(byte_range) != 4:
            continue
        values = [as_int(v) for v in byte_range]
        if any(v is None for v in values):
            continue
        start, length = values[2], values[3]
        assert start is not None and length is not None
        if size > start + length + _SIGNATURE_SLACK:
            count += 1
    return count


def _linearization(reader: PdfReader) -> set[int]:
    """The object numbers of a linearized file's linearization dictionary and
    hint streams. The trailer doesn't refer to them: the dictionary is
    found as the file's first object, and the hint streams by the byte
    offsets in its `/H`. They aren't content a page could be missing."""
    offsets = {
        number: offset
        for entries in reader.xref.values()
        for number, offset in entries.items()
        if isinstance(offset, int)
    }
    if not offsets:
        return set()
    first = min(offsets, key=lambda number: offsets[number])
    try:
        head = reader.get_object(first)
    except Exception:
        return set()
    if not isinstance(head, DictionaryObject) or "/Linearized" not in head:
        return set()
    found = {first}
    hints = head.get("/H")
    if isinstance(hints, ArrayObject) and len(hints) in (2, 4):
        wanted = {int(hints[index]) for index in range(0, len(hints), 2)}
        found |= {number for number, offset in offsets.items() if offset in wanted}
    return found


def _unreferenced(
    reader: PdfReader, clock: Callable[[], float], exempt: set[int] | None = None
) -> tuple[int, int, int, bool]:
    """(unreferenced objects, of which streams, of which with text operators,
    complete). Objects in `exempt` (a linearized file's hint streams) aren't
    counted, unless they draw text."""
    start = clock()
    in_file: set[int] = set()
    for entries in reader.xref.values():
        in_file.update(entries)
    in_file.update(reader.xref_objStm)
    reachable: set[int] = set()
    containers: set[int] = {stream for stream, _ in reader.xref_objStm.values()}
    pending: list[Any] = [reader.trailer]
    steps = 0
    while pending:
        steps += 1
        if steps > MAX_OBJECTS or (steps % 1000 == 0 and clock() - start > TIME_BUDGET):
            return 0, 0, 0, False
        obj = pending.pop()
        if isinstance(obj, IndirectObject):
            if obj.idnum in reachable:
                continue
            reachable.add(obj.idnum)
            try:
                obj = obj.get_object()
            except Exception:
                continue
        if isinstance(obj, DictionaryObject):  # streams are dictionaries too
            pending.extend(obj.values())
        elif isinstance(obj, ArrayObject):
            pending.extend(obj)
    orphans = in_file - reachable - containers
    exempt = exempt or set()
    streams = text_streams = 0
    excused = 0
    for idnum in sorted(orphans):
        if clock() - start > TIME_BUDGET:
            return len(orphans), streams, text_streams, False
        try:
            obj = reader.get_object(idnum)
        except Exception:
            continue
        draws_text = False
        if isinstance(obj, StreamObject):
            peek = bounded_stream_data(obj, MAX_STREAM_PEEK)
            draws_text = peek is not None and bool(_TEXT_OPERATORS.search(peek))
        if idnum in exempt and not draws_text:
            excused += 1  # the linearization dictionary or a hint stream
            continue
        if not isinstance(obj, StreamObject) or as_name(obj.get("/Type")) in ("/XRef", "/ObjStm"):
            continue
        streams += 1
        if draws_text:
            text_streams += 1
    return len(orphans) - excused, streams, text_streams, True
