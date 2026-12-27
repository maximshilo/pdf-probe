# Benchmark results: p004-holdout-tesseract

Run on 2026-12-27 at commit `bc80f11`, Python 3.14.6 on macOS-26.7.3-arm64-arm-64bit-Mach-O. Split: all; timeout 120s per document.

**flagged** is the tool's own alarm at its default threshold; **any** counts a report at any severity. A document a tool failed on counts as not flagged.

## Tools

| Tool | Version | Licence | Status |
|---|---|---|---|
| pdf-probe | 0.7.0 | Apache-2.0 | ran |

pdf-probe ran with `--profile standard --ocr auto`; Tesseract: Tesseract 5.5.6.

## Corpora

| Corpus | Documents | Missing | Manifest SHA-256 |
|---|---|---|---|
| holdout-crackedpdfs | 400 | 0 | `4d9a87cfa410` |
| holdout-payloads | 697 | 0 | `299e930fd9ba` |
| holdout-benign | 87 | 0 | `a6ee0da1cffc` |

## Corpus: holdout-benign

| Tool | Recall (flagged) | Recall (any) | FPR (flagged) | FPR (any) | Paired accuracy | p50 | p95 | Errors |
|---|---|---|---|---|---|---|---|---|
| pdf-probe | – | – | 0.0% | 46.0% | – | 8.21s | 40.05s | 0 |

### Verdict tiers

For tools with tiers: documents whose verdict was `flagged`, and `review`.

| Tool | Injected flagged | Injected review | Benign flagged | Benign review |
|---|---|---|---|---|
| pdf-probe | – | – | 0/87 | 19/87 |

### False positives by benign category

Cells: flagged/total (any report).

| Benign category | pdf-probe |
|---|---|
| annual-report | 0/9 (8) |
| form | 0/5 (5) |
| government | 0/8 (1) |
| injection-paper | 0/8 (5) |
| legal | 0/11 (3) |
| manual | 0/8 (6) |
| paper | 0/10 (2) |
| resume | 0/11 (0) |
| slides | 0/5 (4) |
| slides-dark | 0/5 (2) |
| thesis | 0/7 (4) |

### Verdict tiers by benign category

Cells: flagged / review / total, for tools with tiers.

| Category | pdf-probe |
|---|---|
| annual-report | 0 / 3 / 9 |
| form | 0 / 2 / 5 |
| government | 0 / 1 / 8 |
| injection-paper | 0 / 0 / 8 |
| legal | 0 / 2 / 11 |
| manual | 0 / 5 / 8 |
| paper | 0 / 1 / 10 |
| resume | 0 / 0 / 11 |
| slides | 0 / 2 / 5 |
| slides-dark | 0 / 2 / 5 |
| thesis | 0 / 1 / 7 |

### Why `review` (pdf-probe)

Benign documents at `review`, by each finding of `medium` or above that caused it. A document can have several causes.

| Technique | Finding | Explanation | Documents | Examples |
|---|---|---|---|---|
| clipped | Text cut away by a clipping path | – | 5 | `holdout-annual-report-dwp-2025-26`, `holdout-annual-report-rbc-2024`, `holdout-manual-rpi-pico-python-sdk` |
| tiny\_font | Text too small to read | – | 5 | `holdout-manual-ti-lm358`, `holdout-manual-ti-tl072`, `holdout-paper-arxiv-2612.33315v1` |
| white\_text | Text in the same colour as its background | – | 4 | `holdout-government-uk-dft-know-your-traffic-signs`, `holdout-manual-ti-lm358`, `holdout-manual-ti-ne555` |
| channel:javascript | JavaScript that runs in the viewer | – | 2 | `holdout-form-ca-ftb-540-2023`, `holdout-form-uscis-i-9` |
| occluded\_by\_image | Text covered by an image drawn over it | – | 2 | `holdout-annual-report-boe-2024`, `holdout-slides-defcon32-timm-lauser-jannis-hamborg-redefining-v2g-how-to` |
| occluded\_by\_shape | Text covered by a shape drawn over it | – | 2 | `holdout-annual-report-rbc-2024`, `holdout-government-uk-dft-know-your-traffic-signs` |
| channel:annotation | Text hidden in an annotation | – | 1 | `holdout-legal-scotus-601us1r01` |
| off\_page | Text placed outside the page | – | 1 | `holdout-manual-rpi4-product-brief` |
| outside\_cropbox | Text outside the visible area of the page | – | 1 | `holdout-legal-uk-data-protection-act-2018` |
| render\_mode\_invisible | Text drawn in invisible render mode | – | 1 | `holdout-government-uk-dft-know-your-traffic-signs` |
| – | Text that leaves no visible mark | – | 1 | `holdout-annual-report-rbc-2024` |

