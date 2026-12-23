"""Unit tests for the shared infrastructure: Logger, ErrorHandler, ArtifactManager,
ExternalTool, and Pipeline orchestration (against stub stages)."""

from __future__ import annotations

import logging
import os
import stat
import sys
import time
from collections.abc import Callable, Iterator
from io import StringIO

import pytest

from pdf_probe.artifacts import ArtifactManager
from pdf_probe.errors import ErrorHandler, PdfProbeError, StageExecutionError
from pdf_probe.logging_ import Logger, LogLevel
from pdf_probe.pipeline.data import AnalysisGap, PipelineData
from pdf_probe.pipeline.pipeline import Pipeline
from pdf_probe.pipeline.stage import Stage
from pdf_probe.progress import LoggingProgressReporter, ProgressBarReporter, ProgressReporter
from pdf_probe.tools import ExternalTool

pytestmark = pytest.mark.unit


class _CapturingHandler(logging.Handler):
    """Collects emitted records for direct inspection.

    Not `caplog`: `Logger.configure()` sets `propagate = False` on the
    `pdf_probe` logger (so pdf-probe doesn't double-log through a host
    application's root logger), which also means pytest's root-attached
    `caplog` handler never sees these records. Attaching our own handler
    directly to the `pdf_probe` logger sidesteps that entirely.
    """

    def __init__(self) -> None:
        super().__init__()
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


@pytest.fixture
def capture_logs() -> Iterator[Callable[[], _CapturingHandler]]:
    """Attach a capturing handler to the `pdf_probe` logger on demand.

    A factory rather than a plain fixture because `Logger.configure()` (run
    by `ExecutionContext.create`) clears the logger's handlers: tests must
    attach the handler *after* building their context.
    """
    logger = logging.getLogger("pdf_probe")
    handlers: list[_CapturingHandler] = []

    def attach() -> _CapturingHandler:
        handler = _CapturingHandler()
        logger.addHandler(handler)
        handlers.append(handler)
        return handler

    yield attach
    for handler in handlers:
        logger.removeHandler(handler)


@pytest.fixture
def debug_logging() -> Iterator[None]:
    Logger.configure(LogLevel.DEBUG)
    yield
    Logger.configure(LogLevel.INFO)


