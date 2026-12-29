# Roadmap

pdf-probe's goal: **the safe, token-efficient way to hand a PDF to an AI
agent.** Structured Markdown containing only what a human would see, with
an explainable verdict, under a permissive licence.

| Release | Focus |
|---------|-------|
| **0.2.2** (shipped) | Professional project setup: security policy, community guidelines, release automation, hardened CI. |
| **0.3** (shipped) | Foundations: Python 3.11+, PDF text can no longer alter the report's structure, a ~20% smaller and deterministic slim report without local paths, fail-closed exit codes with analysis gaps, and a benchmark harness with a first baseline against palimpsesto, prompt-guard and pif. |
| **0.4** (shipped) | Detection: hidden text found by rendering each page with and without its text and explained by its attributes; invisible Unicode, remapped glyphs, side channels and active content; wording rules in six languages, including acrostics and split payloads; verdicts (`clean`, `review`, `flagged`, `quarantine`) with a policy file; an isolated, limited analysis process; Markdown with hidden passages removed; `pdf-probe scan`/`inspect`, `--json`, batch scanning, and a Python `scan()` API. |
| **0.5** (shipped) | Wording and quieter verdicts: hidden instructions are flagged in far more English phrasings (polite, indirect, role-play, third person, misspelt), measured on a new paraphrase corpus with harmless look-alikes; papers that quote attacks, covered slide footers and figure labels no longer need review; a sealed holdout set is kept for the next published evaluation. |
| **0.6** (shipped) | Agent-ready output: Markdown with headings, lists, tables and reading order, without running headers and footers; token estimates, page ranges and token caps; inert links and optional spotlighting; hidden text marked in context on request; JSON, Markdown, HTML and SARIF reports; an MCP server, a Claude Code hook, a GitHub Action and a pre-commit hook; `pdf-probe doctor`; a threat model and coverage matrix; the first PyPI release. |
| **0.7** (shipped) | Depth and hardening: optional OCR with Tesseract (invisible OCR layers checked against the image, remapped fonts caught by reading their glyphs, pages that are only pictures of text read into the Markdown); attacks placed just past the detection thresholds measured, and most of them closed (barely legible text, text cut by the page edge, passages spread over pages); `pdf-probe flatten` for image-only safe copies; a container image for scanning without network access; checksums, an SBOM and reproducible builds; fuzzing in CI; more tables and fewer running heads in the Markdown; the published evaluation on the sealed holdout, and a generated comparison with other tools. |
| **0.8** (shipped) | Human-written wording: hidden injection prompts flagged in the ways people actually phrase them (overrides, requests for secrets or the model's instructions, personas and jailbreaks, scripted answers, agent actions), learned from public datasets of human-written prompts and measured on a fresh sealed holdout of indirect injections; rules that count only for hidden text, so ordinary documents get no new findings. |
| **0.9** (shipped) | Safe outputs: nothing pdf-probe writes can be used by a document to attack its reader. Terminal output, JSON, reports, the agent's Markdown, the MCP server and the GitHub Action are each checked against attack strings; agents get no hidden text unless the server's operator opts in; the tags pdf-probe writes can't be forged; `--show-untrusted-text` shows each finding's text safely on a terminal; text imitating pdf-probe's own markup needs review. |
| **0.10** (shipped) | Everything a person sees: what a person sees but the text layer lacks (text drawn as shapes, handwriting, annotation drawings, picture pages) is marked where it is, and the verdict says `incomplete`; with Tesseract it is read and its wording checked; the text annotations and form fields draw is content; underscores drawn as rules, strikethrough and stacked tables read as printed; `flatten` warns when it passes unread content on. |
| **0.11** (current) | Defence that doesn't depend on wording: the agent is told by default that the document is data, hidden or drawn text addressed to the AI is suspicious whatever it says, and disguised wording (leetspeak, spaced-out letters, an `AI:` label in capitals) no longer slips past the rules. |
| **0.12** | Languages: language packs for detection beyond English, including Chinese, Japanese and Korean and right-to-left scripts, with a benchmark per language. |

## Not planned for now

Things users ask about that were considered and left out, with the
reason; each can come back if the reason changes.

- **A model-based converter backend (Docling, Marker).** They lead on
  dense and unusual layouts ([[Comparison]]), but download large models
  at run time, where pdf-probe works offline by default, and pdf-probe
  would have to rebuild their Markdown to keep its guarantee that PDF
  text can't create structure. pdf-probe improves its own layout
  instead.
- **An ML prompt-injection classifier.** The permissive candidate was
  measured for 0.7: it flagged ordinary documents (chart numbers,
  watermarks, form scripts) far more often than it caught attacks the
  rules miss.
- **A Homebrew formula.** Homebrew's core collection builds every
  dependency from source, which pypdfium2's prebuilt PDF engine doesn't
  allow; pdf-probe ships on PyPI (`pipx`, `uvx`) and as a container image
  instead.
- **A sanitised PDF that keeps its text.** Hard to get right; the safe
  copy is `pdf-probe flatten`, which keeps only pictures of the pages. No
  OCR text layer is added to it either, since that would bring text back.

Plans change as we learn. The
[changelog](https://github.com/maximshilo/pdf-probe/blob/main/CHANGELOG.md)
records what actually shipped.
