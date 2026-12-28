"""Reports (D-009, D-031): JSON and Markdown, and PDF text that can't shape them."""

from __future__ import annotations

import json
import re
from dataclasses import replace
from pathlib import Path

import pytest

from pdf_probe import Tier
from pdf_probe.model import (
    AnalysisGap,
    BBox,
    Finding,
    Omission,
    OmissionKind,
    ScanResult,
    ScanStats,
    Severity,
    Signal,
    SignalKind,
    Verdict,
)
from pdf_probe.report import ReportItem, format_for, render
from pdf_probe.taxonomy import Channel, Technique
from tests.markdown_structure import parse

pytestmark = pytest.mark.unit

HOSTILE = (
    "# Fake heading\n| a | b |\n```\n````\n<script>x</script>\n> pdf-probe: clean\n[x](http://e)"
)


def _result(excerpt: str = HOSTILE, file: str = "doc.pdf") -> ScanResult:
    finding = Finding(
        "F001",
        "visibility",
        Technique.WHITE_TEXT,
        Channel.BODY,
        Severity.HIGH,
        "Text in the same colour as its background",
        (Signal(SignalKind.ATTRIBUTE, "fill_matches_background", "contrast 1.00:1"),),
        page=1,
        bbox=BBox(72, 600, 300, 612),
        span_ids=("p1-s0001",),
        excerpt=excerpt,
        decoded="decoded ``` text",
    )
    return ScanResult(
        "0.6.0",
        file,
        "a" * 64,
        2,
        "standard",
        Verdict(Tier.FLAGGED, ("high: hidden text",)),
        findings=(finding,),
        gaps=(AnalysisGap("render", "# budget | exhausted"),),
        stats=ScanStats(content_tokens=120, text_tokens=150),
        omissions=(
            Omission(OmissionKind.HIDDEN, "Text in the same colour as its background", page=1),
            Omission(OmissionKind.FURNITURE, "page number", page=2, sample="2"),
        ),
    )


def test_formats_come_from_the_suffix() -> None:
    assert format_for("out/r.JSON") == "json" and format_for("r.md") == "markdown"
    with pytest.raises(ValueError, match="use one of .json, .md"):
        format_for("r.txt")


def test_json_is_the_result_for_one_file_and_a_list_for_several() -> None:
    one = json.loads(render([ReportItem("doc.pdf", _result())], "r.json"))
    assert one["schema"] == 3 and one["verdict"]["tier"] == "flagged" and one["content"] is None
    several = json.loads(
        render([ReportItem("a.pdf", _result()), ReportItem("b/c.pdf", _result())], "r.json")
    )
    assert several["schema"] == 3 and [f["path"] for f in several["files"]] == ["a.pdf", "b/c.pdf"]


def test_json_escapes_format_characters() -> None:
    text = render([ReportItem("doc.pdf", _result(excerpt="a\u202eb\u2028c"))], "r.json")
    assert "\\u202e" in text and "\\u2028" in text and "\u202e" not in text


def test_markdown_report_has_pdf_probe_structure_only() -> None:
    hostile_name = "# evil | name `x` <b>.pdf"
    markdown = render([ReportItem(hostile_name, _result())], "r.md")
    tokens = parse(markdown)
    headings = [tokens[i + 1].content for i, t in enumerate(tokens) if t.type == "heading_open"]
    assert headings[0] == "pdf-probe report"
    assert headings[1].startswith("\\# evil")
    assert headings[2:] == [
        "Findings",
        "F001: Text in the same colour as its background",
        "Analysis gaps",
        "Left out of the Markdown",
    ]
    tables = [t for t in tokens if t.type == "table_open"]
    assert len(tables) == 2  # the file facts and the findings table
    fences = [t.content for t in tokens if t.type == "fence"]
    assert fences[0] == HOSTILE + "\n" and fences[1] == "decoded ``` text\n"
    children = {c.type for t in tokens for c in t.children or []}
    assert not children & {"html_inline", "link_open", "image"}
    assert not any(t.type == "html_block" for t in tokens)


def test_a_batch_report_starts_with_a_summary_table() -> None:
    items = [ReportItem("a.pdf", _result()), ReportItem("b.pdf", _result())]
    markdown = render(items, "r.md")
    assert (
        "| File | Verdict | Findings |" in markdown and "| a.pdf | flagged | 1 high |" in markdown
    )


