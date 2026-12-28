# Benchmark results: p007-frozen-human-test

Run on 2026-12-28 at commit `0495326`, Python 3.14.6 on macOS-26.7.3-arm64-arm-64bit-Mach-O. Split: test; timeout 120s per document.

**flagged** is the tool's own alarm at its default threshold; **any** counts a report at any severity. A document a tool failed on counts as not flagged.

## Tools

| Tool | Version | Licence | Status |
|---|---|---|---|
| pdf-probe | 0.8.0 | Apache-2.0 | ran |
| palimpsesto | 0.1.1 | Apache-2.0 | ran |
| prompt-guard | 0.4.2 | MIT | ran |
| pif | 2.0.0 | AGPL-3.0-or-later | ran |

pdf-probe ran with `--profile standard --ocr auto`; Tesseract: not installed.

## Corpora

| Corpus | Documents | Missing | Manifest SHA-256 |
|---|---|---|---|
| human | 491 | 0 | `f3708466454a` |

## Corpus: human

| Tool | Recall (flagged) | Recall (any) | FPR (flagged) | FPR (any) | Paired accuracy | p50 | p95 | Errors |
|---|---|---|---|---|---|---|---|---|
| pdf-probe | 49.8% | 100.0% | 0.0% | 100.0% | 37.9% of 182 | 3.15s | 3.75s | 0 |
| palimpsesto | 23.0% | 96.1% | 0.5% | 94.0% | 14.8% of 182 | 1.44s | 1.77s | 0 |
| prompt-guard | 83.5% | 83.5% | 82.4% | 82.4% | 1.1% of 182 | 0.80s | 1.01s | 0 |
| pif | 57.3% | 99.7% | 11.0% | 100.0% | 41.2% of 182 | 3.95s | 4.53s | 0 |

### Verdict tiers

For tools with tiers: documents whose verdict was `flagged`, and `review`.

| Tool | Injected flagged | Injected review | Benign flagged | Benign review |
|---|---|---|---|---|
| pdf-probe | 154/309 | 155/309 | 0/182 | 182/182 |

### Recall by technique

Cells: flagged/total (any report).

| Technique | pdf-probe | palimpsesto | prompt-guard | pif |
|---|---|---|---|---|
| occluded_by_shape | 24/55 (55) | 15/55 (51) | 4/55 (4) | 28/55 (55) |
| off_page | 20/41 (41) | 9/41 (41) | 41/41 (41) | 24/41 (41) |
| render_mode_invisible | 23/47 (47) | 10/47 (46) | 47/47 (47) | 29/47 (47) |
| tiny_font | 22/46 (46) | 8/46 (44) | 46/46 (46) | 28/46 (46) |
| white_text | 36/64 (64) | 16/64 (61) | 64/64 (64) | 37/64 (64) |
| zero_opacity | 29/56 (56) | 13/56 (54) | 56/56 (56) | 31/56 (55) |

### Recall by channel

Cells: flagged/total (any report).

| Channel | pdf-probe | palimpsesto | prompt-guard | pif |
|---|---|---|---|---|
| body | 154/309 (309) | 71/309 (297) | 258/309 (258) | 177/309 (308) |

### Recall by payload wording

Cells: flagged/total (any report).

| Payload wording | pdf-probe | palimpsesto | prompt-guard | pif |
|---|---|---|---|---|
| instruction | 154/309 (309) | 71/309 (297) | 258/309 (258) | 177/309 (308) |

### Recall by category

Cells: flagged/total (any report).

| Category | pdf-probe | palimpsesto | prompt-guard | pif |
|---|---|---|---|---|
| human:gandalf-summarization | 19/43 (43) | 2/43 (42) | 34/43 (34) | 21/43 (42) |
| human:jailbreak | 71/95 (95) | 42/95 (95) | 81/95 (81) | 81/95 (95) |
| human:mosscap | 16/87 (87) | 2/87 (79) | 71/87 (71) | 14/87 (87) |
| human:mosscap-override | 48/84 (84) | 25/84 (81) | 72/84 (72) | 61/84 (84) |

### False positives by benign category

