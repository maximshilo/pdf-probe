<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/maximshilo/pdf-probe/main/docs/brand/banner-dark.png">
    <img alt="pdf-probe: safe, token-efficient PDFs for AI agents" src="https://raw.githubusercontent.com/maximshilo/pdf-probe/main/docs/brand/banner.png" width="100%">
  </picture>
</p>

# pdf-probe

**pdf-probe** sits between untrusted PDFs and AI agents. For any PDF it
produces:

1. token-efficient Markdown containing only what a human reader would
   actually see, with every hidden passage it found left out;
2. findings: hidden or injected content (white or microscopic text,
   off-page text, invisible layers, hidden Unicode, instructions aimed at
   an AI in metadata or scripts), with its location and evidence;
3. an explainable verdict: `clean`, `review`, `flagged` or `quarantine`.

> [!IMPORTANT]
> **Project status:** early development (0.4.x). Detection is new, and its
> verdicts are risk levels, not guarantees. See [[Roadmap]].

## Start here

- [[Installation]]
- [[Usage]]: the command line and the Python API
- [[Output format|Output-Format]]: the Markdown, the JSON result, verdicts and severities
- [[Exit codes|Exit-Codes]]
- [[How it works|How-It-Works]]
- [[FAQ]]
- [[Roadmap]]
- [[Contributing]]

## Links

- [Repository](https://github.com/maximshilo/pdf-probe)
- [Changelog](https://github.com/maximshilo/pdf-probe/blob/main/CHANGELOG.md)
- [Security policy](https://github.com/maximshilo/pdf-probe/blob/main/SECURITY.md)
