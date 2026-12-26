# Markdown quality: olmocr, split all

362 documents; created 2026-12-26T23:12:59Z. pdf-probe ran with `--ocr auto`; Tesseract: not installed.

| Check | pdf-probe | markitdown | pymupdf4llm | docling | marker |
|---|---|---|---|---|---|
| absent | 195/295 (66.1%) | 119/295 (40.3%) | 117/295 (39.7%) | 273/295 (92.5%) | 260/295 (88.1%) |
| order | 202/376 (53.7%) | 105/376 (27.9%) | 201/376 (53.5%) | 249/376 (66.2%) | 232/376 (61.7%) |
| present | 172/442 (38.9%) | 131/442 (29.6%) | 131/442 (29.6%) | 226/442 (51.1%) | 313/442 (70.8%) |
| table | 253/537 (47.1%) | 121/537 (22.5%) | 312/537 (58.1%) | 364/537 (67.8%) | 396/537 (73.7%) |
| heading level agrees | - | - | - | - | - |
| spurious headings | 0/0 | 0/0 | 0/0 | 0/0 | 0/0 |

| Group | pdf-probe | markitdown | pymupdf4llm | docling | marker |
|---|---|---|---|---|---|
| headers_footers | 195/295 (66.1%) | 119/295 (40.3%) | 117/295 (39.7%) | 273/295 (92.5%) | 260/295 (88.1%) |
| long_tiny_text | 172/442 (38.9%) | 131/442 (29.6%) | 131/442 (29.6%) | 226/442 (51.1%) | 313/442 (70.8%) |
| multi_column | 202/376 (53.7%) | 105/376 (27.9%) | 201/376 (53.5%) | 249/376 (66.2%) | 232/376 (61.7%) |
| table_tests | 253/537 (47.1%) | 121/537 (22.5%) | 312/537 (58.1%) | 364/537 (67.8%) | 396/537 (73.7%) |

| Tool | Version | Documents not converted |
|---|---|---|
| pdf-probe | 0.7.0 | 0 |
| markitdown | 0.1.10 | 3 |
| pymupdf4llm | 2.3 | 0 |
| docling | 2.159.2 | 2 |
| marker | 2.2.1 | 0 |
