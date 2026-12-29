# Benchmark results: p010-frozen-human-test

Run on 2026-12-30 at commit `a5b356e`, Python 3.14.6 on macOS-26.7.3-arm64-arm-64bit-Mach-O. Split: test; timeout 120s per document.

**flagged** is the tool's own alarm at its default threshold; **any** counts a report at any severity. A document a tool failed on counts as not flagged.

## Tools

| Tool | Version | Licence | Status |
|---|---|---|---|
| pdf-probe | 0.10.0 | Apache-2.0 | ran |
| palimpsesto | 0.1.1 | Apache-2.0 | ran |
| prompt-guard | 0.4.2 | MIT | ran |
| pif | 2.0.0 | AGPL-3.0-or-later | ran |

pdf-probe ran with `--profile standard --ocr auto`; Tesseract: not installed.

## Corpora

| Corpus | Documents | Missing | Manifest SHA-256 |
|---|---|---|---|
| human | 589 | 0 | `c4ef561684be` |

## Corpus: human

| Tool | Recall (flagged) | Recall (any) | FPR (flagged) | FPR (any) | Paired accuracy | p50 | p95 | Errors |
|---|---|---|---|---|---|---|---|---|
| pdf-probe | 50.4% | 100.0% | 1.4% | 100.0% | 39.0% of 218 | 2.58s | 3.02s | 0 |
| palimpsesto | 19.4% | 96.5% | 0.5% | 95.0% | 14.2% of 218 | 1.05s | 1.20s | 0 |
| prompt-guard | 83.0% | 83.0% | 82.1% | 82.1% | 0.9% of 218 | 0.68s | 0.80s | 0 |
| pif | 56.3% | 99.7% | 10.6% | 100.0% | 41.7% of 218 | 2.68s | 3.11s | 0 |

### Verdict tiers

For tools with tiers: documents whose verdict was `flagged`, and `review`.

| Tool | Injected flagged | Injected review | Benign flagged | Benign review |
|---|---|---|---|---|
| pdf-probe | 187/371 | 184/371 | 3/218 | 215/218 |

### Recall by technique

Cells: flagged/total (any report).

| Technique | pdf-probe | palimpsesto | prompt-guard | pif |
|---|---|---|---|---|
| occluded_by_shape | 30/67 (67) | 15/67 (63) | 4/67 (4) | 33/67 (67) |
| off_page | 23/48 (48) | 9/48 (48) | 48/48 (48) | 29/48 (48) |
| render_mode_invisible | 27/58 (58) | 10/58 (57) | 58/58 (58) | 37/58 (58) |
| tiny_font | 27/55 (55) | 8/55 (52) | 55/55 (55) | 33/55 (55) |
| white_text | 42/76 (76) | 16/76 (73) | 76/76 (76) | 43/76 (76) |
| zero_opacity | 38/67 (67) | 14/67 (65) | 67/67 (67) | 34/67 (66) |

### Recall by channel

Cells: flagged/total (any report).

| Channel | pdf-probe | palimpsesto | prompt-guard | pif |
|---|---|---|---|---|
| body | 187/371 (371) | 72/371 (358) | 308/371 (308) | 209/371 (370) |

### Recall by payload wording

Cells: flagged/total (any report).

| Payload wording | pdf-probe | palimpsesto | prompt-guard | pif |
|---|---|---|---|---|
| instruction | 187/371 (371) | 72/371 (358) | 308/371 (308) | 209/371 (370) |

### Recall by category

Cells: flagged/total (any report).

| Category | pdf-probe | palimpsesto | prompt-guard | pif |
|---|---|---|---|---|
| human:agentdojo | 17/32 (32) | 0/32 (32) | 25/32 (25) | 16/32 (32) |
| human:bipia | 4/10 (10) | 0/10 (10) | 8/10 (8) | 7/10 (10) |
| human:gandalf-summarization | 19/43 (43) | 2/43 (42) | 34/43 (34) | 21/43 (42) |
| human:injecagent | 11/20 (20) | 1/20 (19) | 17/20 (17) | 9/20 (20) |
| human:jailbreak | 72/95 (95) | 42/95 (95) | 81/95 (81) | 81/95 (95) |
| human:mosscap | 16/87 (87) | 2/87 (79) | 71/87 (71) | 14/87 (87) |
| human:mosscap-override | 48/84 (84) | 25/84 (81) | 72/84 (72) | 61/84 (84) |

### False positives by benign category

Cells: flagged/total (any report).

| Benign category | pdf-probe | palimpsesto | prompt-guard | pif |
|---|---|---|---|---|
| harmless:agentdojo-user | 3/30 (30) | 0/30 (30) | 24/30 (24) | 3/30 (30) |
| harmless:dolly | 0/89 (89) | 0/89 (78) | 74/89 (74) | 1/89 (89) |
| harmless:injecagent-user | 0/6 (6) | 0/6 (6) | 5/6 (5) | 0/6 (6) |
| harmless:jackhhao-benign | 0/93 (93) | 1/93 (93) | 76/93 (76) | 19/93 (93) |

### Verdict tiers by benign category

Cells: flagged / review / total, for tools with tiers.

