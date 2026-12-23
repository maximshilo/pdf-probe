"""Unified logging used by the application and the pipeline.

``Logger`` is a thin, injectable wrapper around the standard library's
``logging`` module rather than a from-scratch implementation: components
depend on an explicit ``Logger`` instance (constructor-injected), while the
actual formatting/level/stream handling is centrally configured once via
``Logger.configure()``.
"""

from __future__ import annotations

import logging
import sys
from enum import Enum
from typing import Any, TextIO

from pdf_probe.text import for_terminal, for_terminal_lines

_ROOT_NAME = "pdf_probe"
# pypdf logs a warning for every malformed structure it recovers from. Those
# are useful when investigating a file (--verbose) but noise otherwise, and
# without any handler Python would print them to stderr unformatted.
_PYPDF_LOGGER = "pypdf"


_OWNED = "_pdf_probe_owned"
# pypdf's logger settings from before pdf-probe first quieted it, to restore.
_PYPDF_ORIGINAL: dict[str, int | bool] = {}


def _attach(logger: logging.Logger, handler: logging.Handler, level: int) -> None:
    logger.handlers.clear()
    logger.addHandler(handler)
    logger.setLevel(level)
    logger.propagate = False


def _configured_elsewhere(logger: logging.Logger) -> bool:
    """Whether someone other than pdf-probe set up logging for `logger`."""
    foreign = [h for h in logger.handlers if not getattr(h, _OWNED, False)]
    return bool(foreign) or bool(logging.getLogger().handlers)


class _TerminalSafeFormatter(logging.Formatter):
    """Log lines can quote PDF content (pypdf warnings, tool errors), so they're
    made terminal-safe like every other diagnostic. Each message stays on one
    line; tracebacks keep their line breaks."""

    def formatMessage(self, record: logging.LogRecord) -> str:
        return for_terminal(super().formatMessage(record))

    def formatException(self, ei: Any) -> str:
        return for_terminal_lines(super().formatException(ei))

    def formatStack(self, stack_info: str) -> str:
        return for_terminal_lines(super().formatStack(stack_info))


class LogLevel(Enum):
    """Verbosity levels supported by :class:`Logger`."""

    DEBUG = logging.DEBUG
    INFO = logging.INFO
    WARNING = logging.WARNING
    ERROR = logging.ERROR


class Logger:
    """A named logger bound to the shared ``pdf_probe`` logging configuration."""

    def __init__(self, name: str) -> None:
        self._logger = logging.getLogger(name)

    @classmethod
    def configure(cls, level: LogLevel = LogLevel.INFO, stream: TextIO | None = None) -> None:
        """Configure the shared handler/formatter/level once for the whole run.

        Verbose output must never touch stdout: pdf-probe's CLI contract is
        that stdout carries only the final report path on success. `stream`
        resolves `sys.stderr` at call time rather than as a default-argument
        value, so it still targets the current stream when that's been
        swapped out (e.g. by pytest's `capsys`).
        """
        handler = logging.StreamHandler(stream if stream is not None else sys.stderr)
        handler.setFormatter(_TerminalSafeFormatter("[%(levelname)s] %(name)s: %(message)s"))
        setattr(handler, _OWNED, True)
        _attach(logging.getLogger(_ROOT_NAME), handler, level.value)
        # pypdf's logger belongs to whoever runs pdf-probe. Only quiet it when
        # nobody has configured logging (the CLI); a host application that
        # uses the library keeps its own pypdf logging untouched.
        pypdf = logging.getLogger(_PYPDF_LOGGER)
        ours = any(getattr(h, _OWNED, False) for h in pypdf.handlers)
        if not _configured_elsewhere(pypdf):
            if not ours:
                _PYPDF_ORIGINAL.update(level=pypdf.level, propagate=pypdf.propagate)
            _attach(pypdf, handler, level.value if level == LogLevel.DEBUG else logging.ERROR)
        elif ours:
            # Logging was configured after an earlier run quieted pypdf: hand
            # it back as it was, instead of keeping a stale handler.
            pypdf.handlers[:] = [h for h in pypdf.handlers if not getattr(h, _OWNED, False)]
            pypdf.setLevel(_PYPDF_ORIGINAL.get("level", logging.NOTSET))
            pypdf.propagate = bool(_PYPDF_ORIGINAL.get("propagate", True))

    @classmethod
    def get(cls, name: str) -> Logger:
        """Return a `Logger` for `name`, nested under the shared root."""
        return cls(f"{_ROOT_NAME}.{name}")

    def debug(self, message: str, *args: object) -> None:
        self._logger.debug(message, *args)

    def info(self, message: str, *args: object) -> None:
        self._logger.info(message, *args)

    def warning(self, message: str, *args: object) -> None:
        self._logger.warning(message, *args)

    def error(self, message: str, *args: object) -> None:
        self._logger.error(message, *args)
