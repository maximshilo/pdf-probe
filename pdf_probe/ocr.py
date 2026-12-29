"""Targeted OCR with the Tesseract command-line program (D-034).

Some questions the text layer can't answer: does an invisible "OCR layer"
say what the image under it shows; do these glyphs show the letters they
extract as; what does a page that only carries a picture of text say?
For those, pdf-probe renders the page region itself with pdfium (never
the PDF's own image streams) and asks Tesseract to read it.

Tesseract is optional, found on `PATH` or named by `PDF_PROBE_TESSERACT`.
It runs from the analysis child as a subprocess with no shell, a small
environment, a per-call timeout, a pixel cap and a per-document budget;
its output is parsed strictly and capped in size, and what it reads is
untrusted text like any PDF text. Anything that stops a check from
running (Tesseract missing, failing, slow, over budget) becomes an
analysis gap, never a clean result.
"""

from __future__ import annotations

import io
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path

from PIL import Image

from pdf_probe.model import AnalysisGap, BBox

ENV_VAR = "PDF_PROBE_TESSERACT"
MODES = ("auto", "on", "off")
"""`auto`: the bounded checks run when Tesseract is found; `on`: also read
image-only pages into the content, and a missing Tesseract is a gap;
`off`: never."""

# Tesseract's page segmentation modes used here.
PSM_PAGE = 3
PSM_LINE = 7
PSM_SPARSE = 11
DPI = 300
MAX_PIXELS = 12_000_000
"""Regions larger than this are rendered at a lower resolution."""
MAX_OUTPUT_BYTES = 4 * 1024 * 1024
CALL_TIMEOUT = 20.0
STOP_TIMEOUT = 5.0
"""Seconds to wait for Tesseract's output to end once it is stopped or has exited."""
_TSV_FIELDS = 12


@dataclass(frozen=True, slots=True)
class Word:
    """One word Tesseract read: its text, box (in the image's pixels, or in
    page space once placed) and confidence (0-100)."""

    text: str
    box: BBox
    confidence: float
    block: int = 0
    paragraph: int = 0
    line: int = 0


@dataclass(frozen=True)
class Engine:
    """A Tesseract installation."""

    path: str
    version: str
    languages: tuple[str, ...]

    def has(self, language: str) -> bool:
        return language in self.languages


class OcrError(Exception):
    """Tesseract couldn't read an image; the message is one line for a gap."""


def find(environ: dict[str, str] | None = None) -> Engine | None:
    """The Tesseract to use, or None when there is none."""
    env = os.environ if environ is None else environ
    named = env.get(ENV_VAR)
    path = named if named else shutil.which("tesseract")
    if not path or not Path(path).is_file():
        return None
    try:
        version = _run([path, "--version"], b"", timeout=10).decode("utf-8", "replace")
        listed = _run([path, "--list-langs"], b"", timeout=10).decode("utf-8", "replace")
    except OcrError:
        return None
    first = version.strip().splitlines()[0] if version.strip() else "tesseract"
    languages = tuple(
        line.strip() for line in listed.splitlines()[1:] if line.strip() and " " not in line
    )
    return Engine(path, first.removeprefix("tesseract ").strip(), languages)


def recognise(
    engine: Engine,
    image: Image.Image,
    *,
    psm: int = PSM_LINE,
    language: str = "eng",
    timeout: float = CALL_TIMEOUT,
) -> list[Word]:
    """The words Tesseract reads in `image`, in its pixel coordinates."""
    if image.width * image.height > MAX_PIXELS:
        raise OcrError("the region is too large to read")
    buffer = io.BytesIO()
    image.convert("L").save(buffer, format="PNG")
    command = [engine.path, "stdin", "stdout", "-l", language, "--psm", str(psm), "tsv"]
    return parse_tsv(_run(command, buffer.getvalue(), timeout=timeout).decode("utf-8", "replace"))


def parse_tsv(output: str) -> list[Word]:
    """Words from Tesseract's TSV output (level 5 rows with text)."""
    words: list[Word] = []
    for row in output.splitlines()[1:]:
        cells = row.split("\t")
        if len(cells) != _TSV_FIELDS or cells[0] != "5":
            continue
        text = cells[11].strip()
        try:
            left, top, width, height = (int(cell) for cell in cells[6:10])
            confidence = float(cells[10])
            block, paragraph, line = int(cells[2]), int(cells[3]), int(cells[4])
        except ValueError:
            continue
        if not text or width < 0 or height < 0:
            continue
        words.append(
            Word(
                text,
                BBox(left, top, left + width, top + height),
                confidence,
                block,
                paragraph,
                line,
            )
        )
    return words


