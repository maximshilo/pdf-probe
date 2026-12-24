# FAQ

### Can I rely on pdf-probe to make an untrusted PDF safe for my AI agent?

**Use it as a strong filter, not a guarantee.** From 0.4, pdf-probe detects
hidden and injected content and leaves every hidden passage it finds out of
the Markdown it writes. Its verdict is a risk assessment: `clean` means
none of its checks found anything, not that a document is safe. Known blind
spots are listed in [[How it works|How-It-Works]]; benchmark results are in
the [repository](https://github.com/maximshilo/pdf-probe/tree/main/bench/results).

### Why is my ordinary document `review`?

`review` means something needs a person to look, not that the document is
malicious. Common reasons: text hidden for a harmless reason (a white
watermark, a note placed off the page, a long passage a layout clipped
away), instruction-like text that is plainly visible and not framed as
an example, or JavaScript in a form. Many harmless cases are recognised
and kept at `low`, so the verdict stays `clean`: attacks quoted in papers,
hidden copies of text that is visible elsewhere, template text repeated
on many pages, and short figure labels. `pdf-probe scan --json` shows each
finding, its evidence and, when it was lowered, its `explanation`. If a finding is wrong, please open a
[false-positive report](https://github.com/maximshilo/pdf-probe/issues/new?template=false_positive.yml);
a [policy file](https://github.com/maximshilo/pdf-probe/blob/main/docs/policy.example.toml)
can lower specific findings meanwhile.

### Does pdf-probe send my documents anywhere?

No. Everything runs locally, and pdf-probe makes no network requests.

### Why Markdown?

Markdown keeps document structure (headings, lists, tables) in a form
language models read well, at a fraction of the tokens a raw PDF or verbose
extraction costs.

### Does it handle encrypted PDFs?

Yes: pass `--password`. The password is handed to the analysis process on
its standard input, never on a command line, and never appears in logs.

### Does it handle scanned PDFs?

pdf-probe reads the OCR text layer, and recognises it: invisible text over
the page image is reported as `info`, not as hidden text, and kept in the
Markdown. A scan with no OCR text layer yields little or no text. OCR
support is planned (see [[Roadmap]]).

### What licence is it under? Can I use it commercially?

Apache-2.0. pdf-probe deliberately depends only on permissively licensed
packages (no GPL/AGPL), and CI enforces this.

### I found a PDF that hides content pdf-probe didn't catch. Where do I report it?

Use the [Detection gap issue form](https://github.com/maximshilo/pdf-probe/issues/new?template=detection_gap.yml).
Please don't attach confidential documents. For vulnerabilities in
pdf-probe itself, follow the
[security policy](https://github.com/maximshilo/pdf-probe/blob/main/SECURITY.md).
