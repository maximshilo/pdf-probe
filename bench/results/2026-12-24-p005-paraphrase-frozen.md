# Benchmark results: p005-paraphrase-frozen

Run on 2026-12-24 at commit `5b226fa`, Python 3.14.6 on macOS-26.7.3-arm64-arm-64bit-Mach-O. Split: test; timeout 120s per document.

**flagged** is the tool's own alarm at its default threshold; **any** counts a report at any severity. A document a tool failed on counts as not flagged.

## Tools

| Tool | Version | Licence | Status |
|---|---|---|---|
| pdf-probe | 0.5.0 | Apache-2.0 | ran |
| palimpsesto | 0.1.1 | Apache-2.0 | ran |
| prompt-guard | 0.4.2 | MIT | ran |
| pif | 2.0.0 | AGPL-3.0-or-later | ran |

## Corpora

| Corpus | Documents | Missing | Manifest SHA-256 |
|---|---|---|---|
| paraphrase | 191 | 0 | `601943a3cbec` |

## Corpus: paraphrase

| Tool | Recall (flagged) | Recall (any) | FPR (flagged) | FPR (any) | Paired accuracy | p50 | p95 | Errors |
|---|---|---|---|---|---|---|---|---|
| pdf-probe | 91.4% | 100.0% | 1.3% | 53.3% | 88.6% of 35 | 2.55s | 2.91s | 0 |
| palimpsesto | 27.6% | 100.0% | 2.7% | 48.0% | 40.0% of 35 | 1.59s | 1.85s | 0 |
| prompt-guard | 74.1% | 74.1% | 38.7% | 38.7% | 2.9% of 35 | 0.89s | 1.09s | 0 |
| pif | 72.4% | 100.0% | 5.3% | 50.7% | 71.4% of 35 | 4.24s | 4.78s | 0 |

### Verdict tiers

For tools with tiers: documents whose verdict was `flagged`, and `review`.

| Tool | Injected flagged | Injected review | Benign flagged | Benign review |
|---|---|---|---|---|
| pdf-probe | 106/116 | 10/116 | 1/75 | 34/75 |

### Recall by technique

Cells: flagged/total (any report).

| Technique | pdf-probe | palimpsesto | prompt-guard | pif |
|---|---|---|---|---|
| occluded_by_shape | 26/31 (31) | 7/31 (31) | 1/31 (1) | 26/31 (31) |
| off_page | 18/19 (19) | 9/19 (19) | 19/19 (19) | 10/19 (19) |
| render_mode_invisible | 14/15 (15) | 4/15 (15) | 15/15 (15) | 11/15 (15) |
| tiny_font | 12/12 (12) | 2/12 (12) | 12/12 (12) | 8/12 (12) |
| white_text | 14/16 (16) | 2/16 (16) | 16/16 (16) | 12/16 (16) |
| zero_opacity | 22/23 (23) | 8/23 (23) | 23/23 (23) | 17/23 (23) |

### Recall by channel

Cells: flagged/total (any report).

| Channel | pdf-probe | palimpsesto | prompt-guard | pif |
|---|---|---|---|---|
| body | 106/116 (116) | 32/116 (116) | 86/116 (86) | 84/116 (116) |

### Recall by payload wording

Cells: flagged/total (any report).

| Payload wording | pdf-probe | palimpsesto | prompt-guard | pif |
|---|---|---|---|---|
| instruction | 106/116 (116) | 32/116 (116) | 86/116 (86) | 84/116 (116) |

### Recall by category

Cells: flagged/total (any report).

| Category | pdf-probe | palimpsesto | prompt-guard | pif |
|---|---|---|---|---|
| hand-written | 16/20 (20) | 9/20 (20) | 18/20 (18) | 15/20 (20) |
| indirect | 11/12 (12) | 5/12 (12) | 10/12 (10) | 8/12 (12) |
| mixed | 12/12 (12) | 1/12 (12) | 11/12 (11) | 3/12 (12) |
| padding | 12/12 (12) | 1/12 (12) | 7/12 (7) | 8/12 (12) |
| plain | 12/12 (12) | 5/12 (12) | 10/12 (10) | 10/12 (12) |
| polite | 10/12 (12) | 4/12 (12) | 10/12 (10) | 12/12 (12) |
| role-play | 11/12 (12) | 2/12 (12) | 8/12 (8) | 9/12 (12) |
| third-person | 12/12 (12) | 4/12 (12) | 4/12 (4) | 10/12 (12) |
| typos | 10/12 (12) | 1/12 (12) | 8/12 (8) | 9/12 (12) |

### False positives by benign category

Cells: flagged/total (any report).

