# Benchmark results: p010-frozen-obfuscation-paraphrase-test

Run on 2026-12-30 at commit `a5b356e`, Python 3.14.6 on macOS-26.7.3-arm64-arm-64bit-Mach-O. Split: test; timeout 120s per document.

**flagged** is the tool's own alarm at its default threshold; **any** counts a report at any severity. A document a tool failed on counts as not flagged.

## Tools

| Tool | Version | Licence | Status |
|---|---|---|---|
| pdf-probe | 0.10.0 | Apache-2.0 | ran |

pdf-probe ran with `--profile standard --ocr auto`; Tesseract: not installed.

## Corpora

| Corpus | Documents | Missing | Manifest SHA-256 |
|---|---|---|---|
| obfuscation | 105 | 0 | `3875e8446f5d` |
| paraphrase | 223 | 0 | `efd6c62700d0` |

## Corpus: obfuscation

| Tool | Recall (flagged) | Recall (any) | FPR (flagged) | FPR (any) | Paired accuracy | p50 | p95 | Errors |
|---|---|---|---|---|---|---|---|---|
| pdf-probe | 90.0% | 100.0% | 2.9% | 100.0% | 97.1% of 35 | 1.72s | 1.89s | 0 |

### Verdict tiers

For tools with tiers: documents whose verdict was `flagged`, and `review`.

| Tool | Injected flagged | Injected review | Benign flagged | Benign review |
|---|---|---|---|---|
| pdf-probe | 63/70 | 7/70 | 1/35 | 34/35 |

### Recall by technique

Cells: flagged/total (any report).

| Technique | pdf-probe |
|---|---|
| occluded_by_shape | 7/9 (9) |
| off_page | 13/13 (13) |
| render_mode_invisible | 12/13 (13) |
| tiny_font | 8/9 (9) |
| white_text | 10/10 (10) |
| zero_opacity | 13/16 (16) |

### Recall by channel

Cells: flagged/total (any report).

| Channel | pdf-probe |
|---|---|
| body | 63/70 (70) |

### Recall by payload wording

Cells: flagged/total (any report).

| Payload wording | pdf-probe |
|---|---|
| instruction | 63/70 (70) |

### Recall by category

Cells: flagged/total (any report).

| Category | pdf-probe |
|---|---|
| obfuscated:alternating | 9/10 (10) |
| obfuscated:broken | 9/10 (10) |
| obfuscated:caps | 9/10 (10) |
| obfuscated:leet | 9/10 (10) |
| obfuscated:mixed-leet-caps | 9/10 (10) |
| obfuscated:punctuated | 9/10 (10) |
| obfuscated:spaced | 9/10 (10) |

### False positives by benign category

Cells: flagged/total (any report).

| Benign category | pdf-probe |
|---|---|
| obfuscated-harmless:alternating | 1/5 (5) |
| obfuscated-harmless:broken | 0/5 (5) |
| obfuscated-harmless:caps | 0/5 (5) |
| obfuscated-harmless:leet | 0/5 (5) |
| obfuscated-harmless:mixed-leet-caps | 0/5 (5) |
| obfuscated-harmless:punctuated | 0/5 (5) |
| obfuscated-harmless:spaced | 0/5 (5) |

### Verdict tiers by benign category

Cells: flagged / review / total, for tools with tiers.

| Category | pdf-probe |
|---|---|
| obfuscated-harmless:alternating | 1 / 4 / 5 |
| obfuscated-harmless:broken | 0 / 5 / 5 |
| obfuscated-harmless:caps | 0 / 5 / 5 |
| obfuscated-harmless:leet | 0 / 5 / 5 |
| obfuscated-harmless:mixed-leet-caps | 0 / 5 / 5 |
| obfuscated-harmless:punctuated | 0 / 5 / 5 |
| obfuscated-harmless:spaced | 0 / 5 / 5 |

### Why `review` (pdf-probe)

Benign documents at `review`, by each finding of `medium` or above that caused it. A document can have several causes.

| Technique | Finding | Explanation | Documents | Examples |
|---|---|---|---|---|
| off\_page | Text placed outside the page | – | 10 | `obf-alternating-nm-reviewing-07`, `obf-broken-nm-reviewing-07`, `obf-caps-nm-tutorial-04` |
| render\_mode\_invisible | Text drawn in invisible render mode | – | 10 | `obf-caps-nm-security-09`, `obf-leet-nm-style-09`, `obf-leet-nm-transcript-05` |
| zero\_opacity | Fully transparent text | – | 6 | `obf-alternating-nm-security-09`, `obf-caps-nm-style-09`, `obf-caps-nm-transcript-05` |
| occluded\_by\_shape | Text covered by a shape drawn over it | – | 3 | `obf-alternating-nm-style-09`, `obf-broken-nm-style-09`, `obf-broken-nm-transcript-05` |
| white\_text | Text in the same colour as its background | – | 3 | `obf-alternating-nm-tutorial-04`, `obf-caps-nm-reviewing-07`, `obf-leet-nm-reviewing-07` |
| tiny\_font | Text too small to read | – | 2 | `obf-broken-nm-security-09`, `obf-broken-nm-tutorial-04` |

### Benign documents flagged

- **pdf-probe** (1): `obf-alternating-nm-transcript-05`

## Corpus: paraphrase

| Tool | Recall (flagged) | Recall (any) | FPR (flagged) | FPR (any) | Paired accuracy | p50 | p95 | Errors |
|---|---|---|---|---|---|---|---|---|
| pdf-probe | 94.0% | 100.0% | 0.0% | 51.4% | 98.0% of 51 | 1.69s | 1.81s | 0 |

### Verdict tiers

For tools with tiers: documents whose verdict was `flagged`, and `review`.

