"""Artifact persistence: the one place pdf-probe writes files to disk."""

from __future__ import annotations

import errno
import os
import secrets
import stat
from pathlib import Path

from pdf_probe.logging_ import Logger


def _resolve(path: Path) -> Path:
    try:
        return path.resolve()
    except RuntimeError as exc:  # a symlink loop, on Python < 3.13
        raise OSError(errno.ELOOP, "Too many levels of symbolic links", str(path)) from exc


def _existing_mode(target: Path) -> int | None:
    try:
        return stat.S_IMODE(target.stat().st_mode)
    except FileNotFoundError:
        return None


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
        keeps its permissions and is only replaced if it is writable, and a
        new file gets the usual `0o666 & ~umask`.
        """
        target = _resolve(path)
        existing_mode = _existing_mode(target)
        if existing_mode is not None and not os.access(target, os.W_OK):
            raise PermissionError(errno.EACCES, "Permission denied", str(target))
        temporary = target.with_name(f".{target.name}.{secrets.token_hex(8)}.tmp")
        # 0o666 lets the kernel apply the umask, as a plain write would. Reading
        # the umask instead would mean briefly changing it for the whole process.
        # O_BINARY (Windows) leaves newline translation to the text layer alone;
        # otherwise the C runtime would translate a second time ("\r\r\n").
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
        descriptor = os.open(temporary, flags, 0o666)
        try:
            with os.fdopen(descriptor, "w", encoding=encoding) as handle:
                handle.write(content)
            if existing_mode is not None:
                os.chmod(temporary, existing_mode)
            os.replace(temporary, target)
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
        self._logger.debug(f"Saved artifact: {path}")
        return path

    def save_report(self, content: str, path: Path) -> Path:
        return self.save(path, content)
