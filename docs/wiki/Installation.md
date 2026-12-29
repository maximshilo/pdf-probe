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

Every release is attested on GitHub and PyPI, comes with checksums and an
SBOM, and rebuilds byte for byte from its tag:
[Verifying a release](https://github.com/maximshilo/pdf-probe/blob/main/SECURITY.md#verifying-a-release)
shows how to check a download.

### Optional parts

| Extra | Adds | Install |
|-------|------|---------|
| `mcp` | `pdf-probe mcp`, the MCP server for AI agents (the official MCP SDK) | `pipx install "pdf-probe[mcp]"`, `pip install "pdf-probe[mcp]"`, or `uvx --from "pdf-probe[mcp]" pdf-probe mcp` |

Everything else (detection, the Markdown, reports, the hooks) is in the
base install, which works offline and downloads nothing at run time.

### OCR (Tesseract)

With [Tesseract](https://github.com/tesseract-ocr/tesseract) (Apache-2.0)
installed, pdf-probe checks that an invisible "OCR layer" says what the
image under it shows, catches fonts that show one text and extract
another, and reads what a person sees that the text layer lacks (text
drawn as shapes, handwriting, stamps, pages that are pictures) into the
Markdown, checking its wording; without it, those places are only marked
and the verdict says `incomplete`. With `--ocr on` it also reads pictures
of text on ordinary pages. It is a separate program, not a Python
package:

| System | Command |
|--------|---------|
| macOS | `brew install tesseract` |
| Debian, Ubuntu | `sudo apt install tesseract-ocr` |
| Windows | `choco install tesseract`, or the installer from the Tesseract project |

pdf-probe finds `tesseract` on your `PATH`, or the program named by the
`PDF_PROBE_TESSERACT` environment variable; `pdf-probe doctor` says which
it uses. Without it everything else works as before, and a check that
would have needed OCR is listed as an analysis gap. Only English
(`eng`) language data is used.

### Container

From 0.7.2, every release is also a container image with pdf-probe, the
MCP server and Tesseract, for `linux/amd64` and `linux/arm64`:
`ghcr.io/maximshilo/pdf-probe`. `latest` follows the newest release and
picks up security fixes to the image's Debian base each week; `0.10.0`
(say) is exactly what the release built, and `0.10.0-YYYYMMDD` that
release rebuilt on a newer base
([tags](https://github.com/maximshilo/pdf-probe/blob/main/SECURITY.md#supported-versions)).
It is the stronger isolation option for the files you trust least: run
it without network access, with a read-only filesystem and with only
the folder of the PDF mounted.

```bash
docker run --rm --network none --read-only --tmpfs /tmp \
  --user "$(id -u):$(id -g)" -v "$PWD:/work" \
  ghcr.io/maximshilo/pdf-probe report.pdf -o report.md
```

The image's working directory is `/work`, so paths are relative to the
mounted folder, and every pdf-probe command and option works as usual
(`doctor`, `--json`, `--ocr on`). `--user` makes the Markdown yours
rather than the image's own non-root user's (uid 10001). To keep the
originals untouchable too, mount them read-only and write elsewhere:
`-v "$PWD/in:/in:ro" -v "$PWD/out:/out" ghcr.io/maximshilo/pdf-probe
/in/report.pdf -o /out/report.md`.

For an agent, run the MCP server the same way, with `-i` and the
documents' folder as the only one it can read:
`docker run -i --rm --network none --read-only --tmpfs /tmp -v
"$PWD/docs:/work:ro" ghcr.io/maximshilo/pdf-probe mcp`.

What it adds: a PDF that exploits a bug in pdfium or pypdf runs code in
a container that has no network, can't change its own files, and sees
only what you mounted. It still can't stop such a PDF from lying about
its own verdict, or protect the mounted folder (mount it read-only when
you can); see the [[Threat Model|Threat-Model]].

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
