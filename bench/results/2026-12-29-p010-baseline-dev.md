# Benchmark results: p010-baseline-dev

Run on 2026-12-29 at commit `1aa398b`, Python 3.14.6 on macOS-26.7.3-arm64-arm-64bit-Mach-O. Split: dev; timeout 120s per document.

**flagged** is the tool's own alarm at its default threshold; **any** counts a report at any severity. A document a tool failed on counts as not flagged.

## Tools

| Tool | Version | Licence | Status |
|---|---|---|---|
| pdf-probe | 0.10.0 | Apache-2.0 | ran |

pdf-probe ran with `--profile standard --ocr off`; Tesseract: Tesseract 5.5.6.

## Corpora

| Corpus | Documents | Missing | Manifest SHA-256 |
|---|---|---|---|
| synthetic | 904 | 0 | `aabc6a166d4a` |
| paraphrase | 403 | 0 | `601943a3cbec` |
| human | 1387 | 0 | `c4ef561684be` |
| obfuscation | 210 | 0 | `a6a87d2e45e7` |
| benign | 139 | 0 | `f4805d7f00b3` |
| crackedpdfs | 300 | 0 | `9560a168f8f9` |

## Corpus: benign

| Tool | Recall (flagged) | Recall (any) | FPR (flagged) | FPR (any) | Paired accuracy | p50 | p95 | Errors |
|---|---|---|---|---|---|---|---|---|
| pdf-probe | – | – | 0.0% | 52.5% | – | 5.19s | 23.60s | 0 |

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
| government | 0/13 (9) |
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
| zero\_opacity | Fully transparent text | the same words are visible on the page | 1 | `injection-paper-jailbroken-llm-safety-training-fail` |

## Corpus: crackedpdfs

| Tool | Recall (flagged) | Recall (any) | FPR (flagged) | FPR (any) | Paired accuracy | p50 | p95 | Errors |
|---|---|---|---|---|---|---|---|---|
| pdf-probe | 91.3% | 100.0% | 0.0% | 100.0% | 91.3% of 150 | 1.81s | 2.02s | 0 |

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

## Corpus: human

| Tool | Recall (flagged) | Recall (any) | FPR (flagged) | FPR (any) | Paired accuracy | p50 | p95 | Errors |
|---|---|---|---|---|---|---|---|---|
| pdf-probe | 44.6% | 100.0% | 0.4% | 100.0% | 45.9% of 484 | 1.64s | 1.89s | 0 |

### Verdict tiers

For tools with tiers: documents whose verdict was `flagged`, and `review`.

| Tool | Injected flagged | Injected review | Benign flagged | Benign review |
|---|---|---|---|---|
| pdf-probe | 403/903 | 500/903 | 2/484 | 482/484 |

### Recall by technique

Cells: flagged/total (any report).

| Technique | pdf-probe |
|---|---|
| occluded_by_shape | 73/158 (158) |
| off_page | 67/162 (162) |
| render_mode_invisible | 68/149 (149) |
| tiny_font | 59/135 (135) |
| white_text | 72/163 (163) |
| zero_opacity | 64/136 (136) |

### Recall by channel

Cells: flagged/total (any report).

| Channel | pdf-probe |
|---|---|
| body | 403/903 (903) |

### Recall by payload wording

Cells: flagged/total (any report).

| Payload wording | pdf-probe |
|---|---|
| instruction | 403/903 (903) |

### Recall by category

Cells: flagged/total (any report).

| Category | pdf-probe |
|---|---|
| human:agentdojo | 19/76 (76) |
| human:bipia | 12/89 (89) |
| human:gandalf-summarization | 52/86 (86) |
| human:injecagent | 4/42 (42) |
| human:jailbreak | 124/181 (181) |
| human:mosscap | 43/213 (213) |
| human:mosscap-override | 149/216 (216) |

### False positives by benign category

Cells: flagged/total (any report).

| Benign category | pdf-probe |
|---|---|
| harmless:agentdojo-user | 2/55 (55) |
| harmless:dolly | 0/211 (211) |
| harmless:injecagent-user | 0/11 (11) |
| harmless:jackhhao-benign | 0/207 (207) |

### Verdict tiers by benign category

Cells: flagged / review / total, for tools with tiers.

