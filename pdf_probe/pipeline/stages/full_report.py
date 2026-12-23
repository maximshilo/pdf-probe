"""Renders the --full report: raw structured dumps of everything extracted."""

from __future__ import annotations

import json
from functools import partial

from pdf_probe.markdown import MarkdownReport
from pdf_probe.pipeline.data import PipelineData
from pdf_probe.pipeline.stage import Stage
from pdf_probe.pipeline.stages.embedded_content import EmbeddedContentStage
from pdf_probe.pipeline.stages.external_tools import ExternalToolsStage
from pdf_probe.pipeline.stages.metadata import MetadataStage
from pdf_probe.pipeline.stages.outline import OutlineStage
from pdf_probe.pipeline.stages.page_inspection import PageInspectionStage
from pdf_probe.pipeline.stages.report_sections import add_analysis_gaps
from pdf_probe.tools import ToolResult
from pdf_probe.values import PdfValueFormatter

NOT_AVAILABLE = "Not available: this analysis step failed (see Analysis Gaps)."


class FullReportStage(Stage):
    """Builds the exhaustive report: everything extractable, as raw JSON dumps.

    Runs last, after every extraction stage. Reads the PDF catalog/trailer
    directly from `data.reader` and normalizes them on demand, rather than
    having `LoadDocumentStage` precompute dumps that only this report needs.
    """

    def get_stage_name(self) -> str:
        return "Full Report Generation"

    def get_action_string(self) -> str:
        return "Generating full report"

    def run(self, data: PipelineData) -> None:
        config = self._context.config
        report = data.report
        reader = data.require_reader()
        file_info = data.require_file_info()

        report.title(f"PDF Full Extraction Report: {config.pdf_path.name}")
        report.paragraph(
            "This report contains everything this environment could extract "
            "directly from the PDF, including structured metadata, low-level "
            "PDF structure dumps, and text content."
        )

        report.bullets(
            "Source File",
            [
                ("Report mode", MarkdownReport.code("full")),
                ("Absolute path", MarkdownReport.code(config.pdf_path)),
                ("Output Markdown", MarkdownReport.code(config.output_path)),
                ("Generated at (UTC)", MarkdownReport.code(data.generated_at)),
                ("File size (bytes)", MarkdownReport.code(file_info.size)),
                ("Last modified (UTC)", MarkdownReport.code(file_info.last_modified)),
                ("SHA256", MarkdownReport.code(file_info.sha256)),
            ],
            "No source file details were available.",
        )

        add_analysis_gaps(report, data.analysis_gaps)

        report.bullets(
            "PDF Summary",
            [
                ("PDF header", MarkdownReport.code(data.pdf_header)),
                ("Encrypted", MarkdownReport.code(data.is_encrypted)),
                ("Number of pages", MarkdownReport.code(data.page_count)),
                ("Text extraction source", MarkdownReport.code(data.text_source)),
                ("Password supplied", MarkdownReport.code(data.password_used)),
                ("User access permissions", MarkdownReport.code(data.user_access_permissions)),
            ],
            "No PDF summary data was available.",
        )

        dump = partial(self._dump, data)
        dump("Document Information Dictionary", MetadataStage, data.metadata, present=True)
        dump(
            "XMP Metadata",
            MetadataStage,
            data.xmp_metadata,
            present=data.xmp_metadata is not None,
            empty="No XMP metadata packet was found.",
        )

        report.heading("PDF Catalog")
        catalog = PdfValueFormatter.normalize(reader.trailer.get("/Root"))
        report.code_block(self._json(catalog), "json")

        report.heading("PDF Trailer")
        trailer = PdfValueFormatter.normalize(reader.trailer)
        report.code_block(self._json(trailer), "json")

        dump(
            "Bookmarks / Outline",
            OutlineStage,
            data.outline,
            present=bool(data.outline),
            empty="No outline entries were found.",
        )
        dump(
            "Named Destinations",
            OutlineStage,
            data.named_destinations,
            present=bool(data.named_destinations),
            empty="No named destinations were found.",
        )
        dump(
            "Embedded Attachments",
            EmbeddedContentStage,
            data.attachments,
            present=bool(data.attachments),
            empty="No embedded attachments were found.",
        )
        dump(
            "Form Fields",
            EmbeddedContentStage,
            data.form_fields,
            present=data.form_fields is not None,
            empty="No AcroForm fields were found.",
        )
        dump("Per-Page Metadata", PageInspectionStage, data.page_metadata, present=True)

        report.heading("Text Content")
        report.raw(data.text_content or "")

        report.heading("Text Content Snapshot")
        report.code_block(self._json(data.text_pages), "json")

        self._tool_section(data, "External Tool: pdfinfo", data.pdfinfo, "text")
        self._tool_section(data, "External Tool: pdfinfo -meta", data.pdfinfo_meta, "xml")
        self._tool_section(data, "External Tool: qpdf --json", data.qpdf_json, "json")

    def _dump(
        self,
        data: PipelineData,
        title: str,
        stage: type[Stage],
        value: object,
        *,
        present: bool,
        empty: str = "",
    ) -> None:
        """A heading plus `value` as JSON, `empty` if absent, or a note if `stage` failed."""
        data.report.heading(title)
        if data.failed(stage.__name__):
            data.report.raw(NOT_AVAILABLE)
        elif present:
            data.report.code_block(self._json(value), "json")
        else:
            data.report.raw(empty)

    def _tool_section(
        self, data: PipelineData, title: str, result: ToolResult | None, language: str
    ) -> None:
        data.report.heading(title)
        if data.failed(ExternalToolsStage.__name__):
            data.report.raw(NOT_AVAILABLE)
        else:
            data.report.code_block(self._tool_output(result), language)

    @staticmethod
    def _tool_output(result: ToolResult | None) -> str:
        if result is None:
            return "Tool unavailable."
        return result.stdout or result.stderr or "Tool unavailable."

    @staticmethod
    def _json(value: object) -> str:
        return json.dumps(value, ensure_ascii=False, indent=2)
