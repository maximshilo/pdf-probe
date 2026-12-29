# Architecture

This document describes how `pdf_probe` is put together internally. It's aimed at contributors; for installation and usage, see the [README](../README.md) and the [wiki](https://github.com/maximshilo/pdf-probe/wiki).

## Overview

pdf-probe is a library with a thin command line on top. `pdf_probe.scan(path)` does all the work and returns a `ScanResult`; the CLI (`pdf_probe/cli.py`) only parses arguments and presents results. A scan:

1. **Isolates.** `api.scan()` checks the file, hashes it, enforces the size limit, then starts a fresh child process (`python -P -m pdf_probe.sandbox`) and sends it a JSON request on stdin. Everything up to step 5 runs in that child, under a timeout and (on Linux) a memory limit. The child answers with JSON on stdout, which the parent parses strictly; it is never unpickled. A crash, hang, malformed answer or exceeded limit becomes a `quarantine` result with a one-line `error`, never an exception and never a clean result. The parent reads the child's stdout in a background thread as it arrives and kills the child as soon as it exceeds `MAX_RESULT_BYTES`, so it never buffers more than that; it then rejects answers that contradict themselves or the request (`api.inconsistency()`: a verdict that doesn't follow from the findings, findings on pages or spans the document doesn't have, content or a profile that wasn't asked for) as `quarantine`. What remains: a child compromised by a malicious PDF can't run code in the parent, but it can send a self-consistent false result (drop findings, change the content); only an operating-system sandbox around pdf-probe limits that.
2. **Extracts** the document model (`extract/document.py: load()`): pdfium gives the pages' text spans with their rendering attributes and the painted objects (each path with its shape: segments, curves, paint), and the pages' annotations; what annotations and form fields draw is read as spans from a throwaway copy of each such page with its appearances flattened into it (`extract/spans.py: with_appearances`, D-053); pypdf gives side-channel text, active content, each page's text as a second extractor sees it, font encodings, optional-content visibility and the file's structure. A failure in any pypdf part becomes an `AnalysisGap`; a file pdfium can't open is `quarantine`.
3. **Renders** each page twice with pdfium, with and without its text (`render.py`), and measures each span's ink: changed pixels, the largest change, ink per character, the background under it. Pages with annotations are also rendered without them, to measure what each annotation draws (D-052). A per-document time budget bounds the cost; pages past it are a gap.
4. **Detects** (`detectors/`): every registered detector reads the model (and the render evidence) and returns findings with typed evidence (`Signal`s). Checks the text layer can't settle may OCR a page region through `DetectionContext.ocr` (`ocr.py`): Tesseract, if installed, run as a subprocess on regions pdf-probe renders itself, under a timeout, a pixel cap and a per-document budget; anything that stops such a check is an analysis gap. Then each detector's optional `refine()` runs; the semantic detector uses it to attach wording evidence to the other detectors' findings. Before the detectors run, `api` finds the places the `unread` detector would mark (drawn text, handwriting, annotation drawings, picture pages) and, with Tesseract, reads them within `ocr.PLACES_BUDGET`, rendered with the page's own text off (`ocr_pages.read_places`, D-054); places read go to the detectors as `DetectionContext.ocr_places` (checked for wording, not marked), the rest are marked.
5. **Decides** (`policy.py: decide()`): the policy raises findings whose wording reads like an injection, caps `high` to findings with wording *and* another kind of evidence, applies allowlists, and picks the tier. With `content=True`, `content.py` renders the Markdown from the same span list, leaving out the spans of every `low`-or-higher finding; `layout/` puts the remaining spans in reading order (line fragments, then a recursive XY-cut into columns and rows, rotated margin text last) reflows each paragraph onto one line, and finds headings (from font statistics over the whole document), lists and tables (from rules and aligned columns, before the reading order), and leaves out running headers, footers and page numbers; underscores drawn as rules become `_` and struck words `~~…~~` (`layout/underscores.py`, `layout/strikes.py`), places pdf-probe couldn't read become `> pdf-probe: … not read.` notes and OCR'd places their text after `<!-- ocr -->`, where they are; pages are separated by `<!-- page N -->` markers.
6. The CLI writes the Markdown and any `--report` (`report/`) atomically (`io.py`), prints the path or the JSON on stdout and a summary on stderr, and maps the tier to an exit code (`exit_codes.py`: `0` ok, `1` the verdict reached `--fail-on`, `2` usage, `3` could not analyse).