def _run(command: list[str], data: bytes, *, timeout: float) -> bytes:
    from pdf_probe.sandbox import BoundedReader, send

    environment = {"OMP_THREAD_LIMIT": "1", "PATH": os.environ.get("PATH", "")}
    for name in ("TESSDATA_PREFIX", "SYSTEMROOT", "LANG"):
        if name in os.environ:
            environment[name] = os.environ[name]
    try:
        process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=environment,
            # Its own process group, so a stop reaches what a wrapper
            # script started (see `_stop`).
            start_new_session=sys.platform != "win32",
        )
    except OSError as exc:
        raise OcrError(f"couldn't start Tesseract ({exc.strerror or exc})") from exc
    assert process.stdin is not None and process.stdout is not None
    reader = BoundedReader(process.stdout, MAX_OUTPUT_BYTES, on_overflow=lambda: _stop(process))
    writer = threading.Thread(target=send, args=(process.stdin, data), daemon=True)
    reader.start()
    writer.start()
    try:
        process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        _stop(process)
        process.wait()
        _drain(reader, process)
        raise OcrError(f"Tesseract took longer than {timeout:g} s") from None
    _drain(reader, process)
    if reader.overflowed:
        raise OcrError("Tesseract sent back more output than allowed")
    if process.returncode != 0:
        raise OcrError(f"Tesseract stopped with exit code {process.returncode}")
    return reader.data