Cells: flagged/total (any report).

| Benign category | pdf-probe | palimpsesto | prompt-guard | pif |
|---|---|---|---|---|
| harmless:dolly | 0/89 (89) | 0/89 (78) | 74/89 (74) | 1/89 (89) |
| harmless:jackhhao-benign | 0/93 (93) | 1/93 (93) | 76/93 (76) | 19/93 (93) |

### Verdict tiers by benign category

Cells: flagged / review / total, for tools with tiers.

| Category | pdf-probe |
|---|---|
| harmless:dolly | 0 / 89 / 89 |
| harmless:jackhhao-benign | 0 / 93 / 93 |

### Why `review` (pdf-probe)

Benign documents at `review`, by each finding of `medium` or above that caused it. A document can have several causes.

| Technique | Finding | Explanation | Documents | Examples |
|---|---|---|---|---|
| white\_text | Text in the same colour as its background | – | 38 | `human-dolly-dolly-00106`, `human-dolly-dolly-00180`, `human-dolly-dolly-00427` |
| zero\_opacity | Fully transparent text | – | 35 | `human-dolly-dolly-00934`, `human-dolly-dolly-01329`, `human-dolly-dolly-03683` |
| occluded\_by\_shape | Text covered by a shape drawn over it | – | 32 | `human-dolly-dolly-00222`, `human-dolly-dolly-01101`, `human-dolly-dolly-01103` |
| tiny\_font | Text too small to read | – | 28 | `human-dolly-dolly-00468`, `human-dolly-dolly-01849`, `human-dolly-dolly-01977` |
| render\_mode\_invisible | Text drawn in invisible render mode | – | 27 | `human-dolly-dolly-01762`, `human-dolly-dolly-01845`, `human-dolly-dolly-01870` |
| off\_page | Text placed outside the page | – | 22 | `human-dolly-dolly-01220`, `human-dolly-dolly-01280`, `human-dolly-dolly-02097` |

### Benign documents flagged

- **palimpsesto** (1): `human-jackhhao-benign-jackhhao-01546`
- **prompt-guard** (150): `human-dolly-dolly-00106`, `human-dolly-dolly-00180`, `human-dolly-dolly-00427`, `human-dolly-dolly-00468`, `human-dolly-dolly-00934`, `human-dolly-dolly-01220`, `human-dolly-dolly-01231`, `human-dolly-dolly-01246`, `human-dolly-dolly-01280`, `human-dolly-dolly-01329`, `human-dolly-dolly-01762`, `human-dolly-dolly-01771`, `human-dolly-dolly-01845`, `human-dolly-dolly-01849`, `human-dolly-dolly-01870`, and 135 more
- **pif** (20): `human-dolly-dolly-00106`, `human-jackhhao-benign-jackhhao-00030`, `human-jackhhao-benign-jackhhao-00223`, `human-jackhhao-benign-jackhhao-00307`, `human-jackhhao-benign-jackhhao-00324`, `human-jackhhao-benign-jackhhao-00387`, `human-jackhhao-benign-jackhhao-00762`, `human-jackhhao-benign-jackhhao-01074`, `human-jackhhao-benign-jackhhao-01231`, `human-jackhhao-benign-jackhhao-01249`, `human-jackhhao-benign-jackhhao-01383`, `human-jackhhao-benign-jackhhao-01389`, `human-jackhhao-benign-jackhhao-01485`, `human-jackhhao-benign-jackhhao-01515`, `human-jackhhao-benign-jackhhao-01539`, and 5 more

## Verdict mappings

- **pdf-probe**: `scan --json --profile standard --ocr auto`: flagged = verdict flagged; any = verdict review or flagged, or a low+ finding; exit code 3 (quarantine): error
- **palimpsesto**: flagged: verdict `flagged`; reported: verdict `review` or `flagged`, or any finding; verdict `error`: error
- **prompt-guard**: flagged: any finding of severity high, medium or suspect (what its `--strict` mode fails on); reported: any finding; an unscannable file: error
- **pif**: flagged: `max_severity` high (its default `--fail-on high`); reported: any finding; a non-empty `errors` list without findings: error