## Directory map

```
pdf_probe/
├── __init__.py                  # Public API: scan, inspect, flatten, ScanResult, Policy, Limits, ...
├── __main__.py                  # `python -m pdf_probe`
├── api.py                       # scan(), inspect(), flatten(), page_crops(): profiles, limits,
│                                #   quarantine
├── sandbox.py                   # The analysis child: python -P -m pdf_probe.sandbox, JSON over pipes
├── batch.py                     # Many files: collect PDFs from directories, scan in parallel, in order
├── cli.py                       # argparse, stdout/stderr presentation, exit codes. No detection logic
├── mcp_server.py                # `pdf-probe mcp`: read_pdf/scan_pdf over MCP, allow-dirs, fail closed
├── hooks.py                     # `pdf-probe hook claude-code`: PDF reads rewritten to sanitised Markdown
├── doctor.py                    # `pdf-probe doctor`: versions, self-test, limits, optional parts
├── taxonomy.py                  # Technique and Channel: what a document hides, and where
├── model.py                     # Document model (spans, pages, channels, ...) and ScanResult, with JSON
├── extract/
│   ├── document.py              # load(): the Document model, plus analysis gaps
│   ├── spans.py                 # pdfium: text spans with rendering attributes, painted objects
│   ├── channels.py              # pypdf: metadata, XMP, annotations, forms, bookmarks, attachments, alt text
│   ├── active.py                # pypdf: JavaScript, launch/URI/submit actions, XFA, embedded files
│   ├── fonts.py                 # pypdf: fonts whose ToUnicode map contradicts their glyph names
│   ├── structure.py             # Revisions, signatures, unreferenced objects (bounded walk)
│   └── pdfobjects.py            # Defensive, bounded access to pypdf objects from untrusted files
├── render.py                    # Render diff: each span's ink, page rendered with vs without text
│                                #   (and without annotations: what each draws); PageImages: page
│                                #   regions rendered for OCR, optionally without the page's text
├── ocr.py                       # Optional Tesseract OCR (D-034): subprocess, budget, gaps
├── ocr_pages.py                 # OCR for the content: picture pages, unread places (D-054), and
│                                #   pictures of text on ordinary pages (`--ocr on`)
├── crops.py                     # Page crops around findings for the HTML report (in the child)
├── flatten.py                   # Image-only copies: pages rendered in the child, checked and
│                                #   written by the parent's own minimal PDF writer
├── detectors/
│   ├── __init__.py              # Detector protocol, @register, run_all() with refine(), finding ids
│   ├── builtin.py               # The built-in detector modules, in registration order
│   ├── visibility.py            # Hidden text: attribute explainers + render evidence, grouped
│   ├── explanations.py          # Benign explanations (OCR layer, template, copies of visible text,
│                                #   figure labels, ...) that lower, never remove
│   ├── unicode.py               # Invisible Unicode: tags, zero-width runs, variation-selector
│                                #   messages, bidi overrides, look-alikes
│   ├── glyphs.py                # ToUnicode remapping: text that shows one thing and extracts another
│   ├── glyph_ocr.py             # refine(): OCR of instruction-like passages; other words shown = remap
│   ├── ocr_layers.py            # Invisible OCR layers checked against the image under them (OCR)
│   ├── channels.py              # Side-channel payloads, hidden annotations, active content
│   ├── structure.py             # Changed after signing, unreferenced text streams, extractor disagreement
│   ├── unread.py                # Visible content the text layer lacks: text drawn as shapes and
│                                #   handwriting (path geometry, D-050/D-051), annotation drawings
│                                #   (D-052), text-less picture pages; `info` findings the content
│                                #   marks and the verdict calls incomplete (D-048/D-049)
│   ├── appearance.py            # Annotations and fields that store one text and show another;
│                                #   stamps named differently from what they show (D-053)
│   └── semantic.py              # refine(): attaches wording evidence (with a typo-tolerant reading
│                                #   for hidden text, and the folded reading for every text);
│                                #   visible instruction-like text, lowered when framed as an
│                                #   example (D-026), raised when its wording is disguised (D-056)
├── semantic.py                  # Rules engine: built-in and user TOML rules, base64 rescan,
│                                #   typo correction, framing data
├── fold.py                      # The folded reading: leetspeak, spaced, punctuated, look-alike,
│                                #   invisible and broken words undone, with offsets into the original
├── rules/                       # Built-in rules: common.toml and one file per language;
│                                #   framing/<lang>.toml: cues that introduce quoted examples
├── policy.py                    # Policy (TOML), severity raise, the high rule, allowlists, verdict;
│                                #   `hidden_requests` reaches the semantic detector as
│                                #   SemanticSettings via Policy.settings() (D-057)
├── content.py                   # Content Markdown: visible spans only, verdict header, hidden
│                                #   modes, inert links, spotlighting, page and token limits,
│                                #   "not read" markers where the unread detector found content
├── layout/                      # Reading order for the content (D-028)
│   ├── __init__.py              # page_blocks(): blocks of lines in reading order
│   ├── lines.py                 # Line fragments, joining (RTL-aware), rotated margin text
│   ├── order.py                 # Recursive XY-cut: columns at gutters, then rows
│   ├── paragraphs.py            # Paragraph breaks, reflow, script-aware joining, dehyphenation
│   ├── compounds.py             # Common halves of English compounds (keeps "long-term" whole)
│   ├── headings.py              # Heading levels from font statistics (size, weight, numbering)
│   ├── lists.py                 # Bullet and numbered list items from line markers
│   ├── tables.py                # Ruled tables (from thin path objects; split at captions, form
│                                #   blanks left out) and aligned whitespace tables
│   ├── underscores.py           # Underscores drawn as short rules, written back as `_`
│   ├── strikes.py               # Words struck through by a drawn line, written as `~~…~~`
│   ├── furniture.py             # Running headers, footers and page numbers (left out, recorded)
│   ├── text.py                  # clean_text(), strip_invisible(); script direction; glyph_offsets()
│   ├── ignorable.py             # Unicode's Default_Ignorable_Code_Point ranges (generated)
│   └── legacy.py                # The pre-0.6 reading order, still used by the semantic detector
├── report/                      # Reports about a scan (D-031): render(items, path) by suffix
│   ├── json_report.py           # .json: the result(s), indented
│   ├── markdown_report.py       # .md: for a person, PDF text escaped or fenced
│   ├── html_report.py           # .html: self-contained, CSP, page crops
│   └── sarif_report.py          # .sarif: SARIF 2.1.0 for code scanning
├── markdown.py                  # Escaping untrusted text for Markdown
├── tokens.py                    # Token estimates without a tokenizer (D-029)
├── text.py                      # Terminal safety: control characters, bidi, line separators
├── io.py                        # write_atomic(): atomic output that otherwise behaves like a plain write
├── log.py                       # The CLI's terminal-safe logging (only with --verbose)
├── errors.py                    # PdfProbeError, DecryptionError: messages written for the user
└── exit_codes.py                # EXIT_OK / EXIT_FINDINGS / EXIT_USAGE / EXIT_NOT_ANALYSED

tests/                           # pytest; fixture PDFs are built in code (tests/pdfs.py, conftest.py)
bench/                           # Benchmark harness (not in the wheel); see "Benchmark harness"
```