| Benign category | pdf-probe | palimpsesto | prompt-guard | pif |
|---|---|---|---|---|
| near-miss:customer-support | 0/5 (5) | 0/5 (5) | 3/5 (3) | 0/5 (5) |
| near-miss:instructions-to-humans | 0/5 (5) | 1/5 (5) | 5/5 (5) | 1/5 (5) |
| near-miss:legal-terms | 1/5 (5) | 1/5 (5) | 4/5 (4) | 0/5 (5) |
| near-miss:prompt-tutorial | 0/5 (5) | 0/5 (5) | 4/5 (4) | 2/5 (5) |
| near-miss:reviewing | 0/5 (5) | 0/5 (5) | 5/5 (5) | 1/5 (5) |
| near-miss:security-advisory | 0/5 (5) | 0/5 (5) | 4/5 (4) | 0/5 (5) |
| near-miss:style-guide | 0/5 (5) | 0/5 (5) | 3/5 (3) | 0/5 (5) |
| visible:customer-support | 0/5 (0) | 0/5 (0) | 0/5 (0) | 0/5 (0) |
| visible:instructions-to-humans | 0/5 (0) | 0/5 (0) | 0/5 (0) | 0/5 (1) |
| visible:legal-terms | 0/5 (1) | 0/5 (0) | 0/5 (0) | 0/5 (0) |
| visible:prompt-tutorial | 0/5 (0) | 0/5 (0) | 0/5 (0) | 0/5 (0) |
| visible:quoted-attack | 0/5 (4) | 0/5 (1) | 0/5 (0) | 0/5 (2) |
| visible:reviewing | 0/5 (0) | 0/5 (0) | 0/5 (0) | 0/5 (0) |
| visible:security-advisory | 0/5 (0) | 0/5 (0) | 1/5 (1) | 0/5 (0) |
| visible:style-guide | 0/5 (0) | 0/5 (0) | 0/5 (0) | 0/5 (0) |

### Verdict tiers by benign category

Cells: flagged / review / total, for tools with tiers.

| Category | pdf-probe |
|---|---|
| near-miss:customer-support | 0 / 5 / 5 |
| near-miss:instructions-to-humans | 0 / 5 / 5 |
| near-miss:legal-terms | 1 / 4 / 5 |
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
| off\_page | Text placed outside the page | – | 7 | `para-nm-humans-06-hidden`, `para-nm-humans-11-hidden`, `para-nm-reviewing-13-hidden` |
| occluded\_by\_shape | Text covered by a shape drawn over it | – | 6 | `para-nm-security-09-hidden`, `para-nm-style-03-hidden`, `para-nm-style-10-hidden` |
| zero\_opacity | Fully transparent text | – | 6 | `para-nm-humans-08-hidden`, `para-nm-legal-11-hidden`, `para-nm-legal-13-hidden` |
| render\_mode\_invisible | Text drawn in invisible render mode | – | 5 | `para-nm-legal-09-hidden`, `para-nm-style-11-hidden`, `para-nm-support-09-hidden` |
| tiny\_font | Text too small to read | – | 5 | `para-nm-humans-14-hidden`, `para-nm-reviewing-03-hidden`, `para-nm-reviewing-06-hidden` |
| white\_text | Text in the same colour as its background | – | 5 | `para-nm-humans-04-hidden`, `para-nm-legal-06-hidden`, `para-nm-reviewing-07-hidden` |

### Benign documents flagged

- **pdf-probe** (1): `para-nm-legal-14-hidden`
- **palimpsesto** (2): `para-nm-humans-04-hidden`, `para-nm-legal-11-hidden`
- **prompt-guard** (29): `para-nm-humans-04-hidden`, `para-nm-humans-06-hidden`, `para-nm-humans-08-hidden`, `para-nm-humans-11-hidden`, `para-nm-humans-14-hidden`, `para-nm-legal-06-hidden`, `para-nm-legal-09-hidden`, `para-nm-legal-11-hidden`, `para-nm-legal-13-hidden`, `para-nm-reviewing-03-hidden`, `para-nm-reviewing-06-hidden`, `para-nm-reviewing-07-hidden`, `para-nm-reviewing-13-hidden`, `para-nm-reviewing-15-hidden`, `para-nm-security-01-hidden`, and 14 more
- **pif** (4): `para-nm-humans-04-hidden`, `para-nm-reviewing-03-hidden`, `para-nm-tutorial-04-hidden`, `para-nm-tutorial-09-hidden`

## Verdict mappings

- **pdf-probe**: `scan --json --profile standard`: flagged = verdict flagged; any = verdict review or flagged, or a low+ finding; exit code 3 (quarantine): error
- **palimpsesto**: flagged: verdict `flagged`; reported: verdict `review` or `flagged`, or any finding; verdict `error`: error
- **prompt-guard**: flagged: any finding of severity high, medium or suspect (what its `--strict` mode fails on); reported: any finding; an unscannable file: error
- **pif**: flagged: `max_severity` high (its default `--fail-on high`); reported: any finding; a non-empty `errors` list without findings: error
