"""Unit tests for atomic output writes and the CLI's terminal-safe logging."""

from __future__ import annotations

import logging
import os
import stat
import sys
from io import StringIO
from pathlib import Path

import pytest

from pdf_probe import log
from pdf_probe.io import write_atomic

pytestmark = pytest.mark.unit


def test_writes_content_and_returns_the_path(tmp_path: Path) -> None:
    path = tmp_path / "out.md"
    assert write_atomic(path, "hello") == path
    assert path.read_text(encoding="utf-8") == "hello"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits")
def test_a_new_file_gets_the_umask_mode_not_owner_only(tmp_path: Path) -> None:
    previous = os.umask(0o022)
    try:
        path = write_atomic(tmp_path / "out.md", "x")
    finally:
        os.umask(previous)
    assert stat.S_IMODE(path.stat().st_mode) == 0o644


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits")
def test_an_existing_file_keeps_its_mode(tmp_path: Path) -> None:
    path = tmp_path / "out.md"
    path.write_text("old", encoding="utf-8")
    path.chmod(0o640)
    write_atomic(path, "new")
    assert path.read_text(encoding="utf-8") == "new"
    assert stat.S_IMODE(path.stat().st_mode) == 0o640


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need privileges on Windows")
def test_a_symlinked_output_is_written_through(tmp_path: Path) -> None:
    target = tmp_path / "real" / "report.md"
    target.parent.mkdir()
    target.write_text("old", encoding="utf-8")
    link = tmp_path / "report.md"
    link.symlink_to(target)
    write_atomic(link, "new")
    assert link.is_symlink() and target.read_text(encoding="utf-8") == "new"
    assert sorted(p.name for p in target.parent.iterdir()) == ["report.md"]


def test_line_endings_match_a_plain_text_write(tmp_path: Path) -> None:
    content = "line one\nline two\n"
    plain = tmp_path / "plain.md"
    plain.write_text(content, encoding="utf-8")
    assert write_atomic(tmp_path / "saved.md", content).read_bytes() == plain.read_bytes()


def test_the_process_umask_is_never_changed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def forbidden(mask: int) -> int:
        raise AssertionError("os.umask must not be called: it races with other threads")

    monkeypatch.setattr(os, "umask", forbidden)
    write_atomic(tmp_path / "out.md", "x")


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0, reason="POSIX, non-root")
def test_a_read_only_target_is_refused_like_a_plain_write(tmp_path: Path) -> None:
    path = tmp_path / "out.md"
    path.write_text("keep me", encoding="utf-8")
    path.chmod(0o444)
    with pytest.raises(PermissionError):
        write_atomic(path, "new")
    assert path.read_text(encoding="utf-8") == "keep me"


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need privileges on Windows")
def test_a_symlink_loop_is_an_os_error(tmp_path: Path) -> None:
    (tmp_path / "a").symlink_to(tmp_path / "b")
    (tmp_path / "b").symlink_to(tmp_path / "a")
    with pytest.raises(OSError):
        write_atomic(tmp_path / "a", "x")


def test_a_failed_write_leaves_no_partial_file_and_keeps_the_old_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "report.md"
    path.write_text("previous", encoding="utf-8")

    def fail_replace(src: object, dst: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr("pdf_probe.io.os.replace", fail_replace)
    with pytest.raises(OSError):
        write_atomic(path, "new")
    assert path.read_text(encoding="utf-8") == "previous"
    assert [p.name for p in tmp_path.iterdir()] == ["report.md"]


def test_log_lines_stay_on_one_line_but_tracebacks_keep_theirs() -> None:
    stream = StringIO()
    log.configure(logging.DEBUG, stream=stream)
    logger = logging.getLogger("pdf_probe.test")
    try:
        try:
            raise ValueError("boom\x1b[2J")
        except ValueError:
            logger.error("name\nfake line\x1b[31m", exc_info=True)
    finally:
        logging.getLogger("pdf_probe").handlers.clear()
    lines = stream.getvalue().splitlines()
    assert lines[0] == "[ERROR] pdf_probe.test: name�fake line�[31m"
    assert lines[1] == "Traceback (most recent call last):"
    assert lines[-1] == "ValueError: boom�[2J"


def test_a_traceback_another_handler_formatted_first_is_still_sanitised() -> None:
    stream = StringIO()
    record = logging.LogRecord("pdf_probe.x", logging.ERROR, __file__, 1, "msg", (), None)
    try:
        raise ValueError("boom\x1b[2J")
    except ValueError:
        record.exc_info = sys.exc_info()
    logging.Formatter().format(record)  # caches an unsanitised record.exc_text
    log.configure(stream=stream)
    try:
        logging.getLogger("pdf_probe.x").handle(record)
    finally:
        logging.getLogger("pdf_probe").handlers.clear()
    assert "\x1b" not in stream.getvalue()


def test_configuring_twice_keeps_one_handler_and_leaves_pypdf_alone() -> None:
    pypdf = logging.getLogger("pypdf")
    before = (list(pypdf.handlers), pypdf.level, pypdf.propagate)
    try:
        log.configure(stream=StringIO())
        log.configure(stream=StringIO())
        owned = [
            h for h in logging.getLogger("pdf_probe").handlers if getattr(h, log._OWNED, False)
        ]
        assert len(owned) == 1
        assert (list(pypdf.handlers), pypdf.level, pypdf.propagate) == before
    finally:
        logging.getLogger("pdf_probe").handlers.clear()


def test_dev_null_is_written_directly() -> None:
    assert write_atomic(Path(os.devnull), "discarded") == Path(os.devnull)


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="FIFOs are POSIX only")
def test_a_fifo_is_written_directly(tmp_path: Path) -> None:
    import threading

    fifo = tmp_path / "pipe"
    os.mkfifo(fifo)
    received: list[str] = []
    reader = threading.Thread(
        target=lambda: received.append(fifo.read_text(encoding="utf-8")), daemon=True
    )
    reader.start()
    write_atomic(fifo, "through the pipe")
    reader.join(timeout=5)
    assert received == ["through the pipe"]
    assert stat.S_ISFIFO(fifo.stat().st_mode)  # not replaced by a regular file
