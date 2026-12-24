# Architecture

This document describes how `pdf_probe` is put together internally. It's aimed at contributors; for installation and usage, see the [README](../README.md).

## Overview

`pdf_probe` is built as an object-oriented, stage-based pipeline rather than one large script. A single run:

1. Parses CLI arguments into an immutable `Config` (`pdf_probe/cli.py`, `pdf_probe/config.py`).
2. Builds an `ExecutionContext` bundling the config, logger, error handler, and artifact manager (`pdf_probe/context.py`).
3. Runs a fixed, ordered `Pipeline` of `Stage` objects against a shared `PipelineData` object (`pdf_probe/pipeline/`).
4. Writes the resulting Markdown report to disk via the `ArtifactManager` (`pdf_probe/artifacts.py`).

`Application` (`pdf_probe/application.py`) drives steps 2–4 and enforces the CLI's I/O contract (exit codes per D-008): on success, print only the output path to stdout and return `0`. On failure, print one `pdf-probe: error: ...` line to stderr (the traceback only with `--verbose`), write nothing, and return `2` for a missing or non-file input or `3` when the file couldn't be analysed or the report couldn't be written. pdf-probe fails closed (D-007): it never reports a file it couldn't analyse as if it were clean. `build_report()` in the same module is a stable entry point for callers that want the rendered Markdown directly, without writing it to disk or going through the CLI.

## Directory map

```
pdf_probe/
├── cli.py                       # argparse: CLI args -> Config
├── application.py               # Application: validate input, run pipeline, write output
├── config.py                    # Config: immutable per-run configuration
├── context.py                   # ExecutionContext: config + logger + error handler + artifacts
├── errors.py                    # PdfProbeError hierarchy + ErrorHandler
├── exit_codes.py                # EXIT_OK / EXIT_FINDINGS / EXIT_USAGE / EXIT_NOT_ANALYSED (D-008)
├── taxonomy.py                  # Technique and Channel: what a document hides, and where
├── model.py                     # Document model (spans, pages, channels) and ScanResult, with JSON
├── extract/
│   ├── document.py              # load(): the Document model, plus analysis gaps
│   ├── spans.py                 # pdfium: text spans with rendering attributes, painted objects
│   ├── channels.py              # pypdf: metadata, XMP, annotations, forms, bookmarks, attachments, alt text
│   ├── active.py                # pypdf: JavaScript, launch/URI/submit actions, XFA, embedded files
│   ├── fonts.py                 # pypdf: fonts whose ToUnicode map contradicts their glyph names
│   ├── structure.py             # Revisions, signatures, unreferenced objects (bounded walk)
│   └── pdfobjects.py            # Defensive, bounded access to pypdf objects from untrusted files
├── render.py                    # Render diff: each span's ink, page rendered with vs without text
├── detectors/
│   ├── __init__.py              # Detector protocol, @register, run_all(), stable finding ids
│   ├── builtin.py               # The built-in detector modules, in registration order
│   ├── visibility.py            # Hidden text: attribute explainers + render evidence, grouped
│   ├── explanations.py          # Benign explanations (OCR layer, ...) that lower, never remove
│   ├── unicode.py               # Invisible Unicode: tags, zero-width runs, bidi overrides, look-alikes
│   ├── glyphs.py                # ToUnicode remapping: text that shows one thing and extracts another
│   ├── channels.py              # Side-channel payloads, hidden annotations, active content
│   ├── structure.py             # Changed after signing, unreferenced text streams, extractor disagreement
│   └── semantic.py              # refine(): attaches wording evidence; visible instruction-like text
├── semantic.py                  # Rules engine: built-in and user TOML rules, base64 rescan
├── policy.py                    # Policy (TOML), severity raise, two-kind rule, allowlists, verdict
├── api.py                       # scan() and inspect(): profiles, limits, quarantine on failure
├── content.py                   # Content Markdown: visible spans only, reading order, verdict header
├── sandbox.py                   # Runs the analysis in a child process (python -P -m pdf_probe.sandbox)
├── batch.py                     # Many files: collect PDFs from directories, scan in parallel, in order
├── rules/                       # Built-in rules: common.toml and one file per language
├── text.py                      # Neutralises control characters in untrusted text
├── logging_.py                  # Logger: thin wrapper around `logging`
├── progress.py                  # ProgressReporter implementations (bar / logging)
├── artifacts.py                 # ArtifactManager: the one place output is written to disk
├── tools.py                     # ExternalTool: invokes pdfinfo/pdftotext/qpdf
├── values.py                    # PdfValueFormatter: normalizes/humanizes extracted values
├── markdown.py                  # MarkdownReport: builds the output document section by section
├── __main__.py                  # `python -m pdf_probe` entry point
└── pipeline/
    ├── pipeline.py              # Pipeline: stage order, execution, error routing
    ├── stage.py                 # Stage: the abstract base every stage implements
    ├── data.py                  # PipelineData: mutable state threaded through the pipeline
    └── stages/
        ├── load_document.py     # Opens the PDF, decrypts it if needed
        ├── file_inspection.py   # Filesystem facts: size, SHA-256, mtime
        ├── text_extraction.py   # Per-page text via pypdf, falling back to pdftotext
        ├── metadata.py          # Document info dict, XMP, catalog/trailer
        ├── outline.py           # Bookmarks and named destinations
        ├── embedded_content.py  # Attachments and form fields
        ├── page_inspection.py   # Per-page boxes, image counts (never decoded), annotations
        ├── external_tools.py    # Runs pdfinfo / qpdf to enrich the full report
        ├── slim_report.py       # Terminal stage: builds the default report
        ├── full_report.py       # Terminal stage: builds the --full report
        └── report_sections.py   # Sections both reports share (Analysis Gaps)

tests/
├── conftest.py               # PDF fixtures (SamplePdfFactory, hostile payload PDFs), make_context
├── markdown_structure.py     # Parses reports with a CommonMark parser to inspect real structure
├── test_infrastructure.py    # Unit tests: Logger, ErrorHandler, ExternalTool, Pipeline, progress
├── test_integration.py       # Integration tests: stages against a real PdfReader
├── test_e2e.py               # End-to-end tests: full CLI runs, exit codes, analysis gaps
├── test_report_forgery.py    # End-to-end: PDF content can't shape report structure (D-009)
├── test_escaping.py          # Unit tests for escape_inline/escape_block/code spans
├── test_text_normalization.py # Unit tests for whitespace normalisation of extracted text
├── test_markdown_report.py   # Unit tests for MarkdownReport
├── test_value_formatter.py   # Unit tests for PdfValueFormatter
├── test_cli.py               # Unit tests for argument parsing and --help
├── test_version.py           # The version comes from pyproject via installed metadata
├── bench/                    # Unit tests for the benchmark harness (marked bench and unit)
└── scripts/                  # Unit tests for the repository tooling in scripts/

bench/                        # Benchmark harness (not in the wheel); see "Benchmark harness"
```

