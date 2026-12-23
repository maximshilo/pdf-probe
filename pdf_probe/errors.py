"""Unified error handling for the application and its pipeline stages."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager

from pdf_probe.logging_ import Logger


class PdfProbeError(Exception):
    """Base class for errors raised anywhere in pdf-probe's own code.

    Carries enough diagnostic context for :class:`ErrorHandler` to format and
    log it uniformly: which component raised it, whether the run can continue
    despite it, and (if it wraps another exception) the original cause.
    """

    def __init__(
        self,
        message: str,
        *,
        component: str = "",
        recoverable: bool = False,
        cause: BaseException | None = None,
    ) -> None:
        super().__init__(message)
        self.component = component
        self.recoverable = recoverable
        self.cause = cause


class DecryptionError(PdfProbeError):
    """Raised when an encrypted PDF cannot be decrypted with the supplied password."""


class StageExecutionError(PdfProbeError):
    """Wraps an unexpected exception raised while a pipeline stage ran."""


class ErrorHandler:
    """Reports and formats :class:`PdfProbeError`\\ s through a shared :class:`Logger`.

    Each pipeline stage runs under ``error_handler.handling(stage.name)``, so
    every stage failure is logged the same way, tagged with its stage.
    """

    def __init__(self, logger: Logger) -> None:
        self._logger = logger

    def report(self, error: PdfProbeError) -> None:
        """Log `error`, tagged with its component.

        Recoverable errors are logged as warnings: nobody else will mention
        them. Fatal errors are re-raised, and whoever catches them (the CLI,
        or a library caller) reports them, so here they are only logged at
        DEBUG to avoid saying the same thing twice.
        """
        log = self._logger.warning if error.recoverable else self._logger.debug
        detail = f"[{error.component}] {error}" if error.component else str(error)
        log(detail)
        if error.cause is not None:
            self._logger.debug(f"Caused by: {error.cause!r}")

    def attempt(self, component: str, action: Callable[[], None]) -> PdfProbeError | None:
        """Run `action` as a recoverable step: report any failure and return it.

        Unlike `handling(..., recoverable=True)`, the caller learns that the
        step failed and why, so it can record the gap instead of losing it.
        """
        try:
            action()
        except PdfProbeError as exc:
            exc.component = exc.component or component
            exc.recoverable = True
            self.report(exc)
            return exc
        except Exception as exc:
            wrapped = StageExecutionError(
                str(exc), component=component, recoverable=True, cause=exc
            )
            self.report(wrapped)
            return wrapped
        return None

    @contextmanager
    def handling(self, component: str, *, recoverable: bool = False) -> Iterator[None]:
        """Run a block of code, reporting any failure as owned by `component`.

        A :class:`PdfProbeError` raised inside the block is reported and then
        re-raised unless it is marked recoverable. Any other exception is
        wrapped in a :class:`StageExecutionError` first. This is the one place
        exception-to-log translation happens, instead of every stage
        duplicating its own try/except formatting.
        """
        try:
            yield
        except PdfProbeError as exc:
            if not exc.component:
                exc.component = component
            self.report(exc)
            if not exc.recoverable:
                raise
        except Exception as exc:
            wrapped = StageExecutionError(
                str(exc), component=component, recoverable=recoverable, cause=exc
            )
            self.report(wrapped)
            if not recoverable:
                raise wrapped from exc
