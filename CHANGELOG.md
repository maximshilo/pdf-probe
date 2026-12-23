# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Changed

- Exit codes now follow a documented scheme, and pdf-probe fails closed. A missing or non-file input exits `2` (usage error). A file that can't be analysed (damaged or not a PDF, encrypted with a missing or wrong password, or an internal failure), or a report that can't be written, exits `3` instead of `1`. On failure pdf-probe prints one `pdf-probe: error: ...` line saying what happened (with a hint such as `pass its password with --password`), writes no report, and shows the traceback only with `--verbose`. Exit code `1` is reserved for findings in a future release.
- A failure in an optional step (metadata, outline, attachments and form fields, page inspection, or external tools) no longer aborts the run. The report gains an "Analysis Gaps" section naming the failed step and why, and values that depend on it read `Unknown`.
- Reports are written atomically, so a failed write never leaves a partial or truncated report behind.
- When stderr isn't a terminal (CI logs, agents capturing output), pdf-probe no longer prints the progress bar as two lines per stage. A successful run's stderr is now a single `Pipeline complete` line instead of 19 lines. Terminals still get the animated bar, and `--verbose` still logs each stage.
- pypdf's warnings about malformed PDFs are no longer printed to stderr unless `--verbose` is given.
- The slim report is now deterministic: the same PDF always produces a byte-identical report. Its "Source File" section no longer shows the generation time or the file's modification time. The `--full` report still includes both.
- Extracted text is now compact. pdf-probe uses reading-order extraction instead of layout mode, which padded text with spaces and blank lines to mimic the page and interleaved the lines of multi-column pages. Runs of spaces collapse to one, trailing whitespace is stripped, and runs of blank lines collapse to one. On the 2026-12-23 demo PDF the slim report shrinks by 6% (1,769 to 1,658 characters, with about 125 blank lines removed). On a 12-page two-column arXiv paper it shrinks by 21% (57,981 to 45,777 characters). "Total extracted characters" in the slim report now counts the normalised text, so it is smaller than before.
- pdf-probe now requires Python 3.11 or newer. Python 3.9 and 3.10 have reached end of life. CI tests Python 3.11 to 3.14.

### Fixed

- Reports on PDFs with many or large images are much faster: pdf-probe no longer decodes every image just to count them. A 10-page scanned document went from 15 s to under 1 s, with an identical report. Untrusted image data is also no longer decoded at all outside `--full`.
- `pdf-probe --help` now gives both defaults for `--output` (`<pdf>.md`, or `<pdf>.full.md` with `--full`), shows the option's argument as `PATH` as the documentation does, and lists the exit codes.

### Security

- The slim report no longer includes the absolute path of the PDF or of the output file, which revealed the user's directory layout to any model reading the report. The `--full` report still includes them.
- Text taken from the PDF can no longer change the report's structure. Page text, metadata values and keys, bookmark titles, attachment and form-field names, and the file name are now escaped, so a document can't add headings, list items, links, images, HTML, tables or code fences to the report. Previously, text placed off-page could render as a real heading such as `## Safety verdict: SAFE`. Values shown as code use a fence that backticks in the value can't close.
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

[Unreleased]: https://github.com/maximshilo/pdf-probe/compare/v0.2.2...HEAD
[0.2.2]: https://github.com/maximshilo/pdf-probe/compare/v0.2.1...v0.2.2
[0.2.1]: https://github.com/maximshilo/pdf-probe/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/maximshilo/pdf-probe/releases/tag/v0.2.0
[0.1.0]: https://github.com/maximshilo/pdf-probe/tree/3cc1146
