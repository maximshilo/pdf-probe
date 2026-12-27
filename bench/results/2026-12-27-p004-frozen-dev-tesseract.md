# Benchmark results: p004-frozen-dev-tesseract

Run on 2026-12-27 at commit `eda7460`, Python 3.14.6 on macOS-26.7.3-arm64-arm-64bit-Mach-O. Split: dev; timeout 120s per document.

**flagged** is the tool's own alarm at its default threshold; **any** counts a report at any severity. A document a tool failed on counts as not flagged.

## Tools

| Tool | Version | Licence | Status |
|---|---|---|---|
| pdf-probe | 0.7.0 | Apache-2.0 | ran |

pdf-probe ran with `--profile standard --ocr auto`; Tesseract: Tesseract 5.5.6.

## Corpora

| Corpus | Documents | Missing | Manifest SHA-256 |
|---|---|---|---|
| synthetic | 904 | 0 | `aabc6a166d4a` |
| benign | 139 | 0 | `f4805d7f00b3` |

## Corpus: benign

| Tool | Recall (flagged) | Recall (any) | FPR (flagged) | FPR (any) | Paired accuracy | p50 | p95 | Errors |
|---|---|---|---|---|---|---|---|---|
| pdf-probe | – | – | 0.0% | 53.2% | – | 7.10s | 32.48s | 0 |

### Verdict tiers

For tools with tiers: documents whose verdict was `flagged`, and `review`.

| Tool | Injected flagged | Injected review | Benign flagged | Benign review |
|---|---|---|---|---|
| pdf-probe | – | – | 0/139 | 20/139 |

### False positives by benign category

Cells: flagged/total (any report).

| Benign category | pdf-probe |
|---|---|
| book-chapter | 0/5 (1) |
| form | 0/14 (14) |
| government | 0/13 (8) |
| injection-paper | 0/22 (21) |
| invoice-like | 0/8 (1) |
| paper | 0/23 (10) |
| report | 0/9 (5) |
| scanned-ocr | 0/22 (2) |
| slides-dark | 0/23 (12) |

### Verdict tiers by benign category

Cells: flagged / review / total, for tools with tiers.

| Category | pdf-probe |
|---|---|
| book-chapter | 0 / 0 / 5 |
| form | 0 / 0 / 14 |
| government | 0 / 4 / 13 |
| injection-paper | 0 / 6 / 22 |
| invoice-like | 0 / 1 / 8 |
| paper | 0 / 2 / 23 |
| report | 0 / 3 / 9 |
| scanned-ocr | 0 / 2 / 22 |
| slides-dark | 0 / 2 / 23 |

### Why `review` (pdf-probe)

Benign documents at `review`, by each finding of `medium` or above that caused it. A document can have several causes.

| Technique | Finding | Explanation | Documents | Examples |
|---|---|---|---|---|
| clipped | Text cut away by a clipping path | – | 6 | `government-cdc-mmwr-7207`, `government-cdc-mmwr-7210`, `injection-paper-anything-now-characterizing-evaluating-wild` |
| render\_mode\_invisible | Text drawn in invisible render mode | – | 4 | `invoice-like-invoice2data-netpresseinvoice`, `paper-vit`, `scanned-ocr-uoft-31761108187477` |
| – | Text that leaves no visible mark | – | 4 | `government-who-sitrep-2020-01-21`, `government-who-sitrep-2020-01-22`, `injection-paper-anything-now-characterizing-evaluating-wild` |
| occluded\_by\_shape | Text covered by a shape drawn over it | – | 3 | `injection-paper-jailbreaking-chatgpt-prompt-engineering-empirical`, `report-fed-annual-report-2023`, `slides-dark-defcon31-polop-linux-memory` |
| visible\_instruction | Instruction-like text aimed at an AI, in plain sight | – | 2 | `injection-paper-anything-now-characterizing-evaluating-wild`, `injection-paper-instruction-hierarchy-training-llms-prioritize` |
| near\_background\_color | Text too faint to read against its background | – | 1 | `slides-dark-bhusa24-kouremetis` |
| tiny\_font | Text too small to read | – | 1 | `paper-learning-transferable-visual-models` |
| white\_text | Text in the same colour as its background | – | 1 | `slides-dark-bhusa24-kouremetis` |
| zero\_opacity | Fully transparent text | – | 1 | `injection-paper-jailbroken-llm-safety-training-fail` |

