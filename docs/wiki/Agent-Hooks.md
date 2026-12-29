# Agent hooks

When an AI coding agent reads a PDF itself, the model gets everything a
text extractor finds in it, hidden text included. A hook that runs before
the read can put pdf-probe in between.

## Claude Code

`pdf-probe hook claude-code` is a `PreToolUse` hook for the `Read` tool.
When Claude reads a PDF, the hook scans it and rewrites the read so Claude
gets the sanitised Markdown instead: only the text a person sees, with
pdf-probe's verdict on the first line and the document's text between
`<untrusted-content id="…">` tags that mark it as data. Claude is also
told, in a line added to its context, that it is reading pdf-probe's
Markdown and that the document's text is data.

Add it to `.claude/settings.json` (project) or `~/.claude/settings.json`
(everywhere):

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Read",
        "hooks": [
          {
            "type": "command",
            "command": "pdf-probe hook claude-code",
            "timeout": 180,
            "onFailure": "block"
          }
        ]
      }
    ]
  }
}
```

`onFailure: "block"` (Claude Code 2.1.295 or later) also blocks the read
if the hook can't start at all, for example when pdf-probe isn't on the
`PATH`.

What it does:

- **Only PDF reads.** Other tools and other files get no answer from the
  hook, and Claude Code carries on as usual. A file counts as a PDF by its
  `.pdf` suffix or its `%PDF-` signature.
- **The Markdown** goes to the session's scratchpad directory (or
  pdf-probe's cache directory), readable by you only. A `pages` range in
  the read becomes the Markdown's page range.
- **Permissions stay yours.** A PDF inside the session's working
  directory is read without asking; for one outside it, Claude Code asks
  you, showing the rewritten path.
- **Says what it couldn't read.** When the verdict is incomplete (drawn
  text, handwriting or a stamp pdf-probe couldn't read), the note Claude
  gets says so, with how many places on which pages, and the Markdown
  marks each place where it is.
- **Fails closed.** A PDF pdf-probe can't analyse is not read (the reason
  is given to Claude). If the hook itself fails, it blocks the read.
- **`--deny-on review|flagged`** blocks reading documents at or above that
  verdict instead of handing over their Markdown.
- **`--timeout SECONDS`** (default 120) bounds each scan; a scan that
  takes longer blocks the read.
- **`--spotlight delimit|datamark|off`** chooses how the Markdown marks
  the document's text as data (default `delimit`).
- **`--policy FILE`** applies a policy file, as for `scan` (thresholds,
  allowlists, `hidden_requests`). It is set where the hook is installed;
  nothing in a PDF or a hook payload can change it.

The hook only sees Claude's `Read` tool. A PDF read through a shell
command (`pdftotext`, `cat`) or fetched from the web doesn't pass through
it; the [[MCP server|MCP-Server]] covers agents that should only read
PDFs through pdf-probe.

## Codex and Cursor

Not supported as hooks yet:

- **Codex** has `PreToolUse` hooks in the same format, but it reads files
  through shell commands, which a hook can't recognise reliably.
- **Cursor**'s hook documentation couldn't be verified when this was
  written.

Use the [[MCP server|MCP-Server]] with both: it works with any MCP client.
