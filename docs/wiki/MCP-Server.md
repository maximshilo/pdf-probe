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
| `read_pdf` | `path`; optional `pages` (`"3"`, `"3-5"`, `"1,4-6"`, `"7-"`), `max_tokens`, `hidden` (`exclude` or `mark`) | The document as Markdown with only what a person would see, starting with pdf-probe's verdict line. The document's text is between `<untrusted-content id="…">` tags with an id only this file gets, and a header line tells the model it is data ([[Output-Format]]). Hidden passages are removed. `hidden=mark` is refused unless the server runs in research mode (below). |
| `scan_pdf` | `path` | The verdict, reasons, findings (what was hidden, where, how, and how many characters) and token counts, as JSON, with `"hidden_text": "withheld"`. No content, and no text of the findings: a side channel's location is only its kind (`metadata`, `attachment`), since its full label quotes names the PDF chose. |

A relative `path` is taken inside the first `--allow-dir`. Long documents
are cut at a block boundary under `max_tokens`, and the last line says
which pages to ask for next. The verdict always covers the whole file.

When a person would see something pdf-probe couldn't read (drawn text,
handwriting, a stamp, a page that is a picture), `read_pdf`'s verdict
line says `incomplete` and the Markdown marks each place
(`> pdf-probe: drawn text or handwriting here, not read.`), so the agent
knows something is there and can tell the user; `scan_pdf` returns
`"incomplete": true` and the `unread_pages`. With Tesseract on the
server's machine, those places are read instead, within a budget.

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
- **No hidden text for agents.** `scan_pdf` withholds what each finding's
  text says, and `read_pdf` refuses `hidden=mark`: an agent that a
  document has already steered would hand the hidden instructions straight
  to itself. Only the person who starts the server can change that
  (research mode, below); no tool argument can. `hidden=include` (hidden
  text unmarked) is never offered.
- **Clean messages.** Errors and refusals name files terminal-safe and
  cut to 120 characters, since whoever sent a file chose its name. An
  analysis gap is given by its step only (`fonts.page3`): its reason
  quotes a parser, which can quote the PDF.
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
| `--spotlight {delimit,datamark,off}` | How `read_pdf` marks the document's text as data (default `delimit`: between tags with the file's id; `datamark` also marks every space; `off` adds nothing). Only the operator sets it. |
| `--policy FILE` | A policy file, as for `scan` (thresholds, allowlists, `hidden_requests`). Only the operator sets it: no tool argument can. |
| `--dangerously-expose-hidden` | Research mode: hand hidden attack text to the agent (see below). |

## Research mode

Studying attacks with an agent is a real use: classifying payloads,
writing detection rules, triaging a corpus. For it, start the server with
`--dangerously-expose-hidden`. Then:

- `scan_pdf` includes each finding's text (`excerpt`, `decoded`), and
  says `"hidden_text": "included"`;
- `read_pdf` accepts `hidden=mark`, and wraps the content in
  `<untrusted-content id="…">` tags;
- every piece of hidden text is between `<untrusted-content id="…">` and
  `<untrusted-content-end id="…">`, with an id the document can't know;
- the tool descriptions tell the agent it will receive attack text, and
  the server prints a warning on stderr when it starts.

This text was written to manipulate AI tools, and labelling it doesn't
guarantee a model won't follow it. Give an agent in research mode no
other tools (no shell, no email, no file writes), and don't use it on
documents whose instructions could do harm if obeyed.
