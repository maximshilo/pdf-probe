"""Orchestrating the pdf-probe pipeline: stage order, execution, error routing."""

from __future__ import annotations

from collections.abc import Sequence

from pdf_probe.context import ExecutionContext
from pdf_probe.errors import PdfProbeError
from pdf_probe.pipeline.data import AnalysisGap, PipelineData
from pdf_probe.pipeline.stage import Stage
from pdf_probe.pipeline.stages.embedded_content import EmbeddedContentStage
from pdf_probe.pipeline.stages.external_tools import ExternalToolsStage
from pdf_probe.pipeline.stages.file_inspection import FileInspectionStage
from pdf_probe.pipeline.stages.full_report import FullReportStage
from pdf_probe.pipeline.stages.load_document import LoadDocumentStage
from pdf_probe.pipeline.stages.metadata import MetadataStage
from pdf_probe.pipeline.stages.outline import OutlineStage
from pdf_probe.pipeline.stages.page_inspection import PageInspectionStage
from pdf_probe.pipeline.stages.slim_report import SlimReportStage
from pdf_probe.pipeline.stages.text_extraction import TextExtractionStage
from pdf_probe.progress import LoggingProgressReporter, ProgressBarReporter, ProgressReporter


class Pipeline:
    """A fixed, ordered sequence of stages run against one `PipelineData`.

    Stage *execution* order (this list) is chosen for correctness (e.g. the
    document must be loaded before anything else can run) and is independent
    of the *rendered report's* section order, which the terminal report stage
    decides for itself once every extraction stage has finished.

    Reports progress via a `ProgressReporter`: a live progress bar by default
    (visible at INFO level, no `-v` needed), or one DEBUG-level line per
    stage under `--verbose`, where the bar would otherwise collide with
    detailed log output. A final summary is always logged at INFO regardless
    of which reporter is in use, counting any optional stages that failed.
    """

    def __init__(
        self,
        stages: list[Stage],
        context: ExecutionContext,
        progress: ProgressReporter | None = None,
    ) -> None:
        self._stages = stages
        self._context = context
        self._progress = progress or self._default_progress_reporter(context)

    @property
    def stages(self) -> Sequence[Stage]:
        return tuple(self._stages)

    @staticmethod
    def _default_progress_reporter(context: ExecutionContext) -> ProgressReporter:
        if context.config.verbose:
            return LoggingProgressReporter(context.logger)
        return ProgressBarReporter()

    @classmethod
    def build(cls, context: ExecutionContext) -> Pipeline:
        stages: list[Stage] = [
            LoadDocumentStage(context),
            FileInspectionStage(context),
            TextExtractionStage(context),
            MetadataStage(context),
            OutlineStage(context),
            EmbeddedContentStage(context),
            PageInspectionStage(context),
            ExternalToolsStage(context),
        ]
        stages.append(FullReportStage(context) if context.config.full else SlimReportStage(context))
        return cls(stages, context)

    def execute(self, data: PipelineData) -> None:
        """Run every stage against `data`.

        A critical stage's failure propagates as a `PdfProbeError`. A
        non-critical stage's failure is appended to `data.analysis_gaps` and
        the run continues (D-007).
        """
        total = len(self._stages)
        self._progress.start(total)
        try:
            for position, stage in enumerate(self._stages, start=1):
                stage_name = stage.get_stage_name()
                action = stage.get_action_string()
                self._progress.stage_started(position, total, stage_name, action)
                self._run_stage(stage, data)
                self._progress.stage_finished(position, total, stage_name, action)
        finally:
            self._progress.finish(total)
        self._log_summary(total, data)

    def _run_stage(self, stage: Stage, data: PipelineData) -> None:
        handler = self._context.error_handler
        if stage.critical:
            with handler.handling(stage.name):
                stage.run(data)
            return
        error = handler.attempt(stage.name, lambda: stage.run(data))
        if error is not None:
            data.analysis_gaps.append(
                AnalysisGap(stage=stage.name, title=stage.get_stage_name(), reason=_reason(error))
            )

    def _log_summary(self, total: int, data: PipelineData) -> None:
        failed = len(data.analysis_gaps)
        summary = f"Pipeline complete: {total - failed}/{total} stages succeeded"
        if failed:
            names = ", ".join(gap.title for gap in data.analysis_gaps)
            summary += f"; optional stages failed: {names} (see Analysis Gaps in the report)"
        self._context.logger.info(summary)


_MAX_REASON_LENGTH = 200


def _reason(error: PdfProbeError) -> str:
    """A short, single-line description of `error` for the report.

    Exception messages can quote PDF content, so the report escapes this
    like any other untrusted text; here it is only shortened.
    """
    cause = error.cause if error.cause is not None else error
    message = " ".join(str(cause).split())
    reason = f"{type(cause).__name__}: {message}" if message else type(cause).__name__
    if len(reason) > _MAX_REASON_LENGTH:
        reason = reason[: _MAX_REASON_LENGTH - 1] + "…"
    return reason
