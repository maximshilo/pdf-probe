<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/brand/banner-dark.png">
    <img alt="pdf-probe: safe, token-efficient PDFs for AI agents" src="docs/brand/banner.png" width="100%">
  </picture>
</p>

<p align="center">
  <a href="https://github.com/maximshilo/pdf-probe/actions/workflows/tests.yml"><img alt="Tests" src="https://github.com/maximshilo/pdf-probe/actions/workflows/tests.yml/badge.svg?branch=main"></a>
  <a href="https://github.com/maximshilo/pdf-probe/actions/workflows/codeql.yml"><img alt="CodeQL" src="https://github.com/maximshilo/pdf-probe/actions/workflows/codeql.yml/badge.svg?branch=main"></a>
  <a href="https://scorecard.dev/viewer/?uri=github.com/maximshilo/pdf-probe"><img alt="OpenSSF Scorecard" src="https://api.scorecard.dev/projects/github.com/maximshilo/pdf-probe/badge"></a>
  <a href="https://codecov.io/gh/maximshilo/pdf-probe"><img alt="Coverage" src="https://codecov.io/gh/maximshilo/pdf-probe/branch/main/graph/badge.svg"></a>
  <br>
  <a href="https://github.com/maximshilo/pdf-probe/blob/main/pyproject.toml"><img alt="Python versions" src="https://img.shields.io/python/required-version-toml?tomlFilePath=https%3A%2F%2Fraw.githubusercontent.com%2Fmaximshilo%2Fpdf-probe%2Fmain%2Fpyproject.toml"></a>
  <a href="https://github.com/maximshilo/pdf-probe/releases"><img alt="Latest release" src="https://img.shields.io/github/v/release/maximshilo/pdf-probe"></a>
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/github/license/maximshilo/pdf-probe"></a>
  <a href="https://github.com/astral-sh/ruff"><img alt="Ruff" src="https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json"></a>
</p>

**pdf-probe** turns PDFs into compact Markdown that AI agents can read at a
fraction of the token cost of a raw document, and is growing into a safety
gateway that reports hidden and injected content before it reaches your
agent.

> [!IMPORTANT]
> **Project status: early development (0.3.x).** pdf-probe extracts a PDF's
> text and metadata into a compact Markdown report that the PDF can't
> tamper with. It does **not yet detect hidden text or prompt-injection
> attempts**, so don't rely on it to make untrusted PDFs safe. Detection is
> the focus of 0.4. A [benchmark harness](bench/README.md) already measures
> detection quality against other tools, and its
> [baseline](bench/results/2026-12-23-baseline.md) sets the bar 0.4 has to
> beat. See the [roadmap](https://github.com/maximshilo/pdf-probe/wiki/Roadmap).

## Why pdf-probe

PDFs are a common way to get instructions in front of an AI agent without
anyone noticing: white-on-white text, text placed off the page, invisible
layers, instructions in metadata. A person reviewing the document sees
nothing unusual, while the model reads everything. Raw PDFs are also an
expensive way to spend a context window.

pdf-probe's goal is to sit between untrusted PDFs and your agents and hand
over:

1. **Clean Markdown** containing only what a human reader would actually
   see.
2. **A findings report** showing where hidden or injected content is, and
   why it was flagged.
3. **An explainable verdict**, so pipelines can decide what to do.

All of it runs locally, with permissively licensed dependencies only.

## Quick start

pdf-probe needs Python 3.11+. It isn't on PyPI yet, so install it from
GitHub:

```bash
pip install "git+https://github.com/maximshilo/pdf-probe.git"
# or, from a clone: pip install .
```

Then point it at a PDF:

```bash
pdf-probe report.pdf             # writes report.md and prints its path
pdf-probe report.pdf --full      # exhaustive forensic report: report.full.md
```

## What you get today

The default **slim report** contains:

- the document's metadata: title, author, dates, producer
- a technical summary: PDF version, page count, encryption, permissions
- extraction notes and a structure summary: bookmarks, attachments, forms,
  images, annotations
- the full extracted text, page by page

Text from the PDF is escaped, so a document can't add headings, lists,
Markdown links or HTML to the report, and control characters are made inert. The slim report has no local paths or
timestamps: the same PDF always produces the same report.

Excerpt:

```markdown
## Core Metadata

- Title: E2E Sample PDF
- Author: pdf-probe test suite

## Technical Summary

- PDF header: `%PDF-1.3`
- Number of pages: `2`
- Encrypted: No

## Text Content

### Page 1

Page one content.
```

`--full` adds raw dumps of the document information dictionary, XMP
metadata, the PDF catalog and trailer, per-page details and, when
installed, the output of `pdfinfo` and `qpdf`. See
[Output format](https://github.com/maximshilo/pdf-probe/wiki/Output-Format)
for every section.

## Usage

| Option | Description |
|--------|-------------|
| `-o`, `--output PATH` | Output path. Defaults to `<pdf>.md`, or `<pdf>.full.md` with `--full`. |
| `--password PASSWORD` | Password for encrypted PDFs (never written to logs). |
| `--full` | Write the exhaustive report instead of the slim one. |
| `-v`, `--verbose` | Debug logging on stderr. stdout only ever contains the output path. |

Exit codes: `0` success, `2` usage error (including a missing input file),
`3` the file couldn't be analysed (damaged, wrong password, or the report
couldn't be written). pdf-probe fails closed: on `2` or `3` it prints one
line on stderr and writes no report. `1` is reserved for findings, once
detection lands.

From Python:

```python
from pathlib import Path
from pdf_probe import build_report

markdown = build_report(Path("report.pdf"), Path("report.md"), password="", full=False)
```

The [wiki](https://github.com/maximshilo/pdf-probe/wiki) covers
[installation](https://github.com/maximshilo/pdf-probe/wiki/Installation)
(including the optional `pdfinfo`, `pdftotext` and `qpdf` tools),
[usage](https://github.com/maximshilo/pdf-probe/wiki/Usage),
[exit codes](https://github.com/maximshilo/pdf-probe/wiki/Exit-Codes),
[how it works](https://github.com/maximshilo/pdf-probe/wiki/How-It-Works),
and the [FAQ](https://github.com/maximshilo/pdf-probe/wiki/FAQ).

## Contributing

Contributions are welcome. Start with [CONTRIBUTING.md](CONTRIBUTING.md).
Found a PDF that hides content pdf-probe should have caught? Please open a
[detection gap](https://github.com/maximshilo/pdf-probe/issues/new?template=detection_gap.yml)
report. Questions go to
[Discussions](https://github.com/maximshilo/pdf-probe/discussions).

This project follows a [code of conduct](CODE_OF_CONDUCT.md).

## Security

Please report vulnerabilities privately; see [SECURITY.md](SECURITY.md).

## License

[Apache-2.0](LICENSE). pdf-probe depends only on permissively licensed
packages, and CI enforces it. See [CHANGELOG.md](CHANGELOG.md) for release
history and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for how it's built.
