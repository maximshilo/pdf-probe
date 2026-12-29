<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/maximshilo/pdf-probe/main/docs/brand/banner-dark.png">
    <img alt="pdf-probe: safe, token-efficient PDFs for AI agents" src="https://raw.githubusercontent.com/maximshilo/pdf-probe/main/docs/brand/banner.png" width="100%">
  </picture>
</p>

# pdf-probe

**pdf-probe** is the safe way to hand a PDF to an AI agent. For any PDF
it produces:

1. token-efficient Markdown with only what a human reader would see
   (headings, lists, tables and reading order included), with every
   hidden passage it found left out;
2. findings: hidden or injected content (white or microscopic text,
   off-page text, invisible layers, hidden Unicode, instructions aimed at
   an AI in metadata or scripts), with its location and evidence;
3. an explainable verdict: `clean`, `review`, `flagged` or `quarantine`,
   marked `incomplete` when a person sees something pdf-probe couldn't
   read (drawn text, handwriting, a stamp), which it marks where it is.

Use it from the command line, from Python, as an MCP server for agents,
as a Claude Code hook, in CI, or in a container. For a person who needs
a document you don't trust, `pdf-probe flatten` writes an image-only
copy with nothing hidden left in it.

> [!IMPORTANT]
> **Project status:** early development (0.11.x). Its verdicts are risk
> levels, not guarantees. See [[Threat model|Threat-Model]] and [[Roadmap]].

## Start here

- [[Installation]]
- [[Usage]]: the command line and the Python API
- [[MCP server|MCP-Server]] and [[Agent hooks|Agent-Hooks]]: for AI agents
- [[CI]]: the GitHub Action and the pre-commit hook
- [[Output format|Output-Format]]: the Markdown, reports, the JSON result, verdicts and severities
- [[Exit codes|Exit-Codes]]
- [[How it works|How-It-Works]]
- [[Coverage]]: every technique, how it's found, how well, known gaps
- [[Threat model|Threat-Model]]: what pdf-probe protects, and what it doesn't
- [[Comparison]]: against other detectors and converters, including where it is behind
- [[Evaluation]]: how the numbers are produced
- [[FAQ]]
- [[Roadmap]]
- [[Contributing]]

## Links

- [Repository](https://github.com/maximshilo/pdf-probe)
- [Changelog](https://github.com/maximshilo/pdf-probe/blob/main/CHANGELOG.md)
- [Security policy](https://github.com/maximshilo/pdf-probe/blob/main/SECURITY.md)
