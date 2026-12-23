# FAQ

### Can I rely on pdf-probe to make an untrusted PDF safe for my AI agent?

**Not yet.** Version 0.3.x extracts text and metadata, and text from the PDF
can't alter the report's structure, but it doesn't detect hidden or injected
content. Detection arrives with 0.4 (see [[Roadmap]]).
Even then, treat its verdict as a risk assessment, not a guarantee.

### Does pdf-probe send my documents anywhere?

No. Everything runs locally, and pdf-probe makes no network requests. The
optional tools (`pdfinfo`, `pdftotext`, `qpdf`) also run locally.

### Why Markdown?

Markdown keeps document structure (headings, lists, tables) in a form
language models read well, at a fraction of the tokens a raw PDF or verbose
extraction costs.

### Does it handle encrypted PDFs?

Yes: pass `--password`. The password is forwarded to the optional external
tools as well, and never appears in logs.

### Does it handle scanned PDFs?

pdf-probe extracts the text layer. A scan with no OCR text layer yields
little or no text. OCR support is planned (see [[Roadmap]]).

### What licence is it under? Can I use it commercially?

Apache-2.0. pdf-probe deliberately depends only on permissively licensed
packages (no GPL/AGPL), and CI enforces this.

### I found a PDF that hides content pdf-probe didn't catch. Where do I report it?

Use the [Detection gap issue form](https://github.com/maximshilo/pdf-probe/issues/new?template=detection_gap.yml).
Please don't attach confidential documents. For vulnerabilities in
pdf-probe itself, follow the
[security policy](https://github.com/maximshilo/pdf-probe/blob/main/SECURITY.md).
