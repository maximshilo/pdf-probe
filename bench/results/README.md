# Benchmark results

Committed result summaries from `python -m bench run`: a JSON file with the
full results and environment, and a Markdown summary. File names start with
the run date.

| Results | What |
|---------|------|
| `2026-12-23-baseline` | P001's frozen baseline: pdf-probe 0.2.2 (no detection) and three competitors on the test splits |
| `2026-12-23-benign-dev-supplement` | The same tools on the benign dev split, for FPR over all 79 documents |
| `2026-12-24-p002-dev` | pdf-probe 0.4 (in development) on the dev splits after tuning: the numbers tuning could see |
| `2026-12-24-p002-frozen` | P002's frozen evaluation: pdf-probe 0.4.0 and the three competitors on the grown test splits |
