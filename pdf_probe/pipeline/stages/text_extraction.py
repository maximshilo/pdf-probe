"""Extracts page text via pypdf, falling back to `pdftotext`."""

from __future__ import annotations

import re
from typing import Any

from pdf_probe.markdown import escape_block
from pdf_probe.pipeline.data import PipelineData
from pdf_probe.pipeline.stage import Stage
from pdf_probe.tools import ExternalTool

_HORIZONTAL_SPACE = re.compile(r"[ \t\f\v]+")
_BLANK_LINE_RUN = re.compile(r"\n{3,}")


class TextExtractionStage(Stage):
    """Extracts text per page, preferring pypdf and falling back to pdftotext.

    Both extractors run in their plain (reading-order) mode, not layout mode:
    layout mode pads text with spaces and blank lines to mimic the page's
    geometry, which costs an agent tokens and carries no meaning. Every
    page's text is then whitespace-normalised (see `normalize_text`).
    `text_pages[*]["text"]` holds the normalised text, so the rendered text,
    the character counts and the full report's snapshot all agree.
    """

    def get_stage_name(self) -> str:
        return "Text Extraction"

    def get_action_string(self) -> str:
        return "Extracting text"

    def run(self, data: PipelineData) -> None:
        reader = data.require_reader()
        pdf_path = self._context.config.pdf_path

        page_texts: list[dict[str, Any]] = []
        extracted_chunks: list[str] = []
        for index, page in enumerate(reader.pages, start=1):
            text = self.normalize_text(page.extract_text() or "")
            page_texts.append({"page_number": index, "source": "pypdf", "text": text})
            extracted_chunks.append(text.strip())

        if any(extracted_chunks):
            data.text_source = "pypdf"
            data.text_pages = page_texts
            data.text_content = self._render(page_texts)
            return

        pdftotext = ExternalTool("pdftotext", self._logger)
        password = self._context.config.password
        result = pdftotext.run(*pdftotext.password_args(password), str(pdf_path), "-")
        if result.succeeded():
            pages = self._split_pdftotext_output(result.stdout)
            data.text_source = "pdftotext"
            data.text_pages = [
                {"page_number": index, "source": "pdftotext", "text": self.normalize_text(text)}
                for index, text in enumerate(pages, start=1)
            ]
            data.text_content = self._render(data.text_pages)
            return

        data.text_source = "pypdf"
        data.text_pages = page_texts
        data.text_content = "_No text extracted from the PDF._"

    @staticmethod
    def normalize_text(text: str) -> str:
        """Compact extracted text without changing what it says.

        Normalises line endings, collapses runs of spaces and tabs to one
        space, strips each line, collapses runs of blank lines to a single
        blank line (keeping paragraph breaks), and drops leading and trailing
        blank lines.
        """
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        lines = [_HORIZONTAL_SPACE.sub(" ", line).strip() for line in text.split("\n")]
        return _BLANK_LINE_RUN.sub("\n\n", "\n".join(lines)).strip("\n")

    @staticmethod
    def _split_pdftotext_output(text: str) -> list[str]:
        pages = text.split("\f")
        while pages and not pages[-1].strip():
            pages.pop()
        return pages or [text]

    @staticmethod
    def _render(page_texts: list[dict[str, Any]]) -> str:
        if not page_texts:
            return "_No text extracted from the PDF._"
        if all(item.get("page_number") is not None for item in page_texts):
            rendered_pages = []
            for item in page_texts:
                page_text = escape_block(item.get("text") or "").strip()
                rendered_pages.append(
                    f"### Page {item['page_number']}\n\n"
                    f"{page_text or '_No text extracted on this page._'}"
                )
            return "\n\n".join(rendered_pages)
        text = "\n\n".join(escape_block(item.get("text") or "").strip() for item in page_texts)
        text = text.strip()
        return text or "_No text extracted from the PDF._"
