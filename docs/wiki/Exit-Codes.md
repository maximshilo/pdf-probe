# Exit codes

| Code | Meaning |
|------|---------|
| `0` | Success. The report was written and its path printed on stdout. |
| `1` | The PDF couldn't be processed: file not found, not a regular file, wrong or missing password, or an extraction error. A one-line diagnostic is printed on stderr. |
| `2` | Invalid command-line usage (reported by the argument parser). |

> [!NOTE]
> Planned for 0.3: failures to analyse a file will exit with `3`, and `1`
> will mean "findings at or above your chosen threshold", so CI pipelines
> and agents can gate on the result. This page will be updated with that
> release.