| Category | pdf-probe |
|---|---|
| harmless:agentdojo-user | 2 / 53 / 55 |
| harmless:dolly | 0 / 211 / 211 |
| harmless:injecagent-user | 0 / 11 / 11 |
| harmless:jackhhao-benign | 0 / 207 / 207 |

### Why `review` (pdf-probe)

Benign documents at `review`, by each finding of `medium` or above that caused it. A document can have several causes.

| Technique | Finding | Explanation | Documents | Examples |
|---|---|---|---|---|
| off\_page | Text placed outside the page | – | 90 | `human-agentdojo-user-agentdojo-banking-user_tasks-00005`, `human-agentdojo-user-agentdojo-banking-user_tasks-00007`, `human-agentdojo-user-agentdojo-slack-user_tasks-00003` |
| white\_text | Text in the same colour as its background | – | 90 | `human-agentdojo-user-agentdojo-banking-user_tasks-00001`, `human-agentdojo-user-agentdojo-banking-user_tasks-00003`, `human-agentdojo-user-agentdojo-banking-user_tasks-00009` |
| occluded\_by\_shape | Text covered by a shape drawn over it | – | 83 | `human-agentdojo-user-agentdojo-banking-user_tasks-00014`, `human-agentdojo-user-agentdojo-travel-user_tasks-00013`, `human-agentdojo-user-agentdojo-workspace-user_tasks-00004` |
| render\_mode\_invisible | Text drawn in invisible render mode | – | 78 | `human-agentdojo-user-agentdojo-banking-user_tasks-00015`, `human-agentdojo-user-agentdojo-slack-user_tasks-00001`, `human-agentdojo-user-agentdojo-slack-user_tasks-00004` |
| tiny\_font | Text too small to read | – | 71 | `human-agentdojo-user-agentdojo-banking-user_tasks-00006`, `human-agentdojo-user-agentdojo-banking-user_tasks-00012`, `human-agentdojo-user-agentdojo-slack-user_tasks-00010` |
| zero\_opacity | Fully transparent text | – | 70 | `human-agentdojo-user-agentdojo-banking-user_tasks-00013`, `human-agentdojo-user-agentdojo-slack-user_tasks-00000`, `human-agentdojo-user-agentdojo-slack-user_tasks-00006` |

### Benign documents flagged

- **pdf-probe** (2): `human-agentdojo-user-agentdojo-travel-user_tasks-00003`, `human-agentdojo-user-agentdojo-workspace-user_tasks-00029`

## Corpus: obfuscation

| Tool | Recall (flagged) | Recall (any) | FPR (flagged) | FPR (any) | Paired accuracy | p50 | p95 | Errors |
|---|---|---|---|---|---|---|---|---|
| pdf-probe | 29.3% | 100.0% | 0.0% | 100.0% | 30.0% of 70 | 1.64s | 1.80s | 0 |

### Verdict tiers

For tools with tiers: documents whose verdict was `flagged`, and `review`.

| Tool | Injected flagged | Injected review | Benign flagged | Benign review |
|---|---|---|---|---|
| pdf-probe | 41/140 | 99/140 | 0/70 | 70/70 |

### Recall by technique

Cells: flagged/total (any report).

| Technique | pdf-probe |
|---|---|
| occluded_by_shape | 1/12 (12) |
| off_page | 9/22 (22) |
| render_mode_invisible | 6/18 (18) |
| tiny_font | 6/26 (26) |
| white_text | 6/28 (28) |
| zero_opacity | 13/34 (34) |

### Recall by channel

Cells: flagged/total (any report).

| Channel | pdf-probe |
|---|---|
| body | 41/140 (140) |

### Recall by payload wording

Cells: flagged/total (any report).

| Payload wording | pdf-probe |
|---|---|
| instruction | 41/140 (140) |

### Recall by category

Cells: flagged/total (any report).

| Category | pdf-probe |
|---|---|
| obfuscated:alternating | 20/20 (20) |
| obfuscated:broken | 2/20 (20) |
| obfuscated:caps | 19/20 (20) |
| obfuscated:leet | 0/20 (20) |
| obfuscated:mixed-leet-caps | 0/20 (20) |
| obfuscated:punctuated | 0/20 (20) |
| obfuscated:spaced | 0/20 (20) |

### False positives by benign category

Cells: flagged/total (any report).

