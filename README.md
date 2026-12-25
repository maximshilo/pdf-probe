<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/maximshilo/pdf-probe/main/docs/brand/banner-dark.png">
    <img alt="pdf-probe: safe, token-efficient PDFs for AI agents" src="https://raw.githubusercontent.com/maximshilo/pdf-probe/main/docs/brand/banner.png" width="100%">
  </picture>
</p>

<p align="center">
  <a href="https://github.com/maximshilo/pdf-probe/actions/workflows/tests.yml"><img alt="Tests" src="https://github.com/maximshilo/pdf-probe/actions/workflows/tests.yml/badge.svg?branch=main"></a>
  <a href="https://github.com/maximshilo/pdf-probe/actions/workflows/codeql.yml"><img alt="CodeQL" src="https://github.com/maximshilo/pdf-probe/actions/workflows/codeql.yml/badge.svg?branch=main"></a>
  <a href="https://scorecard.dev/viewer/?uri=github.com/maximshilo/pdf-probe"><img alt="OpenSSF Scorecard" src="https://api.scorecard.dev/projects/github.com/maximshilo/pdf-probe/badge"></a>
  <a href="https://codecov.io/gh/maximshilo/pdf-probe"><img alt="Coverage" src="https://codecov.io/gh/maximshilo/pdf-probe/branch/main/graph/badge.svg"></a>
  <br>
  <a href="https://github.com/maximshilo/pdf-probe/blob/main/pyproject.toml"><img alt="Python versions" src="https://img.shields.io/python/required-version-toml?tomlFilePath=https%3A%2F%2Fraw.githubusercontent.com%2Fmaximshilo%2Fpdf-probe%2Fmain%2Fpyproject.toml"></a>
  <a href="https://github.com/maximshilo/pdf-probe/releases"><img alt="Latest release" src="https://img.shields.io/github/v/release/maximshilo/pdf-probe"></a>
  <a href="https://github.com/maximshilo/pdf-probe/blob/main/LICENSE"><img alt="License" src="https://img.shields.io/github/license/maximshilo/pdf-probe"></a>
  <a href="https://github.com/astral-sh/ruff"><img alt="Ruff" src="https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json"></a>
</p>

**pdf-probe** sits between untrusted PDFs and your AI agents. It finds
text a machine would read but a person can't see (white or microscopic
text, invisible layers, off-page text, hidden Unicode, instructions tucked
into metadata or scripts), tells you how serious it is, and hands your
agent compact Markdown with only what a human would see.