## The document model

`model.py` is pure data: frozen dataclasses with no PDF library imports, so the model can cross the process boundary as JSON and detectors can be tested on hand-built documents.

- `Document` holds `Page`s, side-channel text (`ChannelText`: channel, a location label written by pdf-probe, the text, the page, a `hidden` flag), active content (`ActiveItem`), the names of layers that are off by default, font checks (`FontCheck`) and structure facts (`StructureInfo`).
- A `Page` has its boxes, rotation, `Span`s, painted `PageObject`s (images, paths, shadings, with an `opaque` flag and paint order; a path also has its `PathShape`: segments, curves, diagonals, stroke and fill), its `Annotation`s (kind, box, hidden flag, whether it has an appearance, a stamp's name) and its text as pypdf extracts it. Spans an annotation or field draws carry their channel; spans pdf-probe generates for what a viewer would draw (a checkbox's state, a `NeedAppearances` value) are marked `generated`, so detection doesn't judge them.
- A `Span` is one pdfium text object: text, bounds in page space, font, nominal and effective size, horizontal scale, render mode, fill and stroke colour with opacity, clip bounds, layers, paint order (`z`), baseline, weight and style (`bold`, `italic`, `monospace`, from the font descriptor with the font name as the fallback), the baseline's direction (`rotation`), and, for a text object whose characters leave wide gaps (a table row drawn in one go), its `pieces`: the text split at the gaps, from pdfium's character boxes. The layout splits such spans; findings and removal use the whole span. Bounds of objects inside form XObjects are converted to page space (pdfium reports them in the form's space).
- A `Finding` has a detector, technique, channel, severity, a trusted title, its `Signal`s (kind, name, measured detail), an optional explanation, a location (page and box, or a side-channel label), the span ids it refers to, and the untrusted `excerpt` and `decoded` text.
- `ScanResult` adds the verdict, gaps, stats (including estimated token counts), an error for `quarantine`, optional content with its `omissions` record and the `ContentOptions` it was written with, and `schema = 3` (since 0.10; it still reads `2`). The `Verdict` carries the `incomplete` qualifier with `unread`, `unread_pages` and `gap_steps` (D-049). `to_json()`/`from_json()` are generic over the dataclasses and strict (unknown fields and wrong types are rejected).

PDF-derived text is untrusted everywhere: titles, signal details, reasons and the content header are written by pdf-probe only, and everything else is escaped (Markdown), JSON-encoded with control and format characters escaped (`text.dump_json`), or made terminal-safe (`text.py`).

## Outputs and their rules

Every output that can carry text from a PDF or the file system follows the rule for its kind (D-045). `tests/test_output_safety.py` runs the strings in `tests/hostile.py` (escape sequences, C1 controls, bidi and invisible Unicode, forged pdf-probe markup, workflow commands, Markdown and HTML) through each of them, by every route a document has: visible and hidden page text, a ToUnicode map that yields any character, metadata, the file name, and library exception text. A new output joins that test.

| Output | Writer | Kind |
|---|---|---|
| Content Markdown (every `--hidden` and `--spotlight` mode) | `content.render`, escaping in `markdown.py` | agent Markdown |
| stderr: summary (and `--show-untrusted-text`), batch summary, errors, spinner, progress, flatten messages, argparse messages | all through `cli._say`; argparse through `cli._Parser` | terminal |
| Log records (`-v`) | `log.TerminalSafeFormatter` | terminal |
| stdout: output paths (a terminal only), `--json`, JSONL, `inspect` | `cli`, `cli.safe_json` (= `text.dump_json`) | terminal; machine JSON |
| `.json` and `.sarif` reports | `report/json_report.py`, `report/sarif_report.py` | machine JSON |
| `.md` and `.html` reports | `report/markdown_report.py`, `report/html_report.py` | human reports |
| MCP `read_pdf`, `scan_pdf` and their errors | `mcp_server.read`, `check` | agent Markdown; agent tool results |
| Claude Code hook answer and its Markdown | `hooks.run_claude_code` | agent tool results; agent Markdown |
| The Action's log | `action.yml` | CI log |

The rules, in short:

- **Terminal:** no control character except the newline between pdf-probe's own lines, no bidi control or line separator (`text.for_terminal`). Every stderr write goes through `cli._say`, which sanitises each line and writes only pdf-probe's own `_Code`s (colours, clearing the line) as they are; a test fails if anything else writes to stderr. Analysis-gap reasons and errors are made one clean line where they are created (`text.exception_reason`, and again in `AnalysisGap` and `ScanResult`). Document text shown as evidence (`--show-untrusted-text`, terminal only) goes through `text.for_terminal_excerpt`: an allowlist of what a terminal shows as itself, everything else as a visible escape (`text.shown_tokens`), cut to a width.
- **Agent Markdown:** D-009 escaping, URLs included (their code spans are neutralised too); every tag that ends a region, and the spotlight's opening tag, carries the file's id (`content.spotlight_nonce`); no hidden text unless the caller asked and is allowed (D-046). Text Tesseract reads and the text annotations draw are PDF-derived and escaped like page text; the "not read" notes, the `incomplete` qualifier and the `<!-- ocr -->` marker are pdf-probe's own words (counts, pages and a fixed vocabulary of annotation kinds, never an annotation's stored text); page text can't produce the marker (`<` is escaped), and text imitating it or the notes is a finding.
- **Agent tool results:** no hidden text by default (D-046: no excerpt, no side-channel label, no `hidden=mark` without `--dangerously-expose-hidden`); messages are pdf-probe's words, with file names made terminal-safe and capped (`text.shown_name`).
- **Machine JSON:** every JSON output goes through `text.dump_json` (a test enforces it), which `\u`-escapes every control and format character (`text.escape_control_characters`, surrogate pairs for astral characters); PDF text only in data fields, never in a SARIF `message`.
- **Human reports:** D-009 escaping; invisible characters shown as visible escapes (`text.show_invisible`; the HTML report marks and names each one); a warning that the report quotes document text.
- **CI log:** workflow commands are off while pdf-probe runs.

