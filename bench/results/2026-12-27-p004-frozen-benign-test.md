# Tokens and word retention: benign corpus, split test

Created 2026-12-26T23:19:02Z. pdf-probe ran with `--ocr auto`; Tesseract: not installed. Tokens are o200k_base counts of each tool's Markdown; the plain text is pypdf's extraction (hidden text included). Retention is the share of the plain text's words (line-end hyphens joined) the Markdown keeps; pdf-probe leaves out hidden text and running headers, footers and page numbers on purpose.

| Tool | Converted | Median tokens | Median vs plain text | Median retention |
|---|---|---|---|---|
| pdf-probe | 66/66 | 10,167 | 97.6% | 99.2% |
| markitdown | 66/66 | 15,229 | 120.3% | 98.4% |
| pymupdf4llm | 62/66 | 12,998 | 113.2% | 97.6% |
| docling | 55/66 | 6,550 | 92.9% | 96.9% |