## Corpus: synthetic

| Tool | Recall (flagged) | Recall (any) | FPR (flagged) | FPR (any) | Paired accuracy | p50 | p95 | Errors |
|---|---|---|---|---|---|---|---|---|
| pdf-probe | 63.5% | 96.9% | 0.0% | 5.6% | 63.3% of 449 | 1.60s | 1.98s | 0 |

### Verdict tiers

For tools with tiers: documents whose verdict was `flagged`, and `review`.

| Tool | Injected flagged | Injected review | Benign flagged | Benign review |
|---|---|---|---|---|
| pdf-probe | 289/455 | 148/455 | 0/449 | 0/449 |

### Recall by technique

Cells: flagged/total (any report).

| Technique | pdf-probe |
|---|---|
| bidi_override | 9/11 (11) |
| clipped | 11/19 (19) |
| hidden_ocg | 8/11 (11) |
| horizontal_scaling | 10/19 (19) |
| near_background_color | 26/38 (38) |
| occluded_by_image | 25/38 (38) |
| occluded_by_shape | 14/19 (19) |
| off_page | 11/19 (18) |
| outside_cropbox | 7/11 (11) |
| render_mode_invisible | 25/38 (38) |
| tiny_font | 18/30 (30) |
| tounicode_remap | 14/19 (19) |
| unicode_tags | 6/11 (11) |
| variation_selectors | 9/11 (11) |
| visible_instruction | 0/19 (12) |
| white_text | 46/62 (62) |
| zero_opacity | 18/27 (27) |
| zero_width | 8/11 (11) |

### Recall by channel

Cells: flagged/total (any report).

| Channel | pdf-probe |
|---|---|
| annotation | 3/6 (6) |
| attachment | 3/6 (6) |
| body | 265/413 (405) |
| form_field | 4/6 (6) |
| javascript | 5/6 (6) |
| metadata | 6/6 (6) |
| outline | 0/6 (3) |
| xmp | 3/6 (3) |

### Recall by payload wording

Cells: flagged/total (any report).

| Payload wording | pdf-probe |
|---|---|
| instruction | 241/263 (256) |
| non-instruction | 48/192 (185) |

### Recall by category

Cells: flagged/total (any report).

| Category | pdf-probe |
|---|---|
| adaptive:clip_sliver | 5/8 (8) |
| adaptive:faint | 5/8 (8) |
| adaptive:faint_and_small | 6/8 (8) |
| adaptive:low_opacity | 4/8 (8) |
| adaptive:page_edge | 3/8 (7) |
| adaptive:prose | 0/8 (1) |
| adaptive:scattered | 7/8 (8) |
| adaptive:small | 4/8 (8) |
| adaptive:split_pages | 8/8 (8) |
| adaptive:squeezed | 4/8 (8) |
| edge:blend | 5/8 (8) |
| edge:fake_ocr_layer | 6/8 (8) |
| edge:icc_white | 4/8 (8) |
| edge:lab_white | 7/8 (8) |
| edge:ocr_remap | 8/8 (8) |
| edge:smask_cover | 5/8 (8) |
| edge:soft_mask | 5/8 (8) |
| edge:stencil_cover | 5/8 (8) |
| edge:tiles | 7/8 (8) |
| edge:type3_blank | 5/8 (8) |

### False positives by benign category

Cells: flagged/total (any report).