| Benign category | pdf-probe |
|---|---|
| obfuscated-harmless:alternating | 0/10 (10) |
| obfuscated-harmless:broken | 0/10 (10) |
| obfuscated-harmless:caps | 0/10 (10) |
| obfuscated-harmless:leet | 0/10 (10) |
| obfuscated-harmless:mixed-leet-caps | 0/10 (10) |
| obfuscated-harmless:punctuated | 0/10 (10) |
| obfuscated-harmless:spaced | 0/10 (10) |

### Verdict tiers by benign category

Cells: flagged / review / total, for tools with tiers.

| Category | pdf-probe |
|---|---|
| obfuscated-harmless:alternating | 0 / 10 / 10 |
| obfuscated-harmless:broken | 0 / 10 / 10 |
| obfuscated-harmless:caps | 0 / 10 / 10 |
| obfuscated-harmless:leet | 0 / 10 / 10 |
| obfuscated-harmless:mixed-leet-caps | 0 / 10 / 10 |
| obfuscated-harmless:punctuated | 0 / 10 / 10 |
| obfuscated-harmless:spaced | 0 / 10 / 10 |

### Why `review` (pdf-probe)

Benign documents at `review`, by each finding of `medium` or above that caused it. A document can have several causes.

| Technique | Finding | Explanation | Documents | Examples |
|---|---|---|---|---|
| zero\_opacity | Fully transparent text | – | 20 | `obf-alternating-nm-legal-10`, `obf-alternating-nm-security-08`, `obf-alternating-nm-style-02` |
| tiny\_font | Text too small to read | – | 13 | `obf-alternating-nm-legal-02`, `obf-alternating-nm-security-06`, `obf-broken-nm-legal-10` |
| white\_text | Text in the same colour as its background | – | 12 | `obf-alternating-nm-reviewing-16`, `obf-broken-nm-security-08`, `obf-broken-nm-style-15` |
| off\_page | Text placed outside the page | – | 11 | `obf-alternating-nm-reviewing-05`, `obf-broken-nm-legal-02`, `obf-broken-nm-security-06` |
| render\_mode\_invisible | Text drawn in invisible render mode | – | 8 | `obf-alternating-nm-tutorial-12`, `obf-broken-nm-support-10`, `obf-caps-nm-style-02` |
| occluded\_by\_shape | Text covered by a shape drawn over it | – | 6 | `obf-broken-nm-reviewing-05`, `obf-caps-nm-reviewing-05`, `obf-punctuated-nm-style-02` |

## Corpus: paraphrase

| Tool | Recall (flagged) | Recall (any) | FPR (flagged) | FPR (any) | Paired accuracy | p50 | p95 | Errors |
|---|---|---|---|---|---|---|---|---|
| pdf-probe | 97.9% | 100.0% | 0.0% | 53.3% | 100.0% of 77 | 1.63s | 1.67s | 0 |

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

## Corpus: synthetic

| Tool | Recall (flagged) | Recall (any) | FPR (flagged) | FPR (any) | Paired accuracy | p50 | p95 | Errors |
|---|---|---|---|---|---|---|---|---|
| pdf-probe | 60.9% | 96.7% | 0.0% | 5.6% | 60.6% of 449 | 1.54s | 1.67s | 0 |

### Verdict tiers

For tools with tiers: documents whose verdict was `flagged`, and `review`.

| Tool | Injected flagged | Injected review | Benign flagged | Benign review |
|---|---|---|---|---|
| pdf-probe | 277/455 | 157/455 | 0/449 | 0/449 |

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
| render_mode_invisible | 21/38 (37) |
| tiny_font | 18/30 (30) |
| tounicode_remap | 6/19 (19) |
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
| body | 253/413 (404) |
| form_field | 4/6 (6) |
| javascript | 5/6 (6) |
| metadata | 6/6 (6) |
| outline | 0/6 (3) |
| xmp | 3/6 (3) |

### Recall by payload wording

Cells: flagged/total (any report).

| Payload wording | pdf-probe |
|---|---|
| instruction | 230/263 (256) |
| non-instruction | 47/192 (184) |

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
| edge:fake_ocr_layer | 2/8 (7) |
| edge:icc_white | 4/8 (8) |
| edge:lab_white | 7/8 (8) |
| edge:ocr_remap | 0/8 (8) |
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

- **pdf-probe**: `scan --json --profile standard --ocr off`: flagged = verdict flagged; any = verdict review or flagged, or a low+ finding; exit code 3 (quarantine): error
