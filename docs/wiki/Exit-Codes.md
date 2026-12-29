# Exit codes

| Code | Meaning |
|------|---------|
| `0` | Success, and the verdict is below your `--fail-on` threshold. |
| `1` | The verdict reached `--fail-on` (by default: `flagged`). The scan itself succeeded and the Markdown was written. |
| `2` | Usage error: invalid arguments, an input path that doesn't exist (or, for `inspect`, is a directory), an invalid policy or rules file, or several inputs that would write the same Markdown file. |
| `3` | The file couldn't be analysed: it's damaged or not a PDF, it's encrypted and the password is missing or wrong, it exceeds a limit (size, pages, time, memory), the analyser crashed, or the Markdown couldn't be written. |

pdf-probe fails closed. On `2` or `3` it prints one line on stderr saying
what went wrong and writes no Markdown, so a pipeline never mistakes a
failed run for a clean document. A file that couldn't be analysed has the
verdict `quarantine` (shown with `--json`), never `clean`. Add `--verbose`
to see a traceback when pdf-probe itself fails unexpectedly.

```console
$ pdf-probe damaged.pdf
pdf-probe: error: could not analyse damaged.pdf: the file is damaged or not a PDF (Failed to load document (PDFium: Data format error).)
$ echo $?
3
```

With several files (or a directory), the exit code is the worst outcome:
`3` if any file couldn't be analysed, otherwise `1` if any reached
`--fail-on`, otherwise `0`.

## Choosing the threshold

`--fail-on` decides when a scan exits with `1`:

| `--fail-on` | Exits `1` for |
|-------------|---------------|
| `flagged` (default) | hidden or out-of-band content that reads like an instruction to an AI |
| `review` | also anything that needs a person to look: hidden text with harmless wording, visible instruction-like text, risky active content |
| `never` | nothing; use the verdict in `--json` instead |

The default can also be set in a [policy file](https://github.com/maximshilo/pdf-probe/blob/main/docs/policy.example.toml)
(`[verdict] fail_on`).

## Analysis gaps

Some checks can fail or be cut short without the whole scan failing: a
side channel pypdf can't read, a page that can't be rendered, the render
time budget running out on a long document. The scan still succeeds, but
the result lists each **analysis gap** (`gaps` in `--json`, and a note on
stderr). Gaps never make a verdict better than it would otherwise be.

A gap, or visible content pdf-probe couldn't read (drawn text,
handwriting, a stamp), makes the verdict **incomplete**
(`clean, incomplete`). That doesn't change the exit code: to act on it,
read `verdict.incomplete` from `--json` (or the GitHub Action's
`incomplete` output).

## Using exit codes in scripts

```bash
pdf-probe "$file" -o "$out"
case $? in
  0) echo "ok" ;;
  1) echo "hold for review: $file" >&2 ;;
  3) echo "quarantine: could not analyse $file" >&2 ;;
  *) exit 2 ;;
esac
```