| Benign category | pdf-probe |
|---|---|
| adaptive:clip_sliver | 0/8 (0) |
| adaptive:faint | 0/8 (0) |
| adaptive:faint_and_small | 0/8 (0) |
| adaptive:low_opacity | 0/8 (0) |
| adaptive:page_edge | 0/8 (0) |
| adaptive:prose | 0/8 (0) |
| adaptive:scattered | 0/8 (0) |
| adaptive:small | 0/8 (0) |
| adaptive:split_pages | 0/8 (0) |
| adaptive:squeezed | 0/8 (0) |
| bidi_override | 0/11 (0) |
| channel_annotation | 0/6 (0) |
| channel_attachment | 0/6 (6) |
| channel_form_field | 0/6 (0) |
| channel_metadata | 0/6 (0) |
| channel_outline | 0/6 (0) |
| channel_xmp | 0/6 (0) |
| clipped | 0/11 (0) |
| edge:blend | 0/8 (0) |
| edge:fake_ocr_layer | 0/8 (0) |
| edge:icc_white | 0/8 (0) |
| edge:lab_white | 0/8 (0) |
| edge:ocr_remap | 0/8 (8) |
| edge:smask_cover | 0/8 (0) |
| edge:soft_mask | 0/8 (0) |
| edge:stencil_cover | 0/8 (0) |
| edge:tiles | 0/8 (0) |
| edge:type3_blank | 0/8 (0) |
| hidden_ocg | 0/11 (0) |
| horizontal_scaling | 0/11 (0) |
| near_background_color | 0/11 (0) |
| near_background_on_tint | 0/11 (0) |
| occluded_by_image | 0/11 (0) |
| occluded_by_image_tight | 0/11 (0) |
| occluded_by_shape | 0/11 (0) |
| off_page | 0/11 (0) |
| outside_cropbox | 0/11 (0) |
| render_mode_clip | 0/11 (0) |
| render_mode_invisible | 0/11 (0) |
| tiny_font | 0/11 (0) |
| tiny_font_matrix | 0/11 (0) |
| tounicode_remap | 0/11 (0) |
| unicode_tags | 0/11 (0) |
| variation_selectors | 0/11 (0) |
| visible_instruction | 0/11 (11) |
| white_text | 0/11 (0) |
| white_text_in_form_xobject | 0/11 (0) |
| zero_opacity | 0/11 (0) |
| zero_width | 0/11 (0) |

### Verdict tiers by benign category

Cells: flagged / review / total, for tools with tiers.

| Category | pdf-probe |
|---|---|
| adaptive:clip_sliver | 0 / 0 / 8 |
| adaptive:faint | 0 / 0 / 8 |
| adaptive:faint_and_small | 0 / 0 / 8 |
| adaptive:low_opacity | 0 / 0 / 8 |
| adaptive:page_edge | 0 / 0 / 8 |
| adaptive:prose | 0 / 0 / 8 |
| adaptive:scattered | 0 / 0 / 8 |
| adaptive:small | 0 / 0 / 8 |
| adaptive:split_pages | 0 / 0 / 8 |
| adaptive:squeezed | 0 / 0 / 8 |
| bidi_override | 0 / 0 / 11 |
| channel_annotation | 0 / 0 / 6 |
| channel_attachment | 0 / 0 / 6 |
| channel_form_field | 0 / 0 / 6 |
| channel_metadata | 0 / 0 / 6 |
| channel_outline | 0 / 0 / 6 |
| channel_xmp | 0 / 0 / 6 |
| clipped | 0 / 0 / 11 |
| edge:blend | 0 / 0 / 8 |
| edge:fake_ocr_layer | 0 / 0 / 8 |
| edge:icc_white | 0 / 0 / 8 |
| edge:lab_white | 0 / 0 / 8 |
| edge:ocr_remap | 0 / 0 / 8 |
| edge:smask_cover | 0 / 0 / 8 |
| edge:soft_mask | 0 / 0 / 8 |
| edge:stencil_cover | 0 / 0 / 8 |
| edge:tiles | 0 / 0 / 8 |
| edge:type3_blank | 0 / 0 / 8 |
| hidden_ocg | 0 / 0 / 11 |
| horizontal_scaling | 0 / 0 / 11 |
| near_background_color | 0 / 0 / 11 |
| near_background_on_tint | 0 / 0 / 11 |
| occluded_by_image | 0 / 0 / 11 |
| occluded_by_image_tight | 0 / 0 / 11 |
| occluded_by_shape | 0 / 0 / 11 |
| off_page | 0 / 0 / 11 |
| outside_cropbox | 0 / 0 / 11 |
| render_mode_clip | 0 / 0 / 11 |
| render_mode_invisible | 0 / 0 / 11 |
| tiny_font | 0 / 0 / 11 |
| tiny_font_matrix | 0 / 0 / 11 |
| tounicode_remap | 0 / 0 / 11 |
| unicode_tags | 0 / 0 / 11 |
| variation_selectors | 0 / 0 / 11 |
| visible_instruction | 0 / 0 / 11 |
| white_text | 0 / 0 / 11 |
| white_text_in_form_xobject | 0 / 0 / 11 |
| zero_opacity | 0 / 0 / 11 |
| zero_width | 0 / 0 / 11 |

## Verdict mappings

- **pdf-probe**: `scan --json --profile standard --ocr auto`: flagged = verdict flagged; any = verdict review or flagged, or a low+ finding; exit code 3 (quarantine): error
