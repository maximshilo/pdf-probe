# Exit codes

| Code | Meaning |
|------|---------|
| `0` | Success. The report was written and its path printed on stdout. |
| `1` | Reserved for "findings at or above your chosen threshold" (planned for 0.4). pdf-probe doesn't use it yet. |
| `2` | Usage error: invalid arguments (reported by the argument parser), or the input path doesn't exist or isn't a file. |
| `3` | The file couldn't be analysed: it's damaged or not a PDF, it's encrypted and the password is missing or wrong, a required step failed, or the report couldn't be written. |

pdf-probe fails closed. When it exits with `2` or `3`, it prints one line on
stderr saying what went wrong and writes no report, so a pipeline never
mistakes a failed run for a clean document. Add `--verbose` to see the full
traceback.

```console
$ pdf-probe damaged.pdf
pdf-probe: error: could not analyse damaged.pdf: the file is damaged or not a PDF (PdfStreamError: Stream has ended unexpectedly) (run with --verbose for details)
$ echo $?
3
```

## Analysis gaps

Some steps only enrich the report: metadata, outline, attachments and form
fields, page inspection, and the external tools. If one of them fails, the
run still succeeds (exit `0`), but the report starts with an
**Analysis Gaps** section naming each failed step and why. Values that
depend on a failed step read `Unknown` rather than looking empty, and the
final log line counts the failed steps.

## Using exit codes in scripts

```bash
pdf-probe "$file" -o "$out" || {
  status=$?
  [ "$status" -eq 3 ] && echo "quarantine: could not analyse $file" >&2
  exit "$status"
}
```
