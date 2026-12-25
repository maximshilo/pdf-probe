"""`pdf-probe doctor`: what this installation can do, in one place.

It reports pdf-probe's and Python's versions, the PDF libraries, whether
a scan works end to end (a tiny PDF made here, scanned in the isolated
child process like any other), what the isolation enforces on this
platform, and which optional parts are installed. Parts that don't exist
yet are listed as such, so a missing feature isn't mistaken for a broken
install.
"""

from __future__ import annotations

import os
import platform
import sys
import tempfile
import time
from dataclasses import asdict, dataclass
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

OK, MISSING, UNSUPPORTED, FAILED, PLANNED = (
    "ok",
    "missing",
    "not supported here",
    "failed",
    "planned",
)


@dataclass(frozen=True)
class Check:
    name: str
    status: str
    detail: str = ""
    hint: str = ""


def checks() -> list[Check]:
    from pdf_probe import __version__

    found = [
        Check("pdf-probe", OK, __version__),
        Check("python", OK, f"{platform.python_version()} ({sys.executable})"),
        Check("platform", OK, platform.platform()),
    ]
    for name in ("pypdf", "pypdfium2", "pillow"):
        found.append(_package(name, required=True))
    found.append(_self_test())
    found.append(
        Check(
            "memory limit",
            OK if sys.platform.startswith("linux") else UNSUPPORTED,
            (
                "the analysis process is limited to 2 GiB"
                if sys.platform.startswith("linux")
                else "only Linux enforces a per-process memory limit; timeouts and size and page "
                "limits apply everywhere"
            ),
        )
    )
    mcp = _package("mcp", required=False)
    found.append(
        Check(
            "mcp server",
            mcp.status,
            mcp.detail,
            "" if mcp.status == OK else 'pip install "pdf-probe[mcp]"',
        )
    )
    found += [
        _ocr(),
        Check("ml signals", PLANNED, "optional model signals are planned, not in this version"),
    ]
    return found


# Parts whose absence leaves pdf-probe working (they are listed, not failed).
OPTIONAL = frozenset({"mcp server", "ocr"})
OCR_INSTALL = (
    "install Tesseract: brew install tesseract (macOS), apt install tesseract-ocr "
    "(Debian, Ubuntu), choco install tesseract (Windows); or set PDF_PROBE_TESSERACT"
)


def _ocr() -> Check:
    from pdf_probe import ocr

    engine = ocr.find()
    named = os.environ.get(ocr.ENV_VAR)
    if engine is None and named:
        return Check(
            "ocr",
            MISSING,
            f"{ocr.ENV_VAR} names {named}, which isn't a working Tesseract",
            f"point {ocr.ENV_VAR} at the tesseract program, or unset it",
        )
    if engine is None:
        return Check(
            "ocr",
            MISSING,
            "Tesseract not found: invisible text layers and remapped fonts aren't checked, "
            "and pages that are only images of text give no Markdown",
            OCR_INSTALL,
        )
    if not engine.has("eng"):
        return Check(
            "ocr",
            MISSING,
            f"Tesseract {engine.version} ({engine.path}) has no English data (eng)",
            "install the English language data (tesseract-ocr-eng)",
        )
    return Check("ocr", OK, f"Tesseract {engine.version} ({engine.path})")


def healthy(results: list[Check]) -> bool:
    """Whether the core works: every required check is ok."""
    return all(c.status not in (FAILED, MISSING) for c in results if c.name not in OPTIONAL)


def _package(name: str, *, required: bool) -> Check:
    try:
        detail = version(name)
    except PackageNotFoundError:
        status = MISSING
        return Check(name, status, "not installed", f"pip install {name}" if required else "")
    if name == "pypdfium2":
        try:
            import pypdfium2

            detail += f" (pdfium {pypdfium2.PDFIUM_INFO.version})"
        except Exception:  # an older pypdfium2 without the build info
            pass
    return Check(name, OK, detail)


def _self_test() -> Check:
    from pdf_probe.api import scan
    from pdf_probe.model import Tier

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "doctor.pdf"
        path.write_bytes(tiny_pdf("pdf-probe doctor"))
        start = time.perf_counter()
        result = scan(path, content=True)
        seconds = time.perf_counter() - start
    if (
        result.verdict.tier is Tier.CLEAN
        and result.content
        and "pdf-probe doctor" in result.content
    ):
        return Check(
            "self-test", OK, f"scanned a one-page PDF in its own process in {seconds:.2f} s"
        )
    reason = result.error or f"unexpected verdict {result.verdict.tier.value}"
    return Check("self-test", FAILED, reason, "run with --verbose and report it as a bug")


def tiny_pdf(text: str) -> bytes:
    """A minimal one-page PDF showing `text` (ASCII) in Helvetica."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        xref,
    )
    return bytes(out)


def as_text(results: list[Check]) -> str:
    width = max(len(c.name) for c in results)
    lines = []
    for check in results:
        line = f"{check.status:<18} {check.name:<{width}}  {check.detail}"
        if check.hint:
            line += f"  ({check.hint})"
        lines.append(line.rstrip())
    return "\n".join(lines) + "\n"


def as_json(results: list[Check]) -> list[dict[str, str]]:
    return [asdict(check) for check in results]
