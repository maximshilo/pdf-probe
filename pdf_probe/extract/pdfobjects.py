"""Defensive access to pypdf objects from untrusted files.

In a hostile PDF any entry can be missing, indirect, of the wrong type, or
part of a reference cycle. These helpers return `None` instead of raising,
and `Walk` bounds every traversal by a count and a set of visited objects,
so a crafted file can neither crash nor hang an extractor.
"""

from __future__ import annotations

import zlib
from typing import Any

from pypdf.generic import (
    ArrayObject,
    ByteStringObject,
    DictionaryObject,
    IndirectObject,
    NameObject,
    NumberObject,
    StreamObject,
    TextStringObject,
)

from pdf_probe.text import without_surrogates

# Values longer than this are truncated: enough for any payload a person
# could have hidden, small enough to keep results compact.
MAX_TEXT = 4096


class LimitReached(Exception):
    """A traversal hit its bound; the caller records an analysis gap."""


def resolve(obj: Any) -> Any:
    """`obj` with indirect references followed, or None if that fails."""
    try:
        seen = 0
        while isinstance(obj, IndirectObject):
            obj = obj.get_object()
            seen += 1
            if seen > 32:
                return None
        return obj
    except Exception:
        return None


def as_dict(obj: Any) -> DictionaryObject | None:
    value = resolve(obj)
    return value if isinstance(value, DictionaryObject) else None


def as_array(obj: Any) -> ArrayObject | None:
    value = resolve(obj)
    return value if isinstance(value, ArrayObject) else None


def as_int(obj: Any) -> int | None:
    value = resolve(obj)
    return (
        int(value)
        if isinstance(value, NumberObject | int) and not isinstance(value, bool)
        else None
    )


def as_name(obj: Any) -> str | None:
    value = resolve(obj)
    return str(value) if isinstance(value, NameObject) else None


def as_text(obj: Any) -> str | None:
    """A PDF string (or name) as text, truncated; None for anything else."""
    value = resolve(obj)
    if isinstance(value, TextStringObject):
        text = str(value)
    elif isinstance(value, ByteStringObject):
        text = bytes(value).decode("latin-1")
    elif isinstance(value, NameObject):
        text = str(value)[1:]
    elif isinstance(value, str):
        text = value
    else:
        return None
    return without_surrogates(text[:MAX_TEXT])


def get(container: Any, key: str) -> Any:
    """`container[key]`, resolved, or None."""
    mapping = as_dict(container)
    if mapping is None:
        return None
    try:
        return resolve(mapping.get(key))
    except Exception:
        return None


def identity(obj: Any) -> int:
    """A stable key for cycle detection: the object number if indirect, else `id()`."""
    if isinstance(obj, IndirectObject):
        return obj.idnum * 1_000_003 + obj.generation
    indirect = getattr(obj, "indirect_reference", None)
    if isinstance(indirect, IndirectObject):
        return indirect.idnum * 1_000_003 + indirect.generation
    return id(obj)


class Walk:
    """A bounded, cycle-safe traversal budget shared by one extractor."""

    def __init__(self, limit: int) -> None:
        self.limit = limit
        self.count = 0
        self._seen: set[int] = set()

    def visit(self, obj: Any) -> bool:
        """Whether to descend into `obj`: False if it was already seen.

        Raises `LimitReached` once more than `limit` objects were visited.
        """
        key = identity(obj)
        if key in self._seen:
            return False
        self._seen.add(key)
        self.count += 1
        if self.count > self.limit:
            raise LimitReached(f"more than {self.limit:,} objects")
        return True


def bounded_stream_data(stream: Any, limit: int) -> bytes | None:
    """A stream's decoded bytes if they fit in `limit`, else None.

    Only unfiltered and Flate streams are decoded, with the output capped,
    so a small compressed stream can't expand into gigabytes.
    """
    value = resolve(stream)
    if not isinstance(value, StreamObject):
        return None
    filters = resolve(value.get("/Filter"))
    if isinstance(filters, ArrayObject):
        names = [as_name(f) for f in filters]
    else:
        names = [as_name(filters)] if filters is not None else []
    try:
        raw = value._data  # the undecoded bytes; pypdf keeps them here
    except AttributeError:
        return None
    if not isinstance(raw, bytes):
        return None
    if not names:
        return raw if len(raw) <= limit else None
    if names != ["/FlateDecode"] or resolve(value.get("/DecodeParms")) is not None:
        return None
    decompressor = zlib.decompressobj()
    try:
        data = decompressor.decompress(raw, limit + 1)
    except zlib.error:
        return None
    return data if len(data) <= limit else None
