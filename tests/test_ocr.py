"""The OCR engine (D-034): finding Tesseract, running it safely, failing into gaps.

Most tests use a fake `tesseract` (a small Python program behind a shell or
batch wrapper, named by PDF_PROBE_TESSERACT) so they are deterministic and
run where Tesseract isn't installed; one test uses the real program when
it is.
"""

from __future__ import annotations

import os
import shutil
import sys
import threading
import time
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

from pdf_probe import Tier, ocr, scan
from pdf_probe.model import BBox
from pdf_probe.render import PageImages
from tests.pdfs import text, write_pdf

pytestmark = pytest.mark.integration

_HEADER = (
    "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
)

READS = f"""
sys.stdin.buffer.read()
print({_HEADER!r})
print("5\\t1\\t1\\t1\\t1\\t1\\t10\\t20\\t100\\t30\\t95.5\\tHello")
print("5\\t1\\t1\\t1\\t1\\t2\\t120\\t20\\t80\\t30\\t91.0\\tworld")
"""
HANGS = "import time\ntime.sleep(60)"
CRASHES = "sys.stdin.buffer.read()\nsys.exit(3)"
FLOODS = "while True:\n    sys.stdout.write('x' * 65536)"


def fake_tesseract(folder: Path, behaviour: str, *, replace_shell: bool = True) -> Path:
    """A fake `tesseract`: answers --version and --list-langs, and runs
    `behaviour` (Python) for an OCR call. On Windows it is a `.cmd` file, so
    `cmd.exe` runs Python as a child; elsewhere a shell script that `exec`s
    Python, unless `replace_shell` is False (the Windows shape)."""
    program = folder / "fake_tesseract.py"
    program.write_text(
        "import sys\n"
        "if '--version' in sys.argv:\n    print('tesseract 5.0.0-fake'); sys.exit(0)\n"
        "if '--list-langs' in sys.argv:\n"
        "    print('List of available languages (2):'); print('eng'); print('osd'); sys.exit(0)\n"
        + behaviour
        + "\n",
        encoding="utf-8",
    )
    if sys.platform == "win32":
        wrapper = folder / "tesseract.cmd"
        wrapper.write_text(f'@"{sys.executable}" "{program}" %*\n', encoding="utf-8")
    else:
        wrapper = folder / "tesseract"
        run = "exec " if replace_shell else ""
        wrapper.write_text(
            f'#!/bin/sh\n{run}"{sys.executable}" "{program}" "$@"\n', encoding="utf-8"
        )
        wrapper.chmod(0o755)
    return wrapper


