# Output format

pdf-probe writes Markdown. There are two report modes.

## Slim report (default)

A human-readable summary followed by the extracted text. Sections, in
order:

- **Source File:** file name, size, SHA-256, paths, timestamps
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
- **Text Content:** the extracted text, one `### Page N` section per page

## Full report (`--full`)

Everything pdf-probe can extract, mostly as JSON blocks:

- source file and PDF summary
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

> [!NOTE]
> Report contents are being reworked for agent consumption: tighter output,
> no local paths, and separate files for content and findings. See
> [[Roadmap]]. Changes are recorded in the
> [changelog](https://github.com/maximshilo/pdf-probe/blob/main/CHANGELOG.md).