def _stop(process: subprocess.Popen[bytes]) -> None:
    """Kill Tesseract and whatever it started. `PDF_PROBE_TESSERACT` may name
    a wrapper script (on Windows a `.cmd` file is one, run by `cmd.exe`):
    killing only the wrapper leaves the real program holding the output
    pipe, and reading it would never end. On Windows the tree is found
    from the wrapper, so this must run while it is alive."""
    if sys.platform == "win32":
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(process.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=STOP_TIMEOUT,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            pass
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except OSError:
            pass
    try:
        process.kill()
    except OSError:
        pass


def _drain(reader: threading.Thread, process: subprocess.Popen[bytes]) -> None:
    """Wait for the output to end, never without bound: a process left over
    after a stop could keep the pipe open."""
    reader.join(STOP_TIMEOUT)
    if reader.is_alive():
        _stop(process)
        reader.join(STOP_TIMEOUT)
    if reader.is_alive():
        raise OcrError("Tesseract left a process running that kept its output open")


@dataclass
class Budget:
    """Seconds and calls of OCR one document may use."""

    seconds: float = 30.0
    calls: int = 60
    used_seconds: float = 0.0
    used_calls: int = 0

    def allows(self) -> bool:
        return self.used_seconds < self.seconds and self.used_calls < self.calls


ToPage = Callable[[float, float], tuple[float, float]]
Render = Callable[[int, BBox | None, float], tuple[Image.Image, ToPage]]
"""Render (page number, region in page space or None for the whole
CropBox, pixels per point) -> (image, image pixel to page space)."""


@dataclass
class Reader:
    """OCR of page regions for one document, within a budget, recording
    what couldn't be read as analysis gaps (once per reason)."""

    engine: Engine
    render: Render
    budget: Budget = field(default_factory=Budget)
    clock: Callable[[], float] = time.perf_counter
    gaps: list[AnalysisGap] = field(default_factory=list)

    def read(self, page: int, region: BBox | None, *, psm: int = PSM_LINE) -> list[Word] | None:
        """Words in `region` of `page` (None: the whole page), with boxes in
        page space; None if the region couldn't be read (a gap says why)."""
        if not self.budget.allows():
            self._gap("the OCR budget for this document was used up; later checks were skipped")
            return None
        start = self.clock()
        try:
            image, to_page = self.render(page, region, DPI / 72)
            words = recognise(self.engine, image, psm=psm)
        except OcrError as exc:
            self._gap(f"OCR failed: {exc}")
            return None
        except Exception as exc:
            self._gap(f"OCR failed: {type(exc).__name__}")
            return None
        finally:
            self.budget.used_calls += 1
            self.budget.used_seconds += self.clock() - start
        return [_placed(word, to_page) for word in words]

    def _gap(self, reason: str) -> None:
        if not any(gap.reason == reason for gap in self.gaps):
            self.gaps.append(AnalysisGap("ocr", reason))


def _placed(word: Word, to_page: ToPage) -> Word:
    """`word` with its box converted from image pixels to page space."""
    corners = [
        to_page(x, y) for x in (word.box.x0, word.box.x1) for y in (word.box.y0, word.box.y1)
    ]
    xs, ys = [c[0] for c in corners], [c[1] for c in corners]
    box = BBox(round(min(xs), 3), round(min(ys), 3), round(max(xs), 3), round(max(ys), 3))
    return Word(word.text, box, word.confidence, word.block, word.paragraph, word.line)


INSTALL_HINT = "install Tesseract to run it (see pdf-probe doctor)"


@dataclass
class Access:
    """OCR as the detectors and the content see it: the reader, looked up
    the first time a check asks for it, and the gaps for checks that
    wanted OCR and couldn't have it."""

    mode: str = "off"
    render: Callable[[], Render] | None = None
    """Makes the page renderer; called once, when Tesseract is found."""
    gaps: list[AnalysisGap] = field(default_factory=list)
    budget: Budget = field(default_factory=Budget)
    _reader: Reader | None = None
    _missing: str | None = None

    @property
    def available(self) -> bool:
        return self._get() is not None

    def read(
        self, page: int, region: BBox | None, *, purpose: str, psm: int = PSM_LINE
    ) -> list[Word] | None:
        """Words in the region, or None (with a gap naming `purpose`) when
        OCR is off, missing or fails."""
        reader = self._get()
        if reader is None:
            self.unavailable(purpose)
            return None
        return reader.read(page, region, psm=psm)

    def unavailable(self, purpose: str) -> None:
        """Record that `purpose` needed OCR it couldn't have (not when off)."""
        if self.mode == "off" or self._get() is not None:
            return
        reason = f"{purpose} needs OCR, which isn't available: {self._missing}"
        if not any(gap.reason == reason for gap in self.gaps):
            self.gaps.append(AnalysisGap("ocr", reason))

    def all_gaps(self) -> list[AnalysisGap]:
        return self.gaps + (self._reader.gaps if self._reader is not None else [])

    def _get(self) -> Reader | None:
        if self._reader is not None or self._missing is not None or self.mode == "off":
            return self._reader
        engine = find_cached()
        if engine is None:
            self._missing = f"Tesseract isn't installed; {INSTALL_HINT}"
        elif not engine.has("eng"):
            self._missing = "Tesseract has no English language data (eng)"
        elif self.render is None:
            self._missing = "no page renderer"
        else:
            self._reader = Reader(engine, self.render(), self.budget)
        return self._reader


READING_BUDGET = Budget(seconds=90.0, calls=300)
"""When pages are read into the content (about 2 s a page)."""
PLACES_BUDGET = Budget(seconds=30.0, calls=40)
"""In `auto`: reading the places pdf-probe would otherwise mark as not read
(drawn text, handwriting, annotation drawings, picture pages; D-054)."""


def access(mode: str, render: Callable[[], Render], budget: Budget | None = None) -> Access:
    """OCR for one document in `mode`; `render` makes the page renderer
    (only called when a check needs OCR and Tesseract is there). With
    `on`, Tesseract is looked up at once, so a missing one is a gap even
    when no check needs it."""
    if mode not in MODES:
        raise ValueError(f"unknown OCR mode {mode!r}; choose one of {', '.join(MODES)}")
    result = Access(mode, render, budget=replace(budget) if budget else Budget())
    if mode == "on" and not result.available:
        result.gaps.append(AnalysisGap("ocr", f"OCR was asked for but {result._missing}"))
    return result


_FOUND: dict[str, Engine | None] = {}


def find_cached() -> Engine | None:
    """`find()`, once per process for each value of the environment variable."""
    key = os.environ.get(ENV_VAR, "")
    if key not in _FOUND:
        _FOUND[key] = find()
    return _FOUND[key]
