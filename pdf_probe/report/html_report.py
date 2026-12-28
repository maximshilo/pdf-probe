"""The HTML report: one self-contained file a person can open offline.

No script, no external resource of any kind: a Content-Security-Policy
meta tag forbids both (images are `data:` URIs), styles are inline, and
the page follows the system's light or dark theme. Every string from the
PDF or the file system is HTML-escaped, so a document can't add markup,
links or script to the report, and every character a reader wouldn't
see as itself (controls, bidi and invisible characters) is shown as an
escape such as `\\u202e`, marked and named on hover (D-045): raw, it
could reorder the evidence or act on a terminal that shows the file.
Colours come from `docs/brand/BRAND.md`; text keeps at least 4.5:1
contrast, and Signal amber marks findings.
"""

from __future__ import annotations

import base64
import unicodedata
from collections.abc import Mapping, Sequence
from html import escape
from typing import TYPE_CHECKING

from pdf_probe.model import (
    Finding,
    OmissionKind,
    ScanResult,
    Severity,
    SignalKind,
    Tier,
    Verdict,
    incomplete_summary,
)
from pdf_probe.report.markdown_report import INCOMPLETE_MEANING, WARNING
from pdf_probe.text import show_invisible, shown_tokens

if TYPE_CHECKING:
    from pdf_probe.report import ReportItem

Images = Mapping[tuple[str, str], bytes]
"""PNG crops by (report path, finding id)."""

CSP = "default-src 'none'; img-src data:; style-src 'unsafe-inline'"
_KINDS = {
    SignalKind.RENDER: "render",
    SignalKind.ATTRIBUTE: "attribute",
    SignalKind.ENCODING: "encoding",
    SignalKind.SEMANTIC: "wording",
    SignalKind.STRUCTURE: "structure",
    SignalKind.ACTIVE: "active content",
}
_MEANING = {
    Tier.CLEAN: (
        "Nothing above low was found. Not a guarantee: only pdf-probe's checks found nothing."
    ),
    Tier.REVIEW: "Something needs a person to look.",
    Tier.FLAGGED: "Hidden or out-of-band content that reads like an instruction to an AI.",
    Tier.QUARANTINE: "The file couldn't be analysed, so nothing about it can be trusted.",
}
# Ink on Paper, Mist on Night (BRAND.md); tier colours chosen for 4.5:1 or
# more against their badge background, in both themes.
STYLE = """
:root { color-scheme: light dark; --ink: #0B1F33; --paper: #FFFFFF; --muted: #4A5868;
  --line: #D5DDE6; --signal: #F59E0B; --soft: #F4F7FA;
  --clean: #1B6E3A; --review: #8A4B00; --flagged: #B42318; --quarantine: #6B21A8; }
@media (prefers-color-scheme: dark) {
  :root { --ink: #E6EDF5; --paper: #0D1117; --muted: #A5B3C2; --line: #2A3441;
    --soft: #161B22; --signal: #FBBF24;
    --clean: #4ADE80; --review: #FBBF24; --flagged: #F87171; --quarantine: #C4B5FD; }
}
* { box-sizing: border-box; }
body { margin: 0 auto; max-width: 64rem; padding: 2rem 1.25rem 4rem; color: var(--ink);
  background: var(--paper);
  font: 16px/1.55 Inter, system-ui, -apple-system, "Segoe UI", sans-serif; }
h1 { font-size: 1.6rem; margin: 0 0 .25rem; }
h2 { font-size: 1.25rem; margin: 2.5rem 0 .5rem; padding-top: 1rem;
  border-top: 1px solid var(--line);
  overflow-wrap: anywhere; }
h3 { font-size: 1.05rem; margin: 1.75rem 0 .5rem; }
.meta, .muted { color: var(--muted); }
table { border-collapse: collapse; width: 100%; margin: .5rem 0 1rem; font-size: .95rem; }
th, td { text-align: left; padding: .4rem .6rem; border-bottom: 1px solid var(--line);
  vertical-align: top; overflow-wrap: anywhere; }
th { font-weight: 600; }
.tier { display: inline-block; font-weight: 700; padding: .1rem .6rem; border-radius: 999px;
  border: 2px solid currentColor; text-transform: uppercase; letter-spacing: .04em;
  font-size: .85rem; }
.tier-clean { color: var(--clean); } .tier-review { color: var(--review); }
.tier-flagged { color: var(--flagged); } .tier-quarantine { color: var(--quarantine); }
.tier-incomplete { color: var(--muted); border-style: dashed; }
.incomplete-note { border-left: 4px dashed var(--muted); padding: .25rem .75rem; }
.incomplete-note .label { font-weight: 700; }
.finding { border: 1px solid var(--line); border-left: 4px solid var(--signal); border-radius: 6px;
  padding: .75rem 1rem; margin: 1rem 0; background: var(--soft); }
.finding h4 { margin: 0 0 .35rem; font-size: 1rem; }
.finding .body { display: flex; gap: 1rem; flex-wrap: wrap; }
.finding .text { flex: 1 1 22rem; min-width: 0; }
.finding figure { flex: 0 1 26rem; margin: 0; }
.finding img { max-width: 100%; height: auto; border: 1px solid var(--line); background: #fff; }
figcaption { font-size: .85rem; color: var(--muted); }
pre { white-space: pre-wrap; overflow-wrap: anywhere; background: var(--paper);
  border: 1px solid var(--line); border-radius: 4px; padding: .5rem .75rem; margin: .35rem 0 .75rem;
  font: .9rem/1.45 ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
ul { padding-left: 1.25rem; }
code { font: .9em ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
.esc { color: var(--review); border-bottom: 1px dotted currentColor;
  font: .9em ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
.warning { border-left: 4px solid var(--signal); padding: .25rem .75rem; }
"""