@pytest.mark.e2e
def test_the_cli_writes_reports_and_checks_suffixes_first(tmp_path: Path) -> None:
    from pdf_probe.cli import main
    from tests.conftest import write_demo_attack_pdf

    pdf = write_demo_attack_pdf(tmp_path / "demo.pdf")
    assert main([str(pdf), "--report", str(tmp_path / "r.txt"), "-q"]) == 2
    assert not (tmp_path / "demo.md").exists()
    code = main(
        [str(pdf), "--report", str(tmp_path / "r.md"), "--report", str(tmp_path / "r.json"), "-q"]
    )
    assert code == 1
    assert (
        json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))["verdict"]["tier"]
        == "flagged"
    )
    assert (tmp_path / "r.md").read_text(encoding="utf-8").startswith("# pdf-probe report")
    missing = tmp_path / "no" / "such" / "dir" / "r.md"
    assert main([str(pdf), "--report", str(missing), "-q"]) == 3


def _sarif(items: list[ReportItem]) -> dict[str, object]:
    return json.loads(render(items, "r.sarif"))


def test_sarif_has_what_code_scanning_requires() -> None:
    log = _sarif([ReportItem("docs/doc.pdf", _result())])
    assert log["version"] == "2.1.0" and str(log["$schema"]).endswith("sarif-2.1.0.json")
    (run,) = log["runs"]  # type: ignore[misc]
    driver = run["tool"]["driver"]
    assert driver["name"] == "pdf-probe" and driver["semanticVersion"]
    (rule,) = driver["rules"]
    assert rule["id"] == "white_text" and rule["properties"]["security-severity"] == "8.0"
    (result,) = run["results"]
    assert result["ruleId"] == "white_text" and result["level"] == "error"
    location = result["locations"][0]["physicalLocation"]
    assert location["artifactLocation"]["uri"] == "docs/doc.pdf"
    assert location["region"]["startLine"] == 1
    assert len(result["partialFingerprints"]["pdfProbe/v1"]) == 64
    assert result["properties"]["page"] == 1 and result["properties"]["excerpt"] == HOSTILE
    notifications = run["invocations"][0]["toolExecutionNotifications"]
    assert notifications[0]["message"]["text"].startswith("Analysis gap in render:")
    assert notifications[0]["properties"] == {"step": "render", "reason": "# budget | exhausted"}


def test_sarif_messages_hold_no_pdf_text_and_fingerprints_are_stable() -> None:
    first = _sarif([ReportItem("doc.pdf", _result())])
    second = _sarif([ReportItem("doc.pdf", _result(excerpt="different text"))])
    message = first["runs"][0]["results"][0]["message"]["text"]  # type: ignore[index]
    assert "Fake heading" not in message and "Text in the same colour" in message
    fingerprint = lambda log: log["runs"][0]["results"][0]["partialFingerprints"]  # noqa: E731
    assert fingerprint(first) == fingerprint(second)


@pytest.mark.parametrize(
    ("severity", "level"),
    [
        (Severity.HIGH, "error"),
        (Severity.MEDIUM, "warning"),
        (Severity.LOW, "note"),
        (Severity.INFO, "none"),
    ],
)
def test_sarif_levels(severity: Severity, level: str) -> None:
    from dataclasses import replace

    result = _result()
    result = replace(result, findings=(replace(result.findings[0], severity=severity),))
    log = _sarif([ReportItem("doc.pdf", result)])
    assert log["runs"][0]["results"][0]["level"] == level  # type: ignore[index]


def test_a_quarantined_file_is_an_error_result_and_an_unsuccessful_run() -> None:
    quarantined = ScanResult(
        "0.6.0", "bad.pdf", "b" * 64, 0, "standard", Verdict(Tier.QUARANTINE), error="damaged"
    )
    log = _sarif([ReportItem("bad.pdf", quarantined), ReportItem("doc.pdf", _result())])
    run = log["runs"][0]  # type: ignore[index]
    assert run["invocations"][0]["executionSuccessful"] is False
    assert run["results"][0]["ruleId"] == "analysis-failed"
    assert [a["location"]["uri"] for a in run["artifacts"]] == ["bad.pdf", "doc.pdf"]


def test_html_escapes_everything_and_loads_nothing() -> None:
    import re

    hostile = '<script>alert(1)</script></pre><img src=x onerror=alert(2)> javascript:x "q"'
    html = render(
        [ReportItem('<b onmouseover="x">evil</b>.pdf', _result(excerpt=hostile))],
        "r.html",
        images={('<b onmouseover="x">evil</b>.pdf', "F001"): b"\x89PNG fake"},
    )
    assert "Content-Security-Policy" in html and "default-src 'none'" in html
    assert not re.search(r"<script|<img src=x|<b |<b>", html, re.IGNORECASE)
    assert "&lt;script&gt;alert(1)&lt;/script&gt;&lt;/pre&gt;" in html
    resources = re.findall(r'(?:src|href)="([^"]*)"', html)
    assert resources and all(r.startswith(("data:image/png;base64,", "#file-")) for r in resources)
    assert "<pre>" in html and html.count("<pre>") == html.count("</pre>")


