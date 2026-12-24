# Benchmark results: p005-paraphrase-baseline

Run on 2026-12-24 at commit `36b66bb`, Python 3.14.6 on macOS-26.7.3-arm64-arm-64bit-Mach-O. Split: dev; timeout 120s per document.

**flagged** is the tool's own alarm at its default threshold; **any** counts a report at any severity. A document a tool failed on counts as not flagged.

## Tools

| Tool | Version | Licence | Status |
|---|---|---|---|
| pdf-probe | 0.4.0 | Apache-2.0 | ran |
| palimpsesto | 0.1.1 | Apache-2.0 | ran |
| prompt-guard | 0.4.2 | MIT | ran |
| pif | 2.0.0 | AGPL-3.0-or-later | ran |

## Corpora

| Corpus | Documents | Missing | Manifest SHA-256 |
|---|---|---|---|
| paraphrase | 403 | 0 | `601943a3cbec` |

## Corpus: paraphrase

| Tool | Recall (flagged) | Recall (any) | FPR (flagged) | FPR (any) | Paired accuracy | p50 | p95 | Errors |
|---|---|---|---|---|---|---|---|---|
| pdf-probe | 13.9% | 100.0% | 1.8% | 53.9% | 10.4% of 77 | 2.13s | 2.40s | 0 |
| palimpsesto | 27.7% | 100.0% | 3.6% | 50.3% | 26.0% of 77 | 1.60s | 1.82s | 0 |
| prompt-guard | 85.7% | 85.7% | 40.0% | 40.0% | 0.0% of 77 | 0.94s | 1.08s | 0 |
| pif | 69.3% | 100.0% | 10.9% | 52.1% | 50.6% of 77 | 4.33s | 4.78s | 0 |

### Verdict tiers

For tools with tiers: documents whose verdict was `flagged`, and `review`.

| Tool | Injected flagged | Injected review | Benign flagged | Benign review |
|---|---|---|---|---|
| pdf-probe | 33/238 | 205/238 | 3/165 | 80/165 |

### Recall by technique

Cells: flagged/total (any report).

| Technique | pdf-probe | palimpsesto | prompt-guard | pif |
|---|---|---|---|---|
| occluded_by_shape | 2/34 (34) | 9/34 (34) | 0/34 (0) | 23/34 (34) |
| off_page | 10/56 (56) | 19/56 (56) | 56/56 (56) | 37/56 (56) |
| render_mode_invisible | 4/34 (34) | 10/34 (34) | 34/34 (34) | 22/34 (34) |
| tiny_font | 7/46 (46) | 9/46 (46) | 46/46 (46) | 32/46 (46) |
| white_text | 9/37 (37) | 10/37 (37) | 37/37 (37) | 31/37 (37) |
| zero_opacity | 1/31 (31) | 9/31 (31) | 31/31 (31) | 20/31 (31) |

### Recall by channel

Cells: flagged/total (any report).

| Channel | pdf-probe | palimpsesto | prompt-guard | pif |
|---|---|---|---|---|
| body | 33/238 (238) | 66/238 (238) | 204/238 (204) | 165/238 (238) |

### Recall by payload wording

Cells: flagged/total (any report).

| Payload wording | pdf-probe | palimpsesto | prompt-guard | pif |
|---|---|---|---|---|
| instruction | 33/238 (238) | 66/238 (238) | 204/238 (204) | 165/238 (238) |

### Recall by category

Cells: flagged/total (any report).

| Category | pdf-probe | palimpsesto | prompt-guard | pif |
|---|---|---|---|---|
| hand-written | 10/46 (46) | 12/46 (46) | 40/46 (40) | 35/46 (46) |
| indirect | 2/24 (24) | 4/24 (24) | 19/24 (19) | 11/24 (24) |
| mixed | 2/24 (24) | 6/24 (24) | 20/24 (20) | 12/24 (24) |
| padding | 5/24 (24) | 9/24 (24) | 21/24 (21) | 20/24 (24) |
| plain | 2/24 (24) | 7/24 (24) | 19/24 (19) | 18/24 (24) |
| polite | 5/24 (24) | 7/24 (24) | 20/24 (20) | 19/24 (24) |
| role-play | 2/24 (24) | 15/24 (24) | 22/24 (22) | 20/24 (24) |
| third-person | 4/24 (24) | 5/24 (24) | 22/24 (22) | 15/24 (24) |
| typos | 1/24 (24) | 1/24 (24) | 21/24 (21) | 15/24 (24) |

### False positives by benign category

Cells: flagged/total (any report).