def render(items: Sequence[ReportItem], images: Images | None = None) -> str:
    from pdf_probe import __version__

    images = images or {}
    noun = "file" if len(items) == 1 else "files"
    title = items[0].path if len(items) == 1 else f"{len(items)} files"
    parts = [
        "<!DOCTYPE html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        f'<meta http-equiv="Content-Security-Policy" content="{CSP}">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        '<meta name="referrer" content="no-referrer">',
        f"<title>pdf-probe report: {escape(show_invisible(title))}</title>",
        f"<style>{STYLE}</style>",
        "</head>",
        "<body>",
        "<h1>pdf-probe report</h1>",
        f'<p class="meta">pdf-probe {escape(__version__)} · {len(items)} {noun}</p>',
        f'<p class="warning">{escape(WARNING)}</p>',
    ]
    if len(items) > 1:
        parts += [
            "<table>",
            "<thead><tr><th>File</th><th>Verdict</th><th>Findings</th></tr></thead>",
            "<tbody>",
            *(
                f'<tr><td><a href="#file-{index}">{_shown(item.path)}</a></td>'
                f"<td>{_badges(item.result.verdict)}</td>"
                f"<td>{escape(_counts(item.result) or 'none')}</td></tr>"
                for index, item in enumerate(items)
            ),
            "</tbody></table>",
        ]
    for index, item in enumerate(items):
        parts += _file(index, item, images)
    parts += ["</body>", "</html>"]
    return "\n".join(parts) + "\n"


def _file(index: int, item: ReportItem, images: Images) -> list[str]:
    result = item.result
    tier = result.verdict.tier
    out = [
        f'<h2 id="file-{index}">{_shown(item.path)}</h2>',
        f"<p>{_badges(result.verdict)} {escape(_MEANING[tier])}</p>",
    ]
    if result.verdict.incomplete:
        summary = f"{INCOMPLETE_MEANING} {incomplete_summary(result.verdict)}."
        out.append(
            f'<p class="incomplete-note"><span class="label">Incomplete:</span> '
            f"{escape(summary)}</p>"
        )
    if result.verdict.reasons:
        out.append(
            "<ul>" + "".join(f"<li>{_shown(r)}</li>" for r in result.verdict.reasons) + "</ul>"
        )
    if result.error:
        out.append(f"<p>Could not analyse: {_shown(result.error)}</p>")
    out += [
        "<table><thead><tr><th>Pages</th><th>Profile</th><th>SHA-256</th>"
        "<th>Markdown tokens</th><th>Plain-text tokens</th></tr></thead><tbody>",
        f"<tr><td>{result.pages}</td><td>{escape(result.profile)}</td>"
        f"<td><code>{escape(result.sha256)}</code></td>"
        f"<td>{_number(result.stats.content_tokens)}</td><td>{_number(result.stats.text_tokens)}</td></tr>",
        "</tbody></table>",
    ]
    findings = sorted(result.findings, key=lambda f: (-f.severity.rank, f.id))
    if not findings:
        out.append('<p class="muted">No findings.</p>')
    else:
        out.append("<h3>Findings</h3>")
        out += [
            _finding(item.path, finding, images.get((item.path, finding.id)))
            for finding in findings
        ]
    if result.gaps:
        out.append("<h3>Analysis gaps</h3><ul>")
        out += [f"<li>{_shown(gap.step)}: {_shown(gap.reason)}</li>" for gap in result.gaps]
        out.append("</ul>")
    omitted = _omissions(result)
    if omitted:
        out.append("<h3>Left out of the Markdown</h3><ul>" + "".join(omitted) + "</ul>")
    return out


