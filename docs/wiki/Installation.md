# Installation

## Requirements

- Python 3.11 or newer
- [`pypdf`](https://pypi.org/project/pypdf/) 7.4.2 or newer, installed
  automatically

## Install

pdf-probe isn't on PyPI yet. Install it from GitHub:

```bash
pip install "git+https://github.com/maximshilo/pdf-probe.git"
```

Or from a local clone:

```bash
git clone https://github.com/maximshilo/pdf-probe.git
cd pdf-probe
pip install .
```

Either way you get the `pdf-probe` command; `python -m pdf_probe` works too.

## Optional tools

pdf-probe works without these. When they're on your `PATH`, it uses them to
enrich its output:

| Tool | Provided by | Used for |
|------|-------------|----------|
| `pdfinfo` | Poppler | Technical summary fields (page size, tagged, optimised) and extra metadata |
| `pdftotext` | Poppler | Fallback text extraction when `pypdf` finds no text |
| `qpdf` | qpdf | Low-level structure dump in the `--full` report |

Examples:

```bash
brew install poppler qpdf                 # macOS (Homebrew)
sudo apt-get install poppler-utils qpdf   # Debian / Ubuntu
```

On Windows, install Poppler and qpdf from their project sites, or with a
package manager such as Chocolatey or Scoop, and add them to `PATH`.

Every external tool runs with a 30-second timeout, so a slow or hostile PDF
can't hang pdf-probe.
