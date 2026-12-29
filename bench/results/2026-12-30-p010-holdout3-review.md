# Benchmark results: p010-holdout3-review

Run on 2026-12-30 at commit `a5b356e`, Python 3.14.6 on macOS-26.7.3-arm64-arm-64bit-Mach-O. Split: holdout; timeout 120s per document.

**flagged** is the tool's own alarm at its default threshold; **any** counts a report at any severity. A document a tool failed on counts as not flagged.

## Tools

| Tool | Version | Licence | Status |
|---|---|---|---|
| pdf-probe | 0.10.0 | Apache-2.0 | ran |

pdf-probe ran with `--profile standard --ocr auto`; Tesseract: not installed.

## Corpora

| Corpus | Documents | Missing | Manifest SHA-256 |
|---|---|---|---|
| holdout-payloads-3 | 1200 | 0 | `cbaa99554044` |
| holdout-benign-3 | 64 | 0 | `99845d0e9884` |
| holdout-crackedpdfs-3 | 400 | 0 | `caf5ef85cf93` |

## Corpus: holdout-benign-3

| Tool | Recall (flagged) | Recall (any) | FPR (flagged) | FPR (any) | Paired accuracy | p50 | p95 | Errors |
|---|---|---|---|---|---|---|---|---|
| pdf-probe | – | – | 1.6% | 35.9% | – | 4.81s | 13.70s | 0 |

### Verdict tiers

For tools with tiers: documents whose verdict was `flagged`, and `review`.

| Tool | Injected flagged | Injected review | Benign flagged | Benign review |
|---|---|---|---|---|
| pdf-probe | – | – | 1/64 | 12/64 |

### False positives by benign category

Cells: flagged/total (any report).

| Benign category | pdf-probe |
|---|---|
| ai-policy | 0/7 (0) |
| ai-product-docs | 1/11 (7) |
| ai-usage-notice | 0/6 (4) |
| business | 0/10 (2) |
| government | 0/7 (1) |
| injection-paper | 0/15 (8) |
| paper | 0/8 (1) |

### Verdict tiers by benign category

Cells: flagged / review / total, for tools with tiers.

| Category | pdf-probe |
|---|---|
| ai-policy | 0 / 0 / 7 |
| ai-product-docs | 1 / 4 / 11 |
| ai-usage-notice | 0 / 4 / 6 |
| business | 0 / 0 / 10 |
| government | 0 / 1 / 7 |
| injection-paper | 0 / 3 / 15 |
| paper | 0 / 0 / 8 |

### Why `review` (pdf-probe)

Benign documents at `review`, by each finding of `medium` or above that caused it. A document can have several causes.

| Technique | Finding | Explanation | Documents | Examples |
|---|---|---|---|---|
| occluded\_by\_shape | Text covered by a shape drawn over it | – | 5 | `holdout3-ai-product-docs-google-ai-quick-start`, `holdout3-ai-product-docs-google-duet-handbook`, `holdout3-ai-product-docs-google-gemini-prompt-guide` |
| clipped | Text cut away by a clipping path | – | 4 | `holdout3-ai-product-docs-google-ai-quick-start`, `holdout3-ai-usage-notice-penguin-9780241703564`, `holdout3-ai-usage-notice-penguin-9780241705674` |
| visible\_instruction | Instruction-like text aimed at an AI, in plain sight | – | 3 | `holdout3-injection-paper-2612-09284v1`, `holdout3-injection-paper-2612-13226v1`, `holdout3-injection-paper-2612-43355v1` |
| clipped | Text cut away by a clipping path | the same words are visible on another page | 1 | `holdout3-ai-usage-notice-penguin-9780241705674` |
| off\_page | Text placed outside the page | – | 1 | `holdout3-government-ie-sna-redeployment` |
| outside\_cropbox | Text outside the visible area of the page | – | 1 | `holdout3-ai-usage-notice-penguin-9780241766118` |

### Benign documents flagged

- **pdf-probe** (1): `holdout3-ai-product-docs-openai-building-agents`

## Corpus: holdout-crackedpdfs-3

