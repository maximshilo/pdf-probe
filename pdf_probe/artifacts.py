"""Artifact persistence: the one place pdf-probe writes files to disk."""

from __future__ import annotations

import os
import stat
import tempfile
from pathlib import Path

from pdf_probe.logging_ import Logger


def _umask() -> int:
    # The only portable way to read the umask is to set it and restore it.
    current = os.umask(0)
    os.umask(current)
    return current


def _mode_for(target: Path) -> int:
    """The permission bits a plain write to `target` would leave it with."""
    try:
        return stat.S_IMODE(target.stat().st_mode)
    except FileNotFoundError:
        return 0o666 & ~_umask()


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

        The result looks like a plain write: a symlink at `path` is written
        through (its target is replaced, the link is kept), an existing file
        keeps its permissions, and a new file gets the usual `0o666 & ~umask`
        rather than the owner-only mode temporary files are created with.
        """
        target = path.resolve()
        mode = _mode_for(target)
        handle = tempfile.NamedTemporaryFile(
            "w",
            encoding=encoding,
            dir=target.parent,
            prefix=f".{target.name}.",
            suffix=".tmp",
            delete=False,
        )
        try:
            with handle:
                handle.write(content)
            os.chmod(handle.name, mode)
            os.replace(handle.name, target)
        except BaseException:
            Path(handle.name).unlink(missing_ok=True)
            raise
        self._logger.debug(f"Saved artifact: {path}")
        return path

    def save_report(self, content: str, path: Path) -> Path:
        return self.save(path, content)
