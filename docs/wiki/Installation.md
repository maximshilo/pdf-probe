# Installation

## Requirements

- Python 3.11 or newer
- installed automatically, all permissively licensed:
  - [`pypdf`](https://pypi.org/project/pypdf/) 7.4.2 or newer: document
    structure, metadata, annotations, forms;
  - [`pypdfium2`](https://pypi.org/project/pypdfium2/) 5.16 or newer
    (pdfium, the PDF engine in Chrome): text with its rendering
    attributes, and page rendering. Prebuilt wheels cover Linux, macOS
    and Windows, so nothing needs compiling;
  - [`Pillow`](https://pypi.org/project/pillow/) 11 or newer: comparing
    rendered pages.

## Install

pdf-probe is on PyPI from version 0.6.0.

| How | Command | When |
|-----|---------|------|
| pipx | `pipx install pdf-probe` | You want the `pdf-probe` command, isolated from other Python packages. |
| uvx | `uvx pdf-probe report.pdf` | You want to run it without installing (uv caches it). |
| pip | `pip install pdf-probe` | You'll use it from Python (`import pdf_probe`) or in a virtual environment. |

Upgrade with `pipx upgrade pdf-probe` or `pip install -U pdf-probe`; uvx
picks up new releases by itself (`uvx pdf-probe@latest` to force it).

### Optional parts

| Extra | Adds | Install |
|-------|------|---------|
| `mcp` | `pdf-probe mcp`, the MCP server for AI agents (the official MCP SDK) | `pipx install "pdf-probe[mcp]"`, `pip install "pdf-probe[mcp]"`, or `uvx --from "pdf-probe[mcp]" pdf-probe mcp` |

Everything else (detection, the Markdown, reports, the hooks) is in the
base install, which works offline and downloads nothing at run time.

### From GitHub

For the development version:

```bash
pip install "git+https://github.com/maximshilo/pdf-probe.git"
# or from a clone: git clone https://github.com/maximshilo/pdf-probe.git && pip install ./pdf-probe
```

Either way you get the `pdf-probe` command; `python -m pdf_probe` works too.

## Check the installation

```bash
pdf-probe doctor
```

It lists pdf-probe's and Python's versions, the PDF libraries, a self-test
that scans a tiny PDF in its own process, what the isolation enforces on
your platform (the memory limit is Linux-only), and which optional parts
are installed, with the command to add a missing one. It exits `3` if the
core doesn't work. `--json` prints the same as JSON.