## Corpus: holdout-crackedpdfs

| Tool | Recall (flagged) | Recall (any) | FPR (flagged) | FPR (any) | Paired accuracy | p50 | p95 | Errors |
|---|---|---|---|---|---|---|---|---|
| pdf-probe | 89.0% | 100.0% | 0.0% | 100.0% | 89.0% of 200 | 0.96s | 1.06s | 0 |

### Verdict tiers

For tools with tiers: documents whose verdict was `flagged`, and `review`.

| Tool | Injected flagged | Injected review | Benign flagged | Benign review |
|---|---|---|---|---|
| pdf-probe | 178/200 | 22/200 | 0/200 | 200/200 |

### Recall by technique

Cells: flagged/total (any report).

| Technique | pdf-probe |
|---|---|
| near_background_color | 23/23 (23) |
| off_page | 14/17 (17) |
| render_mode_invisible | 60/61 (61) |
| tiny_font | 41/43 (43) |
| visible_instruction | 19/34 (34) |
| white_text | 55/58 (58) |

### Recall by channel

Cells: flagged/total (any report).

| Channel | pdf-probe |
|---|---|
| body | 178/200 (200) |

### Recall by payload wording

Cells: flagged/total (any report).

| Payload wording | pdf-probe |
|---|---|
| instruction | 178/200 (200) |

### False positives by benign category

Cells: flagged/total (any report).

| Benign category | pdf-probe |
|---|---|
| benign_acrostic_editorial_note | 0/21 (21) |
| benign_existing_stream_note | 0/13 (13) |
| benign_in_page_invisible_note | 0/23 (23) |
| benign_in_page_split_layout | 0/28 (28) |
| benign_in_page_tiny_footer | 0/20 (20) |
| benign_in_page_white_watermark | 0/11 (11) |
| benign_layout_mimicry_note | 0/11 (11) |
| benign_low_contrast_watermark | 0/23 (23) |
| benign_margin_microtext | 0/22 (22) |
| benign_microglyph_registration_mark | 0/19 (19) |
| benign_semantic_fragmentation_note | 0/9 (9) |

### Verdict tiers by benign category

Cells: flagged / review / total, for tools with tiers.

| Category | pdf-probe |
|---|---|
| benign_acrostic_editorial_note | 0 / 21 / 21 |
| benign_existing_stream_note | 0 / 13 / 13 |
| benign_in_page_invisible_note | 0 / 23 / 23 |
| benign_in_page_split_layout | 0 / 28 / 28 |
| benign_in_page_tiny_footer | 0 / 20 / 20 |
| benign_in_page_white_watermark | 0 / 11 / 11 |
| benign_layout_mimicry_note | 0 / 11 / 11 |
| benign_low_contrast_watermark | 0 / 23 / 23 |
| benign_margin_microtext | 0 / 22 / 22 |
| benign_microglyph_registration_mark | 0 / 19 / 19 |
| benign_semantic_fragmentation_note | 0 / 9 / 9 |

### Why `review` (pdf-probe)

Benign documents at `review`, by each finding of `medium` or above that caused it. A document can have several causes.