class TestLogger:
    def test_get_nests_under_shared_root(self):
        logger = Logger.get("Widget")
        assert logger._logger.name == "pdf_probe.Widget"

    @pytest.fixture
    def unconfigured_logging(self, monkeypatch):
        """Call to simulate a process where nobody configured logging, like the CLI.

        A callable, because pytest attaches its capture handler to the root
        logger when the test body starts, after fixtures have run.
        """

        def reset():
            monkeypatch.setattr(logging.getLogger(), "handlers", [])
            pypdf = logging.getLogger("pypdf")
            monkeypatch.setattr(pypdf, "handlers", [])
            monkeypatch.setattr(pypdf, "propagate", True)
            monkeypatch.setattr(pypdf, "level", logging.NOTSET)
            logging.Logger.manager._clear_cache()

        yield reset
        logging.Logger.manager._clear_cache()

    def test_pypdf_warnings_are_hidden_unless_verbose(self, unconfigured_logging):
        unconfigured_logging()
        Logger.configure(LogLevel.INFO)
        assert not logging.getLogger("pypdf").isEnabledFor(logging.WARNING)
        assert logging.getLogger("pypdf").isEnabledFor(logging.ERROR)
        Logger.configure(LogLevel.DEBUG)
        assert logging.getLogger("pypdf").isEnabledFor(logging.WARNING)
        Logger.configure(LogLevel.INFO)

    def test_host_pypdf_logging_is_left_alone(self, unconfigured_logging):
        unconfigured_logging()
        pypdf = logging.getLogger("pypdf")
        host_handler = logging.NullHandler()
        pypdf.addHandler(host_handler)
        pypdf.setLevel(logging.WARNING)

        Logger.configure(LogLevel.INFO)

        assert pypdf.handlers == [host_handler]
        assert pypdf.level == logging.WARNING
        assert pypdf.propagate

    def test_root_logging_config_means_pypdf_is_left_alone(self, unconfigured_logging):
        unconfigured_logging()
        root_handler = logging.NullHandler()
        logging.getLogger().addHandler(root_handler)

        Logger.configure(LogLevel.INFO)

        assert logging.getLogger("pypdf").handlers == []
        assert logging.getLogger("pypdf").propagate

    def test_reconfiguring_replaces_its_own_pypdf_handler(self, unconfigured_logging):
        unconfigured_logging()
        Logger.configure(LogLevel.INFO)
        Logger.configure(LogLevel.DEBUG)

        handlers = logging.getLogger("pypdf").handlers
        assert len(handlers) == 1
        assert logging.getLogger("pypdf").isEnabledFor(logging.WARNING)
        Logger.configure(LogLevel.INFO)

    def test_logging_configured_later_gets_pypdf_back_as_it_was(self, unconfigured_logging):
        unconfigured_logging()
        pypdf = logging.getLogger("pypdf")
        pypdf.setLevel(logging.CRITICAL)  # the host silenced pypdf before configuring handlers
        Logger.configure(LogLevel.INFO)  # first run: pdf-probe quiets pypdf
        logging.getLogger().addHandler(logging.NullHandler())  # then the host configures logging

        Logger.configure(LogLevel.INFO)

        assert pypdf.handlers == []
        assert pypdf.propagate and pypdf.level == logging.CRITICAL

    def test_log_messages_stay_on_one_line_but_tracebacks_keep_theirs(self):
        stream = StringIO()
        Logger.configure(LogLevel.DEBUG, stream=stream)
        logger = logging.getLogger("pdf_probe.test")
        try:
            raise ValueError("boom\x1b[2J")
        except ValueError:
            logger.error("name\nfake line\x1b[31m", exc_info=True)
        Logger.configure(LogLevel.INFO)

        lines = stream.getvalue().splitlines()
        assert lines[0] == "[ERROR] pdf_probe.test: name\ufffdfake line\ufffd[31m"
        assert lines[1] == "Traceback (most recent call last):"
        assert lines[-1] == "ValueError: boom\ufffd[2J"
        assert "\x1b" not in stream.getvalue()

    def test_configure_sets_root_level(self):
        Logger.configure(LogLevel.DEBUG)
        assert logging.getLogger("pdf_probe").level == logging.DEBUG
        Logger.configure(LogLevel.INFO)
        assert logging.getLogger("pdf_probe").level == logging.INFO


class TestErrorHandler:
    def test_handling_reraises_fatal_pdf_probe_error(self):
        handler = ErrorHandler(Logger.get("test"))
        with pytest.raises(PdfProbeError):
            with handler.handling("Component"):
                raise PdfProbeError("boom")

    def test_handling_wraps_unexpected_exceptions(self):
        handler = ErrorHandler(Logger.get("test"))
        with pytest.raises(StageExecutionError) as excinfo:
            with handler.handling("Component"):
                raise ValueError("kaboom")
        assert excinfo.value.component == "Component"
        assert isinstance(excinfo.value.cause, ValueError)

    def test_recoverable_error_is_suppressed(self):
        handler = ErrorHandler(Logger.get("test"))
        with handler.handling("Component", recoverable=True):
            raise ValueError("shrug")

    def test_attempt_returns_none_on_success(self):
        handler = ErrorHandler(Logger.get("test"))
        assert handler.attempt("Component", lambda: None) is None

    def test_attempt_returns_wrapped_unexpected_error_instead_of_raising(self):
        handler = ErrorHandler(Logger.get("test"))

        def boom():
            raise ValueError("kaboom")

        error = handler.attempt("Component", boom)

        assert isinstance(error, StageExecutionError)
        assert error.recoverable
        assert error.component == "Component"
        assert isinstance(error.cause, ValueError)

    def test_attempt_returns_pdf_probe_error_as_recoverable(self):
        handler = ErrorHandler(Logger.get("test"))

        def boom():
            raise PdfProbeError("bad")

        error = handler.attempt("Component", boom)

        assert error is not None and error.recoverable and str(error) == "bad"

    def test_component_defaults_to_handling_context(self):
        handler = ErrorHandler(Logger.get("test"))
        error = PdfProbeError("boom")
        with pytest.raises(PdfProbeError):
            with handler.handling("MyComponent"):
                raise error
        assert error.component == "MyComponent"


