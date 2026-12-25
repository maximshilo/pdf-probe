# MCP server

`pdf-probe mcp` lets an AI agent read PDFs through pdf-probe instead of
opening them itself. It is a [Model Context Protocol](https://modelcontextprotocol.io)
server on stdin/stdout with two tools.

## Install and connect

```bash
pipx install "pdf-probe[mcp]"        # or: pip install "pdf-probe[mcp]"
```

**Claude Code:**

```bash
claude mcp add pdf-probe -- pdf-probe mcp --allow-dir ~/Documents
```

**Claude Desktop, Cursor and other clients** (their MCP settings file):

```json
{
  "mcpServers": {
    "pdf-probe": {
      "command": "pdf-probe",
      "args": ["mcp", "--allow-dir", "/path/to/your/pdfs"]
    }
  }
}
```

With `uvx`, use `"command": "uvx"` and
`"args": ["--from", "pdf-probe[mcp]", "pdf-probe", "mcp", "--allow-dir", "..."]`.

## Tools

| Tool | Arguments | Returns |
|------|-----------|---------|
| `read_pdf` | `path`; optional `pages` (`"3"`, `"3-5"`, `"1,4-6"`, `"7-"`), `max_tokens`, `hidden` (`exclude` or `mark`) | The document as Markdown with only what a person would see, starting with pdf-probe's verdict line. Hidden passages are removed (`exclude`, the default) or kept in `<hidden>` tags (`mark`). |
| `scan_pdf` | `path` | The verdict, reasons, findings (what was hidden, where, how, with an excerpt) and token counts, as JSON. No content. |

A relative `path` is taken inside the first `--allow-dir`. Long documents
are cut at a block boundary under `max_tokens`, and the last line says
which pages to ask for next. The verdict always covers the whole file.

## Hardening

- **Allowed directories only.** Paths are resolved, symbolic links
  included, and must land on a regular file inside an `--allow-dir`
  (repeatable; default: the directory the server was started in).
  `../`, links that point out, directories and other files are refused.
- **Isolated, limited scans.** Every call analyses the file in a separate
  process with a timeout (`--timeout`, default 120 s) and size, page and
  (on Linux) memory limits.
- **Fail closed.** A file that can't be analysed is a tool error with the
  reason, never content. `--refuse-on review` or `--refuse-on flagged`
  withholds the content at or above that verdict too; the agent can still
  call `scan_pdf` to see why.
- **No forensic mode.** `hidden=include` (hidden text unmarked) is not
  offered: it would hand the agent exactly what pdf-probe keeps from it.
- **Bounded answers.** `--max-tokens` (default 20,000) caps every
  `read_pdf` answer; a call can ask for less, not more.

## Options

| Option | Description |
|--------|-------------|
| `--allow-dir DIR` | A directory the tools may read; repeat for several. |
| `--refuse-on {review,flagged}` | Withhold the content at or above this verdict. |
| `--max-tokens N` | The largest `read_pdf` answer, in estimated tokens (default 20,000). |
| `--profile {fast,standard,thorough}` | The scan profile (default `standard`). |
| `--timeout SECONDS` | Give up on a file after this long (default 120). |
