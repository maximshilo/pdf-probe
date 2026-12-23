"""The mutable state threaded through the pipeline, stage by stage."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from pypdf import PdfReader

from pdf_probe.errors import PdfProbeError
from pdf_probe.markdown import MarkdownReport
from pdf_probe.tools import ToolResult


@dataclass
class FileInfo:
    """Filesystem facts about the source PDF, independent of its contents."""

    size: int
    last_modified: str | None
    sha256: str


@dataclass(frozen=True)
class AnalysisGap:
    """An optional analysis step that failed, so its part of the report is missing.

    `stage` is the stage's class name (for code that needs to know which data
    is missing); `title` is its human-readable name and `reason` a short,
    single-line description of the failure, for the report.
    """

    stage: str
    title: str
    reason: str


@dataclass
class PipelineData:
    """Everything extracted from a single PDF over the life of one pipeline run.

    A typed, explicit replacement for the old free-form `report_data` dict:
    every extraction stage populates the handful of fields it owns, and the
    terminal report stage reads whichever fields its report format needs.
    Fields stay `Optional`/empty by default and are only populated when a
    stage that produces them actually runs (e.g. `*_meta` fields stay `None`
    outside `--full` mode).
    """

    generated_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    report: MarkdownReport = field(default_factory=MarkdownReport)
    analysis_gaps: list[AnalysisGap] = field(default_factory=list)

    # LoadDocumentStage
    reader: PdfReader | None = None
    is_encrypted: bool | None = None
    password_used: bool | None = None
    page_count: int | None = None
    pdf_header: str | None = None
    user_access_permissions: Any = None

    # FileInspectionStage
    file_info: FileInfo | None = None

    # TextExtractionStage
    text_source: str | None = None
    text_pages: list[dict[str, Any]] = field(default_factory=list)
    text_content: str | None = None

    # MetadataStage
    metadata: Any = None
    xmp_metadata: dict[str, Any] | None = None
    catalog_language: Any = None

    # OutlineStage
    outline: list[dict[str, Any]] = field(default_factory=list)
    named_destinations_count: int = 0
    named_destinations: dict[str, Any] | None = None

    # EmbeddedContentStage
    attachment_summary: list[dict[str, Any]] = field(default_factory=list)
    attachments: dict[str, Any] | None = None
    form_field_names: list[str] = field(default_factory=list)
    form_fields: dict[str, Any] | None = None

    # PageInspectionStage
    page_overview: list[dict[str, Any]] = field(default_factory=list)
    page_metadata: list[dict[str, Any]] | None = None

    # ExternalToolsStage
    pdfinfo: ToolResult | None = None
    pdfinfo_fields: dict[str, str] = field(default_factory=dict)
    pdfinfo_meta: ToolResult | None = None
    qpdf_json: ToolResult | None = None

    def failed(self, stage: str) -> bool:
        """Whether the stage with class name `stage` failed and left its data unset."""
        return any(gap.stage == stage for gap in self.analysis_gaps)

    def require_reader(self) -> PdfReader:
        """The loaded document, for stages that run after `LoadDocumentStage`."""
        if self.reader is None:
            raise PdfProbeError("The document has not been loaded.")
        return self.reader

    def require_file_info(self) -> FileInfo:
        """The file facts, for stages that run after `FileInspectionStage`."""
        if self.file_info is None:
            raise PdfProbeError("The file has not been inspected.")
        return self.file_info
