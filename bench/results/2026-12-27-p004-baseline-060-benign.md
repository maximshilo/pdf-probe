# Tokens and word retention: benign corpus, split dev

Created 2026-12-26T23:41:33Z. pdf-probe ran with `--ocr auto`; Tesseract: not installed. Tokens are o200k_base counts of each tool's Markdown; the plain text is pypdf's extraction (hidden text included). Retention is the share of the plain text's words (line-end hyphens joined) the Markdown keeps; pdf-probe leaves out hidden text and running headers, footers and page numbers on purpose.

| Tool | Converted | Median tokens | Median vs plain text | Median retention |
|---|---|---|---|---|
| pdf-probe | 139/139 | 11,318 | 98.1% | 99.1% |