@pytest.fixture
def fake(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    def install(behaviour: str) -> ocr.Engine:
        folder = tmp_path / f"bin-{abs(hash(behaviour))}"
        folder.mkdir(exist_ok=True)
        monkeypatch.setenv(ocr.ENV_VAR, str(fake_tesseract(folder, behaviour)))
        engine = ocr.find()
        assert engine is not None
        return engine

    return install


def _image() -> Image.Image:
    return Image.new("L", (300, 60), 255)


def test_find_reads_the_version_and_languages(fake) -> None:  # type: ignore[no-untyped-def]
    engine = fake(READS)
    assert engine.version == "5.0.0-fake" and engine.has("eng") and not engine.has("deu")


def test_a_missing_program_is_none(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv(ocr.ENV_VAR, str(tmp_path / "no-such-tesseract"))
    assert ocr.find() is None


def test_words_come_back_from_the_tsv(fake) -> None:  # type: ignore[no-untyped-def]
    words = ocr.recognise(fake(READS), _image())
    assert [(w.text, w.confidence) for w in words] == [("Hello", 95.5), ("world", 91.0)]
    assert words[0].box == BBox(10, 20, 110, 50)


def test_malformed_rows_are_skipped() -> None:
    rows = [
        _HEADER,
        "5\t1\t1\t1\t1\t1\tx\t2\t3\t4\t50\tbad",
        "4\t1\t1\t1\t1\t0\t0\t0\t9\t9\t-1\t",
        "5\t1\t1\t1\t1\t2\t1\t2\t3\t4\t80\tgood",
        "too\tfew\tcells",
    ]
    assert [w.text for w in ocr.parse_tsv("\n".join(rows))] == ["good"]


@pytest.mark.parametrize(
    ("behaviour", "message"),
    [
        (HANGS, "took longer than"),
        (CRASHES, "exit code 3"),
        (FLOODS, "more output than allowed"),
    ],
)
def test_failures_are_one_line_errors(fake, behaviour: str, message: str) -> None:  # type: ignore[no-untyped-def]
    engine = fake(behaviour)
    start = time.perf_counter()
    with pytest.raises(ocr.OcrError, match=message):
        ocr.recognise(engine, _image(), timeout=3)
    assert time.perf_counter() - start < 30


def test_an_oversized_region_is_refused(fake) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(ocr.OcrError, match="too large"):
        ocr.recognise(fake(READS), Image.new("L", (5000, 5000), 255))


def test_the_reader_places_words_on_the_page_and_keeps_to_its_budget(
    fake, tmp_path: Path  # type: ignore[no-untyped-def]
) -> None:
    pdf = write_pdf(tmp_path / "page.pdf", lambda b, p: p.add(text("Hello world", y=700)))
    images = PageImages(pdf)
    try:
        reader = ocr.Reader(fake(READS), images, budget=ocr.Budget(calls=1))
        words = reader.read(1, BBox(60, 680, 360, 720))
        assert words is not None and words[0].text == "Hello"
        # Pixels at 300 dpi from the region's top-left corner, back in points.
        assert words[0].box.x0 == pytest.approx(60 + 10 * 72 / 300, abs=0.5)
        assert words[0].box.y1 == pytest.approx(720 - 20 * 72 / 300, abs=0.5)
        assert reader.read(1, None) is None
        assert [gap.reason for gap in reader.gaps] == [
            "the OCR budget for this document was used up; later checks were skipped"
        ]
    finally:
        images.close()


def test_access_records_why_a_check_had_no_ocr(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ocr.ENV_VAR, "/no/such/tesseract")
    auto = ocr.access("auto", lambda: pytest.fail("no renderer without Tesseract"))
    assert auto.gaps == [] and not auto.available
    assert auto.read(1, None, purpose="Checking the OCR layer on page 1") is None
    (gap,) = auto.all_gaps()
    assert gap.reason.startswith("Checking the OCR layer on page 1 needs OCR")
    on = ocr.access("on", lambda: pytest.fail("no renderer without Tesseract"))
    assert [g.reason for g in on.gaps] == [
        "OCR was asked for but Tesseract isn't installed; install Tesseract to run it "
        "(see pdf-probe doctor)"
    ]
    off = ocr.access("off", lambda: pytest.fail("no renderer when off"))
    off.unavailable("anything")
    assert off.all_gaps() == []


@pytest.mark.e2e
def test_scan_with_ocr_on_and_no_tesseract_lists_a_gap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(ocr.ENV_VAR, str(tmp_path / "missing"))
    pdf = write_pdf(tmp_path / "plain.pdf", lambda b, p: p.add(text("An ordinary sentence.")))
    result = scan(pdf, ocr="on")
    assert result.verdict.tier is Tier.CLEAN
    assert any(gap.step == "ocr" for gap in result.gaps)
    assert not scan(pdf).gaps and not scan(pdf, ocr="off").gaps
    with pytest.raises(ValueError, match="unknown OCR mode"):
        scan(pdf, ocr="sometimes")


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract isn't installed")
def test_the_real_tesseract_reads_a_rendered_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(ocr.ENV_VAR, raising=False)
    engine = ocr.find()
    assert engine is not None and engine.has("eng")
    image = Image.new("L", (900, 80), 255)
    ImageDraw.Draw(image).text(
        (10, 20), "Quarterly invoice approved", fill=0, font=ImageFont.load_default(size=36)
    )
    words = [w.text for w in ocr.recognise(engine, image)]
    assert words == ["Quarterly", "invoice", "approved"]
    assert os.environ.get(ocr.ENV_VAR) is None


def test_doctor_reports_tesseract(fake, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    from pdf_probe import doctor

    fake(READS)
    (found,) = [c for c in doctor.checks() if c.name == "ocr"]
    assert found.status == doctor.OK and "5.0.0-fake" in found.detail
    monkeypatch.setenv(ocr.ENV_VAR, "/no/such/tesseract")
    (missing,) = [c for c in doctor.checks() if c.name == "ocr"]
    assert missing.status == doctor.MISSING and ocr.ENV_VAR in missing.detail
    assert doctor.healthy(doctor.checks())


def test_tesseract_gets_only_the_environment_it_needs(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, str] = {}

    class Process:
        stdin = None
        stdout = None
        returncode = 0

        def __init__(self, command: list[str], **kwargs: object) -> None:
            seen.update(kwargs["env"])  # type: ignore[arg-type]
            raise OSError("not started")

    monkeypatch.setenv("TESSDATA_PREFIX", "/opt/tessdata")
    monkeypatch.setenv("SECRET_TOKEN", "do-not-pass")
    monkeypatch.setattr(ocr.subprocess, "Popen", Process)
    with pytest.raises(ocr.OcrError):
        ocr._run(["tesseract", "--version"], b"", timeout=1)
    assert seen["TESSDATA_PREFIX"] == "/opt/tessdata"
    assert seen["OMP_THREAD_LIMIT"] == "1" and "PATH" in seen
    assert "SECRET_TOKEN" not in seen
    assert set(seen) <= {"OMP_THREAD_LIMIT", "PATH", "TESSDATA_PREFIX", "SYSTEMROOT", "LANG"}


@pytest.mark.parametrize(
    ("behaviour", "message"), [(HANGS, "took longer than"), (FLOODS, "more output")]
)
def test_a_wrapper_whose_child_outlives_it_is_stopped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, behaviour: str, message: str
) -> None:
    # The wrapper starts Tesseract as a child instead of becoming it (a
    # Windows .cmd always does): stopping only the wrapper would leave the
    # child holding the output pipe, and reading it would never end.
    monkeypatch.setenv(ocr.ENV_VAR, str(fake_tesseract(tmp_path, behaviour, replace_shell=False)))
    engine = ocr.find()
    assert engine is not None
    outcome: list[BaseException] = []

    def read() -> None:
        try:
            ocr.recognise(engine, Image.new("L", (40, 20), 255), timeout=2)
        except BaseException as exc:  # noqa: BLE001 - reported to the test thread
            outcome.append(exc)

    worker = threading.Thread(target=read, daemon=True)
    started = time.monotonic()
    worker.start()
    worker.join(30)
    assert not worker.is_alive(), "reading Tesseract's output never ended"
    assert time.monotonic() - started < 20
    assert outcome and isinstance(outcome[0], ocr.OcrError) and message in str(outcome[0])