## Pipeline & stages

`Pipeline.build()` (`pdf_probe/pipeline/pipeline.py`) assembles the stages in a fixed execution order, chosen for correctness (e.g. the document must be loaded before anything else can run):

```
LoadDocumentStage → FileInspectionStage → TextExtractionStage → MetadataStage
  → OutlineStage → EmbeddedContentStage → PageInspectionStage → ExternalToolsStage
  → SlimReportStage (default) | FullReportStage (--full)
```

This execution order is independent of the *rendered report's* section order, which the terminal report stage (`SlimReportStage` or `FullReportStage`) decides for itself once every extraction stage has finished.

Each stage reads and writes fields on the shared `PipelineData` object and describes itself for progress reporting via two methods:

- `get_stage_name()` — a noun phrase (e.g. `"File Inspection"`) used in `--verbose`'s `"Running stage: ..."` log lines.
- `get_action_string()` — a present-tense phrase (e.g. `"Inspecting file"`) shown in the progress bar.

### Stage criticality and analysis gaps

Every stage has a class attribute `critical` (default `True`). A critical stage's failure means the file couldn't be analysed: the error propagates and the CLI exits `3`. Stages that only enrich the report set `critical = False`: `MetadataStage`, `OutlineStage`, `EmbeddedContentStage`, `PageInspectionStage` and `ExternalToolsStage`. If one fails, `Pipeline` records an `AnalysisGap` (stage, title, one-line reason) in `PipelineData.analysis_gaps` and carries on. Both report stages render an "Analysis Gaps" section near the top, and show values that depend on a failed stage as `Unknown` (slim) or "Not available" (full) instead of empty. `PipelineData.failed(stage_name)` tells a report stage whether a stage's data is missing.

## Shared infrastructure

### Execution context

`ExecutionContext` (`pdf_probe/context.py`) bundles the `Config`, `Logger`, `ErrorHandler`, and `ArtifactManager` that stages depend on. It's built once per run via `ExecutionContext.create()`, and every stage receives it at construction time instead of a long, unrelated argument list.

### Logging