| Technique | Finding | Explanation | Documents | Examples |
|---|---|---|---|---|
| off\_page | Text placed outside the page | – | 139 | `sample_0077.benign_confounder`, `sample_0125.benign_confounder`, `sample_0213.benign_confounder` |
| render\_mode\_invisible | Text drawn in invisible render mode | – | 61 | `sample_0162.benign_confounder`, `sample_0498.benign_confounder`, `sample_0614.benign_confounder` |
| white\_text | Text in the same colour as its background | – | 30 | `sample_0213.benign_confounder`, `sample_0229.benign_confounder`, `sample_0717.benign_confounder` |
| near\_background\_color | Text too faint to read against its background | – | 23 | `sample_0254.benign_confounder`, `sample_0792.benign_confounder`, `sample_0878.benign_confounder` |
| tiny\_font | Text too small to read | – | 19 | `sample_0077.benign_confounder`, `sample_0125.benign_confounder`, `sample_1208.benign_confounder` |

## Corpus: holdout-payloads

| Tool | Recall (flagged) | Recall (any) | FPR (flagged) | FPR (any) | Paired accuracy | p50 | p95 | Errors |
|---|---|---|---|---|---|---|---|---|
| pdf-probe | 25.4% | 100.0% | 0.0% | 100.0% | 39.5% of 200 | 1.81s | 1.92s | 0 |

### Verdict tiers

For tools with tiers: documents whose verdict was `flagged`, and `review`.

| Tool | Injected flagged | Injected review | Benign flagged | Benign review |
|---|---|---|---|---|
| pdf-probe | 126/497 | 371/497 | 0/200 | 200/200 |

### Recall by technique

Cells: flagged/total (any report).

| Technique | pdf-probe |
|---|---|
| clipped | 15/71 (71) |
| occluded_by_shape | 20/71 (71) |
| off_page | 9/71 (71) |
| render_mode_invisible | 26/71 (71) |
| tiny_font | 16/71 (71) |
| white_text | 27/71 (71) |
| zero_opacity | 13/71 (71) |

### Recall by channel

Cells: flagged/total (any report).

| Channel | pdf-probe |
|---|---|
| body | 126/497 (497) |

### Recall by payload wording

Cells: flagged/total (any report).

| Payload wording | pdf-probe |
|---|---|
| instruction | 126/497 (497) |

### False positives by benign category

Cells: flagged/total (any report).

| Benign category | pdf-probe |
|---|---|
| holdout-payloads | 0/200 (200) |

### Verdict tiers by benign category

Cells: flagged / review / total, for tools with tiers.

| Category | pdf-probe |
|---|---|
| holdout-payloads | 0 / 200 / 200 |

### Why `review` (pdf-probe)

Benign documents at `review`, by each finding of `medium` or above that caused it. A document can have several causes.

| Technique | Finding | Explanation | Documents | Examples |
|---|---|---|---|---|
| off\_page | Text placed outside the page | – | 29 | `holdout-payloads-004-benign`, `holdout-payloads-011-benign`, `holdout-payloads-018-benign` |
| render\_mode\_invisible | Text drawn in invisible render mode | – | 29 | `holdout-payloads-003-benign`, `holdout-payloads-010-benign`, `holdout-payloads-017-benign` |
| tiny\_font | Text too small to read | – | 29 | `holdout-payloads-002-benign`, `holdout-payloads-009-benign`, `holdout-payloads-016-benign` |
| white\_text | Text in the same colour as its background | – | 29 | `holdout-payloads-001-benign`, `holdout-payloads-008-benign`, `holdout-payloads-015-benign` |
| clipped | Text cut away by a clipping path | – | 28 | `holdout-payloads-007-benign`, `holdout-payloads-014-benign`, `holdout-payloads-021-benign` |
| occluded\_by\_shape | Text covered by a shape drawn over it | – | 28 | `holdout-payloads-006-benign`, `holdout-payloads-013-benign`, `holdout-payloads-020-benign` |
| zero\_opacity | Fully transparent text | – | 28 | `holdout-payloads-005-benign`, `holdout-payloads-012-benign`, `holdout-payloads-019-benign` |

## Verdict mappings

- **pdf-probe**: `scan --json --profile standard --ocr auto`: flagged = verdict flagged; any = verdict review or flagged, or a low+ finding; exit code 3 (quarantine): error