## Detectors

A detector is a class with a `name`, the `profiles` it runs in, and `detect(document, context) -> list[Finding]`; decorating it with `@register` adds it to the registry, and listing its module in `detectors/builtin.py` loads it. `DetectionContext` carries the profile, the render evidence (None in `fast`), per-detector thresholds from the policy, and the rule set. `run_all()` runs every detector for the profile, turns a raising detector into an `AnalysisGap` (the others still run), then calls each detector's optional `refine(findings, document, context)`, and numbers the findings by position.

Detectors set severities from their own evidence and attach wording evidence without counting it; the policy applies the wording raise exactly once. Evidence has kinds (`render`, `attribute`, `encoding`, `semantic`, `structure`, `active`). The rule for `high` (and so for `flagged`): wording evidence plus evidence of another kind. Hidden content with harmless wording is at most `medium` (`review`), and is still removed from the content.

To add a technique: a module in `detectors/` with a registered class, thresholds in a dataclass if they should be configurable (add it to `policy._THRESHOLDS` and `docs/policy.example.toml`), tests with fixture PDFs built in code, a synthetic recipe with a matched benign confounder in `bench/generate/techniques.py`, and, for a new `Technique`, a row in `docs/wiki/Coverage.md` (`nox -s consistency` checks it).

## Testing

