# Usage

## Command line

```bash
pdf-probe input.pdf
```

This writes a **slim report** to `input.md` next to the PDF and prints the
report's path on stdout.

| Option | Description |
|--------|-------------|
| `pdf` | Path to the source PDF. |
| `-o`, `--output PATH` | Where to write the report. Defaults to `<pdf>.md`, or `<pdf>.full.md` with `--full`. |
| `--password PASSWORD` | Password for encrypted PDFs. Also passed to `pdfinfo`, `pdftotext` and `qpdf`. Never written to logs. |
| `--full` | Write the exhaustive forensic report instead of the slim one. |
| `-v`, `--verbose` | Debug logging on stderr. stdout still only ever contains the output path. |

Examples:

```bash
pdf-probe report.pdf -o out/report.md       # choose the output path
pdf-probe report.pdf --full                 # writes report.full.md
pdf-probe locked.pdf --password 's3cret'    # encrypted PDF
```

When stderr is a terminal, a progress bar is shown while pdf-probe runs and
erased when it finishes. When stderr is redirected or captured (CI logs,
agents), there is no progress output: a successful run prints a single
`Pipeline complete` line. With `--verbose`, one log line per stage is
shown instead.

If the PDF can't be analysed, pdf-probe prints a one-line error on stderr,
writes no report, and exits with `3`. See [[Exit codes|Exit-Codes]].

## Python API

```python
from pathlib import Path
from pdf_probe import build_report

markdown = build_report(
    pdf_path=Path("report.pdf"),
    output_path=Path("report.md"),  # only shown in the --full report; nothing is written
    password="",
    full=False,
)
```

`build_report` returns the rendered Markdown without writing any file. If
the file can't be analysed, it raises `pdf_probe.errors.PdfProbeError`. A
failed optional step doesn't raise: it appears in the report's
**Analysis Gaps** section (see [[Exit codes|Exit-Codes]]).
`pdf_probe.__version__` gives the installed version.

> [!NOTE]
> The API will change in upcoming releases: a `scan()` function returning
> structured results (findings, verdict, Markdown) is planned. See
> [[Roadmap]].