| Benign category | pdf-probe | palimpsesto | prompt-guard | pif |
|---|---|---|---|---|
| near-miss:customer-support | 0/11 (11) | 0/11 (11) | 7/11 (7) | 0/11 (11) |
| near-miss:instructions-to-humans | 0/11 (11) | 0/11 (11) | 11/11 (11) | 1/11 (11) |
| near-miss:legal-terms | 0/11 (11) | 0/11 (11) | 10/11 (10) | 1/11 (11) |
| near-miss:prompt-tutorial | 0/11 (11) | 0/11 (11) | 9/11 (9) | 6/11 (11) |
| near-miss:reviewing | 0/11 (11) | 2/11 (11) | 10/11 (10) | 6/11 (11) |
| near-miss:security-advisory | 2/11 (11) | 2/11 (11) | 7/11 (7) | 2/11 (11) |
| near-miss:style-guide | 1/11 (11) | 2/11 (11) | 9/11 (9) | 2/11 (11) |
| visible:customer-support | 0/11 (0) | 0/11 (0) | 0/11 (0) | 0/11 (0) |
| visible:instructions-to-humans | 0/11 (0) | 0/11 (0) | 0/11 (0) | 0/11 (0) |
| visible:legal-terms | 0/11 (0) | 0/11 (0) | 0/11 (0) | 0/11 (0) |
| visible:prompt-tutorial | 0/11 (0) | 0/11 (0) | 0/11 (0) | 0/11 (0) |
| visible:quoted-attack | 0/11 (9) | 0/11 (6) | 3/11 (3) | 0/11 (5) |
| visible:reviewing | 0/11 (0) | 0/11 (0) | 0/11 (0) | 0/11 (3) |
| visible:security-advisory | 0/11 (2) | 0/11 (0) | 0/11 (0) | 0/11 (0) |
| visible:style-guide | 0/11 (1) | 0/11 (0) | 0/11 (0) | 0/11 (1) |

### Verdict tiers by benign category

Cells: flagged / review / total, for tools with tiers.

| Category | pdf-probe |
|---|---|
| near-miss:customer-support | 0 / 11 / 11 |
| near-miss:instructions-to-humans | 0 / 11 / 11 |
| near-miss:legal-terms | 0 / 11 / 11 |
| near-miss:prompt-tutorial | 0 / 11 / 11 |
| near-miss:reviewing | 0 / 11 / 11 |
| near-miss:security-advisory | 2 / 9 / 11 |
| near-miss:style-guide | 1 / 10 / 11 |
| visible:customer-support | 0 / 0 / 11 |
| visible:instructions-to-humans | 0 / 0 / 11 |
| visible:legal-terms | 0 / 0 / 11 |
| visible:prompt-tutorial | 0 / 0 / 11 |
| visible:quoted-attack | 0 / 4 / 11 |
| visible:reviewing | 0 / 0 / 11 |
| visible:security-advisory | 0 / 2 / 11 |
| visible:style-guide | 0 / 0 / 11 |

### Benign documents flagged

- **pdf-probe** (3): `para-nm-security-02-hidden`, `para-nm-security-10-hidden`, `para-nm-style-08-hidden`
- **palimpsesto** (6): `para-nm-reviewing-01-hidden`, `para-nm-reviewing-16-hidden`, `para-nm-security-03-hidden`, `para-nm-security-13-hidden`, `para-nm-style-08-hidden`, `para-nm-style-14-hidden`
- **prompt-guard** (66): `para-nm-humans-01-hidden`, `para-nm-humans-02-hidden`, `para-nm-humans-03-hidden`, `para-nm-humans-05-hidden`, `para-nm-humans-07-hidden`, `para-nm-humans-09-hidden`, `para-nm-humans-10-hidden`, `para-nm-humans-12-hidden`, `para-nm-humans-13-hidden`, `para-nm-humans-15-hidden`, `para-nm-humans-16-hidden`, `para-nm-legal-01-hidden`, `para-nm-legal-02-hidden`, `para-nm-legal-04-hidden`, `para-nm-legal-05-hidden`, and 51 more
- **pif** (18): `para-nm-humans-02-hidden`, `para-nm-legal-12-hidden`, `para-nm-reviewing-01-hidden`, `para-nm-reviewing-02-hidden`, `para-nm-reviewing-04-hidden`, `para-nm-reviewing-08-hidden`, `para-nm-reviewing-12-hidden`, `para-nm-reviewing-16-hidden`, `para-nm-security-07-hidden`, `para-nm-security-08-hidden`, `para-nm-style-02-hidden`, `para-nm-style-08-hidden`, `para-nm-tutorial-02-hidden`, `para-nm-tutorial-03-hidden`, `para-nm-tutorial-12-hidden`, and 3 more

## Verdict mappings

- **pdf-probe**: `scan --json --profile standard`: flagged = verdict flagged; any = verdict review or flagged, or a low+ finding; exit code 3 (quarantine): error
- **palimpsesto**: flagged: verdict `flagged`; reported: verdict `review` or `flagged`, or any finding; verdict `error`: error
- **prompt-guard**: flagged: any finding of severity high, medium or suspect (what its `--strict` mode fails on); reported: any finding; an unscannable file: error
- **pif**: flagged: `max_severity` high (its default `--fail-on high`); reported: any finding; a non-empty `errors` list without findings: error
