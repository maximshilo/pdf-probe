"""pdf-probe's own exceptions. Their messages are written for the user: one line,
saying what happened (and, where it helps, what to do)."""


class PdfProbeError(Exception):
    """Something pdf-probe can explain went wrong, e.g. the file isn't a PDF."""


class DecryptionError(PdfProbeError):
    """The PDF is encrypted and the password is missing or wrong."""
