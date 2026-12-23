"""Integration tests: exercise the pipeline's stages directly against real PDFs,
without going through the CLI or report rendering."""

from __future__ import annotations

import hashlib
from pathlib import Path
from unittest.mock import patch

import pytest
from pypdf import PageObject

from pdf_probe.context import ExecutionContext
from pdf_probe.errors import PdfProbeError
from pdf_probe.pipeline.data import PipelineData
from pdf_probe.pipeline.pipeline import Pipeline
from pdf_probe.pipeline.stages.external_tools import ExternalToolsStage
from pdf_probe.pipeline.stages.metadata import MetadataStage
from pdf_probe.pipeline.stages.outline import OutlineStage
from pdf_probe.pipeline.stages.page_inspection import PageInspectionStage
from pdf_probe.pipeline.stages.text_extraction import TextExtractionStage
from pdf_probe.tools import ExternalTool, ToolResult
from tests.conftest import SamplePdfFactory, load_reader, write_demo_attack_pdf, write_image_pdf

pytestmark = pytest.mark.integration


def run_pipeline(context: ExecutionContext) -> PipelineData:
    data = PipelineData()
    Pipeline.build(context).execute(data)
    return data


def loaded_data(pdf_path: Path) -> PipelineData:
    """Pipeline data as `LoadDocumentStage` would leave it, for testing later stages alone."""
    data = PipelineData()
    data.reader = load_reader(pdf_path)
    return data


class TestPipelineSlim:
    def test_core_fields(self, sample_pdf, make_context):
        data = run_pipeline(make_context(sample_pdf))

        assert data.page_count == 2
        assert not data.is_encrypted
        assert data.text_source == "pypdf"
        assert data.file_info.sha256 == hashlib.sha256(sample_pdf.read_bytes()).hexdigest()
        assert data.metadata["/Title"] == "E2E Sample PDF"
        assert data.metadata["/Author"] == "pdf-probe test suite"
        assert data.xmp_metadata is None

    def test_outline_and_attachments(self, sample_pdf, make_context):
        data = run_pipeline(make_context(sample_pdf))

        assert len(data.outline) == 1
        assert data.outline[0]["title"] == SamplePdfFactory.BOOKMARK_TITLE

        assert data.attachment_summary == [
            {
                "name": SamplePdfFactory.ATTACHMENT_NAME,
                "file_count": 1,
                "total_bytes": len(SamplePdfFactory.ATTACHMENT_DATA),
                "sizes": [len(SamplePdfFactory.ATTACHMENT_DATA)],
            }
        ]
        assert data.form_field_names == []

    def test_full_only_fields_stay_empty(self, sample_pdf, make_context):
        data = run_pipeline(make_context(sample_pdf, full=False))

        assert data.attachments is None
        assert data.form_fields is None
        assert data.named_destinations is None
        assert data.page_metadata is None


class TestPipelineFull:
    def test_full_only_fields_populated(self, sample_pdf, make_context):
        context = make_context(sample_pdf, full=True)
        data = PipelineData()
        Pipeline.build(context).execute(data)

        assert (
            data.attachments[SamplePdfFactory.ATTACHMENT_NAME][0]["text"]
            == SamplePdfFactory.ATTACHMENT_DATA.decode()
        )
        assert data.form_fields is None
        assert len(data.page_metadata) == 2
        assert data.page_metadata[0]["mediabox"] == [0.0, 0.0, 200, 100]


class TestPipelineEncrypted:
    def test_wrong_password_raises(self, encrypted_pdf, make_context):
        context = make_context(encrypted_pdf, password="wrong")
        with pytest.raises(PdfProbeError):
            Pipeline.build(context).execute(PipelineData())

    def test_correct_password_decrypts(self, encrypted_pdf, make_context):
        context = make_context(encrypted_pdf, password=SamplePdfFactory.ENCRYPTED_PASSWORD)
        data = PipelineData()
        Pipeline.build(context).execute(data)

        assert data.is_encrypted
        assert data.password_used
        assert data.page_count == 2


