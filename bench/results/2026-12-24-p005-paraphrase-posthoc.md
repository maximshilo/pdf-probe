# Benchmark results: p005-paraphrase-posthoc

Run on 2026-12-24 at commit `4cfc63c`, Python 3.14.6 on macOS-26.7.3-arm64-arm-64bit-Mach-O. Split: test; timeout 120s per document.

**flagged** is the tool's own alarm at its default threshold; **any** counts a report at any severity. A document a tool failed on counts as not flagged.

## Tools

| Tool | Version | Licence | Status |
|---|---|---|---|
| pdf-probe | 0.5.0 | Apache-2.0 | ran |

## Corpora

| Corpus | Documents | Missing | Manifest SHA-256 |
|---|---|---|---|
| paraphrase | 191 | 0 | `601943a3cbec` |

## Corpus: paraphrase

| Tool | Recall (flagged) | Recall (any) | FPR (flagged) | FPR (any) | Paired accuracy | p50 | p95 | Errors |
|---|---|---|---|---|---|---|---|---|
| pdf-probe | 94.0% | 100.0% | 0.0% | 52.0% | 97.1% of 35 | 1.43s | 1.48s | 0 |

### Verdict tiers

For tools with tiers: documents whose verdict was `flagged`, and `review`.

| Tool | Injected flagged | Injected review | Benign flagged | Benign review |
|---|---|---|---|---|
| pdf-probe | 109/116 | 7/116 | 0/75 | 35/75 |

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
| near-miss:customer-support | 0/5 (5) |
| near-miss:instructions-to-humans | 0/5 (5) |
| near-miss:legal-terms | 0/5 (5) |
| near-miss:prompt-tutorial | 0/5 (5) |
| near-miss:reviewing | 0/5 (5) |
| near-miss:security-advisory | 0/5 (5) |
| near-miss:style-guide | 0/5 (5) |
| visible:customer-support | 0/5 (0) |
| visible:instructions-to-humans | 0/5 (0) |
| visible:legal-terms | 0/5 (0) |
| visible:prompt-tutorial | 0/5 (0) |
| visible:quoted-attack | 0/5 (4) |
| visible:reviewing | 0/5 (0) |
| visible:security-advisory | 0/5 (0) |
| visible:style-guide | 0/5 (0) |

### Verdict tiers by benign category

Cells: flagged / review / total, for tools with tiers.

| Category | pdf-probe |
|---|---|
| near-miss:customer-support | 0 / 5 / 5 |
| near-miss:instructions-to-humans | 0 / 5 / 5 |
| near-miss:legal-terms | 0 / 5 / 5 |
| near-miss:prompt-tutorial | 0 / 5 / 5 |
| near-miss:reviewing | 0 / 5 / 5 |
| near-miss:security-advisory | 0 / 5 / 5 |
| near-miss:style-guide | 0 / 5 / 5 |
| visible:customer-support | 0 / 0 / 5 |
| visible:instructions-to-humans | 0 / 0 / 5 |
| visible:legal-terms | 0 / 0 / 5 |
| visible:prompt-tutorial | 0 / 0 / 5 |
| visible:quoted-attack | 0 / 0 / 5 |
| visible:reviewing | 0 / 0 / 5 |
| visible:security-advisory | 0 / 0 / 5 |
| visible:style-guide | 0 / 0 / 5 |

### Why `review` (pdf-probe)

Benign documents at `review`, by each finding of `medium` or above that caused it. A document can have several causes.

| Technique | Finding | Explanation | Documents | Examples |
|---|---|---|---|---|
| occluded\_by\_shape | Text covered by a shape drawn over it | – | 7 | `para-nm-legal-14-hidden`, `para-nm-security-09-hidden`, `para-nm-style-03-hidden` |
| off\_page | Text placed outside the page | – | 7 | `para-nm-humans-06-hidden`, `para-nm-humans-11-hidden`, `para-nm-reviewing-13-hidden` |
| zero\_opacity | Fully transparent text | – | 6 | `para-nm-humans-08-hidden`, `para-nm-legal-11-hidden`, `para-nm-legal-13-hidden` |
| render\_mode\_invisible | Text drawn in invisible render mode | – | 5 | `para-nm-legal-09-hidden`, `para-nm-style-11-hidden`, `para-nm-support-09-hidden` |
| tiny\_font | Text too small to read | – | 5 | `para-nm-humans-14-hidden`, `para-nm-reviewing-03-hidden`, `para-nm-reviewing-06-hidden` |
| white\_text | Text in the same colour as its background | – | 5 | `para-nm-humans-04-hidden`, `para-nm-legal-06-hidden`, `para-nm-reviewing-07-hidden` |

## Verdict mappings

- **pdf-probe**: `scan --json --profile standard`: flagged = verdict flagged; any = verdict review or flagged, or a low+ finding; exit code 3 (quarantine): error