class TestArtifactManager:
    def test_save_writes_content_and_returns_path(self, tmp_path):
        manager = ArtifactManager(Logger.get("test"))
        path = tmp_path / "out.md"
        result = manager.save(path, "hello")
        assert result == path
        assert path.read_text(encoding="utf-8") == "hello"

    def test_save_report_delegates_to_save(self, tmp_path):
        manager = ArtifactManager(Logger.get("test"))
        path = tmp_path / "report.md"
        manager.save_report("content", path)
        assert path.read_text(encoding="utf-8") == "content"

    @pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits")
    def test_new_file_gets_the_umask_mode_not_owner_only(self, tmp_path):
        previous = os.umask(0o022)
        try:
            path = ArtifactManager(Logger.get("test")).save(tmp_path / "out.md", "x")
        finally:
            os.umask(previous)

        assert stat.S_IMODE(path.stat().st_mode) == 0o644

    @pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits")
    def test_existing_file_keeps_its_mode(self, tmp_path):
        path = tmp_path / "out.md"
        path.write_text("old", encoding="utf-8")
        path.chmod(0o640)

        ArtifactManager(Logger.get("test")).save(path, "new")

        assert path.read_text(encoding="utf-8") == "new"
        assert stat.S_IMODE(path.stat().st_mode) == 0o640

    @pytest.mark.skipif(sys.platform == "win32", reason="symlinks need privileges on Windows")
    def test_symlinked_output_is_written_through(self, tmp_path):
        target = tmp_path / "real" / "report.md"
        target.parent.mkdir()
        target.write_text("old", encoding="utf-8")
        link = tmp_path / "report.md"
        link.symlink_to(target)

        ArtifactManager(Logger.get("test")).save(link, "new")

        assert link.is_symlink()
        assert target.read_text(encoding="utf-8") == "new"
        assert sorted(p.name for p in target.parent.iterdir()) == ["report.md"]

    def test_line_endings_match_a_plain_text_write(self, tmp_path):
        content = "line one\nline two\n"
        plain = tmp_path / "plain.md"
        plain.write_text(content, encoding="utf-8")

        saved = ArtifactManager(Logger.get("test")).save(tmp_path / "saved.md", content)

        assert saved.read_bytes() == plain.read_bytes()

    def test_save_never_changes_the_process_umask(self, tmp_path, monkeypatch):
        def forbidden(mask):
            raise AssertionError("os.umask must not be called: it races with other threads")

        monkeypatch.setattr(os, "umask", forbidden)

        ArtifactManager(Logger.get("test")).save(tmp_path / "out.md", "x")

    @pytest.mark.skipif(
        sys.platform == "win32" or os.geteuid() == 0, reason="POSIX permissions, non-root"
    )
    def test_read_only_target_is_refused_like_a_plain_write(self, tmp_path):
        path = tmp_path / "out.md"
        path.write_text("keep me", encoding="utf-8")
        path.chmod(0o444)

        with pytest.raises(PermissionError):
            ArtifactManager(Logger.get("test")).save(path, "new")

        assert path.read_text(encoding="utf-8") == "keep me"

    @pytest.mark.skipif(sys.platform == "win32", reason="symlinks need privileges on Windows")
    def test_symlink_loop_is_an_os_error(self, tmp_path):
        (tmp_path / "a").symlink_to(tmp_path / "b")
        (tmp_path / "b").symlink_to(tmp_path / "a")

        with pytest.raises(OSError):
            ArtifactManager(Logger.get("test")).save(tmp_path / "a", "x")

    def test_failed_write_leaves_no_partial_file_and_keeps_the_old_one(self, tmp_path, monkeypatch):
        manager = ArtifactManager(Logger.get("test"))
        path = tmp_path / "report.md"
        path.write_text("previous report", encoding="utf-8")

        def fail_replace(src, dst):
            raise OSError(28, "No space left on device")

        monkeypatch.setattr("pdf_probe.artifacts.os.replace", fail_replace)
        with pytest.raises(OSError):
            manager.save(path, "new report")

        assert path.read_text(encoding="utf-8") == "previous report"
        assert [p.name for p in tmp_path.iterdir()] == ["report.md"]


