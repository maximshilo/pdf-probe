"""The built-in detectors. Importing this module registers them, in this order."""

from importlib import import_module

MODULES = (
    "visibility",
    "unicode",
    "glyphs",
    "channels",
    "structure",
    "unread",
    "appearance",
    "semantic",
    "glyph_ocr",
)

for _module in MODULES:
    import_module(f"pdf_probe.detectors.{_module}")