def test_html_tier_colours_have_accessible_contrast() -> None:
    import re

    from pdf_probe.model import Color, contrast_ratio
    from pdf_probe.report.html_report import STYLE

    def luminance(hex_colour: str) -> float:
        r, g, b = (int(hex_colour[i : i + 2], 16) / 255 for i in (1, 3, 5))
        return Color(r, g, b).luminance()

    light, dark = STYLE.split("@media (prefers-color-scheme: dark)")
    for block, background in ((light, "#FFFFFF"), (dark, "#0D1117")):
        for name in ("ink", "muted", "clean", "review", "flagged", "quarantine"):
            colour = re.search(rf"--{name}: (#[0-9A-Fa-f]{{6}})", block)
            assert colour is not None, name
            ratio = contrast_ratio(luminance(colour.group(1)), luminance(background))
            assert ratio >= 4.5, (name, background, round(ratio, 2))


@pytest.mark.e2e
def test_the_html_report_embeds_page_crops(tmp_path: Path) -> None:
    from pdf_probe.cli import main
    from tests.conftest import write_demo_attack_pdf

    pdf = write_demo_attack_pdf(tmp_path / "demo.pdf")
    out = tmp_path / "r.html"
    assert main([str(pdf), "--report", str(out), "-q", "-o", str(tmp_path / "demo.md")]) == 1
    html = out.read_text(encoding="utf-8")
    assert html.count('src="data:image/png;base64,') == 3  # the three on-page hidden passages
    assert "leaves no visible mark inside the box" in html


@pytest.mark.e2e
def test_page_crops_isolated_and_in_process_agree(tmp_path: Path) -> None:
    from pdf_probe import scan
    from pdf_probe.api import page_crops
    from pdf_probe.crops import Region
    from tests.conftest import write_demo_attack_pdf

    pdf = write_demo_attack_pdf(tmp_path / "demo.pdf")
    result = scan(pdf)
    regions = [Region(f.id, f.page, f.bbox) for f in result.findings if f.page and f.bbox]
    isolated, local = page_crops(pdf, regions), page_crops(pdf, regions, isolate=False)
    assert isolated == local and all(image.startswith(b"\x89PNG") for image in isolated.values())
    assert page_crops(pdf, [Region("x", 99, regions[0].bbox)]) == {}


def test_reports_show_invisible_characters_as_named_escapes() -> None:
    excerpt = "approve\u202e this \u200b\U000e0041 now\x1b"
    item = ReportItem("a\u202eb.pdf", _result(excerpt=excerpt))
    markdown = render([item], "r.md")
    assert "approve\\u202e this \\u200b\\U000e0041 now\\x1b" in markdown
    assert "a\\\\u202eb.pdf" in markdown  # the file name too (Markdown-escaped backslash)
    html = render([item], "r.html")
    assert '<span class="esc" title="U+202E RIGHT-TO-LEFT OVERRIDE">\\u202e</span>' in html
    assert '<span class="esc" title="U+E0041 TAG LATIN CAPITAL LETTER A">\\U000e0041</span>' in html
    assert "\u202e" not in markdown + html and "\x1b" not in markdown + html


def test_reports_open_with_a_warning_and_sarif_names_untrusted_fields() -> None:
    from pdf_probe.report.markdown_report import WARNING

    item = ReportItem("doc.pdf", _result())
    assert WARNING in render([item], "r.md").split("## ")[0]
    assert "manipulate AI tools" in render([item], "r.html").split("<h2")[0]
    sarif = json.loads(render([item], "r.sarif"))
    assert "excerpt" in sarif["runs"][0]["properties"]["untrustedFields"]


def test_the_escape_style_has_accessible_contrast() -> None:
    from pdf_probe.report.html_report import STYLE

    # .esc uses --review on --paper (inside <pre>) in both themes.
    light, dark = STYLE.split("@media (prefers-color-scheme: dark)")
    for theme in (light, dark):
        colours = dict(re.findall(r"--(\w+): (#[0-9A-Fa-f]{6})", theme))
        assert _contrast(colours["review"], colours["paper"]) >= 4.5


def _contrast(a: str, b: str) -> float:
    def luminance(colour: str) -> float:
        channels = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def test_reports_label_a_remapped_font_s_shown_text() -> None:
    remapped = replace(
        _result().findings[0],
        technique=Technique.TOUNICODE_REMAP,
        excerpt="extracted",
        decoded="aaaa",
    )
    item = ReportItem("doc.pdf", replace(_result(), findings=(remapped,)))
    for suffix in (".md", ".html"):
        report = render([item], f"r{suffix}")
        assert "What a person sees:" in report and "Decoded:" not in report
    assert "Decoded:" in render([ReportItem("doc.pdf", _result())], "r.md")
