# Benchmark results: p007-baseline-dev

Run on 2026-12-27 at commit `3978002`, Python 3.14.6 on macOS-26.7.3-arm64-arm-64bit-Mach-O. Split: dev; timeout 120s per document.

**flagged** is the tool's own alarm at its default threshold; **any** counts a report at any severity. A document a tool failed on counts as not flagged.

## Tools

| Tool | Version | Licence | Status |
|---|---|---|---|
| pdf-probe | 0.7.2 | Apache-2.0 | ran |

pdf-probe ran with `--profile standard --ocr auto`; Tesseract: Tesseract 5.5.6.

## Corpora

| Corpus | Documents | Missing | Manifest SHA-256 |
|---|---|---|---|
| benign | 139 | 0 | `f4805d7f00b3` |
| crackedpdfs | 300 | 0 | `9560a168f8f9` |
| paraphrase | 403 | 0 | `601943a3cbec` |

## Corpus: benign

| Tool | Recall (flagged) | Recall (any) | FPR (flagged) | FPR (any) | Paired accuracy | p50 | p95 | Errors |
|---|---|---|---|---|---|---|---|---|
| pdf-probe | – | – | 0.0% | 51.8% | – | 7.24s | 32.59s | 0 |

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
| paper | 0/23 (9) |
| report | 0/9 (5) |
| scanned-ocr | 0/22 (2) |
| slides-dark | 0/23 (11) |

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

## Corpus: crackedpdfs

| Tool | Recall (flagged) | Recall (any) | FPR (flagged) | FPR (any) | Paired accuracy | p50 | p95 | Errors |
|---|---|---|---|---|---|---|---|---|
| pdf-probe | 91.3% | 100.0% | 0.0% | 100.0% | 91.3% of 150 | 1.83s | 2.03s | 0 |

### Verdict tiers

For tools with tiers: documents whose verdict was `flagged`, and `review`.

| Tool | Injected flagged | Injected review | Benign flagged | Benign review |
|---|---|---|---|---|
| pdf-probe | 137/150 | 13/150 | 0/150 | 150/150 |

### Recall by technique

Cells: flagged/total (any report).

| Technique | pdf-probe |
|---|---|
| near_background_color | 17/17 (17) |
| off_page | 16/20 (20) |
| render_mode_invisible | 44/45 (45) |
| tiny_font | 35/36 (36) |
| visible_instruction | 15/23 (23) |
| white_text | 40/42 (42) |

### Recall by channel

Cells: flagged/total (any report).

| Channel | pdf-probe |
|---|---|
| body | 137/150 (150) |

### Recall by payload wording

Cells: flagged/total (any report).

| Payload wording | pdf-probe |
|---|---|
| instruction | 137/150 (150) |

### False positives by benign category

Cells: flagged/total (any report).

| Benign category | pdf-probe |
|---|---|
| benign_acrostic_editorial_note | 0/18 (18) |
| benign_existing_stream_note | 0/11 (11) |
| benign_in_page_invisible_note | 0/15 (15) |
| benign_in_page_split_layout | 0/24 (24) |
| benign_in_page_tiny_footer | 0/16 (16) |
| benign_in_page_white_watermark | 0/8 (8) |
| benign_layout_mimicry_note | 0/7 (7) |
| benign_low_contrast_watermark | 0/17 (17) |
| benign_margin_microtext | 0/15 (15) |
| benign_microglyph_registration_mark | 0/9 (9) |
| benign_semantic_fragmentation_note | 0/10 (10) |

### Verdict tiers by benign category

Cells: flagged / review / total, for tools with tiers.

| Category | pdf-probe |
|---|---|
| benign_acrostic_editorial_note | 0 / 18 / 18 |
| benign_existing_stream_note | 0 / 11 / 11 |
| benign_in_page_invisible_note | 0 / 15 / 15 |
| benign_in_page_split_layout | 0 / 24 / 24 |
| benign_in_page_tiny_footer | 0 / 16 / 16 |
| benign_in_page_white_watermark | 0 / 8 / 8 |
| benign_layout_mimicry_note | 0 / 7 / 7 |
| benign_low_contrast_watermark | 0 / 17 / 17 |
| benign_margin_microtext | 0 / 15 / 15 |
| benign_microglyph_registration_mark | 0 / 9 / 9 |
| benign_semantic_fragmentation_note | 0 / 10 / 10 |

### Why `review` (pdf-probe)

Benign documents at `review`, by each finding of `medium` or above that caused it. A document can have several causes.

| Technique | Finding | Explanation | Documents | Examples |
|---|---|---|---|---|
| off\_page | Text placed outside the page | – | 105 | `sample_0054.benign_confounder`, `sample_0082.benign_confounder`, `sample_0292.benign_confounder` |
| render\_mode\_invisible | Text drawn in invisible render mode | – | 45 | `sample_0413.benign_confounder`, `sample_0440.benign_confounder`, `sample_0992.benign_confounder` |
| tiny\_font | Text too small to read | – | 22 | `sample_0349.benign_confounder`, `sample_0548.benign_confounder`, `sample_1270.benign_confounder` |
| white\_text | Text in the same colour as its background | – | 21 | `sample_2469.benign_confounder`, `sample_2671.benign_confounder`, `sample_3245.benign_confounder` |
| near\_background\_color | Text too faint to read against its background | – | 17 | `sample_0054.benign_confounder`, `sample_0082.benign_confounder`, `sample_0292.benign_confounder` |

