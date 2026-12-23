"""Detector adapters, by name."""

from __future__ import annotations

from bench.adapters.base import Adapter, DocResult, ParseError, Verdict
from bench.adapters.competitors import Palimpsesto, Pif, PromptGuard
from bench.adapters.pdf_probe import PdfProbe

ADAPTERS: dict[str, type[Adapter]] = {
    cls.name: cls for cls in (PdfProbe, Palimpsesto, PromptGuard, Pif)
}

__all__ = ["ADAPTERS", "Adapter", "DocResult", "ParseError", "Verdict"]