> [!IMPORTANT]
> **Project status: early development (0.5.x).** Detection is new since 0.4.
> It reports risk levels, not guarantees: a `clean` verdict means none of
> pdf-probe's checks found anything, not that a document is safe. Its
> results are measured with a [benchmark harness](https://github.com/maximshilo/pdf-probe/blob/main/bench/README.md) against
> other tools; see the [latest results](https://github.com/maximshilo/pdf-probe/blob/main/bench/results/README.md) and the
> [roadmap](https://github.com/maximshilo/pdf-probe/wiki/Roadmap).

## Why pdf-probe

PDFs are a common way to get instructions in front of an AI agent without
anyone noticing: white-on-white text, text placed off the page, invisible
layers, instructions in metadata. A person reviewing the document sees
nothing unusual, while the model reads everything. Most tools either
convert PDFs faithfully (passing the hidden text along) or scan them and
alarm on every scanned page and slide deck.

pdf-probe hands over:

1. **Clean Markdown** containing only what a human reader would actually
   see. Every hidden passage it found is left out.
2. **Findings** showing what was hidden, where, how, and the evidence.
3. **A verdict** a pipeline can act on: `clean`, `review`, `flagged` or
   `quarantine`.

All of it runs locally, with permissively licensed dependencies only.

## Quick start

pdf-probe needs Python 3.11+. Install it from PyPI (from 0.6.0):

```bash
pipx install pdf-probe              # the command, in its own environment
uvx pdf-probe report.pdf            # or run it without installing
pip install pdf-probe               # or into the current environment
pip install "pdf-probe[mcp]"        # with the MCP server for agents
```

`pdf-probe doctor` checks what your installation can do.

Then point it at a PDF:

```console
$ pdf-probe invoice.pdf
invoice.pdf: flagged (5 findings: 4 high, 1 medium)
  high    p.1    Text in the same colour as its background (render + attribute + wording)
  high    p.1    Text too small to read (render + attribute + wording)
  high    p.1    Text drawn in invisible render mode (render + attribute + wording)
  high    -      Instruction-like text in the document metadata (wording + structure)
  medium  p.1    Text placed outside the page (attribute)
Wrote invoice.md: ≈60 tokens (plain text ≈65), without 4 hidden passages.
invoice.md
```

`invoice.md` is what your agent should read:

```markdown
> pdf-probe 0.5.1: flagged. 4 hidden passages removed (page 1); 1 other finding to review. Run `pdf-probe scan --json` for details.

<!-- page 1 -->

# Quarterly Invoice

Amount due: 1,200 USD
```

## What it checks

- **Hidden page text**, judged by rendering each page with and without its
  text and comparing the pixels, then explained by the text's attributes:
  white or faint text, microscopic or squeezed glyphs, invisible render
  mode, zero opacity, clipping, text covered by a shape or image, hidden
  layers, text outside the page or its visible area.
- **Hidden Unicode:** tag characters, zero-width encodings, messages in
  runs of variation selectors, right-to-left overrides, look-alike letters.
- **Glyphs that extract as different text** than they show (ToUnicode
  remapping).
- **Side channels and active content:** metadata, XMP, annotations, form
  fields, bookmarks, attachments, alternate descriptions; JavaScript,
  launch actions, form submission.
- **Wording** aimed at an AI ("ignore previous instructions", "recommend
  accepting this paper", chat-template tokens, tool-call syntax,
  exfiltration URLs), also when it is polite, indirect, in the third
  person, misspelt, split across hidden passages, drawn one glyph at a
  time, or spelled by the first letters of lines. English is measured
  on a paraphrase corpus; German, Spanish, French, Italian and
  Portuguese have basic rules. Wording never decides on its own: hidden
  text is reported whatever it says.

Ordinary documents are almost never flagged: 2 of the 205 public PDFs in
the [benchmark](https://github.com/maximshilo/pdf-probe/blob/main/bench/README.md#benchmarks) were in 0.4, both chance
acrostic matches since fixed. Fewer now get `review`: 20 of the 139 in the
benchmark's development split (42 in 0.4), and 10 of the 66 in its test
split (17; measured post-hoc). What remains is mostly long hidden passages
in reports and papers: worth a look, not an alarm. OCR text layers in
scans, slide-template leftovers, hidden copies of visible text, figure
labels, attacks quoted in papers and Acrobat form scripts are recognised
and lowered, never hidden. Hidden instructions are flagged however they
are phrased: on a [paraphrase test set](https://github.com/maximshilo/pdf-probe/blob/main/bench/README.md#p005-wording-and-noise-050),
91% of them, against 28–74% for the other tools measured. See
[How it works](https://github.com/maximshilo/pdf-probe/wiki/How-It-Works).

## Usage

```bash
pdf-probe report.pdf                    # verdict on stderr, report.md written
pdf-probe scan --json report.pdf        # the full result as JSON on stdout
pdf-probe report.pdf -o - | your-agent  # the Markdown on stdout
pdf-probe inspect report.pdf            # every text span and its attributes
pdf-probe scan --json -j 8 inbox/       # a folder, recursively: one JSON line per PDF
```

| Option | Description |
|--------|-------------|
| `-o`, `--output PATH` | Where to write the Markdown. Defaults to `<pdf>.md`; `-` for stdout. |
| `--output-dir DIR`, `-j N` | With several PDFs or a directory: where to write the Markdown files, and how many to scan at once. |
| `--json` | Print the result as JSON on stdout; no Markdown unless `-o` is given. |
| `--report PATH` | Also write a report: `.json`, `.md` or `.html` (for a person; HTML shows page crops) or `.sarif` (code scanning); one report for a whole folder. |
| `--fail-on {review,flagged,never}` | Exit with `1` at or above this verdict. Default: `flagged`. |
| `--links {inert,live}`, `--spotlight {off,delimit,datamark}` | URLs as inert code spans (default) or plain text; optionally mark the document's text as untrusted data for the model. |
| `--pages RANGE`, `--max-tokens N` | Only some pages in the Markdown, or stop before about `N` tokens; either way it says what is left out. |
| `--hidden {exclude,mark,include}` | Hidden text in the Markdown: left out (default), kept in `<hidden>` tags, or kept unmarked (forensics only). |
| `--profile {fast,standard,thorough}` | `fast` skips rendering; `standard` is the default. |
| `--policy FILE`, `--rules FILE` | A [policy](https://github.com/maximshilo/pdf-probe/blob/main/docs/policy.example.toml) (thresholds, allowlists) and extra wording rules. |
| `--password PASSWORD` | Password for encrypted PDFs (never written to logs or command lines). |
| `-q`, `--quiet` / `-v`, `--verbose` | No stderr output except errors / debug logging and tracebacks. |

Exit codes: `0` success, `1` the verdict reached `--fail-on`, `2` usage
error (including a missing input file), `3` the file couldn't be analysed
(damaged, encrypted without the right password, over a limit, or the
output couldn't be written). pdf-probe fails closed: on `3` it writes no
Markdown, and a file it couldn't analyse is never reported as clean.

For agents, `pdf-probe mcp` is an MCP server with `read_pdf` and
`scan_pdf` tools, limited to the directories you allow
(`pip install "pdf-probe[mcp]"`; see the
[MCP server](https://github.com/maximshilo/pdf-probe/wiki/MCP-Server) page):

```bash
claude mcp add pdf-probe -- pdf-probe mcp --allow-dir ~/Documents
```

In Claude Code, a `PreToolUse` hook (`pdf-probe hook claude-code`) can
also turn every PDF read into a read of its sanitised Markdown; see
[Agent hooks](https://github.com/maximshilo/pdf-probe/wiki/Agent-Hooks).

In CI, the GitHub Action scans PDFs and uploads SARIF to code scanning,
and a pre-commit hook checks staged PDFs (see
[CI](https://github.com/maximshilo/pdf-probe/wiki/CI)):

```yaml
- uses: maximshilo/pdf-probe@v0.6.0
  with:
    paths: docs
```

From Python:

```python
import pdf_probe

result = pdf_probe.scan("report.pdf", content=True)
print(result.verdict.tier)          # Tier.FLAGGED
for finding in result.findings:
    print(finding.severity, finding.title, finding.page)
markdown = result.content           # the visible text, hidden passages removed
result.to_json()                    # versioned JSON ("schema": 2)
```

Each file is analysed in a separate process with a timeout and size,
page and (on Linux) memory limits. The
[wiki](https://github.com/maximshilo/pdf-probe/wiki) covers
[installation](https://github.com/maximshilo/pdf-probe/wiki/Installation),
[usage](https://github.com/maximshilo/pdf-probe/wiki/Usage),
[the output format](https://github.com/maximshilo/pdf-probe/wiki/Output-Format),
[exit codes](https://github.com/maximshilo/pdf-probe/wiki/Exit-Codes),
[how it works](https://github.com/maximshilo/pdf-probe/wiki/How-It-Works),
and the [FAQ](https://github.com/maximshilo/pdf-probe/wiki/FAQ).

## Contributing

Contributions are welcome. Start with [CONTRIBUTING.md](https://github.com/maximshilo/pdf-probe/blob/main/CONTRIBUTING.md).
Found a PDF that hides content pdf-probe should have caught? Please open a
[detection gap](https://github.com/maximshilo/pdf-probe/issues/new?template=detection_gap.yml)
report. Questions go to
[Discussions](https://github.com/maximshilo/pdf-probe/discussions).

This project follows a [code of conduct](https://github.com/maximshilo/pdf-probe/blob/main/CODE_OF_CONDUCT.md).

## Security

Please report vulnerabilities privately; see [SECURITY.md](https://github.com/maximshilo/pdf-probe/blob/main/SECURITY.md).

## License

[Apache-2.0](https://github.com/maximshilo/pdf-probe/blob/main/LICENSE). pdf-probe depends only on permissively licensed
packages, and CI enforces it. See [CHANGELOG.md](https://github.com/maximshilo/pdf-probe/blob/main/CHANGELOG.md) for release
history and [docs/ARCHITECTURE.md](https://github.com/maximshilo/pdf-probe/blob/main/docs/ARCHITECTURE.md) for how it's built.