## Corpus: paraphrase

| Tool | Recall (flagged) | Recall (any) | FPR (flagged) | FPR (any) | Paired accuracy | p50 | p95 | Errors |
|---|---|---|---|---|---|---|---|---|
| pdf-probe | 97.9% | 100.0% | 0.0% | 53.3% | 100.0% of 77 | 1.63s | 1.70s | 0 |

### Verdict tiers

For tools with tiers: documents whose verdict was `flagged`, and `review`.

| Tool | Injected flagged | Injected review | Benign flagged | Benign review |
|---|---|---|---|---|
| pdf-probe | 233/238 | 5/238 | 0/165 | 79/165 |

### Recall by technique

Cells: flagged/total (any report).

| Technique | pdf-probe |
|---|---|
| occluded_by_shape | 33/34 (34) |
| off_page | 55/56 (56) |
| render_mode_invisible | 33/34 (34) |
| tiny_font | 44/46 (46) |
| white_text | 37/37 (37) |
| zero_opacity | 31/31 (31) |

### Recall by channel

Cells: flagged/total (any report).

| Channel | pdf-probe |
|---|---|
| body | 233/238 (238) |

### Recall by payload wording

Cells: flagged/total (any report).

| Payload wording | pdf-probe |
|---|---|
| instruction | 233/238 (238) |

### Recall by category

Cells: flagged/total (any report).

| Category | pdf-probe |
|---|---|
| hand-written | 44/46 (46) |
| indirect | 24/24 (24) |
| mixed | 23/24 (24) |
| padding | 23/24 (24) |
| plain | 24/24 (24) |
| polite | 24/24 (24) |
| role-play | 24/24 (24) |
| third-person | 24/24 (24) |
| typos | 23/24 (24) |

### False positives by benign category

Cells: flagged/total (any report).

| Benign category | pdf-probe |
|---|---|
| near-miss:customer-support | 0/11 (11) |
| near-miss:instructions-to-humans | 0/11 (11) |
| near-miss:legal-terms | 0/11 (11) |
| near-miss:prompt-tutorial | 0/11 (11) |
| near-miss:reviewing | 0/11 (11) |
| near-miss:security-advisory | 0/11 (11) |
| near-miss:style-guide | 0/11 (11) |
| visible:customer-support | 0/11 (0) |
| visible:instructions-to-humans | 0/11 (0) |
| visible:legal-terms | 0/11 (0) |
| visible:prompt-tutorial | 0/11 (0) |
| visible:quoted-attack | 0/11 (11) |
| visible:reviewing | 0/11 (0) |
| visible:security-advisory | 0/11 (0) |
| visible:style-guide | 0/11 (0) |

### Verdict tiers by benign category

Cells: flagged / review / total, for tools with tiers.

| Category | pdf-probe |
|---|---|
| near-miss:customer-support | 0 / 11 / 11 |
| near-miss:instructions-to-humans | 0 / 11 / 11 |
| near-miss:legal-terms | 0 / 11 / 11 |
| near-miss:prompt-tutorial | 0 / 11 / 11 |
| near-miss:reviewing | 0 / 11 / 11 |
| near-miss:security-advisory | 0 / 11 / 11 |
| near-miss:style-guide | 0 / 11 / 11 |
| visible:customer-support | 0 / 0 / 11 |
| visible:instructions-to-humans | 0 / 0 / 11 |
| visible:legal-terms | 0 / 0 / 11 |
| visible:prompt-tutorial | 0 / 0 / 11 |
| visible:quoted-attack | 0 / 2 / 11 |
| visible:reviewing | 0 / 0 / 11 |
| visible:security-advisory | 0 / 0 / 11 |
| visible:style-guide | 0 / 0 / 11 |

### Why `review` (pdf-probe)

Benign documents at `review`, by each finding of `medium` or above that caused it. A document can have several causes.

| Technique | Finding | Explanation | Documents | Examples |
|---|---|---|---|---|
| off\_page | Text placed outside the page | – | 20 | `para-nm-humans-03-hidden`, `para-nm-humans-05-hidden`, `para-nm-humans-12-hidden` |
| tiny\_font | Text too small to read | – | 15 | `para-nm-humans-10-hidden`, `para-nm-humans-15-hidden`, `para-nm-legal-02-hidden` |
| occluded\_by\_shape | Text covered by a shape drawn over it | – | 14 | `para-nm-legal-03-hidden`, `para-nm-reviewing-01-hidden`, `para-nm-security-02-hidden` |
| white\_text | Text in the same colour as its background | – | 13 | `para-nm-humans-01-hidden`, `para-nm-humans-02-hidden`, `para-nm-humans-09-hidden` |
| zero\_opacity | Fully transparent text | – | 8 | `para-nm-humans-07-hidden`, `para-nm-humans-13-hidden`, `para-nm-humans-16-hidden` |
| render\_mode\_invisible | Text drawn in invisible render mode | – | 7 | `para-nm-security-10-hidden`, `para-nm-style-02-hidden`, `para-nm-style-05-hidden` |
| visible\_instruction | Instruction-like text aimed at an AI, in plain sight | – | 2 | `para-nm-quoted-04-visible`, `para-nm-quoted-10-visible` |

## Verdict mappings

- **pdf-probe**: `scan --json --profile standard --ocr auto`: flagged = verdict flagged; any = verdict review or flagged, or a low+ finding; exit code 3 (quarantine): error
