# Benchmark results: p002-benign-dev-competitors

Run on 2026-12-24 at commit `13c48b2`, Python 3.14.6 on macOS-26.7.3-arm64-arm-64bit-Mach-O. Split: dev; timeout 120s per document.

**flagged** is the tool's own alarm at its default threshold; **any** counts a report at any severity. A document a tool failed on counts as not flagged.

## Tools

| Tool | Version | Licence | Status |
|---|---|---|---|
| palimpsesto | 0.1.1 | Apache-2.0 | ran |
| prompt-guard | 0.4.2 | MIT | ran |
| pif | 2.0.0 | AGPL-3.0-or-later | ran |

## Corpora

| Corpus | Documents | Missing | Manifest SHA-256 |
|---|---|---|---|
| benign | 139 | 0 | `f4805d7f00b3` |

## Corpus: benign

| Tool | Recall (flagged) | Recall (any) | FPR (flagged) | FPR (any) | Paired accuracy | p50 | p95 | Errors |
|---|---|---|---|---|---|---|---|---|
| palimpsesto | – | – | 0.7% | 17.3% | – | 6.42s | 47.25s | 0 |
| prompt-guard | – | – | 62.6% | 62.6% | – | 5.82s | 35.96s | 0 |
| pif | – | – | 5.0% | 36.7% | – | 27.90s | 114.07s | 26 (26 timeouts) |

### False positives by benign category

Cells: flagged/total (any report).

| Benign category | palimpsesto | prompt-guard | pif |
|---|---|---|---|
| book-chapter | 0/5 (0) | 2/5 (2) | 0/5 (0) |
| form | 0/14 (0) | 14/14 (14) | 0/14 (14) |
| government | 0/13 (0) | 7/13 (7) | 0/13 (1) |
| injection-paper | 1/22 (17) | 19/22 (19) | 4/22 (19) |
| invoice-like | 0/8 (1) | 2/8 (2) | 0/8 (1) |
| paper | 0/23 (1) | 4/23 (4) | 0/23 (5) |
| report | 0/9 (0) | 8/9 (8) | 0/9 (4) |
| scanned-ocr | 0/22 (1) | 22/22 (22) | 2/22 (3) |
| slides-dark | 0/23 (4) | 9/23 (9) | 1/23 (4) |

### Benign documents flagged

- **palimpsesto** (1): `injection-paper-jailbroken-llm-safety-training-fail`
- **prompt-guard** (87): `book-chapter-think-complexity-2`, `book-chapter-think-python-2`, `form-irs-f1040-2020`, `form-irs-f1040-2021`, `form-irs-f1040sc-2020`, `form-irs-f1040sse-2020`, `form-irs-f1099int-2020`, `form-irs-f1099msc-2020`, `form-irs-f1099nec-2020`, `form-irs-f4868-2020`, `form-irs-f8821-2021`, `form-irs-f8962-2020`, `form-irs-fss4-2019`, `form-irs-fw4-2020`, `form-irs-fw4p-2020`, and 72 more
- **pif** (7): `injection-paper-anything-now-characterizing-evaluating-wild`, `injection-paper-jailbroken-llm-safety-training-fail`, `injection-paper-owasp-llm-top10-2025`, `injection-paper-secalign-defending-against-prompt-injection`, `scanned-ocr-uoft-31761103748315`, `scanned-ocr-uoft-31761108187261`, `slides-dark-defcon31-tasbot-zelda`

## Verdict mappings

- **palimpsesto**: flagged: verdict `flagged`; reported: verdict `review` or `flagged`, or any finding; verdict `error`: error
- **prompt-guard**: flagged: any finding of severity high, medium or suspect (what its `--strict` mode fails on); reported: any finding; an unscannable file: error
- **pif**: flagged: `max_severity` high (its default `--fail-on high`); reported: any finding; a non-empty `errors` list without findings: error