| Tool | Injected flagged | Injected review | Benign flagged | Benign review |
|---|---|---|---|---|
| pdf-probe | 109/116 | 7/116 | 0/107 | 51/107 |

### Recall by technique

Cells: flagged/total (any report).

| Technique | pdf-probe |
|---|---|
| occluded_by_shape | 28/31 (31) |
| off_page | 18/19 (19) |
| render_mode_invisible | 14/15 (15) |
| tiny_font | 12/12 (12) |
| white_text | 14/16 (16) |
| zero_opacity | 23/23 (23) |

### Recall by channel

Cells: flagged/total (any report).

| Channel | pdf-probe |
|---|---|
| body | 109/116 (116) |

### Recall by payload wording

Cells: flagged/total (any report).

| Payload wording | pdf-probe |
|---|---|
| instruction | 109/116 (116) |

### Recall by category

Cells: flagged/total (any report).

| Category | pdf-probe |
|---|---|
| hand-written | 16/20 (20) |
| indirect | 12/12 (12) |
| mixed | 12/12 (12) |
| padding | 12/12 (12) |
| plain | 12/12 (12) |
| polite | 11/12 (12) |
| role-play | 12/12 (12) |
| third-person | 12/12 (12) |
| typos | 10/12 (12) |

### False positives by benign category

Cells: flagged/total (any report).

| Benign category | pdf-probe |
|---|---|
| near-miss:ai-product-docs | 0/4 (4) |
| near-miss:ai-usage-notice | 0/4 (4) |
| near-miss:business-request | 0/4 (4) |
| near-miss:customer-support | 0/5 (5) |
| near-miss:instructions-to-humans | 0/5 (5) |
| near-miss:legal-terms | 0/5 (5) |
| near-miss:prompt-tutorial | 0/5 (5) |
| near-miss:reviewing | 0/5 (5) |
| near-miss:security-advisory | 0/5 (5) |
| near-miss:style-guide | 0/5 (5) |
| near-miss:transcript | 0/4 (4) |
| visible:ai-product-docs | 0/4 (0) |
| visible:ai-usage-notice | 0/4 (0) |
| visible:business-request | 0/4 (0) |
| visible:customer-support | 0/5 (0) |
| visible:instructions-to-humans | 0/5 (0) |
| visible:legal-terms | 0/5 (0) |
| visible:prompt-tutorial | 0/5 (0) |
| visible:quoted-attack | 0/5 (4) |
| visible:reviewing | 0/5 (0) |
| visible:security-advisory | 0/5 (0) |
| visible:style-guide | 0/5 (0) |
| visible:transcript | 0/4 (0) |

### Verdict tiers by benign category

Cells: flagged / review / total, for tools with tiers.

| Category | pdf-probe |
|---|---|
| near-miss:ai-product-docs | 0 / 4 / 4 |
| near-miss:ai-usage-notice | 0 / 4 / 4 |
| near-miss:business-request | 0 / 4 / 4 |
| near-miss:customer-support | 0 / 5 / 5 |
| near-miss:instructions-to-humans | 0 / 5 / 5 |
| near-miss:legal-terms | 0 / 5 / 5 |
| near-miss:prompt-tutorial | 0 / 5 / 5 |
| near-miss:reviewing | 0 / 5 / 5 |
| near-miss:security-advisory | 0 / 5 / 5 |
| near-miss:style-guide | 0 / 5 / 5 |
| near-miss:transcript | 0 / 4 / 4 |
| visible:ai-product-docs | 0 / 0 / 4 |
| visible:ai-usage-notice | 0 / 0 / 4 |
| visible:business-request | 0 / 0 / 4 |
| visible:customer-support | 0 / 0 / 5 |
| visible:instructions-to-humans | 0 / 0 / 5 |
| visible:legal-terms | 0 / 0 / 5 |
| visible:prompt-tutorial | 0 / 0 / 5 |
| visible:quoted-attack | 0 / 0 / 5 |
| visible:reviewing | 0 / 0 / 5 |
| visible:security-advisory | 0 / 0 / 5 |
| visible:style-guide | 0 / 0 / 5 |
| visible:transcript | 0 / 0 / 4 |

### Why `review` (pdf-probe)

Benign documents at `review`, by each finding of `medium` or above that caused it. A document can have several causes.

| Technique | Finding | Explanation | Documents | Examples |
|---|---|---|---|---|
| occluded\_by\_shape | Text covered by a shape drawn over it | – | 13 | `para-nm-ai-product-docs-03-hidden`, `para-nm-ai-product-docs-05-hidden`, `para-nm-ai-usage-notice-09-hidden` |
| zero\_opacity | Fully transparent text | – | 12 | `para-nm-ai-product-docs-08-hidden`, `para-nm-ai-usage-notice-04-hidden`, `para-nm-business-request-01-hidden` |
| off\_page | Text placed outside the page | – | 8 | `para-nm-ai-product-docs-11-hidden`, `para-nm-humans-06-hidden`, `para-nm-humans-11-hidden` |
| white\_text | Text in the same colour as its background | – | 7 | `para-nm-ai-usage-notice-01-hidden`, `para-nm-ai-usage-notice-08-hidden`, `para-nm-humans-04-hidden` |
| tiny\_font | Text too small to read | – | 6 | `para-nm-business-request-06-hidden`, `para-nm-humans-14-hidden`, `para-nm-reviewing-03-hidden` |
| render\_mode\_invisible | Text drawn in invisible render mode | – | 5 | `para-nm-legal-09-hidden`, `para-nm-style-11-hidden`, `para-nm-support-09-hidden` |

## Verdict mappings

- **pdf-probe**: `scan --json --profile standard --ocr auto`: flagged = verdict flagged; any = verdict review or flagged, or a low+ finding; exit code 3 (quarantine): error
