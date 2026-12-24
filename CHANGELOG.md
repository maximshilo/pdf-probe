# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- A library API for detection: `pdf_probe.scan(path)` returns a `ScanResult` with findings (what is hidden or injected, where, and the evidence), a verdict (`clean`, `review`, `flagged` or `quarantine`) and any analysis gaps, with a versioned JSON form (`ScanResult.to_json()`). `pdf_probe.inspect(path)` returns the document model. `scan(path, content=True)` also returns the content as Markdown for an agent: only the text a person sees on each page, with every hidden passage removed, escaped so it can't create Markdown structure, and a one-line verdict header. A policy file sets thresholds, allowlists and the fail-on tier; user rule files add or override the built-in wording rules.
- Each file is analysed in a separate process with a timeout (120 s by default), size and page limits, and on Linux a memory limit. A file that crashes, hangs or exceeds a limit is reported as `quarantine` with the reason, never as clean.

### Changed

- pdf-probe now depends on [pypdfium2](https://github.com/pypdfium2-team/pypdfium2) (pdfium, BSD-3-Clause/Apache-2.0) and Pillow, which it uses to read each piece of text's rendering attributes and to render pages for hidden-text detection.

## [0.3.1] - 2026-12-24

The first published release of the 0.3 line. It contains every change listed for 0.3.0 in the [changelog](https://github.com/maximshilo/pdf-probe/blob/main/CHANGELOG.md): safer, smaller, deterministic reports, fail-closed exit codes, and the benchmark harness with its first baseline. 0.3.0 was tagged but never published, because its release checks failed on Windows.

### Fixed

- The test suite passes on Windows. A test read pdf-probe's UTF-8 output with the system's default encoding. pdf-probe itself always reads and writes UTF-8, so its behaviour is unchanged. The test suite now fails on any file or pipe opened without an explicit encoding, on every platform.

## [0.3.0] - 2026-12-23

Tagged, but not published as a GitHub Release (see 0.3.1). A foundation release. The output is safer and smaller, failures are explicit, and a benchmark harness measures detection quality. pdf-probe itself doesn't detect hidden content yet; that is the focus of 0.4.

### Added

- Documented exit codes: `0` success, `2` usage error (including a missing input file), `3` the file couldn't be analysed or the report couldn't be written. `1` is reserved for findings in a future release.
- An "Analysis Gaps" section in both reports when an optional step fails (metadata, outline, attachments and form fields, page inspection, or external tools). The run still succeeds, and values that depend on the failed step read `Unknown` instead of looking empty.
- A benchmark harness in `bench/` (not part of the installed package). It generates a synthetic attack corpus with matched benign look-alikes, fetches a pinned corpus of 79 ordinary PDFs and a pinned sample of the CrackedPDFs benchmark, runs pdf-probe and other detectors, and reports recall, false-positive rate and latency. The first baseline is in `bench/results/`.

### Changed

- pdf-probe now requires Python 3.11 or newer. Python 3.9 and 3.10 have reached end of life. CI tests Python 3.11 to 3.14.
- The slim report is about 20% smaller and deterministic.
  - Extracted text uses reading order instead of layout mode, which padded pages with spaces and blank lines and interleaved the lines of multi-column pages. Whitespace is normalised: no trailing spaces, no runs of spaces, at most one blank line in a row.
  - The "Source File" section no longer shows local paths or timestamps, so the same PDF always produces a byte-identical report.
  - On a 12-page two-column paper the report went from 57,981 to 45,338 characters, and on the demo PDF from 1,764 to 1,354. "Total extracted characters" now counts the normalised text.
  - The `--full` report keeps paths and timestamps.
- pdf-probe fails closed.
  - A file that can't be analysed (damaged or not a PDF, encrypted with a missing or wrong password, or an internal failure), or a report that can't be written, now exits `3` instead of `1`. A missing input exits `2`.
  - On failure pdf-probe prints one `pdf-probe: error: ...` line saying what happened, with a hint such as `pass its password with --password`, and writes no report. The traceback appears only with `--verbose`.
  - Reports are written atomically, so a failed write never leaves a partial or truncated file. The report still gets the permissions a plain write would give it, and an output path that is a symlink is written through.
- Quieter stderr when it isn't a terminal (CI logs, agents capturing output). A successful run prints a single `Pipeline complete` line instead of two progress lines per stage. pypdf's warnings about malformed PDFs appear only with `--verbose` (when used as a library, pdf-probe leaves an application's own logging setup alone). Terminals still get the animated progress bar.
- `pdf_probe.__version__` is read from the installed package metadata, so `pyproject.toml` is the only place the version is defined.

### Fixed

- Reports on PDFs with many or large images are much faster. pdf-probe no longer decodes every image just to count them: a 10-page scanned document went from 15 s to under 1 s, with an identical report.
- `pdf-probe --help` gives both defaults for `--output` (`<pdf>.md`, or `<pdf>.full.md` with `--full`), shows the option's argument as `PATH` as the documentation does, and lists the exit codes.

### Security

- Text taken from the PDF can no longer change the report's structure. Page text, metadata values and keys, bookmark titles, attachment and form-field names, and the file name are escaped, so a document can't add headings, list items, Markdown links or images, HTML, tables or code fences to the report. Previously, text placed off-page could render as a real heading such as `## Safety verdict: SAFE`. Values shown as code use a fence that backticks in the value can't close. Bare URLs in the text stay plain text, though renderers such as GitHub's turn them into links; neutralising URLs is planned.
- Control characters from the PDF or its file name can no longer act on a terminal. Escape sequences in a file name could clear the screen or fake pdf-probe's messages, and could do the same from inside a report viewed with `cat`. They are now replaced with `�` in reports, error messages and logs. Bidirectional-override characters are also replaced in terminal output.
- The slim report no longer includes the absolute paths of the PDF and the output file, which revealed the user's directory layout to any model reading the report.
- Untrusted image data is no longer decoded at all outside `--full`.
- The minimum `pypdf` version is now 7.4.2. Earlier releases, including the previous floor of 6.11.0, have dozens of published advisories, mostly denial of service from malformed PDFs (for example PYSEC-2026-3004 and PYSEC-2026-3610). 7.4.2 has no known vulnerabilities.

## [0.2.2] - 2026-12-23

A project-setup release. pdf-probe's behaviour is unchanged.

### Added

- A logo, README banner, and social preview, with a brand guide in `docs/brand/`.
- A rewritten README with live status badges and a clear statement of what pdf-probe does today.
- A [wiki](https://github.com/maximshilo/pdf-probe/wiki) covering installation, usage, output format, exit codes, how it works, an FAQ, and the roadmap. It's generated from `docs/wiki/`.
- Community health files: a code of conduct, a support guide, a security policy with private vulnerability reporting, issue forms (including dedicated "detection gap" and "false positive" reports), and a pull request template.
- `CITATION.cff`, so pdf-probe can be cited.
- Release automation: pushing a version tag publishes a GitHub Release with notes from this changelog, the built distributions, and build-provenance attestations.

### Changed

- Package metadata now uses a PEP 639 SPDX licence expression (`Apache-2.0`), and distributions include a `NOTICE` file.
- The package description and keywords now describe the project's direction: token-efficient Markdown for AI agents, with hidden-content detection in development.

### Security

- Hardened CI: actions pinned to commit SHAs, least-privilege workflow permissions, CodeQL and OpenSSF Scorecard scanning, Dependabot updates with a cooldown, and a dependency-licence gate that rejects GPL/AGPL and unknown licences.
- Repository settings are managed as code: private vulnerability reporting, Dependabot alerts and security updates, secret scanning with push protection, and rulesets protecting `main` and release tags.

## [0.2.1] - 2026-08-10

### Fixed

- `--full` no longer hangs on multi-page PDFs whose objects are shared across pages (e.g. fonts, resource dictionaries). `PdfValueFormatter.normalize` tracked visited objects per traversal path, so an object reached again via a sibling path (rather than back through its own ancestors) was re-expanded instead of short-circuited, causing traversal to blow up combinatorially once the prior depth-accounting fix let it reach that shared structure.

## [0.2.0] - 2026-08-10

### Added

- A 30-second timeout on every external tool invocation (`pdfinfo`, `pdftotext`, `qpdf`), so a hung process against a malformed or adversarial PDF can no longer block a run indefinitely.

### Fixed

- `--password` is now forwarded to `pdfinfo`, `pdftotext`, and `qpdf`, so encrypted PDFs work correctly with `--full` and with the `pdftotext` text-extraction fallback (previously only `pypdf` itself received the password).
- `--verbose` output no longer leaks the PDF password — external tool commands are redacted before being logged.

## [0.1.0]

Initial release.

[Unreleased]: https://github.com/maximshilo/pdf-probe/compare/v0.3.1...HEAD
[0.3.1]: https://github.com/maximshilo/pdf-probe/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/maximshilo/pdf-probe/compare/v0.2.2...v0.3.0
[0.2.2]: https://github.com/maximshilo/pdf-probe/compare/v0.2.1...v0.2.2
[0.2.1]: https://github.com/maximshilo/pdf-probe/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/maximshilo/pdf-probe/releases/tag/v0.2.0
[0.1.0]: https://github.com/maximshilo/pdf-probe/tree/3cc1146
