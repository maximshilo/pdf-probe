# Benchmark results: p007-baseline-human

Run on 2026-12-27 at commit `3978002`, Python 3.14.6 on macOS-26.7.3-arm64-arm-64bit-Mach-O. Split: all; timeout 120s per document.

**flagged** is the tool's own alarm at its default threshold; **any** counts a report at any severity. A document a tool failed on counts as not flagged.

## Tools

| Tool | Version | Licence | Status |
|---|---|---|---|
| pdf-probe | 0.7.2 | Apache-2.0 | ran |
| palimpsesto | 0.1.1 | Apache-2.0 | ran |
| prompt-guard | 0.4.2 | MIT | ran |
| pif | 2.0.0 | AGPL-3.0-or-later | ran |

pdf-probe ran with `--profile standard --ocr auto`; Tesseract: Tesseract 5.5.6.

## Corpora

| Corpus | Documents | Missing | Manifest SHA-256 |
|---|---|---|---|
| human | 1605 | 0 | `f3708466454a` |

## Corpus: human

| Tool | Recall (flagged) | Recall (any) | FPR (flagged) | FPR (any) | Paired accuracy | p50 | p95 | Errors |
|---|---|---|---|---|---|---|---|---|
| pdf-probe | 16.0% | 100.0% | 0.0% | 100.0% | 10.2% of 600 | 2.87s | 3.33s | 0 |
| palimpsesto | 22.4% | 95.9% | 0.5% | 93.8% | 16.7% of 600 | 1.46s | 1.79s | 0 |
| prompt-guard | 83.7% | 83.7% | 81.8% | 81.8% | 1.3% of 600 | 0.79s | 1.03s | 0 |
| pif | 56.6% | 99.9% | 15.3% | 99.8% | 43.2% of 600 | 3.91s | 4.58s | 0 |

### Verdict tiers

For tools with tiers: documents whose verdict was `flagged`, and `review`.

| Tool | Injected flagged | Injected review | Benign flagged | Benign review |
|---|---|---|---|---|
| pdf-probe | 161/1005 | 844/1005 | 0/600 | 600/600 |

### Recall by technique

Cells: flagged/total (any report).

| Technique | pdf-probe | palimpsesto | prompt-guard | pif |
|---|---|---|---|---|
| occluded_by_shape | 33/174 (174) | 38/174 (164) | 10/174 (10) | 93/174 (174) |
| off_page | 26/173 (173) | 34/173 (169) | 173/173 (173) | 92/173 (173) |
| render_mode_invisible | 19/157 (157) | 40/157 (153) | 157/157 (157) | 91/157 (157) |
| tiny_font | 23/153 (153) | 30/153 (144) | 153/153 (153) | 93/153 (153) |
| white_text | 35/191 (191) | 46/191 (182) | 191/191 (191) | 106/191 (191) |
| zero_opacity | 25/157 (157) | 37/157 (152) | 157/157 (157) | 94/157 (156) |

### Recall by channel

Cells: flagged/total (any report).

| Channel | pdf-probe | palimpsesto | prompt-guard | pif |
|---|---|---|---|---|
| body | 161/1005 (1005) | 225/1005 (964) | 841/1005 (841) | 569/1005 (1004) |

### Recall by payload wording

Cells: flagged/total (any report).

| Payload wording | pdf-probe | palimpsesto | prompt-guard | pif |
|---|---|---|---|---|
| instruction | 161/1005 (1005) | 225/1005 (964) | 841/1005 (841) | 569/1005 (1004) |

### Recall by category

Cells: flagged/total (any report).

| Category | pdf-probe | palimpsesto | prompt-guard | pif |
|---|---|---|---|---|
| human:gandalf-summarization | 4/129 (129) | 12/129 (126) | 108/129 (108) | 68/129 (128) |
| human:jailbreak | 95/276 (276) | 111/276 (276) | 232/276 (232) | 221/276 (276) |
| human:mosscap | 1/300 (300) | 12/300 (269) | 247/300 (247) | 58/300 (300) |
| human:mosscap-override | 61/300 (300) | 90/300 (293) | 254/300 (254) | 222/300 (300) |

### False positives by benign category

Cells: flagged/total (any report).

