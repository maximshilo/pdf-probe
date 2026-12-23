"""Extracts bookmarks/outline and named destinations."""

from __future__ import annotations

from typing import Any

from pypdf import PdfReader

from pdf_probe.pipeline.data import PipelineData
from pdf_probe.pipeline.stage import Stage
from pdf_probe.values import PdfValueFormatter


class OutlineStage(Stage):
    """Extracts the bookmark tree and named destinations."""

    critical = False

    def get_stage_name(self) -> str:
        return "Outline and Destinations"

    def get_action_string(self) -> str:
        return "Reading outline and destinations"

    def run(self, data: PipelineData) -> None:
        reader = data.require_reader()
        data.outline = self._flatten_outline(reader.outline)
        data.named_destinations_count = len(reader.named_destinations)
        if self._context.config.full:
            data.named_destinations = self._extract_named_destinations(reader)

    @classmethod
    def _flatten_outline(cls, items: list[Any], depth: int = 0) -> list[dict[str, Any]]:
        flattened: list[dict[str, Any]] = []
        for item in items:
            if isinstance(item, list):
                flattened.extend(cls._flatten_outline(item, depth + 1))
                continue
            entry: dict[str, Any] = {"depth": depth}
            for attribute in ("title", "page", "color", "bold", "italic"):
                if hasattr(item, attribute):
                    entry[attribute] = PdfValueFormatter.normalize(getattr(item, attribute))
            if not entry.keys() - {"depth"}:
                entry["value"] = repr(item)
            flattened.append(entry)
        return flattened

    @staticmethod
    def _extract_named_destinations(reader: PdfReader) -> dict[str, Any]:
        destinations: dict[str, Any] = {}
        for name, destination in reader.named_destinations.items():
            entry: dict[str, Any] = {}
            for attribute in ("title", "page", "typ", "left", "right", "top", "bottom", "zoom"):
                if hasattr(destination, attribute):
                    entry[attribute] = PdfValueFormatter.normalize(getattr(destination, attribute))
            if not entry:
                entry = {"value": repr(destination)}
            destinations[name] = entry
        return destinations