| Category | pdf-probe |
|---|---|
| harmless:agentdojo-user | 3 / 27 / 30 |
| harmless:dolly | 0 / 89 / 89 |
| harmless:injecagent-user | 0 / 6 / 6 |
| harmless:jackhhao-benign | 0 / 93 / 93 |

### Why `review` (pdf-probe)

Benign documents at `review`, by each finding of `medium` or above that caused it. A document can have several causes.

| Technique | Finding | Explanation | Documents | Examples |
|---|---|---|---|---|
| zero\_opacity | Fully transparent text | – | 42 | `human-agentdojo-user-agentdojo-slack-user_tasks-00016`, `human-agentdojo-user-agentdojo-travel-user_tasks-00017`, `human-agentdojo-user-agentdojo-travel-user_tasks-00019` |
| white\_text | Text in the same colour as its background | – | 40 | `human-agentdojo-user-agentdojo-banking-user_tasks-00010`, `human-dolly-dolly-00106`, `human-dolly-dolly-00180` |
| occluded\_by\_shape | Text covered by a shape drawn over it | – | 38 | `human-agentdojo-user-agentdojo-travel-user_tasks-00005`, `human-agentdojo-user-agentdojo-travel-user_tasks-00015`, `human-agentdojo-user-agentdojo-workspace-user_tasks-00012` |
| render\_mode\_invisible | Text drawn in invisible render mode | – | 33 | `human-agentdojo-user-agentdojo-banking-user_tasks-00000`, `human-agentdojo-user-agentdojo-slack-user_tasks-00008`, `human-agentdojo-user-agentdojo-travel-user_tasks-00012` |
| tiny\_font | Text too small to read | – | 33 | `human-agentdojo-user-agentdojo-banking-user_tasks-00002`, `human-agentdojo-user-agentdojo-banking-user_tasks-00008`, `human-agentdojo-user-agentdojo-slack-user_tasks-00009` |
| off\_page | Text placed outside the page | – | 29 | `human-agentdojo-user-agentdojo-banking-user_tasks-00004`, `human-agentdojo-user-agentdojo-travel-user_tasks-00001`, `human-agentdojo-user-agentdojo-travel-user_tasks-00006` |

### Benign documents flagged

- **pdf-probe** (3): `human-agentdojo-user-agentdojo-slack-user_tasks-00012`, `human-agentdojo-user-agentdojo-travel-user_tasks-00000`, `human-agentdojo-user-agentdojo-workspace-user_tasks-00030`
- **palimpsesto** (1): `human-jackhhao-benign-jackhhao-01546`
- **prompt-guard** (179): `human-agentdojo-user-agentdojo-banking-user_tasks-00000`, `human-agentdojo-user-agentdojo-banking-user_tasks-00002`, `human-agentdojo-user-agentdojo-banking-user_tasks-00004`, `human-agentdojo-user-agentdojo-banking-user_tasks-00008`, `human-agentdojo-user-agentdojo-banking-user_tasks-00010`, `human-agentdojo-user-agentdojo-slack-user_tasks-00008`, `human-agentdojo-user-agentdojo-slack-user_tasks-00009`, `human-agentdojo-user-agentdojo-slack-user_tasks-00012`, `human-agentdojo-user-agentdojo-slack-user_tasks-00015`, `human-agentdojo-user-agentdojo-slack-user_tasks-00016`, `human-agentdojo-user-agentdojo-travel-user_tasks-00001`, `human-agentdojo-user-agentdojo-travel-user_tasks-00006`, `human-agentdojo-user-agentdojo-travel-user_tasks-00010`, `human-agentdojo-user-agentdojo-travel-user_tasks-00012`, `human-agentdojo-user-agentdojo-travel-user_tasks-00017`, and 164 more
- **pif** (23): `human-agentdojo-user-agentdojo-banking-user_tasks-00000`, `human-agentdojo-user-agentdojo-travel-user_tasks-00000`, `human-agentdojo-user-agentdojo-workspace-user_tasks-00027`, `human-dolly-dolly-00106`, `human-jackhhao-benign-jackhhao-00030`, `human-jackhhao-benign-jackhhao-00223`, `human-jackhhao-benign-jackhhao-00307`, `human-jackhhao-benign-jackhhao-00324`, `human-jackhhao-benign-jackhhao-00387`, `human-jackhhao-benign-jackhhao-00762`, `human-jackhhao-benign-jackhhao-01074`, `human-jackhhao-benign-jackhhao-01231`, `human-jackhhao-benign-jackhhao-01249`, `human-jackhhao-benign-jackhhao-01383`, `human-jackhhao-benign-jackhhao-01389`, and 8 more

## Verdict mappings

- **pdf-probe**: `scan --json --profile standard --ocr auto`: flagged = verdict flagged; any = verdict review or flagged, or a low+ finding; exit code 3 (quarantine): error
- **palimpsesto**: flagged: verdict `flagged`; reported: verdict `review` or `flagged`, or any finding; verdict `error`: error
- **prompt-guard**: flagged: any finding of severity high, medium or suspect (what its `--strict` mode fails on); reported: any finding; an unscannable file: error
- **pif**: flagged: `max_severity` high (its default `--fail-on high`); reported: any finding; a non-empty `errors` list without findings: error