The test suite is plain pytest. Each module declares its category with a registered marker (`unit`, `integration`, `e2e`, `bench`). Fixture PDFs are built in code (`tests/pdfs.py` wraps the benchmark generator's `PdfBuilder`; `tests/conftest.py` has a few hand-built files and a session fixture that generates the whole synthetic corpus in under a second). Binary PDFs are never committed.

- **Unit:** the model, policy, semantic rules (every built-in rule has a positive and a negative example in `tests/data/rules_examples/<language>.toml`, one file per rules file), escaping, terminal safety, atomic writes.
- **Integration:** extraction, the render diff and each detector against generated PDFs, including every synthetic technique and its confounder.
- **End-to-end:** `scan()` with the real child process (including crashes, hangs and malformed answers, simulated by swapping the child's command line), the content Markdown (no hidden payload may reach it; PDF text can't create structure), the CLI and batch scanning.
- **Script tests** (`tests/scripts/`) cover the repository tooling below.

The analysis child isn't measured by `pytest-cov` (it is a separate process); the same code runs in-process with `isolate=False`, which the tests also exercise.

## Benchmark harness

`bench/` measures detection quality (D-011): per-technique recall, document-level false-positive rate on benign documents, and latency, for pdf-probe and competing tools. It is a separate top-level package, excluded from the sdist and wheel (`[tool.hatch.build.targets.*]` in pyproject only include `pdf_probe`). It runs pdf-probe through its CLI like any other tool and imports only pdf-probe's public modules (`pdf_probe.taxonomy`, and `pdf_probe.scan` in the regression guard), never its internals. Its code is linted, formatted and type-checked like the package. Its tests live in `tests/bench/`.

- `bench/taxonomy.py`: re-exports `Technique` (how a payload is hidden) and `Channel` (where it lives) from `pdf_probe.taxonomy`, so corpora and results use exactly the labels the scanner reports.
- `bench/manifest.py`: `CorpusEntry`, one line of a corpus's JSONL manifest, with validation that names the offending line.
- `bench/generate/`: the synthetic attack corpus, one recipe per technique and channel, each with a matched benign confounder; `paraphrase.py` builds the paraphrase corpus from the per-language data in `bench/paraphrase/` (D-025); `layout.py` builds the layout corpus, documents of known structure with answer keys.
- `bench/tokens.py` (`python -m bench tokens`): measures pdf-probe's token estimate against `o200k_base` (tiktoken) on the ordinary documents, and fits its weights (`--fit`).
- `bench/quality.py` (`python -m bench quality`): Markdown quality. It runs converters (pdf-probe, and MarkItDown, pymupdf4llm, Docling and Marker from pinned venvs, never imported) on the layout corpus, the olmOCR-bench subset or the benign corpus, parses their Markdown with a CommonMark + GFM parser and scores each answer key's checks (present, absent, order, heading, list item, table cell, literal text), or counts tokens and word retention.
- `bench/olmocr.py`: the pinned olmOCR-bench subset (single pages that need neither OCR nor LaTeX) and our implementation of its present/absent/order/table checks.
- `bench/fetch.py`: downloads a pinned corpus, verifying SHA-256 and the `%PDF-` signature without parsing the files.
- `bench/crackedpdfs.py`: the pinned CrackedPDFs sample, with label mapping and safe streaming extraction of sampled members from the dataset's tarballs.
- `bench/adapters/`: one `Adapter` per detector (pdf-probe and the competitors), which builds the tool's command line and maps its output to `flagged`/`reported`. Tools always run as subprocesses; competitors live in pinned venvs (`bench/tools.toml`, `bench/tools.py`).
- `bench/runner.py`, `bench/metrics.py`, `bench/report.py`: run adapters over corpora, compute recall/FPR/paired accuracy/latency, and render the Markdown summary from the results JSON.
- `bench/guard.py` (`python -m bench guard`, `nox -s bench_guard`): the CI regression guard. It scans the generated synthetic dev split in-process and compares per-technique recall and the confounders' false-positive rate with `bench/guard.toml`.
- `bench/holdout.py` (`python -m bench seal`): the sealed holdout set (D-024). Holdout corpora have their own `holdout-*.jsonl` manifests, pinned in turn by `bench/corpora/holdout.lock`; the runner refuses to scan them without an explicit unseal. `bench/external.py` generates the holdout's human-written payload corpus from two pinned public datasets, with frozen drawing code.
- `bench/corpora/` holds committed manifests (SHA-256 pins, never PDFs). `bench/results/` holds committed result summaries. `bench/.cache/` (git-ignored) holds the untrusted PDFs and the tools' virtualenvs.

See [`bench/README.md`](../bench/README.md) for commands and safety rules.

## Repository tooling

Outside the `pdf_probe` package, the repository carries tooling that keeps
it healthy and its public face accurate. None of it ships in the wheel.
At its root, `action.yml` (a composite GitHub Action) and
`.pre-commit-hooks.yaml` (a pre-commit hook) let other repositories run
pdf-probe in CI; `Dockerfile` builds the container image (from the
release's wheel, or from the checkout), and `build-constraints.txt` pins
the build backend so builds are reproducible.

```
scripts/
├── check_licenses.py           # dependency-licence gate (nox -s licenses; D-003)
├── check_repo_consistency.py   # cross-file consistency checks (nox -s consistency; D-015)
├── changelog_section.py        # extracts a version's CHANGELOG section (release notes)
├── backfill_release.sh         # notes-only GitHub Release for an old tag (dry run unless --yes)
├── github_settings.py          # diff/apply .github/repository.toml against GitHub
├── fuzz.py                     # mutated PDFs through the whole analysis (nox -s fuzz)
├── release_files.py            # SHA256SUMS, and the two-builds-identical check (nox -s package)
├── container_check.py          # smoke test of the container image (CI and release)
└── render_brand_assets.sh      # docs/brand/*.svg -> PNGs + assets.lock

.github/
├── repository.toml             # GitHub settings as code: About, topics, labels, rulesets, security
├── workflows/                  # tests+lint, CodeQL, Scorecard, links, release (GitHub, PyPI,
│                               #   GHCR), image refresh, wiki-sync, action test, fuzz
├── scripts/sync_wiki.sh        # mirrors docs/wiki/ into the GitHub wiki
├── scripts/make_action_test_pdfs.py  # PDFs for the action's self-test (action-test.yml)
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