class TestIndividualStages:
    """Lower-level stages, run directly against a real `PdfReader`."""

    def test_page_inspection_overview(self, sample_pdf, make_context):
        context = make_context(sample_pdf)
        data = loaded_data(sample_pdf)

        PageInspectionStage(context).run(data)

        assert [page["page_number"] for page in data.page_overview] == [1, 2]
        assert all(page["image_count"] == 0 for page in data.page_overview)
        assert all(page["annotation_count"] == 0 for page in data.page_overview)

    def test_page_inspection_counts_nested_images(self, tmp_path, make_context):
        pdf = write_image_pdf(tmp_path / "images.pdf")
        data = loaded_data(pdf)

        PageInspectionStage(make_context(pdf)).run(data)

        page = data.page_overview[0]
        assert page["image_count"] == 3 == len(data.require_reader().pages[0].images)
        assert page["image_names"] == ["ImA", "ImB", "Fm1/Inner"]

    def test_page_inspection_never_decodes_images(self, tmp_path, make_context, monkeypatch):
        """Regression (T020): counting images used to decode every one (15 s on a scan)."""
        pdf = write_image_pdf(tmp_path / "images.pdf")
        data = loaded_data(pdf)

        def refuse(*args, **kwargs):
            raise AssertionError("an image was decoded")

        monkeypatch.setattr(PageObject, "_get_image", refuse)
        PageInspectionStage(make_context(pdf)).run(data)

        assert data.page_overview[0]["image_count"] == 3
        assert "image_error" not in data.page_overview[0]

    def test_metadata_catalog_language_absent(self, sample_pdf, make_context):
        context = make_context(sample_pdf)
        data = loaded_data(sample_pdf)

        MetadataStage(context).run(data)

        assert data.catalog_language is None

    def test_text_extraction_uses_pypdf_source(self, sample_pdf, make_context):
        context = make_context(sample_pdf)
        data = loaded_data(sample_pdf)

        TextExtractionStage(context).run(data)

        assert data.text_source == "pypdf"
        assert [item["text"].strip() for item in data.text_pages] == SamplePdfFactory.PAGE_TEXTS

    def test_text_extraction_output_is_whitespace_normalised(self, tmp_path, make_context):
        demo_pdf = write_demo_attack_pdf(tmp_path / "demo.pdf")
        data = loaded_data(demo_pdf)

        TextExtractionStage(make_context(demo_pdf)).run(data)

        assert data.text_content is not None
        assert "\n\n\n" not in data.text_content
        assert all(line == line.rstrip() for line in data.text_content.splitlines())
        assert all("  " not in page["text"] for page in data.text_pages)
        assert "Quarterly Invoice\nAmount due: 1,200 USD" in data.text_content

    def test_flatten_outline_titles(self, sample_pdf, make_context):
        context = make_context(sample_pdf)
        data = loaded_data(sample_pdf)

        OutlineStage(context).run(data)

        assert data.outline[0]["title"] == SamplePdfFactory.BOOKMARK_TITLE
        assert data.outline[0]["depth"] == 0


class TestExternalToolPasswordForwarding:
    """Pins that a configured `--password` reaches every external-tool call.

    Mocks `ExternalTool.run` rather than requiring real pdfinfo/pdftotext/qpdf
    binaries, so these stay meaningful in environments (e.g. CI) where those
    tools aren't installed - only the command-line args each stage builds
    matter here, not what a real tool does with them.
    """

    @staticmethod
    def _unavailable(*args, **kwargs) -> ToolResult:
        return ToolResult(available=False, command=[])

    def test_external_tools_stage_forwards_password(self, sample_pdf, make_context):
        context = make_context(sample_pdf, password="secret123", full=True)
        data = PipelineData()

        with patch.object(ExternalTool, "run", side_effect=self._unavailable) as mock_run:
            ExternalToolsStage(context).run(data)

        calls = [call.args for call in mock_run.call_args_list]
        assert len(calls) == 3  # pdfinfo, pdfinfo -meta, qpdf --json
        for pdfinfo_call in calls[:2]:
            assert "-upw" in pdfinfo_call
            assert pdfinfo_call[pdfinfo_call.index("-upw") + 1] == "secret123"
        assert "--password=secret123" in calls[2]

    def test_text_extraction_fallback_forwards_password_to_pdftotext(
        self, sample_pdf, make_context
    ):
        context = make_context(sample_pdf, password="secret123")
        data = PipelineData()
        data.reader = load_reader(sample_pdf)
        for page in data.reader.pages:
            page.extract_text = lambda *args, **kwargs: ""

        with patch.object(ExternalTool, "run", side_effect=self._unavailable) as mock_run:
            TextExtractionStage(context).run(data)

        args = mock_run.call_args.args
        assert "-layout" not in args
        assert "-upw" in args
        assert args[args.index("-upw") + 1] == "secret123"