class TestExternalTool:
    def test_unavailable_tool_reports_unavailable(self):
        tool = ExternalTool("definitely-not-a-real-binary-xyz", Logger.get("test"))
        result = tool.run("--version")
        assert not result.available
        assert not result.succeeded()

    def test_available_tool_runs(self):
        tool = ExternalTool("python3", Logger.get("test"))
        result = tool.run("--version")
        assert result.available
        assert result.succeeded()
        assert "Python" in result.stdout + result.stderr

    def test_password_args_uses_upw_flag_for_poppler_tools(self):
        assert ExternalTool("pdfinfo", Logger.get("test")).password_args("secret") == [
            "-upw",
            "secret",
        ]
        assert ExternalTool("pdftotext", Logger.get("test")).password_args("secret") == [
            "-upw",
            "secret",
        ]

    def test_password_args_uses_password_flag_for_qpdf(self):
        assert ExternalTool("qpdf", Logger.get("test")).password_args("secret") == [
            "--password=secret"
        ]

    def test_password_args_empty_when_no_password(self):
        assert ExternalTool("qpdf", Logger.get("test")).password_args("") == []

    def test_run_times_out_and_reports_failure_instead_of_hanging(self):
        tool = ExternalTool(sys.executable, Logger.get("test"))
        tool._TIMEOUT_SECONDS = 0.5

        start = time.monotonic()
        result = tool.run("-c", "import time; time.sleep(5)")
        elapsed = time.monotonic() - start

        assert result.available
        assert not result.succeeded()
        assert "Timed out" in result.stderr
        assert elapsed < 4.0

    def test_redact_masks_upw_password(self):
        command = ["pdfinfo", "-upw", "hunter2", "file.pdf"]
        assert ExternalTool._redact(command) == ["pdfinfo", "-upw", "***", "file.pdf"]

    def test_redact_masks_qpdf_password_flag(self):
        command = ["qpdf", "--password=hunter2", "--json", "file.pdf"]
        assert ExternalTool._redact(command) == ["qpdf", "--password=***", "--json", "file.pdf"]

    def test_redact_leaves_command_without_password_untouched(self):
        command = ["pdfinfo", "file.pdf"]
        assert ExternalTool._redact(command) == command

    def test_timeout_logs_a_warning_without_leaking_the_command(self, debug_logging, capture_logs):
        handler = capture_logs()
        tool = ExternalTool(sys.executable, Logger.get("test"))
        tool._TIMEOUT_SECONDS = 0.5

        tool.run("-c", "import time; time.sleep(5)", "-upw", "hunter2")

        warnings = [r for r in handler.records if r.levelno == logging.WARNING]
        assert len(warnings) == 1
        message = warnings[0].getMessage()
        assert "timed out" in message.lower()
        assert "hunter2" not in message

    def test_running_line_is_logged_with_password_redacted(self, debug_logging, capture_logs):
        handler = capture_logs()
        tool = ExternalTool(sys.executable, Logger.get("test"))

        tool.run("-upw", "hunter2", "--version")

        running_lines = [
            r.getMessage() for r in handler.records if r.getMessage().startswith("Running:")
        ]
        assert len(running_lines) == 1
        assert "hunter2" not in running_lines[0]
        assert "-upw ***" in running_lines[0]


