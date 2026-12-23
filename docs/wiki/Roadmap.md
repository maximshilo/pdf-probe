# Roadmap

pdf-probe's goal: **the safe, token-efficient way to hand a PDF to an AI
agent.** Structured Markdown containing only what a human would see, with
an explainable verdict, under a permissive licence.

| Release | Focus |
|---------|-------|
| **0.2.2** | Professional project setup: security policy, community guidelines, release automation, hardened CI. |
| **0.3** | Foundations: modern Python (3.11+), safer output (PDF text can no longer alter the report's structure), compact whitespace, clear exit codes, and a benchmark harness measuring detection quality against other tools. |
| **0.4** | Detection: hidden-text detection (rendering-based), metadata/annotation/attachment scanning, instruction detection, explainable verdicts, and a Python `scan()` API with JSON output. |
| **0.5** | Agent-ready output: high-quality Markdown (headings, lists, tables, reading order), token accounting, separate content and report files, HTML and SARIF reports, an MCP server, CI and agent integrations, and a first PyPI release. |
| **0.6** | Depth: targeted OCR for font tricks and scanned documents, optional ML signals, published benchmark results, fuzzing, signed releases. |

Plans change as we learn. The
[changelog](https://github.com/maximshilo/pdf-probe/blob/main/CHANGELOG.md)
records what actually shipped.
