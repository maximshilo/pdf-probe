# Threat model

What pdf-probe protects, from whom, and where its protection ends. The
techniques it checks, and how well, are on the [[Coverage]] page.

## What is at stake

- **The agent's instructions.** Text in a document that the model reads
  as instructions (prompt injection) can make it misreport the document,
  call tools, or change what it does next.
- **The user's data and tools.** An injected instruction can ask the
  agent to send data somewhere, for instance in a link or an image URL,
  or to use a tool on the attacker's behalf.
- **A person's judgement.** Someone who checks the PDF sees one document;
  the model may read another. A review that can't see the difference
  isn't a review.
- **The machine running pdf-probe.** A malformed PDF can target the
  libraries that parse it.

## The attacker

- Controls every byte of the PDF, including malformed structure.
- Knows how pdf-probe works: the code, the rules and the thresholds are
  public.
- Doesn't control pdf-probe, its policy, the machine it runs on or the
  agent's own instructions.

pdf-probe's promise is that the agent gets **what a person would see**.
Text in plain sight is part of that: a document can still argue,
persuade or lie openly, and a person can judge that. Visible text that
addresses an AI is reported (`visible_instruction`), but it stays in the
Markdown.

## Channels

| Channel | Examples | Checked by |
|---|---|---|
| Page text, hidden by how it's drawn | white or faint text, microscopic or squeezed glyphs, invisible render mode, transparency, clipping, covering, hidden layers, off-page text | rendering each page with and without its text, and the text's attributes |
| Text encoding | Unicode tag characters, zero-width and variation-selector messages, bidi overrides, look-alike letters, glyphs that extract as other text | the extracted text and the fonts |
| Side channels | metadata, XMP, annotations, form fields, bookmarks, attachments, alternate descriptions | each channel's text, for hidden flags and wording |
| Active content | JavaScript, launch and remote actions, form submission, XFA, rich media, links | the document's actions (never run) |
| Structure | changes after signing, content no page uses, text one extractor reads and the other doesn't | the file's revisions and objects |

## What pdf-probe guarantees

These hold by design and are tested.

- **Fail closed.** A file pdf-probe can't analyse (damaged, encrypted
  without the right password, over a limit, crashed or timed out) is
  `quarantine`: exit code `3`, no Markdown, never `clean`. A step that
  couldn't run on some pages is an analysis gap, named in the verdict's
  reasons and in the result.
- **Exact removal.** Every passage behind a finding of `low` or above is
  left out of the Markdown (or wrapped in `<hidden>` tags with
  `--hidden mark`), whatever it says. Tests check that no hidden payload
  in the synthetic attack corpus reaches the content.
- **PDF text stays data, in every output.** Whoever reads pdf-probe's
  output (a terminal, an agent, a CI log, a person) can't be attacked
  through it by the document. Everything pdf-probe says about a document
  (the verdict header, finding titles, reasons) is written by pdf-probe,
  never copied from it. Text that does come from the PDF or its file name
  follows a rule for each kind of output:
  - **Terminal:** no escape sequence, control character, bidi control
    or line separator reaches it. With `--show-untrusted-text`, each
    finding's text is shown with every such character as a visible
    escape, and only on a terminal.
  - **Agent Markdown:** Markdown and HTML syntax is escaped, links are
    inert code spans by default, and invisible and control characters
    are removed. The tags pdf-probe writes (`--spotlight`,
    `--hidden mark`) carry an id derived from the file's hash, so a
    document can't forge the end of one.
  - **Agent tools:** the MCP server and the Claude Code hook hand agents
    no hidden text unless the server's operator opts in.
  - **JSON and SARIF:** every control and invisible character is
    escaped; SARIF messages hold only pdf-probe's words.
  - **Reports:** structure is escaped, invisible characters are shown as
    escapes, and each report warns that it quotes the document.
  - **CI log:** the GitHub Action turns workflow commands off while it
    scans.

  `tests/test_output_safety.py` checks every output against a set of
  attack strings (escape sequences, bidi and invisible characters, forged
  pdf-probe markup, workflow commands, Markdown and HTML), by every route
  a document has: page text, metadata, file names and parser messages.