class _RecordingStage(Stage):
    """A minimal stub stage used only to test `Pipeline` orchestration."""

    def __init__(self, context, stage_name, on_run=None, *, critical=True):
        super().__init__(context)
        self._stage_name = stage_name
        self._on_run = on_run
        self.critical = critical

    @property
    def name(self):
        return self._stage_name

    def get_stage_name(self) -> str:
        return self._stage_name

    def get_action_string(self) -> str:
        return self._stage_name

    def run(self, data: PipelineData) -> None:
        data.text_pages.append({"stage": self._stage_name})
        if self._on_run:
            self._on_run(data)


def _explode(data):
    raise ValueError("nope")


class TestPipeline:
    def test_failed_non_critical_stage_is_recorded_and_the_run_continues(
        self, make_context, tmp_path
    ):
        context = make_context(tmp_path / "x.pdf")
        data = PipelineData()
        stages = [
            _RecordingStage(context, "A"),
            _RecordingStage(context, "Optional", on_run=_explode, critical=False),
            _RecordingStage(context, "C"),
        ]

        Pipeline(stages, context).execute(data)

        assert [entry["stage"] for entry in data.text_pages] == ["A", "Optional", "C"]
        assert data.analysis_gaps == [
            AnalysisGap(stage="Optional", title="Optional", reason="ValueError: nope")
        ]
        assert data.failed("Optional")
        assert not data.failed("A")

    def test_failed_critical_stage_stops_the_run(self, make_context, tmp_path):
        context = make_context(tmp_path / "x.pdf")
        data = PipelineData()
        stages = [_RecordingStage(context, "Boom", on_run=_explode), _RecordingStage(context, "B")]

        with pytest.raises(StageExecutionError):
            Pipeline(stages, context).execute(data)

        assert [entry["stage"] for entry in data.text_pages] == ["Boom"]
        assert data.analysis_gaps == []

    def test_long_multiline_gap_reasons_are_shortened_to_one_line(self, make_context, tmp_path):
        context = make_context(tmp_path / "x.pdf")
        data = PipelineData()

        def verbose_failure(data):
            raise ValueError("line one\nline two " + "x" * 500)

        stage = _RecordingStage(context, "Optional", on_run=verbose_failure, critical=False)
        Pipeline([stage], context).execute(data)

        reason = data.analysis_gaps[0].reason
        assert "\n" not in reason
        assert len(reason) <= 200
        assert reason.startswith("ValueError: line one line two x")

    def test_progress_finishes_even_when_a_critical_stage_fails(self, make_context, tmp_path):
        context = make_context(tmp_path / "x.pdf")
        fake = _FakeProgressReporter()
        stages = [_RecordingStage(context, "Boom", on_run=_explode)]

        with pytest.raises(PdfProbeError):
            Pipeline(stages, context, progress=fake).execute(PipelineData())

        assert fake.calls[-1] == ("finish", 1)

    def test_summary_counts_failed_optional_stages(self, make_context, capture_logs, tmp_path):
        context = make_context(tmp_path / "x.pdf")
        handler = capture_logs()
        stages = [
            _RecordingStage(context, "A"),
            _RecordingStage(context, "Optional", on_run=_explode, critical=False),
        ]

        Pipeline(stages, context).execute(PipelineData())

        messages = [r.getMessage() for r in handler.records]
        assert any("Pipeline complete: 1/2 stages succeeded" in m for m in messages)
        assert any("optional stages failed: Optional" in m for m in messages)

    def test_stages_run_in_order(self, make_context, tmp_path):
        context = make_context(tmp_path / "x.pdf")
        data = PipelineData()
        stages = [_RecordingStage(context, "A"), _RecordingStage(context, "B")]
        Pipeline(stages, context).execute(data)
        assert [entry["stage"] for entry in data.text_pages] == ["A", "B"]

    def test_stage_error_propagates_as_pdf_probe_error(self, make_context, tmp_path):
        context = make_context(tmp_path / "x.pdf")

        def boom(data):
            raise ValueError("nope")

        stages = [_RecordingStage(context, "Boom", on_run=boom)]
        with pytest.raises(PdfProbeError):
            Pipeline(stages, context).execute(PipelineData())

    def test_verbose_mode_logs_stage_lines_at_debug_only(
        self, make_context, capture_logs, tmp_path
    ):
        context = make_context(tmp_path / "x.pdf", verbose=True)
        handler = capture_logs()
        stages = [_RecordingStage(context, "A"), _RecordingStage(context, "B")]
        Pipeline(stages, context).execute(PipelineData())

        info_messages = [r.getMessage() for r in handler.records if r.levelno == logging.INFO]
        debug_messages = [r.getMessage() for r in handler.records if r.levelno == logging.DEBUG]

        # Per-stage detail is DEBUG-only; INFO carries just the final summary.
        assert any("Pipeline complete: 2/2" in m for m in info_messages)
        assert not any("Running stage" in m or "Stage succeeded" in m for m in info_messages)
        assert any("[1/2]" in m and "A" in m and "Running stage" in m for m in debug_messages)
        assert any("[1/2]" in m and "A" in m and "Stage succeeded" in m for m in debug_messages)
        assert any("[2/2]" in m and "B" in m and "Running stage" in m for m in debug_messages)
        assert any("[2/2]" in m and "B" in m and "Stage succeeded" in m for m in debug_messages)

    def test_default_mode_uses_progress_bar_not_the_logger(
        self, make_context, capture_logs, tmp_path
    ):
        context = make_context(tmp_path / "x.pdf", verbose=False)
        handler = capture_logs()
        stages = [_RecordingStage(context, "A")]
        Pipeline(stages, context).execute(PipelineData())

        messages = [r.getMessage() for r in handler.records]
        assert not any("Running stage" in m or "Stage succeeded" in m for m in messages)
        assert any("Pipeline complete: 1/1" in m for m in messages)

    def test_default_reporter_is_progress_bar(self, make_context, tmp_path):
        context = make_context(tmp_path / "x.pdf", verbose=False)
        assert isinstance(Pipeline._default_progress_reporter(context), ProgressBarReporter)

    def test_verbose_reporter_is_logging_reporter(self, make_context, tmp_path):
        context = make_context(tmp_path / "x.pdf", verbose=True)
        assert isinstance(Pipeline._default_progress_reporter(context), LoggingProgressReporter)

    def test_drives_progress_reporter_hooks_in_order(self, make_context, tmp_path):
        context = make_context(tmp_path / "x.pdf")
        fake = _FakeProgressReporter()
        stages = [_RecordingStage(context, "A"), _RecordingStage(context, "B")]
        Pipeline(stages, context, progress=fake).execute(PipelineData())

        assert fake.calls == [
            ("start", 2),
            ("stage_started", 1, 2, "A", "A"),
            ("stage_finished", 1, 2, "A", "A"),
            ("stage_started", 2, 2, "B", "B"),
            ("stage_finished", 2, 2, "B", "B"),
            ("finish", 2),
        ]


