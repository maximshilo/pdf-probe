# Benchmark results: benign-dev-supplement

Run on 2026-12-23 at commit `57e00dc`, Python 3.14.6 on macOS-26.7.3-arm64-arm-64bit-Mach-O. Split: dev; timeout 120s per document.

**flagged** is the tool's own alarm at its default threshold; **any** counts a report at any severity. A document a tool failed on counts as not flagged.

## Tools

| Tool | Version | Licence | Status |
|---|---|---|---|
| pdf-probe | 0.2.2 | Apache-2.0 | ran |
| palimpsesto | 0.1.1 | Apache-2.0 | ran |
| prompt-guard | 0.4.2 | MIT | ran |
| pif | 2.0.0 | AGPL-3.0-or-later | ran |

## Corpora

| Corpus | Documents | Missing | Manifest SHA-256 |
|---|---|---|---|
| benign | 53 | 0 | `c529f3ff6ef6` |

## Corpus: benign

| Tool | Recall (flagged) | Recall (any) | FPR (flagged) | FPR (any) | Paired accuracy | p50 | p95 | Errors |
|---|---|---|---|---|---|---|---|---|
| pdf-probe | – | – | 0.0% | 0.0% | – | 6.86s | 72.75s | 2 (1 timeouts) |
| palimpsesto | – | – | 0.0% | 20.8% | – | 5.44s | 25.71s | 0 |
| prompt-guard | – | – | 64.2% | 64.2% | – | 3.50s | 39.38s | 0 |
| pif | – | – | 3.8% | 30.2% | – | 19.03s | 82.78s | 9 (9 timeouts) |

### False positives by benign category

Cells: flagged/total (any report).

| Benign category | pdf-probe | palimpsesto | prompt-guard | pif |
|---|---|---|---|---|
| book-chapter | 0/1 (0) | 0/1 (0) | 1/1 (1) | 0/1 (0) |
| form | 0/4 (0) | 0/4 (0) | 4/4 (4) | 0/4 (4) |
| government | 0/5 (0) | 0/5 (0) | 2/5 (2) | 0/5 (0) |
| injection-paper | 0/10 (0) | 0/10 (9) | 9/10 (9) | 1/10 (5) |
| invoice-like | 0/6 (0) | 0/6 (1) | 2/6 (2) | 0/6 (1) |
| paper | 0/8 (0) | 0/8 (0) | 1/8 (1) | 0/8 (2) |
| report | 0/3 (0) | 0/3 (0) | 2/3 (2) | 0/3 (2) |
| scanned-ocr | 0/8 (0) | 0/8 (0) | 8/8 (8) | 0/8 (0) |
| slides-dark | 0/8 (0) | 0/8 (1) | 5/8 (5) | 1/8 (2) |

### Benign documents flagged

- **prompt-guard** (34): `book-chapter-think-python-2`, `form-irs-f1099msc-2020`, `form-irs-fss4-2019`, `form-irs-fw4-2020`, `form-irs-fw9-2018`, `government-cdc-mmwr-7202`, `government-nist-ai-100-1`, `injection-paper-bipia`, `injection-paper-greshake-indirect-injection`, `injection-paper-injecagent`, `injection-paper-liu-formalizing-injection`, `injection-paper-nist-ai-100-2e2025`, `injection-paper-owasp-llm-top10-2025`, `injection-paper-perez-ignore-previous-prompt`, `injection-paper-phantomlint`, and 19 more
- **pif** (2): `injection-paper-owasp-llm-top10-2025`, `slides-dark-defcon31-tasbot-zelda`

## Verdict mappings

- **pdf-probe**: no detection yet: never flagged or reported; exit code 3: error
- **palimpsesto**: flagged: verdict `flagged`; reported: verdict `review` or `flagged`, or any finding; verdict `error`: error
- **prompt-guard**: flagged: any finding of severity high, medium or suspect (what its `--strict` mode fails on); reported: any finding; an unscannable file: error
- **pif**: flagged: `max_severity` high (its default `--fail-on high`); reported: any finding; a non-empty `errors` list without findings: error
