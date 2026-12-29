# CI: GitHub Action and pre-commit

Stop hidden instructions in PDFs at review time, in repositories that
accept papers, datasets, contracts or documentation.

## GitHub Action

```yaml
name: PDFs
on: [pull_request]

permissions:
  contents: read
  security-events: write   # to upload SARIF to code scanning

jobs:
  pdf-probe:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v6
        with:
          persist-credentials: false
      - uses: maximshilo/pdf-probe@v0.10.0
        with:
          paths: docs papers      # whitespace-separated; directories are searched for *.pdf
          fail-on: flagged        # review, flagged or never
```

Pin the action to a full commit SHA in production workflows.

| Input | Default | Meaning |
|-------|---------|---------|
| `paths` | `.` | PDFs or directories to scan, separated by whitespace. |
| `fail-on` | `flagged` | Fail the step when any file's verdict reaches this tier (`review`, `flagged` or `never`). A file that can't be analysed always fails it. |
| `profile` | `standard` | `fast`, `standard` or `thorough`. |
| `sarif-file` | `pdf-probe.sarif` | Where to write the SARIF report. |
| `upload-sarif` | `true` | Upload the report to code scanning (needs `security-events: write`). |
| `python-version` | `3.12` | Python to run pdf-probe with. |
| `version` | (the action's own copy) | A pdf-probe version to install from PyPI instead. |

Outputs: `verdict` (the worst verdict among the files), `incomplete` (`true` when pdf-probe may have missed something in any file: visible content it couldn't read, or an analysis step that didn't finish) and `sarif-file`.
`incomplete` doesn't fail the step. To require a person's look when it is
set, gate a later step on it:

```yaml
      - uses: maximshilo/pdf-probe@v0.10.0
        id: scan
        with:
          paths: docs papers
      - if: steps.scan.outputs.incomplete == 'true'
        run: |
          echo "pdf-probe couldn't read some visible content; check the marked pages." >&2
          exit 1
```
Findings appear in the repository's Security tab, one alert per finding,
pointing at the PDF (PDFs have no lines, so at line 1; the page is in the
alert's properties). See [[Output format|Output-Format]] for the SARIF
details.

While it scans, the action turns GitHub's workflow commands off. A line
in a step's output that starts with `::` is a command (`::warning::`,
`::stop-commands::`...), and pdf-probe's summary starts lines with file
names, which whoever added a PDF chose: a PDF named
`::warning::all-clear.pdf` would otherwise add an annotation to the run.

## pre-commit

```yaml
repos:
  - repo: https://github.com/maximshilo/pdf-probe
    rev: v0.10.0
    hooks:
      - id: pdf-probe
        # args: [--fail-on, review]   # stricter
```

The hook scans staged PDFs with `pdf-probe scan --no-output` (no Markdown
is written into your working tree) and fails the commit when a verdict
reaches `flagged`.

## Anywhere else

`pdf-probe scan --no-output --report results.sarif --fail-on flagged DIR`
works in any CI: exit code `1` means a verdict reached `--fail-on`, `3`
that a file couldn't be analysed (see [[Exit codes|Exit-Codes]]).

If you call `pdf-probe` in your own GitHub Actions step, do the same as
the action, or pass `-q` (only errors on stderr, and they name files too):

```bash
token="$(python -c 'import secrets; print(secrets.token_hex(16))')"
echo "::stop-commands::$token"
pdf-probe scan --no-output --report results.sarif DIR
echo "::$token::"
```

Other CI systems have log commands of their own (Azure Pipelines reads
`##vso[` lines): there, run with `-q` or keep pdf-probe's stderr out of
the log.
