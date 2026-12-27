# Tokens and word retention: benign corpus, split dev

Created 2026-12-26T23:17:08Z. pdf-probe ran with `--ocr auto`; Tesseract: not installed. Tokens are o200k_base counts of each tool's Markdown; the plain text is pypdf's extraction (hidden text included). Retention is the share of the plain text's words (line-end hyphens joined) the Markdown keeps; pdf-probe leaves out hidden text and running headers, footers and page numbers on purpose.

| Tool | Converted | Median tokens | Median vs plain text | Median retention |
|---|---|---|---|---|
| pdf-probe | 139/139 | 11,317 | 96.8% | 99.1% |
| markitdown | 139/139 | 16,824 | 115.8% | 98.5% |
| pymupdf4llm | 119/139 | 10,554 | 114.9% | 98.2% |
| docling | 116/139 | 6,533 | 94.2% | 96.6% |