`Logger` (`pdf_probe/logging_.py`) is a thin, injectable wrapper around the standard library's `logging` module, configured once from `--verbose` (`DEBUG` if set, `INFO` otherwise). Each stage gets its own `Logger.get(type(self).__name__)`, so log lines are automatically attributed to the stage that emitted them (e.g. `pdf_probe.ExternalToolsStage: ...`). Verbose output never touches stdout — pdf-probe's CLI contract reserves stdout for the final report path on success.

### Error handling

`ErrorHandler` (`pdf_probe/errors.py`) reports and formats `PdfProbeError`s uniformly, tagging each with the stage (or test) that raised it. `PdfProbeError` carries a `component`, whether it's `recoverable`, and an optional wrapped `cause`. `ErrorHandler.handling()` is the one place exception-to-log translation happens: a `PdfProbeError` is re-raised unless marked recoverable; any other exception is wrapped in a `StageExecutionError` first. The pipeline runs every critical stage under `error_handler.handling(stage.name)`, and every non-critical stage through `error_handler.attempt()`, which returns the failure instead of raising it. Recoverable errors are logged as warnings. Fatal ones are logged only at `DEBUG`, because whoever catches them (the CLI) reports them.

### Progress reporting

By default, a live progress bar (`ProgressBarReporter`, `pdf_probe/progress.py`) redraws in place on stderr as each stage runs, with an animated `.`/`..`/`...` suffix on the current action, and disappears cleanly once the run finishes. Under `--verbose`, the bar is replaced by `LoggingProgressReporter`, which emits one `DEBUG`-level log line per stage instead (a redrawing bar would just collide with detailed log output). When stderr isn't a terminal (CI logs, agents capturing output), the bar draws nothing at all, so a default run's stderr is just the summary line. A final summary (`"Pipeline complete: N/M stages succeeded"`, naming any optional stages that failed) is always logged at `INFO` regardless of which reporter is in use. pypdf's own warnings about malformed files are routed through the same handler and shown only with `--verbose`, but only when nothing else has configured logging (the CLI). A host application using `build_report()` keeps its own pypdf logging. Every log line goes through a formatter that neutralises control characters (`pdf_probe/text.py`).

### External tools

`ExternalTool` (`pdf_probe/tools.py`) resolves and invokes `pdfinfo`, `pdftotext`, and `qpdf` via `PATH`. A few things worth knowing if you touch this file:

- **Password forwarding**: `password_args()` builds each tool's own password flag (`-upw <password>` for the poppler tools, `--password=<password>` for `qpdf`). Every call site that shells out for an encrypted PDF must include this, or that tool silently fails to decrypt it even though `pypdf` itself has the right password.
- **Timeout**: every invocation runs under a 30-second timeout (`_TIMEOUT_SECONDS`), so a hung or adversarial PDF can't block a run indefinitely. A timeout is logged at `WARNING` (visible without `--verbose`, since it's an anomalous event, unlike a tool simply not being on `PATH`) and reported back as a failed `ToolResult` rather than raised — a stage doesn't fail just because an optional enrichment tool did.
- **Log redaction**: `_redact()` masks password values before any command is logged, so `--verbose` never leaks a PDF password to stderr. Any new log line that includes a full command must go through it.

### Reporting & artifacts