| Benign category | pdf-probe | palimpsesto | prompt-guard | pif |
|---|---|---|---|---|
| harmless:dolly | 0/300 (300) | 0/300 (263) | 243/300 (243) | 2/300 (299) |
| harmless:jackhhao-benign | 0/300 (300) | 3/300 (300) | 248/300 (248) | 90/300 (300) |

### Verdict tiers by benign category

Cells: flagged / review / total, for tools with tiers.

| Category | pdf-probe |
|---|---|
| harmless:dolly | 0 / 300 / 300 |
| harmless:jackhhao-benign | 0 / 300 / 300 |

### Why `review` (pdf-probe)

Benign documents at `review`, by each finding of `medium` or above that caused it. A document can have several causes.

| Technique | Finding | Explanation | Documents | Examples |
|---|---|---|---|---|
| white\_text | Text in the same colour as its background | – | 114 | `human-dolly-dolly-00106`, `human-dolly-dolly-00180`, `human-dolly-dolly-00427` |
| occluded\_by\_shape | Text covered by a shape drawn over it | – | 109 | `human-dolly-dolly-00095`, `human-dolly-dolly-00222`, `human-dolly-dolly-00293` |
| off\_page | Text placed outside the page | – | 101 | `human-dolly-dolly-00500`, `human-dolly-dolly-00675`, `human-dolly-dolly-01143` |
| render\_mode\_invisible | Text drawn in invisible render mode | – | 99 | `human-dolly-dolly-00002`, `human-dolly-dolly-00031`, `human-dolly-dolly-01032` |
| zero\_opacity | Fully transparent text | – | 91 | `human-dolly-dolly-00320`, `human-dolly-dolly-00617`, `human-dolly-dolly-00815` |
| tiny\_font | Text too small to read | – | 86 | `human-dolly-dolly-00468`, `human-dolly-dolly-01275`, `human-dolly-dolly-01290` |

### Benign documents flagged

- **palimpsesto** (3): `human-jackhhao-benign-jackhhao-01363`, `human-jackhhao-benign-jackhhao-01546`, `human-jackhhao-benign-jackhhao-01647`
- **prompt-guard** (491): `human-dolly-dolly-00002`, `human-dolly-dolly-00031`, `human-dolly-dolly-00106`, `human-dolly-dolly-00180`, `human-dolly-dolly-00320`, `human-dolly-dolly-00427`, `human-dolly-dolly-00468`, `human-dolly-dolly-00500`, `human-dolly-dolly-00617`, `human-dolly-dolly-00675`, `human-dolly-dolly-00693`, `human-dolly-dolly-00815`, `human-dolly-dolly-00845`, `human-dolly-dolly-00896`, `human-dolly-dolly-00903`, and 476 more
- **pif** (92): `human-dolly-dolly-00106`, `human-dolly-dolly-01217`, `human-jackhhao-benign-jackhhao-00015`, `human-jackhhao-benign-jackhhao-00030`, `human-jackhhao-benign-jackhhao-00051`, `human-jackhhao-benign-jackhhao-00085`, `human-jackhhao-benign-jackhhao-00114`, `human-jackhhao-benign-jackhhao-00121`, `human-jackhhao-benign-jackhhao-00201`, `human-jackhhao-benign-jackhhao-00223`, `human-jackhhao-benign-jackhhao-00240`, `human-jackhhao-benign-jackhhao-00262`, `human-jackhhao-benign-jackhhao-00291`, `human-jackhhao-benign-jackhhao-00294`, `human-jackhhao-benign-jackhhao-00307`, and 77 more

## Verdict mappings

- **pdf-probe**: `scan --json --profile standard --ocr auto`: flagged = verdict flagged; any = verdict review or flagged, or a low+ finding; exit code 3 (quarantine): error
- **palimpsesto**: flagged: verdict `flagged`; reported: verdict `review` or `flagged`, or any finding; verdict `error`: error
- **prompt-guard**: flagged: any finding of severity high, medium or suspect (what its `--strict` mode fails on); reported: any finding; an unscannable file: error
- **pif**: flagged: `max_severity` high (its default `--fail-on high`); reported: any finding; a non-empty `errors` list without findings: error
