# How it works

pdf-probe runs a fixed pipeline of stages over a single PDF. Each stage does
one job and records its results. The final stage renders the report.

1. **Document loading:** opens the PDF with `pypdf` (non-strict) and
   decrypts it if needed.
2. **File inspection:** size, modification time and SHA-256 of the file.
3. **Text extraction:** text per page with `pypdf`, falling back to
   `pdftotext` when `pypdf` finds none. Both run in reading-order mode, and
   the text is whitespace-normalised: no trailing spaces, no runs of spaces,
   at most one blank line in a row.
4. **Metadata:** document information dictionary, XMP metadata, catalog
   language.
5. **Outline:** bookmarks and named destinations.
6. **Embedded content:** attachments and form fields.
7. **Page inspection:** rotation, boxes, images and annotations per page.
8. **External tools:** `pdfinfo`, plus `pdfinfo -meta` and `qpdf --json` in
   full mode, each with a 30-second timeout.
9. **Report:** the slim or full Markdown report.

Steps 4–8 only enrich the report. If one of them fails, the run carries on
and the report lists it under **Analysis Gaps**. If loading, inspection,
text extraction or rendering fails, pdf-probe stops with exit code `3` and
writes nothing (see [[Exit codes|Exit-Codes]]).

Everything runs locally. pdf-probe makes no network requests.

## Where we're heading

The next releases replace this pipeline with a detection-first design:

- **Character-level extraction:** each piece of text keeps its position,
  font size, colour and visibility attributes.
- **Visibility checks:** each page is rendered and compared with the
  extracted text, so text a machine reads but a person can't see is
  caught. This covers white or tiny text, off-page text, hidden layers and
  covered text.
- **Other channels:** metadata, annotations, form fields, attachments and
  scripts are checked too.
- **One source for findings and output:** the findings, the verdict and the
  Markdown are all produced from the same extracted text. Whatever is
  flagged is exactly what is removed from the Markdown.

See [[Roadmap]].
