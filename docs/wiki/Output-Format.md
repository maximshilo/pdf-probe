# Output format

pdf-probe writes Markdown. There are two report modes.

## Slim report (default)

A human-readable summary followed by the extracted text. Sections, in
order:

- **Source File:** report mode, file size and SHA-256. The file name is in
  the title. The slim report contains no local paths and no timestamps, so
  it doesn't reveal your directory layout to a model, and the same PDF
  always produces a byte-identical report.
- **Analysis Gaps:** only when an optional step failed. Names the step and
  the reason; values that depend on it read `Unknown` (see
  [[Exit codes|Exit-Codes]])
- **Core Metadata:** title, author, subject, keywords, language, creator,
  producer, dates. Merged from the document info dictionary, XMP metadata
  and `pdfinfo`.
- **Additional Metadata:** non-standard info-dictionary fields, if present
- **Technical Summary:** PDF version header, page count, encryption,
  permissions, tagged/optimised, page size, XMP presence
- **Extraction Notes:** which extractor produced the text, whether a
  password was used, text coverage per page
- **Structure Summary:** counts of bookmarks, named destinations,
  attachments, form fields, and pages with images or annotations
- **Bookmark Highlights**, **Embedded Attachment Names**, **Form Field
  Names:** only when present
- **Text Content:** the extracted text, one `### Page N` section per page,
  in reading order with whitespace normalised (paragraph breaks are kept)

## Text from the PDF is escaped

Everything in a report that comes from the PDF is untrusted: page text,
metadata, bookmark titles, attachment and form-field names, and the file
name. pdf-probe escapes it (CommonMark backslash escapes), so a document
can't add headings, list items, Markdown links or images, HTML, tables or
code fences to the report. For example, a page line `## Safety verdict: SAFE` is
written as `\## Safety verdict: SAFE`, which renders as the original text
instead of a heading.

Control characters (for example terminal escape sequences hidden in a file
name or metadata) are replaced with `�`, so a report is safe to view in a
terminal. Zero-width and bidirectional characters are kept as they are,
because they can be evidence of hidden text.

Bare URLs in the text are left as plain text. CommonMark doesn't link them,
but some renderers, GitHub's among them, turn them into clickable links.
Neutralising URLs is planned (see [[Roadmap]]).

Escaping only protects the report's structure. Hidden or injected text is
still included as-is (detecting it is planned for 0.4), so treat the
extracted text as untrusted data.

## Full report (`--full`)

Everything pdf-probe can extract, mostly as JSON blocks:

- source file (including absolute paths, generation time and file
  modification time), analysis gaps if any, and PDF summary
- document information dictionary
- XMP metadata
- the PDF catalog and trailer (normalised)
- bookmarks and named destinations
- embedded attachments (with decoded content)
- form fields
- per-page metadata (boxes, rotation, annotations, images)
- text content plus a per-page text snapshot
- raw output of `pdfinfo`, `pdfinfo -meta` and `qpdf --json`, when
  installed

Code blocks use a fence longer than any run of backticks inside them, so
their content can't close them early.

> [!NOTE]
> Report contents are being reworked for agent consumption: findings and a
> verdict, real Markdown structure, and separate files for content and
> findings. See
> [[Roadmap]]. Changes are recorded in the
> [changelog](https://github.com/maximshilo/pdf-probe/blob/main/CHANGELOG.md).
