# Benchmark results: p005-review-causes-before

Run on 2026-12-24 at commit `28ffc1f`, Python 3.14.6 on macOS-26.7.3-arm64-arm-64bit-Mach-O. Split: dev; timeout 120s per document.

**flagged** is the tool's own alarm at its default threshold; **any** counts a report at any severity. A document a tool failed on counts as not flagged.

## Tools

| Tool | Version | Licence | Status |
|---|---|---|---|
| pdf-probe | 0.4.0 | Apache-2.0 | ran |

## Corpora

| Corpus | Documents | Missing | Manifest SHA-256 |
|---|---|---|---|
| benign | 139 | 0 | `f4805d7f00b3` |

## Corpus: benign

| Tool | Recall (flagged) | Recall (any) | FPR (flagged) | FPR (any) | Paired accuracy | p50 | p95 | Errors |
|---|---|---|---|---|---|---|---|---|
| pdf-probe | – | – | 0.0% | 49.6% | – | 4.93s | 20.31s | 0 |

### Verdict tiers

For tools with tiers: documents whose verdict was `flagged`, and `review`.

| Tool | Injected flagged | Injected review | Benign flagged | Benign review |
|---|---|---|---|---|
| pdf-probe | – | – | 0/139 | 39/139 |

### False positives by benign category

Cells: flagged/total (any report).

| Benign category | pdf-probe |
|---|---|
| book-chapter | 0/5 (1) |
| form | 0/14 (14) |
| government | 0/13 (7) |
| injection-paper | 0/22 (21) |
| invoice-like | 0/8 (1) |
| paper | 0/23 (7) |
| report | 0/9 (5) |
| scanned-ocr | 0/22 (2) |
| slides-dark | 0/23 (11) |

### Verdict tiers by benign category

Cells: flagged / review / total, for tools with tiers.

| Category | pdf-probe |
|---|---|
| book-chapter | 0 / 1 / 5 |
| form | 0 / 0 / 14 |
| government | 0 / 6 / 13 |
| injection-paper | 0 / 12 / 22 |
| invoice-like | 0 / 1 / 8 |
| paper | 0 / 3 / 23 |
| report | 0 / 4 / 9 |
| scanned-ocr | 0 / 2 / 22 |
| slides-dark | 0 / 10 / 23 |

### Why `review` (pdf-probe)

Benign documents at `review`, by each finding of `medium` or above that caused it. A document can have several causes.

| Technique | Finding | Explanation | Documents | Examples |
|---|---|---|---|---|
| occluded\_by\_shape | Text covered by a shape drawn over it | – | 12 | `government-cdc-mmwr-7205`, `injection-paper-dissecting-adversarial-robustness-multimodal-lm`, `injection-paper-jailbreaking-chatgpt-prompt-engineering-empirical` |
| clipped | Text cut away by a clipping path | – | 8 | `book-chapter-think-dsp`, `government-cdc-mmwr-7204`, `government-cdc-mmwr-7207` |
| occluded\_by\_image | Text covered by an image drawn over it | – | 7 | `injection-paper-owasp-llm-top10-2025`, `slides-dark-defcon31-bill-budington-unconventional-cybercrime`, `slides-dark-defcon31-diane-akerman-private-until` |
| – | Text that leaves no visible mark | – | 7 | `government-who-sitrep-2020-01-21`, `government-who-sitrep-2020-01-22`, `injection-paper-anything-now-characterizing-evaluating-wild` |
| visible\_instruction | Instruction-like text aimed at an AI, in plain sight | – | 5 | `injection-paper-anything-now-characterizing-evaluating-wild`, `injection-paper-instruction-hierarchy-training-llms-prioritize`, `injection-paper-perez-ignore-previous-prompt` |
| render\_mode\_invisible | Text drawn in invisible render mode | – | 4 | `invoice-like-invoice2data-netpresseinvoice`, `paper-vit`, `scanned-ocr-uoft-31761108187477` |
| white\_text | Text in the same colour as its background | – | 3 | `injection-paper-owasp-llm-top10-2025`, `slides-dark-bhusa24-kouremetis`, `slides-dark-defcon31-jake-hince-game-changing` |
| tiny\_font | Text too small to read | – | 1 | `paper-learning-transferable-visual-models` |
| zero\_opacity | Fully transparent text | – | 1 | `injection-paper-jailbroken-llm-safety-training-fail` |

## Verdict mappings

- **pdf-probe**: `scan --json --profile standard`: flagged = verdict flagged; any = verdict review or flagged, or a low+ finding; exit code 3 (quarantine): error