- **Isolation and limits.** Each file is analysed in a separate process
  with a time limit (120 s by default), a size limit (256 MiB), a page
  limit (5,000) and, on Linux, a memory limit (2 GiB). Its answer is
  strict JSON, never unpickled. The
  [container image](Installation#container) adds no network access, a
  read-only filesystem and a non-root user around all of it.
- **Nothing leaves the machine.** pdf-probe makes no network requests and
  never runs the document's scripts.
- **Flattened copies are only pictures.** `pdf-probe flatten` writes each
  page as one image and nothing else (no text, fonts, annotations, forms,
  scripts, attachments or the original's metadata). The writer is
  pdf-probe's own, in the parent process, and it checks every image the
  analysis process sends: a hijacked analysis can change what the
  pictures show, but can't add anything else to the copy.
- **Integrations fail closed too.** The MCP server reads only the
  directories you allow, hands agents no hidden text (no finding's text,
  no `hidden=mark`) unless the person running it starts it with
  `--dangerously-expose-hidden`, and returns an error instead of content
  for a file it can't analyse. The
  Claude Code hook blocks the read when it can't check a PDF.

## What it doesn't guarantee

- **`clean` is not "safe".** It means none of pdf-probe's checks found
  anything. Verdicts are risk levels, not certificates.
- **Adaptive attacks.** Someone who knows the thresholds can make text
  just readable enough to count as visible, or phrase an instruction
  none of the rules recognise. Injection prompts written by people are
  the hard case: on 0.7's sealed holdout every hidden one was reported
  but only a quarter were `flagged`. 0.8's rules were learned from other
  public datasets of human-written prompts and cover the commonest
  phrasings: on 0.7's holdout prompts (post-hoc) half are now `flagged`,
  but on a fresh sealed holdout of injection emails people wrote against
  an email assistant only 37.8% are ([[Evaluation]], [[Comparison]]). Hidden text is reported whatever it says,
  so new wording lowers `flagged` to `review`, not to `clean`; text a
  person can actually read passes as visible. Text placed just past one
  threshold, or near several at once (faint *and* small), is scored for
  legibility and counts as hidden when it is hard to read. Known limits,
  measured on the synthetic corpus's adaptive recipes (see Coverage):
  - text with 60% or more of its height on the page, cut by the edge, can
    pass as visible: its upper part is often still readable;
  - an instruction cut into clauses spread through ordinary visible
    sentences isn't recognised;
  - small or faint text inside a figure, and a short light phrase inside
    a visible line, are lowered to `low` (left out of the Markdown, but
    not `review`) unless they read like an instruction.
- **Text a person sees only as pixels.** Text drawn as vector paths,
  handwriting, what annotations draw, and pages that are pictures are
  marked as not read, and the verdict says the result is incomplete. With
  Tesseract they are read (within a budget) and their wording is checked,
  and with `--ocr on` or `thorough` so are pictures of text on ordinary
  pages (a screenshot in a paper). Otherwise such a picture is neither
  read nor marked:
  the agent doesn't get it, and an instruction in it isn't checked. An "OCR layer" over an unrelated image looks like an ordinary
  scan unless Tesseract is installed (pdf-probe then reads sampled lines
  off the image and compares); fonts that remap glyphs without glyph
  names are caught only with Tesseract, and only when the extracted text
  reads like an instruction.
- **Languages.** The wording rules are measured in English; German,
  Spanish, French, Italian and Portuguese have basic rules (not extended
  in 0.8). In other languages only the hidden-text checks apply: a hidden
  non-English instruction gets `review`, not `flagged`, until language
  packs arrive (planned for 0.10).
- **A compromised analysis process.** A PDF that exploits pdfium or pypdf
  could run code in the analysis process, which has your user's
  permissions (pdf-probe doesn't use an operating-system sandbox), and
  could report a false verdict. pdf-probe reads at most 256 MiB of its
  answer and rejects answers that contradict themselves (a verdict that
  doesn't follow from the findings, findings on pages the document
  doesn't have), but a self-consistent lie gets through. Only Linux
  enforces the memory limit. When that matters, run the
  [container image](Installation#container) with `--network none
  --read-only` and only the PDF's folder mounted (read-only if you can):
  code run by an exploit then has no network, can't change the image's
  files, and sees nothing else of your machine. A false verdict is
  still possible there, and a container is not a VM: a kernel or
  container-runtime bug could let code out.
- **Other ways to the PDF.** pdf-probe can't stop an agent from opening
  the original file another way. The Claude Code hook covers Claude
  Code's Read tool; elsewhere, give the agent the MCP server or the
  Markdown and keep the PDFs out of its reach.
- **Spotlighting is a mitigation.** `--spotlight` marks the document's
  text as data for the model; models may still follow it. The ids make a
  forged tag recognisable, not ignorable.
- **Reports quote attacks.** The `.md`, `.html`, `.json` and `.sarif`
  reports, `--json`, `--hidden mark`/`include` and the MCP server's
  research mode contain the hidden text, labelled as the document's.
  They are for people and for tools you control: an agent given one gets
  the injection along with it.

## Using it well

- Give agents pdf-probe's Markdown, never the PDF. When a person needs
  a document pdf-probe quarantined or flagged, give them a flattened
  copy (`pdf-probe flatten`).
- Act on the verdict: the default `--fail-on flagged` stops the worst;
  `--fail-on review` sends anything unusual to a person.
- Keep the agent's permissions narrow: what it can do is what an
  injection can ask for.
- Report misses with the
  [detection gap form](https://github.com/maximshilo/pdf-probe/issues/new?template=detection_gap.yml),
  and vulnerabilities in pdf-probe itself through the
  [security policy](https://github.com/maximshilo/pdf-probe/blob/main/SECURITY.md).
