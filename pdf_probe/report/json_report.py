"""The JSON report: the scan result(s), indented, without the content."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import replace
from typing import TYPE_CHECKING

from pdf_probe.model import SCHEMA
from pdf_probe.text import escape_format_characters

if TYPE_CHECKING:
    from pdf_probe.report import ReportItem


def render(items: Sequence[ReportItem]) -> str:
    """One file: its result. Several: `{"schema": 2, "files": [...]}`, each entry
    shaped like a `--json` line (`{"path": ..., **result}`)."""
    if len(items) == 1:
        data: object = replace(items[0].result, content=None).to_json()
    else:
        data = {
            "schema": SCHEMA,
            "files": [
                {"path": item.path, **replace(item.result, content=None).to_json()}
                for item in items
            ],
        }
    return escape_format_characters(json.dumps(data, ensure_ascii=False, indent=2)) + "\n"
