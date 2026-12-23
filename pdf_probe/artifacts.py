"""Artifact persistence: the one place pdf-probe writes files to disk."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from pdf_probe.logging_ import Logger


class ArtifactManager:
    """Saves generated output to disk, logging each write.

    Today pdf-probe produces exactly one artifact per run (the Markdown
    report), but funneling every write through here rather than ad hoc
    ``Path.write_text`` calls gives future artifact types (diagnostic dumps,
    intermediate files) one consistent place to land.
    """

    def __init__(self, logger: Logger) -> None:
        self._logger = logger

    def save(self, path: Path, content: str, *, encoding: str = "utf-8") -> Path:
        """Write `content` to `path` atomically.

        The content goes to a temporary file in the same directory, which then
        replaces `path` in one step. A failed write (disk full, permissions)
        leaves no partial file behind and never truncates an existing one.
        """
        handle = tempfile.NamedTemporaryFile(
            "w",
            encoding=encoding,
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        )
        try:
            with handle:
                handle.write(content)
            os.replace(handle.name, path)
        except BaseException:
            Path(handle.name).unlink(missing_ok=True)
            raise
        self._logger.debug(f"Saved artifact: {path}")
        return path

    def save_report(self, content: str, path: Path) -> Path:
        return self.save(path, content)
