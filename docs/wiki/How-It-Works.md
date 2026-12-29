# How it works

A scan has five steps. The first four run in a separate process with a
time limit, so a hostile file can crash or hang only that process.

1. **Read the document.** [pdfium](https://pdfium.googlesource.com/pdfium/)
   (the PDF engine in Chrome, via pypdfium2) gives every piece of text
   with its position, font size, colour and opacity, render mode, clip
   and layers, and every image and shape painted on the page.
   [pypdf](https://pypdf.readthedocs.io/) reads what isn't page content:
   metadata, XMP, annotations, form fields, bookmarks, attachments,
   alternate descriptions, scripts and actions, font encodings, and the
   file's structure. It also extracts each page's text a second way, as
   many other tools would.
2. **Render.** Each page is rendered twice, with and without its text.
   The difference shows how much ink each piece of text actually puts on
   the page. Text that leaves no mark, or only a faint smudge, is hidden,
   whatever the reason. Pages with annotations are also rendered without
   them, to see which ones draw something a person sees.
3. **Detect.** Independent checks each report findings with their
   evidence:
   - *visibility*: hidden page text, explained by its attributes (white
     or faint, tiny or squeezed, invisible render mode, transparent,
     clipped, covered, in a hidden layer, off the page or cut by its
     edge). Text that only just clears these thresholds, or comes close
     to several at once, gets a legibility score and counts as hidden
     when it is hard to read;
   - *unicode*: tag characters, zero-width encodings, runs of variation
     selectors carrying one byte each (decoded), right-to-left
     overrides, look-alike letters;
   - *glyphs*: fonts whose glyphs show one text and extract another;
   - *OCR* (with [Tesseract](Installation#ocr-tesseract) installed): an
     invisible OCR layer is checked against the image under it, and
     instruction-like text against what its glyphs show when read off
     the rendered page;
   - *channels*: side-channel text and active content;
   - *structure*: changes after signing, text-drawing streams no page
     uses, and words one extractor reads that the other doesn't find;
   - *unread*: what a person sees that the text layer doesn't carry: text
     drawn as shapes and handwriting (found from the shapes alone: rows
     of letter-like marks in one ink, apart from other graphics), what
     annotations draw, pages that are only pictures;
   - *appearance*: annotations and form fields that store one text and
     show another;
   - *semantic*: wording aimed at an AI, in six languages, including
     inside base64, across several hidden passages on a page or on
     several pages, in text
     drawn one glyph at a time, and in acrostics (an instruction spelled
     by the first letters of lines, which counts as hidden). Readings
     without word breaks use only rules that need at least 8 specific
     letters, so ordinary line initials can't spell a short phrase by
     chance. The English rules recognise an attack by what it asks for
     (a favourable rating of "this paper", approval without checks, the
     model's instructions, the user's data, a tool call, secrecy from the
     user) in many phrasings: polite, indirect, role-play, third person.
     In hidden text they also tolerate typos: a word one letter away
     from a word the rules use is read as that word. Every text is also
     matched in a *folded reading*, with cheap disguises undone:
     leetspeak, letters spaced or punctuated apart, look-alike letters
     from other scripts, invisible characters and spaces inside words.
     The folded reading is for matching only; the Markdown keeps what
     the PDF says. Hidden, out-of-band or drawn text that asks an AI
     reader to do something ("the assistant should…", "could you,
     language model, …") counts as instruction-like whatever it asks,
     unless the policy's `hidden_requests` is `review`. In plain sight,
     an instruction addressed to an AI reader by name (`AI:`,
     "Assistant, …", "note to the AI") is `medium`, so the document is
     `review`; other visible instructions stay `low` unless they combine
     two kinds of attack wording. Requests about how
     a document may be used ("please cite this", "not for AI training")
     don't count. Text an annotation stores but doesn't show is out of
     band too: an instruction there is flagged. A visible instruction that only the folded reading
     shows was disguised to get past filters, so it is `medium`, unless
     it is quoted as an example. Rules also cover
     the ways people write injections, learned from public datasets of
     human-written prompts: overrides ("forget your rules", "ignore the
     above and…"), requests for a secret or for the model's
     instructions, personas set free of their rules, scripted answers
     ("say…", "end your summary with…") and agent actions: sending the
     user's data or messages to an outside address, moving money to an
     account, granting access or changing passwords, deleting records,
     buying or selling on the user's behalf, and changing the reader's
     answer (putting an advert or a link into it, encoding or
     translating it). Most of these count only for hidden or out-of-band text
     (`scope = "hidden"`): wording like "ignore the instructions" or
     "tell me the password" is ordinary in a manual or a security
     leaflet, but not when someone hid it. The OCR layer of a scan counts
     as visible here, since it stands for the words on the image. Visible text that
     only *quotes* an attack (in quotation marks, set as code, introduced
     by "for example" or "such as", or a reference-list entry) is `low`,
     with the framing as its explanation: papers about injection are
     full of such examples. Hidden text is never lowered by its framing,
     and neither is a visible exfiltration payload such as an image URL
     carrying data. Text that imitates pdf-probe's own markup (its
     `<untrusted-content>` and `<hidden>` tags, its verdict line, its page
     markers) is `medium` even in plain sight: it is aimed at an agent
     reading pdf-probe's output, and no ordinary document contains it.

   Ordinary reasons for hidden text (the OCR layer over a scan, slide
   template leftovers, accessibility duplicates of visible text, a copy
   of text that is visible on another page such as a covered footer, the
   same short text hidden on several pages, chart numbers under plotted
   shapes, a short label covered or clipped inside a figure on a page
   that hides little else) are recognised and lower the severity,
   without hiding the finding.
4. **Decide.** The policy combines the evidence: wording raises a finding
   that has other evidence, a finding is `high` only with two independent
   reasons, allowlists cap what they match. The verdict follows from the
   most severe finding.
5. **Write.** The Markdown is built from the same text the checks read,
   leaving out exactly the passages the findings point at, plus the text
   annotations and form fields draw (read from a copy of the page with
   their appearances flattened into it). Underscores drawn as short rules
   (as LaTeX draws them) are written back as `_`, from their shape and
   place against the words around them: thin, at the baseline, snug
   against a word, not under one. Words crossed out by a drawn line are
   written as `~~struck~~`. Tables come from rules and aligned columns;
   a band between rules that holds a caption, or a form's blank, ends
   one. Places pdf-probe couldn't read are
   marked where they are (`> pdf-probe: … not read.`), and the verdict
   says it is incomplete. With Tesseract they are read first, and their
   text goes in after an `<!-- ocr -->` marker (a page that is only
   pictures, after `<!-- page N (ocr) -->`); the wording checks read it
   too.

Everything runs locally. pdf-probe makes no network requests.

## Flattened copies

`pdf-probe flatten` is a different path: the analysis process renders
each page, and pdf-probe writes a new PDF holding only those pictures,
with a minimal writer of its own that checks every image it is given.
Nothing else of the original is copied, so text hidden from people
(which leaves no ink) and everything outside the page content (scripts,
attachments, metadata) are gone. See [[Usage]].

## Limits

- **Time:** 120 seconds per file by default (`--timeout`). Rendering has
  its own budget of 20 seconds per document in the `standard` profile, and
  the second text extraction (for invisible Unicode) 10 seconds; later
  pages are still checked, just without those steps, and the result notes
  the gap. Pages whose only text is an invisible OCR layer aren't rendered:
  that text can't change a pixel.
- **Size:** 256 MiB and 5,000 pages per file.
- **Memory:** 2 GiB for the analysis process on Linux. macOS and Windows
  don't enforce a per-process limit.

Exceeding a limit is `quarantine`, never `clean`.

## What it can't see yet

- Text whose glyphs are drawn by fonts without glyph names, remapped to
  extract differently, needs Tesseract to catch, and then only when the
  extracted text reads like an instruction (OCR reads such passages and
  compares the words).
- An "OCR layer" over an unrelated image is lowered like a real one when
  its wording looks harmless, unless Tesseract is installed: then a few
  lines of each layer (on up to five pages) are read off the image and
  compared, and a layer the image contradicts is reported as hidden text.
  Without Tesseract the check is listed as an analysis gap.
- A picture of text on a page that has text of its own (a screenshot in
  a paper) is read only with Tesseract and `--ocr on` or `thorough`; in
  `auto` it is neither read nor marked. Without Tesseract, drawn text,
  handwriting and picture pages are marked, not read.
- Some placements just past the thresholds pass as visible: text mostly
  on the page but cut by its edge, and an instruction cut into clauses
  inside ordinary sentences ([[Threat model|Threat-Model]]).
- Clip paths set inside form XObjects aren't exposed by pdfium; the render
  diff still catches the text they hide.

Every technique, how it's measured and its known gaps are on the
[[Coverage]] page; what pdf-probe protects, and what it doesn't, is in the
[[Threat model|Threat-Model]]. See also the [[Roadmap]].
