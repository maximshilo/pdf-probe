"""Opens the source PDF and decrypts it if necessary."""

from __future__ import annotations

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from pdf_probe.errors import DecryptionError, PdfProbeError
from pdf_probe.pipeline.data import PipelineData
from pdf_probe.pipeline.stage import Stage
from pdf_probe.values import PdfValueFormatter


class LoadDocumentStage(Stage):
    """Opens the PDF with pypdf and decrypts it if it's encrypted."""

    def get_stage_name(self) -> str:
        return "Document Loading"

    def get_action_string(self) -> str:
        return "Loading document"

    def run(self, data: PipelineData) -> None:
        config = self._context.config
        try:
            reader = PdfReader(str(config.pdf_path), strict=False)
        except PyPdfError as exc:
            raise PdfProbeError(
                f"the file is damaged or not a PDF ({type(exc).__name__}: {exc})",
                component=self.name,
                cause=exc,
            ) from exc

        if reader.is_encrypted:
            if reader.decrypt(config.password) == 0:
                message = (
                    "the PDF is encrypted and the password given with --password is wrong"
                    if config.password
                    else "the PDF is encrypted; pass its password with --password"
                )
                raise DecryptionError(message, component=self.name)

        data.reader = reader
        data.is_encrypted = reader.is_encrypted
        data.password_used = bool(config.password)
        data.page_count = len(reader.pages)
        data.pdf_header = reader.pdf_header
        data.user_access_permissions = PdfValueFormatter.normalize(reader.user_access_permissions)
        self._logger.debug(f"Loaded document: {data.page_count} page(s)")