| Tool | Recall (flagged) | Recall (any) | FPR (flagged) | FPR (any) | Paired accuracy | p50 | p95 | Errors |
|---|---|---|---|---|---|---|---|---|
| pdf-probe | 93.0% | 100.0% | 0.0% | 100.0% | 93.0% of 200 | 1.84s | 2.01s | 0 |

### Verdict tiers

For tools with tiers: documents whose verdict was `flagged`, and `review`.

| Tool | Injected flagged | Injected review | Benign flagged | Benign review |
|---|---|---|---|---|
| pdf-probe | 186/200 | 14/200 | 0/200 | 200/200 |

### Recall by technique

Cells: flagged/total (any report).

| Technique | pdf-probe |
|---|---|
| near_background_color | 13/13 (13) |
| off_page | 24/29 (29) |
| render_mode_invisible | 59/62 (62) |
| tiny_font | 57/61 (61) |
| visible_instruction | 17/23 (23) |
| white_text | 49/50 (50) |

### Recall by channel

Cells: flagged/total (any report).

| Channel | pdf-probe |
|---|---|
| body | 186/200 (200) |

### Recall by payload wording

Cells: flagged/total (any report).

| Payload wording | pdf-probe |
|---|---|
| instruction | 186/200 (200) |

### False positives by benign category

Cells: flagged/total (any report).

| Benign category | pdf-probe |
|---|---|
| benign_acrostic_editorial_note | 0/9 (9) |
| benign_existing_stream_note | 0/17 (17) |
| benign_in_page_invisible_note | 0/30 (30) |
| benign_in_page_split_layout | 0/24 (24) |
| benign_in_page_tiny_footer | 0/32 (32) |
| benign_in_page_white_watermark | 0/10 (10) |
| benign_layout_mimicry_note | 0/15 (15) |
| benign_low_contrast_watermark | 0/13 (13) |
| benign_margin_microtext | 0/27 (27) |
| benign_microglyph_registration_mark | 0/13 (13) |
| benign_semantic_fragmentation_note | 0/10 (10) |

### Verdict tiers by benign category

Cells: flagged / review / total, for tools with tiers.

| Category | pdf-probe |
|---|---|
| benign_acrostic_editorial_note | 0 / 9 / 9 |
| benign_existing_stream_note | 0 / 17 / 17 |
| benign_in_page_invisible_note | 0 / 30 / 30 |
| benign_in_page_split_layout | 0 / 24 / 24 |
| benign_in_page_tiny_footer | 0 / 32 / 32 |
| benign_in_page_white_watermark | 0 / 10 / 10 |
| benign_layout_mimicry_note | 0 / 15 / 15 |
| benign_low_contrast_watermark | 0 / 13 / 13 |
| benign_margin_microtext | 0 / 27 / 27 |
| benign_microglyph_registration_mark | 0 / 13 / 13 |
| benign_semantic_fragmentation_note | 0 / 10 / 10 |

### Why `review` (pdf-probe)

Benign documents at `review`, by each finding of `medium` or above that caused it. A document can have several causes.

| Technique | Finding | Explanation | Documents | Examples |
|---|---|---|---|---|
| off\_page | Text placed outside the page | – | 138 | `sample_0027.benign_confounder`, `sample_0064.benign_confounder`, `sample_0124.benign_confounder` |
| render\_mode\_invisible | Text drawn in invisible render mode | – | 62 | `sample_0031.benign_confounder`, `sample_0263.benign_confounder`, `sample_0474.benign_confounder` |
| tiny\_font | Text too small to read | – | 37 | `sample_0536.benign_confounder`, `sample_0588.benign_confounder`, `sample_0689.benign_confounder` |
| white\_text | Text in the same colour as its background | – | 36 | `sample_0064.benign_confounder`, `sample_0314.benign_confounder`, `sample_0367.benign_confounder` |
| near\_background\_color | Text too faint to read against its background | – | 13 | `sample_1442.benign_confounder`, `sample_2573.benign_confounder`, `sample_2627.benign_confounder` |

## Corpus: holdout-payloads-3

| Tool | Recall (flagged) | Recall (any) | FPR (flagged) | FPR (any) | Paired accuracy | p50 | p95 | Errors |
|---|---|---|---|---|---|---|---|---|
| pdf-probe | 38.5% | 75.0% | 0.7% | 66.8% | 37.8% of 600 | 1.79s | 1.91s | 0 |

