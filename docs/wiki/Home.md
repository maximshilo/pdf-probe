<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/maximshilo/pdf-probe/main/docs/brand/banner-dark.png">
    <img alt="pdf-probe: safe, token-efficient PDFs for AI agents" src="https://raw.githubusercontent.com/maximshilo/pdf-probe/main/docs/brand/banner.png" width="100%">
  </picture>
</p>

# pdf-probe

**pdf-probe** turns PDFs into Markdown for AI agents and people. It
extracts a document's text and metadata into a compact, readable Markdown
report that the PDF can't tamper with.

> [!IMPORTANT]
> **Project status:** pdf-probe is in early development (0.3.x). Today it
> extracts text and metadata. It does **not yet detect hidden text or
> prompt-injection attempts**, so don't rely on it to make an untrusted PDF
> safe. Detection is the focus of 0.4; a benchmark harness already measures
> it against other tools. See [[Roadmap]].

## Where it's heading

pdf-probe is becoming a safety gateway between untrusted PDFs and AI agents.
For any PDF it will produce:

1. token-efficient Markdown containing only what a human reader would
   actually see;
2. a report of hidden or injected content (white text, off-page text,
   invisible layers, instructions aimed at AI) with its location;
3. an explainable safety verdict.

## Start here

- [[Installation]]
- [[Usage]]: the command line and the Python API
- [[Output format|Output-Format]]: what's in the slim and full reports
- [[Exit codes|Exit-Codes]]
- [[How it works|How-It-Works]]
- [[FAQ]]
- [[Roadmap]]
- [[Contributing]]

## Links

- [Repository](https://github.com/maximshilo/pdf-probe)
- [Changelog](https://github.com/maximshilo/pdf-probe/blob/main/CHANGELOG.md)
- [Security policy](https://github.com/maximshilo/pdf-probe/blob/main/SECURITY.md)