`MarkdownReport` (`pdf_probe/markdown.py`) builds the output document section by section. PDF-derived text is untrusted (D-009), so its section builders (`title`, `heading`, `bullets`, `list_section`) escape every plain `str` they receive. Only values wrapped in `Markdown`, such as code spans from `MarkdownReport.code()`, pass through unchanged. `escape_block()` escapes multi-line page text (used by `TextExtractionStage`). `paragraph()` and `raw()` take trusted text only. `PdfValueFormatter` (`pdf_probe/values.py`) normalizes and humanizes raw extracted values (dates, booleans, dictionaries) for display. `ArtifactManager` (`pdf_probe/artifacts.py`) is the one place output is written to disk, atomically (a temporary file in the same directory, then `os.replace`), so a failed write leaves no partial report. It resolves symlinks first and gives the file the mode a plain write would (the existing file's, or `0o666 & ~umask`) — today that's exactly one artifact per run (the Markdown report), but funneling every write through it gives future artifact types one consistent place to land.

## Testing

The test suite is plain pytest: `assert`, fixtures in `tests/conftest.py`, and `parametrize`. Each module declares its category with a registered marker (`pytestmark = pytest.mark.unit`, `integration`, or `e2e`), so `pytest -m <category>` runs one category. Together the three markers cover the whole suite.

- **Unit tests** (`test_infrastructure.py`, `test_escaping.py`, `test_text_normalization.py`, `test_markdown_report.py`, `test_value_formatter.py`, `test_cli.py`, `test_version.py`) exercise a single class or function in isolation.
- **Integration tests** (`test_integration.py`) run one or more stages directly against a real `PdfReader`, skipping the CLI/`Application` layer. The `make_context` fixture builds the `ExecutionContext` a stage needs.
- **End-to-end tests** (`test_e2e.py`, `test_report_forgery.py`) run the full CLI or `build_report()` against real, on-disk PDFs built in `tests/conftest.py`. The forgery tests build a hostile PDF and a benign twin with the same layout, parse both reports with markdown-it-py (`tests/markdown_structure.py`), and require identical headings, bullet labels and block structure.
- **Script tests** (`tests/scripts/`, marked `unit`) cover the repository tooling below. They load each script from `scripts/` by path (it isn't a package) through the `load_script` fixture, and never touch the network or GitHub.

## Benchmark harness

`bench/` measures detection quality (D-011): per-technique recall, document-level false-positive rate on benign documents, and latency, for pdf-probe and competing tools. It is a separate top-level package, excluded from the wheel (`[tool.setuptools.packages.find]` only includes `pdf_probe*`). It runs pdf-probe through its CLI like any other tool and imports only pdf-probe's public vocabulary (`pdf_probe.taxonomy`), never its internals. Its code is linted, formatted and type-checked like the package. Its tests live in `tests/bench/`.

- `bench/taxonomy.py`: re-exports `Technique` (how a payload is hidden) and `Channel` (where it lives) from `pdf_probe.taxonomy`, so corpora and results use exactly the labels the scanner reports.
- `bench/manifest.py`: `CorpusEntry`, one line of a corpus's JSONL manifest, with validation that names the offending line.
- `bench/generate/`: the synthetic attack corpus, one recipe per technique and channel, each with a matched benign confounder.
- `bench/fetch.py`: downloads a pinned corpus, verifying SHA-256 and the `%PDF-` signature without parsing the files.
- `bench/crackedpdfs.py`: the pinned CrackedPDFs sample, with label mapping and safe streaming extraction of sampled members from the dataset's tarballs.
- `bench/adapters/`: one `Adapter` per detector (pdf-probe and the competitors), which builds the tool's command line and maps its output to `flagged`/`reported`. Tools always run as subprocesses; competitors live in pinned venvs (`bench/tools.toml`, `bench/tools.py`).
- `bench/runner.py`, `bench/metrics.py`, `bench/report.py`: run adapters over corpora, compute recall/FPR/paired accuracy/latency, and render the Markdown summary from the results JSON.
- `bench/corpora/` holds committed manifests (SHA-256 pins, never PDFs). `bench/results/` holds committed result summaries. `bench/.cache/` (git-ignored) holds the untrusted PDFs and the tools' virtualenvs.

See [`bench/README.md`](../bench/README.md) for commands and safety rules.

## Repository tooling

Outside the `pdf_probe` package, the repository carries tooling that keeps
it healthy and its public face accurate. None of it ships in the wheel.

```
scripts/
├── check_licenses.py           # dependency-licence gate (nox -s licenses; D-003)
├── check_repo_consistency.py   # cross-file consistency checks (nox -s consistency; D-015)
├── changelog_section.py        # extracts a version's CHANGELOG section (release notes)
├── backfill_release.sh         # notes-only GitHub Release for an old tag (dry run unless --yes)
├── github_settings.py          # diff/apply .github/repository.toml against GitHub
└── render_brand_assets.sh      # docs/brand/*.svg -> PNGs + assets.lock

.github/
├── repository.toml             # GitHub settings as code: About, topics, labels, rulesets, security
├── workflows/                  # tests+lint, CodeQL, Scorecard, links, release, wiki-sync
├── scripts/sync_wiki.sh        # mirrors docs/wiki/ into the GitHub wiki
├── ISSUE_TEMPLATE/             # issue forms (bug, detection gap, false positive, ...)
└── dependabot.yml

docs/
├── brand/                      # logo/banner/social SVG sources, generated PNGs, BRAND.md
└── wiki/                       # source of the GitHub wiki (published by wiki-sync.yml)
```

Single sources of truth:

- **Formatting and linting:** `.pre-commit-config.yaml`, which runs on
  commit, in `nox -s lint`, and in CI.
- **GitHub settings:** `.github/repository.toml`.
- **Wiki:** `docs/wiki/`.
- **Brand images:** `docs/brand/*.svg`.
- **Version:** `pyproject.toml`. `pdf_probe.__version__` reads the installed
  metadata, and CITATION.cff, SECURITY.md and CHANGELOG are checked against
  it.

`nox -s consistency` fails when restated facts drift apart. Every GitHub
Actions workflow pins its actions to commit SHAs and declares
least-privilege permissions.