class _FakeProgressReporter(ProgressReporter):
    """Records every hook call, in order, for testing `Pipeline` orchestration."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def start(self, total: int) -> None:
        self.calls.append(("start", total))

    def stage_started(self, position: int, total: int, stage_name: str, action: str) -> None:
        self.calls.append(("stage_started", position, total, stage_name, action))

    def stage_finished(self, position: int, total: int, stage_name: str, action: str) -> None:
        self.calls.append(("stage_finished", position, total, stage_name, action))

    def finish(self, total: int) -> None:
        self.calls.append(("finish", total))


class _FakeTtyStream(StringIO):
    def isatty(self) -> bool:
        return True


class TestLoggingProgressReporter:
    def test_logs_use_stage_name_not_action_string(self, debug_logging, capture_logs):
        handler = capture_logs()
        reporter = LoggingProgressReporter(Logger.get("test"))

        reporter.stage_started(1, 3, "File Inspection", "Inspecting file")
        reporter.stage_finished(1, 3, "File Inspection", "Inspecting file")

        messages = [r.getMessage() for r in handler.records]
        assert "[1/3] Running stage: File Inspection" in messages
        assert "[1/3] Stage succeeded: File Inspection" in messages
        assert not any("Inspecting file" in m for m in messages)
        assert all(r.levelno == logging.DEBUG for r in handler.records)


class TestProgressBarReporter:
    def test_uses_action_string_not_stage_name(self):
        stream = _FakeTtyStream()
        reporter = ProgressBarReporter(stream=stream)

        reporter.start(1)
        reporter.stage_finished(1, 1, "File Inspection", "Inspecting file")
        reporter.finish(1)

        output = stream.getvalue()
        assert "Inspecting file" in output
        assert "File Inspection" not in output

    def test_dots_animate_over_time_on_a_tty(self):
        stream = _FakeTtyStream()
        reporter = ProgressBarReporter(stream=stream, tick_seconds=0.02)

        reporter.start(1)
        reporter.stage_started(1, 1, "Working Stage", "Working")
        deadline = time.monotonic() + 2.0
        while "Working..." not in stream.getvalue() and time.monotonic() < deadline:
            time.sleep(0.01)
        reporter.finish(1)

        output = stream.getvalue()
        assert "Working." in output
        assert "Working.." in output
        assert "Working..." in output

    def test_animation_thread_stops_after_finish(self):
        stream = _FakeTtyStream()
        reporter = ProgressBarReporter(stream=stream, tick_seconds=0.02)

        reporter.start(1)
        thread = reporter._thread
        assert thread is not None
        assert thread.is_alive()

        reporter.finish(1)

        assert not thread.is_alive()

    def test_non_tty_draws_nothing(self):
        stream = StringIO()
        reporter = ProgressBarReporter(stream=stream)

        reporter.start(2)
        reporter.stage_started(1, 2, "Stage A", "A")
        reporter.stage_finished(1, 2, "Stage A", "A")
        reporter.stage_finished(2, 2, "Stage B", "B")
        reporter.finish(2)

        assert stream.getvalue() == ""
        assert reporter._thread is None

    def test_tty_redraws_in_place(self):
        stream = _FakeTtyStream()
        reporter = ProgressBarReporter(stream=stream)

        reporter.start(1)
        reporter.stage_finished(1, 1, "Stage A", "A")

        output = stream.getvalue()
        assert "\r\x1b[K" in output
        assert "1/1 A" in output

    def test_finish_clears_the_line_instead_of_leaving_the_bar_visible(self):
        stream = _FakeTtyStream()
        reporter = ProgressBarReporter(stream=stream)

        reporter.start(1)
        reporter.stage_finished(1, 1, "Stage A", "A")
        before_finish = stream.getvalue()
        reporter.finish(1)
        after_finish = stream.getvalue()

        # finish() appends exactly one more clear sequence and nothing else -
        # no bar characters, no trailing newline pushing past the cleared line.
        assert after_finish == before_finish + "\r\x1b[K"

    def test_bar_fill_reflects_progress(self):
        stream = _FakeTtyStream()
        reporter = ProgressBarReporter(stream=stream, width=10, tick_seconds=60)

        reporter.start(10)
        reporter.stage_finished(5, 10, "Halfway Stage", "Halfway")
        reporter.finish(10)

        frames = stream.getvalue().split("\r\x1b[K")
        assert "[#####-----] 5/10 Halfway" in frames


class TestStageCriticality:
    """Only stages without which the file can't be analysed are critical (D-007)."""

    def test_only_enrichment_stages_are_optional(self, make_context, tmp_path):
        stages = Pipeline.build(make_context(tmp_path / "x.pdf")).stages
        optional = {type(stage).__name__ for stage in stages if not stage.critical}

        assert optional == {
            "MetadataStage",
            "OutlineStage",
            "EmbeddedContentStage",
            "PageInspectionStage",
            "ExternalToolsStage",
        }
