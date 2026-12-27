"""Writing output files: atomically, and like a plain write in every other way."""

from __future__ import annotations

import errno
import logging
import os
import secrets
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import IO, Any

_LOG = logging.getLogger(__name__)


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


def _is_special(target: Path) -> bool:
    try:
        return not stat.S_ISREG(target.stat().st_mode)
    except FileNotFoundError:
        return False


def write_atomic(path: Path, content: str, *, encoding: str = "utf-8") -> Path:
    """Write `content` to `path` atomically.

    The content goes to a temporary file in the same directory, which then
    replaces `path` in one step. A failed write (disk full, permissions)
    leaves no partial file behind and never truncates an existing one.

    The result looks like a plain write: a symlink at `path` is written
    through (its target is replaced, the link is kept), an existing file
    keeps its permissions and is only replaced if it is writable, and a
    new file gets the usual `0o666 & ~umask`.

    A target that exists and isn't a regular file (`/dev/null`, a FIFO, a
    terminal, `/dev/fd/N` from process substitution) is written directly:
    it can't be replaced by renaming, and nothing partial can be left in it.
    """
    with replacing(path, encoding=encoding) as handle:
        handle.write(content)
    return path


@contextmanager
def replacing(path: Path, *, encoding: str | None = "utf-8") -> Iterator[IO[Any]]:
    """A file to write that replaces `path` atomically when the block ends
    without an exception, as `write_atomic` does; text with `encoding`,
    binary with `encoding=None`. If the block raises, nothing changes."""
    mode = "w" if encoding is not None else "wb"
    target = _resolve(path)
    if _is_special(target):
        with open(target, mode, encoding=encoding) as handle:
            yield handle
        _LOG.debug("wrote %s", path)
        return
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
        with os.fdopen(descriptor, mode, encoding=encoding) as handle:
            yield handle
        if existing_mode is not None:
            os.chmod(temporary, existing_mode)
        os.replace(temporary, target)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    _LOG.debug("wrote %s", path)
