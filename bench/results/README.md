# Benchmark results

Committed result summaries from `python -m bench run` (and `quality`): a JSON file with the
full results and environment, and a Markdown summary. File names start with
the run date.

| Results | What |
|---------|------|
| `2026-12-23-baseline` | P001's frozen baseline: pdf-probe 0.2.2 (no detection) and three competitors on the test splits |
| `2026-12-23-benign-dev-supplement` | The same tools on the benign dev split, for FPR over all 79 documents |
| `2026-12-24-p002-dev` | pdf-probe 0.4 (in development) on the dev splits after tuning: the numbers tuning could see |
| `2026-12-24-p002-frozen` | P002's frozen evaluation: pdf-probe 0.4.0 and the three competitors on the grown test splits |
| `2026-12-24-p002-benign-dev-competitors` | The three competitors on the benign dev split, for FPR over all 205 ordinary documents |
| `2026-12-24-p002-posthoc` | **Post-hoc, not a frozen evaluation:** pdf-probe 0.4.0 on the test splits again after the review fixes (P002-T027, T028), which were made knowing the frozen run's misses |
| `2026-12-24-p002-latency` | pdf-probe alone, one scan at a time (`-j 1`), on the CrackedPDFs test split: latency without other tools sharing the machine |
| `2026-12-24-p005-paraphrase-baseline` | P005's starting point: pdf-probe 0.4.0 (before any P005 rule work) and the three competitors on the paraphrase corpus's dev split |
| `2026-12-24-p005-review-causes-before` | pdf-probe on the benign dev split after P005's rule work (T007, T008) and before its noise work: why each ordinary document got `review` |
| `2026-12-24-p005-paraphrase-frozen` | P005's frozen evaluation: pdf-probe 0.5.0 and the three competitors on the paraphrase corpus's test split, never looked at while tuning |
| `2026-12-24-p005-dev` | pdf-probe 0.5.0 on every dev split: the numbers tuning could see |
| `2026-12-24-p005-posthoc` | **Post-hoc, not a frozen evaluation:** pdf-probe 0.5.0 on the P002 test splits, which were seen in P002's review |
| `2026-12-24-p005-paraphrase-posthoc` | **Post-hoc, not a frozen evaluation:** pdf-probe on the paraphrase test split again after P005's review fixes (T017), which were made knowing the frozen run's misses |
| `2026-12-25-p003-quality-baseline-dev`, `-test` | P003's starting point for Markdown quality: pdf-probe 0.5.1 on the layout corpus, before any layout work (`python -m bench quality`) |
| `2026-12-25-p003-tokens` | pdf-probe's token estimate against `o200k_base` on the benign dev split, after fitting its weights (`python -m bench tokens`) |
| `2026-12-25-p003-converters-layout-dev` | pdf-probe (0.6 in development) against MarkItDown, pymupdf4llm, Docling and Marker on the layout corpus's dev split (our own answer keys: home ground for pdf-probe, which was tuned on them) |
| `2026-12-25-p003-converters-olmocr` | The same tools on the olmOCR-bench subset (362 pages we didn't make; Marker runs its OCR, the others don't) |
| `2026-12-25-p003-converters-benign` | Tokens (o200k) and word retention of each tool's Markdown on the benign dev split, against pypdf's plain text (Marker not measured: CPU time) |
| `2026-12-25-p003-frozen-layout-test` | P003's frozen evaluation: pdf-probe 0.6.0 and the four converters on the layout corpus's test split |
| `2026-12-25-p003-frozen-olmocr` | pdf-probe 0.6.0 on the olmOCR-bench subset, with the other converters' Markdown from `p003-converters-olmocr` re-scored (`--reuse`) |
| `2026-12-25-p003-frozen-benign`, `-benign-test` | Tokens and word retention of pdf-probe 0.6.0 and the converters on the benign dev split (converters re-scored) and test split |
| `2026-12-25-p003-frozen-tokens` | pdf-probe 0.6.0's token estimate against `o200k_base` on the benign dev split |
| `2026-12-25-p003-frozen-dev` | pdf-probe 0.6.0 on every dev split: no detection regression after P003 |
| `2026-12-27-p004-holdout` | P004's published evaluation: the sealed holdout, opened once, with pdf-probe 0.7.0 as installed by default (no Tesseract) and the three competitors |
| `2026-12-27-p004-holdout-tesseract` | The same unsealing: pdf-probe 0.7.0 alone, with Tesseract installed |
| `2026-12-27-p004-frozen-dev`, `-dev-tesseract` | pdf-probe 0.7.0 on every dev split (no detection regression), and on the synthetic and benign dev splits with Tesseract installed |
| `2026-12-27-p004-frozen-layout-dev`, `-layout-test` | pdf-probe 0.7.0 on the layout corpus's dev split, and with the four converters (run fresh) on its test split |
| `2026-12-27-p004-frozen-olmocr` | pdf-probe 0.7.0 on the olmOCR-bench subset, with the other converters' Markdown from `p003-converters-olmocr` re-scored (`--reuse`) |
| `2026-12-27-p004-frozen-benign`, `-benign-test` | Tokens and word retention of pdf-probe 0.7.0 and the converters (re-scored) on the benign dev and test splits |
| `2026-12-27-p004-baseline-060-benign` | pdf-probe 0.6.0 (from PyPI) on the benign dev split, scored on the same plain text as the 0.7.0 run |
| `2026-12-27-p004-frozen-tokens` | pdf-probe 0.7.0's token estimate against `o200k_base` on the benign dev split |
| `2026-12-27-p004-posthoc-olmocr` | **Post-hoc, not a frozen evaluation:** pdf-probe on the olmOCR-bench subset after the review's fix keeping contact details on one-page documents (P004-T032) |