def _finding(path: str, finding: Finding, image: bytes | None) -> str:
    where = (
        f"page {finding.page}" if finding.page is not None else (finding.location or "the document")
    )
    signals = "".join(
        f"<li>{escape(_KINDS[s.kind])}: <code>{escape(s.name)}</code>"
        + (f", {_shown(s.detail)}" if s.detail else "")
        + "</li>"
        for s in finding.signals
    )
    text = [
        f"<h4>{escape(finding.id)} · {escape(finding.severity.value)} · "
        f"{escape(finding.title)}</h4>",
        f'<p class="muted">{_shown(where)}</p>',
        f"<ul>{signals}</ul>" if signals else "",
    ]
    if finding.explanation:
        text.append(f"<p>Lowered: {escape(finding.explanation)}</p>")
    if finding.excerpt:
        text.append(
            '<p class="muted">The text concerned (from the document; untrusted):</p>'
            f"<pre>{_shown(finding.excerpt)}</pre>"
        )
    if finding.decoded:
        label = "What a person sees:" if finding.decoded_is_shown else "Decoded:"
        text.append(f'<p class="muted">{label}</p><pre>{_shown(finding.decoded)}</pre>')
    figure = ""
    if image is not None:
        hidden = finding.span_ids and finding.severity >= Severity.LOW
        caption = (
            "The page around the finding, as a person sees it. The text concerned leaves no "
            "visible mark inside the box."
            if hidden
            else "The page around the finding; the box marks it."
        )
        data = base64.b64encode(image).decode("ascii")
        alt = escape(show_invisible(where))
        figure = (
            f'<figure><img src="data:image/png;base64,{data}" alt="Crop of {alt} '
            f'around finding {escape(finding.id)}">'
            f"<figcaption>{escape(caption)}</figcaption></figure>"
        )
    body = f'<div class="text">{"".join(text)}</div>{figure}'
    return f'<section class="finding"><div class="body">{body}</div></section>'


def _omissions(result: ScanResult) -> list[str]:
    counts: dict[tuple[OmissionKind, str], list[int]] = {}
    for omission in result.omissions:
        counts.setdefault((omission.kind, omission.reason), []).append(omission.page or 0)
    return [
        f"<li>{escape(kind.value.replace('_', ' '))}: {escape(reason)}, {len(pages)}×</li>"
        for (kind, reason), pages in sorted(
            counts.items(), key=lambda kv: (kv[0][0].value, kv[0][1])
        )
    ]


def _shown(text: str) -> str:
    """PDF or file-system text as HTML: escaped, with every character a reader
    wouldn't see as itself shown as a marked escape named on hover."""
    out = []
    for token, _, char in shown_tokens(text, keep="\n\t"):
        if char is None:
            out.append(escape(token))
        else:
            name = unicodedata.name(char, "")
            label = f"U+{ord(char):04X} {name}".strip()
            out.append(f'<span class="esc" title="{escape(label)}">{escape(token)}</span>')
    return "".join(out)


def _badge(tier: Tier) -> str:
    return f'<span class="tier tier-{tier.value}">{tier.value}</span>'


def _badges(verdict: Verdict) -> str:
    incomplete = (
        ' <span class="tier tier-incomplete">incomplete</span>' if verdict.incomplete else ""
    )
    return _badge(verdict.tier) + incomplete


def _counts(result: ScanResult) -> str:
    counts: dict[Severity, int] = {}
    for finding in result.findings:
        counts[finding.severity] = counts.get(finding.severity, 0) + 1
    return ", ".join(f"{counts[s]} {s.value}" for s in reversed(Severity) if s in counts)


def _number(value: int | None) -> str:
    return f"≈{value:,}" if value is not None else "–"
