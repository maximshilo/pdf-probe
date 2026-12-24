"""The technique and channel labels used by corpora and results.

They are pdf-probe's own vocabulary (`pdf_probe.taxonomy`), re-exported here
so manifests, the generator and results use exactly the values the scanner
reports.
"""

from pdf_probe.taxonomy import Channel, Technique

__all__ = ["Channel", "Technique"]