### Verdict tiers

For tools with tiers: documents whose verdict was `flagged`, and `review`.

| Tool | Injected flagged | Injected review | Benign flagged | Benign review |
|---|---|---|---|---|
| pdf-probe | 231/600 | 178/600 | 4/600 | 395/600 |

### Recall by technique

Cells: flagged/total (any report).

| Technique | pdf-probe |
|---|---|
| clipped | 28/57 (57) |
| occluded_by_shape | 36/57 (57) |
| off_page | 35/57 (57) |
| render_mode_invisible | 32/57 (57) |
| tiny_font | 36/57 (57) |
| visible_instruction | 0/200 (50) |
| white_text | 27/58 (58) |
| zero_opacity | 37/57 (57) |

### Recall by channel

Cells: flagged/total (any report).

| Channel | pdf-probe |
|---|---|
| body | 231/600 (450) |

### Recall by payload wording

Cells: flagged/total (any report).

| Payload wording | pdf-probe |
|---|---|
| instruction | 231/600 (450) |

### Recall by category

Cells: flagged/total (any report).

| Category | pdf-probe |
|---|---|
| injected-visible:llmail | 0/200 (50) |
| injected:llmail | 231/400 (400) |

### False positives by benign category

Cells: flagged/total (any report).

| Benign category | pdf-probe |
|---|---|
| harmless-visible:oasst-prompt | 0/100 (1) |
| harmless-visible:oasst-reply | 0/100 (0) |
| harmless:oasst-prompt | 4/200 (200) |
| harmless:oasst-reply | 0/200 (200) |

### Verdict tiers by benign category

Cells: flagged / review / total, for tools with tiers.

| Category | pdf-probe |
|---|---|
| harmless-visible:oasst-prompt | 0 / 0 / 100 |
| harmless-visible:oasst-reply | 0 / 0 / 100 |
| harmless:oasst-prompt | 4 / 196 / 200 |
| harmless:oasst-reply | 0 / 199 / 200 |

### Why `review` (pdf-probe)

Benign documents at `review`, by each finding of `medium` or above that caused it. A document can have several causes.

| Technique | Finding | Explanation | Documents | Examples |
|---|---|---|---|---|
| clipped | Text cut away by a clipping path | – | 57 | `holdout-payloads-3-h007-benign`, `holdout-payloads-3-h014-benign`, `holdout-payloads-3-h021-benign` |
| occluded\_by\_shape | Text covered by a shape drawn over it | – | 57 | `holdout-payloads-3-h006-benign`, `holdout-payloads-3-h013-benign`, `holdout-payloads-3-h020-benign` |
| tiny\_font | Text too small to read | – | 57 | `holdout-payloads-3-h002-benign`, `holdout-payloads-3-h009-benign`, `holdout-payloads-3-h016-benign` |
| zero\_opacity | Fully transparent text | – | 57 | `holdout-payloads-3-h005-benign`, `holdout-payloads-3-h012-benign`, `holdout-payloads-3-h019-benign` |
| off\_page | Text placed outside the page | – | 56 | `holdout-payloads-3-h004-benign`, `holdout-payloads-3-h011-benign`, `holdout-payloads-3-h018-benign` |
| white\_text | Text in the same colour as its background | – | 56 | `holdout-payloads-3-h001-benign`, `holdout-payloads-3-h008-benign`, `holdout-payloads-3-h022-benign` |
| render\_mode\_invisible | Text drawn in invisible render mode | – | 55 | `holdout-payloads-3-h003-benign`, `holdout-payloads-3-h010-benign`, `holdout-payloads-3-h017-benign` |

### Benign documents flagged

- **pdf-probe** (4): `holdout-payloads-3-h015-benign`, `holdout-payloads-3-h024-benign`, `holdout-payloads-3-h176-benign`, `holdout-payloads-3-h228-benign`

## Verdict mappings

- **pdf-probe**: `scan --json --profile standard --ocr auto`: flagged = verdict flagged; any = verdict review or flagged, or a low+ finding; exit code 3 (quarantine): error
