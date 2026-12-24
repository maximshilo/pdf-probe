# Roadmap

pdf-probe's goal: **the safe, token-efficient way to hand a PDF to an AI
agent.** Structured Markdown containing only what a human would see, with
an explainable verdict, under a permissive licence.

| Release | Focus |
|---------|-------|
| **0.2.2** (shipped) | Professional project setup: security policy, community guidelines, release automation, hardened CI. |
| **0.3** (shipped) | Foundations: Python 3.11+, PDF text can no longer alter the report's structure, a ~20% smaller and deterministic slim report without local paths, fail-closed exit codes with analysis gaps, and a benchmark harness with a first baseline against palimpsesto, prompt-guard and pif. |
| **0.4** (shipped) | Detection: hidden text found by rendering each page with and without its text and explained by its attributes; invisible Unicode, remapped glyphs, side channels and active content; wording rules in six languages, including acrostics and split payloads; verdicts (`clean`, `review`, `flagged`, `quarantine`) with a policy file; an isolated, limited analysis process; Markdown with hidden passages removed; `pdf-probe scan`/`inspect`, `--json`, batch scanning, and a Python `scan()` API. |
| **0.5** (current) | Wording and quieter verdicts: hidden instructions are flagged in far more English phrasings (polite, indirect, role-play, third person, misspelt), measured on a new paraphrase corpus with harmless look-alikes; papers that quote attacks, covered slide footers and figure labels no longer need review; a sealed holdout set is kept for the next published evaluation. |
| **0.6** | Agent-ready output: high-quality Markdown (headings, lists, tables, reading order), token accounting, separate content and report files, HTML and SARIF reports, an MCP server, CI and agent integrations, and a first PyPI release. |
| **0.7** | Depth: targeted OCR for font tricks and scanned documents, optional ML signals, the published evaluation on the sealed holdout, adaptive attacks, fuzzing, signed releases. |
| **0.8** | Languages: language packs for detection beyond English, including Chinese, Japanese and Korean and right-to-left scripts, with a benchmark per language. |

Plans change as we learn. The
[changelog](https://github.com/maximshilo/pdf-probe/blob/main/CHANGELOG.md)
records what actually shipped.
