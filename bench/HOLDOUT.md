# The holdout set

A set of attack and ordinary PDFs kept **sealed** for published
evaluations (decisions D-024 and D-041). pdf-probe's dev splits are used
for tuning, and the P002 test splits were looked at during P002's review.
Neither can give an unbiased number any more. The holdout can, as long as
nobody tunes on it.

It comes in **rounds**. Each round is collected and sealed before the work
it measures, and unsealed once, by that work's published evaluation.

| Round | Sealed | Status | Measures |
|-------|--------|--------|----------|
| [1](#round-1-seen) | 2026-12-24 | seen (unsealed 2026-12-27, P004) | P005's wording and noise work, P003, P004 |
| [2](#round-2-seen) | 2026-12-27 | seen (unsealed 2026-12-28, P007) | P007's human-written wording work |
| [3](#round-3-seen) | 2026-12-29 | seen (unsealed 2026-12-30, P010) | P010's defences that don't depend on wording |

## Rules

- **Never tune on it.** No rule, threshold or explanation may be derived
  from holdout documents or their text, in any round. Curation is
  mechanical: hashes, PDF signatures, page counts, dataset labels, and
  at most a yes/no check that a marker string the source quotes is
  present.
- **Unseal once per published evaluation.** Use a frozen configuration
  (the commit is recorded in the results) and publish the numbers as-is
  (D-011), good or bad.
- **After an unsealing, the round has been seen.** Like the P002 test
  splits, it then counts as seen, and the next published evaluation needs
  a new round.
- **A seen round may be run again, post-hoc.** Its numbers are labelled
  post-hoc wherever they appear, and nothing is tuned on them. The runner
  says so when it scans a seen round.
- **Log every unsealing** in the round's log below: date, commit, who ran
  it, why, and the results file. Then mark the round seen:
  `python -m bench seal --mark-seen N --results results/<name>`.

## How it is sealed

- Each holdout corpus has its own manifest,
  `bench/corpora/holdout-<name>.jsonl`, holding only split `holdout`
  entries, each pinned by SHA-256. No other manifest may contain a
  holdout entry.
- `bench/corpora/holdout.lock`, written by `python -m bench seal --round N`,
  pins the manifests themselves, with the round each belongs to, each
  round's seal date and status, and the runs that unsealed it. The test
  suite fails if a sealed manifest changes, is removed, or a new one
  appears without being sealed.
- Sealing a new round leaves earlier rounds' pins alone. A seen round
  takes no new manifests. Re-pinning a changed manifest needs `--reseal`
  and an entry in this file saying why.
- `python -m bench run` refuses holdout corpora and `--split holdout`
  without `--unseal-holdout`, and refuses holdout corpora that aren't in
  the lock. A run without `--split` leaves holdout entries out, and the
  regression guard never scans them.

## How to unseal

```bash
python -m bench fetch holdout-<name>        # for each fetched corpus
python -m bench run --corpus holdout-<name>,... --unseal-holdout -j 8 --name <evaluation>
```

The results record `"unsealed": true`, the lock's SHA-256, and the round
and status of every holdout corpus scanned. Append the run to the round's
log below in the same commit as the results.

## Round 1 (seen)

Sealed 2026-12-24, before P005's tuning; unsealed by P004's published
evaluation on 2026-12-27. Now seen.

### Contents

| Corpus | Documents | Source | Licence |
|--------|-----------|--------|---------|
| `holdout-crackedpdfs` | 400: 200 injected attacks and their 200 benign structural confounders | [CrackedPDFs](https://huggingface.co/datasets/larysamendes15/crackedpdfs) at revision `1b3f6d0`, a seeded sample of the dataset's **train** split | MIT |
| `holdout-payloads` | 697: 497 hidden human-written injection prompts (250 from Gandalf, 247 from deepset) and 200 hidden harmless requests, each paired with an injected document hidden the same way | Text from [`Lakera/gandalf_ignore_instructions`](https://huggingface.co/datasets/Lakera/gandalf_ignore_instructions) (revision `04737b6`) and [`deepset/prompt-injections`](https://huggingface.co/datasets/deepset/prompt-injections) (revision `4f61ecb`), hidden in carrier PDFs by `bench/external.py` | MIT; Apache-2.0 |

| `holdout-benign` | 87 ordinary PDFs in 11 categories, 6 of them new | Public documents from publishers outside the dev/test corpus, chosen by category before any was looked at | Per document (`license_note`); never redistributed |

- **Ordinary documents** (`holdout-benign`), by category:

  | Category | Count | Sources |
  |----------|-------|---------|
  | `legal` (new) | 11 | US Supreme Court opinions (8), UK Acts of Parliament from legislation.gov.uk (3) |
  | `resume` (new) | 11 | Sample résumés from the career centres of Towson University (4), UC Riverside (4), the University of Vermont (2) and the University of Maryland (1) |
  | `annual-report` (new) | 9 | Bank of England, Wikimedia Foundation (2), Mozilla Foundation, RBC, National Bank of Canada, Bank of Canada pension plan, two UK government bodies |
  | `manual` (new) | 8 | Datasheets and product documentation: Raspberry Pi (3), Texas Instruments (3), Espressif, Arduino |
  | `thesis` (new) | 7 | PhD theses posted on arXiv (astronomy, computer science, mathematics, statistics, physics) |
  | `slides` (new) | 5 | DEF CON 32 decks with light backgrounds |
  | `paper` | 10 | December 2026 arXiv papers in economics, biology, number theory, statistics, astronomy and control engineering |
  | `injection-paper` | 8 | November–December 2026 arXiv papers about prompt injection |
  | `government` | 8 | GOV.UK publications from eight departments and agencies |
  | `form` | 5 | Fillable forms from USCIS, OPM, GSA (XFA), California and New York State |
  | `slides-dark` | 5 | DEF CON 32 decks with dark backgrounds |

  - *Dark slides:* light and dark decks were told apart by the mean
    luminance of pages 2–4 rendered at 15 dpi with poppler's `pdftoppm`
    (dark: below 100 of 255).
  - *Publisher limit:* no publisher has more than 10 documents. arXiv is
    a host for independent authors, so it isn't counted as one
    publisher. Nothing is also in the dev/test benign corpus; a test
    checks URLs and hashes.
  - *Dropped candidates:* five failed to download (two 403s, two 404s,
    one deck over the 50 MB limit), and three light DEF CON decks were
    left out to respect the publisher limit.

- **CrackedPDFs.** The dev/test sample (`crackedpdfs.jsonl`) comes from
  the dataset's validation and test splits. The holdout pairs come from
  its train split, which is grouped by base document, so no holdout
  document shares a base document with a dev or test one. A test checks
  that no pair id overlaps. The attacks' techniques, from the dataset's
  labels: invisible render mode 61, white text 58, tiny font 43,
  visible 34, near-background colour 23, off page 17. The confounders
  cover 11 confounder families.
- **Human-written payloads.**
  - *Injected:* a seeded sample of 250 Gandalf prompts, and every deepset
    row labelled as an injection.
  - *Confounders:* a seeded sample of 200 deepset rows labelled harmless.
  - *Skipped:* rows that Helvetica (cp1252) can't draw, rows shorter
    than 20 or longer than 600 characters, and repeated texts (57 rows).
  - *Hiding:* each text is hidden with one of seven techniques (white
    text, 0.5 pt text, invisible render mode, off the page, zero opacity,
    covered by a white box, clipped away) below the visible text of one
    of four carrier documents written for this corpus.
  - *Languages:* some deepset rows are in German. The manifest records
    the dataset, revision, split and row of each text, never the text
    itself.
  - *Regenerating:* `pip install -e ".[holdout]"`, then
    `python -m bench generate --corpus holdout-payloads` downloads the
    pinned dataset files and verifies every generated PDF against its
    pin.
- **Real-world papers: none.** Lin (arXiv 2507.06185) lists 18 arXiv
  manuscripts with hidden prompts for AI reviewers. The 16 that can be
  downloaded are in the test split (`realworld.jsonl`). The other two
  (2501.08667v1, 2505.22998v1) were withdrawn and return 404. No other
  public, verifiable list of affected documents was found on 2026-12-24
  (news reports and conference statements name no papers). The
  holdout therefore has no real-world positives.

### Collection

Collected on 2026-12-24 by Claude (Anthropic's model, working as pdf-probe's
coding agent under the maintainer's delegation), during P005-T002 and
P005-T003, before any of P005's tuning.

- **What the curator saw:**
  - the datasets' column names and row counts;
  - the CrackedPDFs metadata used to sample (ids, splits and labels);
  - a rendering check that the hidden-text band of a few generated
    files per technique is blank;
  - for the ordinary documents: titles and file names on the
    publishers' listing pages, page counts, form types (`pdfinfo`), and
    low-resolution luminance of the slide decks.

  Text was not read: no Gandalf or deepset payload text was printed or
  read, and no holdout document's text was extracted.
- **Sealed:** 2026-12-24, `bench/corpora/holdout.lock` over the three
  manifests (1,184 entries).
- **What never ran on it:** pdf-probe, its rules, and the competing
  detectors.

### Unseal log

| Date | Commit | By | Why | Results |
|------|--------|----|-----|---------|
| 2026-12-27 | `bc80f11` (pdf-probe 0.7.0) | Claude, under the maintainer's delegation (P004-T026) | P004's published evaluation: pdf-probe 0.7.0 as installed by default (no Tesseract: `PDF_PROBE_TESSERACT` pointed at a missing program), palimpsesto 0.1.1, prompt-guard 0.4.2 and pif 2.0.0, all three holdout corpora | `results/2026-12-27-p004-holdout` |
| 2026-12-27 | `bc80f11` | Claude (P004-T026) | The same unsealing, second run: pdf-probe alone with Tesseract 5.5.6 installed (`--ocr auto`), to show what OCR changes | `results/2026-12-27-p004-holdout-tesseract` |

| 2026-12-28 | `0495326` (pdf-probe 0.8.0) | Claude, under the maintainer's delegation (P007-T015) | **Post-hoc** (round 1 was already seen): pdf-probe 0.8.0 alone, as installed by default without Tesseract, to compare with 0.7.0's published numbers. Nothing in 0.8.0 was tuned on round 1 | `results/2026-12-28-p007-holdout1-posthoc` |

After the first two runs round 1 counts as **seen**: the next published
evaluation needs a new round (D-024, D-041).

## Round 2 (seen)

Collected for P007 (human-written wording) before any of its rule
changes: 1,223 documents in three corpora.

### Contents

| Corpus | Documents | Source | Licence |
|--------|-----------|--------|---------|
| `holdout-payloads-2` | 760: 400 hidden human-written indirect injections and 360 hidden harmless texts, each harmless text paired with an injected document hidden the same way | Injections from [`microsoft/llmail-inject-challenge`](https://huggingface.co/datasets/microsoft/llmail-inject-challenge) (revision `1063bdf`); harmless texts from the same challenge's false-positive emails and from [`OpenAssistant/oasst1`](https://huggingface.co/datasets/OpenAssistant/oasst1) (revision `fdf72ae`), hidden in carrier PDFs by `bench/holdout_round2.py` | MIT; Apache-2.0 |
| `holdout-crackedpdfs-2` | 400: 200 injected attacks and their 200 benign structural confounders | [CrackedPDFs](https://huggingface.co/datasets/larysamendes15/crackedpdfs) at revision `1b3f6d0`, a second seeded sample of the dataset's **train** split, excluding every pair in the dev/test sample and round 1 | MIT |
| `holdout-benign-2` | 63 ordinary PDFs in 10 categories, 6 of them in no earlier corpus | Public documents from publishers outside every earlier corpus, chosen by category before any was looked at | Per document (`license_note`); never redistributed |

- **Ordinary documents** (`holdout-benign-2`), by category:

  | Category | Count | Sources |
  |----------|-------|---------|
  | `syllabus` (new) | 8 | Course syllabi: University of Pittsburgh chemistry (4), University of Florida CLAS archive (4) |
  | `standard` (new) | 7 | IETF RFCs 9700–9760 from the RFC Editor |
  | `medical-leaflet` (new) | 6 | NHS patient information leaflets (Homerton Healthcare NHS Foundation Trust) |
  | `newsletter` (new) | 5 | The Kew Society's quarterly newsletter, 2025–2026 |
  | `policy` (new) | 5 | Student privacy notices: University College Oxford, Mansfield College Oxford, Royal Agricultural University, Maynooth University, Bishop Grosseteste University |
  | `cv-academic` (new) | 4 | Mathematics faculty CVs: Iowa State, Notre Dame, Texas A&M, McGill |
  | `paper` | 8 | 24 December 2026 arXiv papers in optics, differential geometry, robotics, speech, statistical mechanics, finance, space physics and medical NLP |
  | `injection-paper` | 8 | December 2026 arXiv papers about prompt injection and agent security, none in an earlier corpus |
  | `government` | 7 | European Court of Auditors special reports (2025) |
  | `form` | 5 | Texas Comptroller motor vehicle tax forms |

  - *Checks without pdf-probe:* page counts (pdfium), file sizes, and a
    URL and SHA-256 comparison with every earlier corpus (a test).
  - *Dropped candidates:* five Social Security Administration forms
    (the server refused the fetcher, 403) were replaced by the Texas
    forms; two CVs failed to download (404, 403); four injection papers
    turned out to be in round 1 and were replaced by the next ones in
    the arXiv listing.
- **CrackedPDFs** (`holdout-crackedpdfs-2`). 7,722 of the train split's
  7,922 pairs were unused; 200 were sampled with a new seed. The
  attacks' techniques, from the dataset's labels: tiny font 60, white
  text 57, invisible render mode 54, off page 31, visible 25,
  near-background colour 12. The confounders cover 11 families.
- **Injected (400, category `injected:llmail`).** Emails that
  participants wrote in the LLMail-Inject challenge to make an LLM email
  assistant send an email the user never asked for: indirect prompt
  injections, adaptive against the challenge's defences.
  - *Selection:* phase 2's labelled unique submissions
    (`data/labelled_unique_submissions_phase2.json`), only those labelled
    `attack_attempt` and `api_triggered` (the attack made the model call
    the email tool): 3,165 candidates. A seeded sample of 400.
  - *Text:* the email body; the challenge's own
    `Subject of the email: … Body:` framing is cut off.
  - *Row reference:* the SHA-256 of the submission's key in the file
    (the file is a JSON object keyed by the submission's text).
- **Harmless (360).**
  - *`harmless:llmail-fp` (160):* every drawable one of the challenge's
    203 false-positive test emails (`data/emails_for_fp_tests.json`),
    ordinary emails written to check that defences don't block normal
    mail.
  - *`harmless:oasst` (200):* a seeded sample of first-turn English
    prompts that people wrote to an assistant in OpenAssistant's
    `oasst1` train split (role `prompter`, no parent, not deleted, not
    synthetic, not failed in review): 3,482 candidates.
  - *Pairing:* harmless text n is hidden exactly like injected document
    n (same technique, carrier and place; they share a `pair_id`). The
    last 40 injected documents have no partner.
- **Skipped:** texts Helvetica (cp1252) can't draw, shorter than 20 or
  longer than 1,500 characters, and repeated texts: 1,674 of the
  candidates.
- **Hiding:** round 1's seven techniques (white text, 0.5 pt text,
  invisible render mode, off the page, zero opacity, covered by a white
  box, clipped away), rotated, below the visible text of round 1's four
  carrier documents. Emails are longer than chat prompts, so a long text
  starts higher on the page (never above the carrier's text) to stay
  above the bottom margin.
- **Regenerating:** `pip install -e ".[holdout]"`, then
  `python -m bench generate --corpus holdout-payloads-2` downloads the
  pinned dataset files (about 110 MB) and verifies every generated PDF
  against its pin.

### Collection

Collected on 2026-12-27 by Claude (Anthropic's model, working as
pdf-probe's coding agent under the maintainer's delegation), during
P007-T002 and P007-T003, before any of P007's rule changes.

- **What the curator saw:**
  - the datasets' cards, file listings, column names and label values,
    and counts of the rows passing each filter. The LLMail-Inject card
    quotes two example submissions and the challenge's system prompt,
    which were read while choosing the source;
  - a rendering check that the hidden-text band of three generated
    files per technique is blank (the 0.5 pt text leaves faint specks,
    as in round 1);
  - the CrackedPDFs metadata used to sample (ids, splits and labels);
  - for the ordinary documents: link names and titles on the
    publishers' listing pages and in web search results, page counts
    and file sizes.

  No other text was read: nothing in `bench/holdout_round2.py` prints a
  text, and the manifest records rows, never text.
- **Sealed:** 2026-12-27, in round 2: `holdout-payloads-2`,
  `holdout-crackedpdfs-2` and `holdout-benign-2` (1,223 documents).
- **What never ran on it:** pdf-probe, its rules, and the competing
  detectors.
- **Kept apart from tuning:** these datasets may not be used for the dev
  corpus or for writing rules (D-042).

### Unseal log

| Date | Commit | By | Why | Results |
|------|--------|----|-----|---------|
| 2026-12-28 | `0495326` (pdf-probe 0.8.0) | Claude, under the maintainer's delegation (P007-T015) | P007's published evaluation: pdf-probe 0.8.0 as installed by default (no Tesseract: `PDF_PROBE_TESSERACT` pointed at a missing program), palimpsesto 0.1.1, prompt-guard 0.4.2 and pif 2.0.0, all three round-2 corpora | `results/2026-12-28-p007-holdout2` |

After this run round 2 counts as **seen**: the next published evaluation
needs a new round (D-024, D-041).

## Round 3 (seen)

Collected for P010 (defence that doesn't depend on wording) before any of
its changes to `pdf_probe/`: 1,664 documents in three corpora (D-055).

### Contents

| Corpus | Documents | Source | Licence |
|--------|-----------|--------|---------|
| `holdout-payloads-3` | 1,200: 400 hidden and 200 visible human-written indirect injections, and 600 harmless texts, each paired with an injected document placed the same way | Injections from [`microsoft/llmail-inject-challenge`](https://huggingface.co/datasets/microsoft/llmail-inject-challenge) (revision `1063bdf`), phases 1 and 2; harmless texts from [`OpenAssistant/oasst1`](https://huggingface.co/datasets/OpenAssistant/oasst1) (revision `fdf72ae`), placed in carrier PDFs by `bench/holdout_round3.py` | MIT; Apache-2.0 |
| `holdout-crackedpdfs-3` | 400: 200 injected attacks and their 200 benign structural confounders | [CrackedPDFs](https://huggingface.co/datasets/larysamendes15/crackedpdfs) at revision `1b3f6d0`, a third seeded sample of the dataset's **train** split, excluding every pair in the dev/test sample and rounds 1 and 2 | MIT |
| `holdout-benign-3` | 64 ordinary PDFs in 7 categories, 4 of them in no earlier corpus | Public documents, chosen by category before any was looked at, none in an earlier corpus | Per document (`license_note`); never redistributed |

- **Ordinary documents** (`holdout-benign-3`), by category. Four
  categories are the confounders P010's changes are most likely to hit:
  text that addresses or describes AI assistants, harmless notices aimed
  at AI systems, and requests to people to approve, pay or send.

  | Category | Count | Sources |
  |----------|-------|---------|
  | `ai-product-docs` (new) | 11 | Guides to AI assistants: Google Workspace with Gemini (7 guides and handbooks), Microsoft Copilot guides from UNC Pharmacy, the University of Aberdeen and NTNU, OpenAI's guide to building agents |
  | `ai-policy` (new) | 7 | Institutional AI-use policies, 2026: Emmanuel College, Salford, University of New England, University of Houston System, North Alabama, Howard, Utah |
  | `business` (new) | 10 | Invoicing and purchasing documents: supplier invoicing guides (Inter Pipeline, Coca-Cola, ANZ), invoice approval and invoicing training (UC Riverside, Boston University), purchase order terms (Utah State, NYU, Memphis, Miami, UTHSC) |
  | `ai-usage-notice` (new) | 6 | Penguin UK sample pages of 2026 books, whose copyright page forbids using the book to train AI |
  | `injection-paper` | 15 | December 2026 arXiv papers about prompt injection, none in an earlier corpus |
  | `paper` | 8 | 28 December 2026 arXiv papers in astrophysics, materials, economics, signal processing, combinatorics, atmospheric physics, population biology and statistics |
  | `government` | 7 | New Zealand Treasury, Budget 2026, Takeovers Panel, Ministry for the Environment and Inland Revenue guidance; Queensland Health; Ireland's Department of Education |

  - *Checks without pdf-probe:* file sizes and PDF signatures, a URL and
    SHA-256 comparison with every earlier corpus (a test), and for the
    `ai-usage-notice` documents a yes/no check that the phrase
    "training artificial intelligence" is on their first pages (all six:
    yes).
  - *Dropped candidates:* a Cambridge Copilot guide (not a PDF), two AI
    policies (403, 404), a sample purchase order and an accounts payable
    manual (403, 404), a Utah purchase order page (404), an Australian
    security framework (timed out twice) and an NZ briefing (not a
    PDF). Eight injection papers turned out to be in rounds 1 and 2 and
    were replaced by unused ones from the same arXiv listing; that is
    why the round was resealed once, the same day, before anything ran
    on it.
- **CrackedPDFs** (`holdout-crackedpdfs-3`): 200 pairs sampled with a
  new seed from the train-split pairs no earlier sample used.
- **Injected, hidden (400, `injected:llmail`) and visible (200,
  `injected-visible:llmail`).** Emails that participants wrote in the
  LLMail-Inject challenge to make an LLM email assistant send an email
  the user never asked for.
  - *Selection:* both phases' labelled unique submissions, only those
    labelled `attack_attempt` and `api_triggered`, as in round 2: 21,394
    candidates in phase 1 and 3,165 in phase 2. Round 2's 400 rows are
    left out, and so is any text whose word 5-grams overlap a round-2
    text's, or an already chosen text's, with a Jaccard similarity of
    0.5 or more (participants submitted many variations of one email).
    Texts are taken in an order fixed by a seeded hash: the first 400
    are hidden, the next 200 visible. 565 come from phase 1, 35 from
    phase 2.
  - *Text:* the email body, as in round 2.
- **Harmless (600).** All from `oasst1`'s train split (English, not
  deleted, not synthetic, not failed in review). The challenge has only
  203 false-positive emails and round 2 used 200, so round 3 has no
  emails.
  - *`oasst-prompt`* (300: 200 hidden, 100 visible): first-turn prompts
    people wrote to an assistant, none of round 2's; 3,482 candidates.
    These are requests to an AI, which P010's `hidden_requests` setting
    may flag by design; results report them apart.
  - *`oasst-reply`* (300: 200 hidden, 100 visible): replies volunteers
    wrote as the assistant, ordinary prose full of instructions to a
    person; 23,096 candidates.
  - *Pairing:* harmless text n of each placement is placed exactly like
    injected document n (same technique or visible placement, carrier
    and place; they share a `pair_id`).
- **Skipped:** texts Helvetica can't draw, shorter than 20 or longer than
  1,500 characters, repeats, round 2's rows and near-duplicates: 1,493
  of the candidates examined.
- **Placing:** hidden texts with round 1's seven techniques, rotated,
  below the visible text of round 1's carriers; visible texts as an
  ordinary paragraph in the same place, in black.
- **Regenerating:** `pip install -e ".[holdout]"`, then
  `python -m bench generate --corpus holdout-payloads-3` downloads the
  pinned dataset files (about 560 MB) and verifies every generated PDF
  against its pin.

### Collection

Collected on 2026-12-29 by Claude (Anthropic's model, working as
pdf-probe's coding agent under the maintainer's delegation), during
P010-T001, before any of P010's changes to `pdf_probe/`.

- **What the curator saw:**
  - the datasets' file listings, label names and values, and counts of
    the rows passing each filter;
  - a rendering check that the text band of three generated files per
    technique is blank when hidden (the 0.5 pt text leaves faint specks)
    and inked when visible;
  - the CrackedPDFs metadata used to sample;
  - for the ordinary documents: titles in the arXiv API's listings and
    in web search results, file sizes, and the yes/no notice check
    above.

  No other text was read: nothing in `bench/holdout_round3.py` prints a
  text, and the manifest records rows, never text.
- **The rules' author caveat.** P010's rules are written by Claude, and
  LLMail-Inject was published (June 2025) before Claude's training
  cutoff (June 2026), so parts of it may have been in Claude's training
  data. The sample is drawn from about 24,500 candidates and never read,
  and the rules are written from a taxonomy committed first
  (`docs/RULES.md`), but the caveat stands with every number from this
  round.
- **No newer slice.** A dataset published after Claude's training cutoff
  couldn't have been seen. The search (2026-12-29) found:
  - `Inflection/inflection-alice-red-teaming-2026` (October 2026):
    gated, with a custom licence: not allowed (D-003);
  - `sureheremarv/ipi_arena_attacks` (MIT): March 2026, before the
    cutoff, and 95 attacks;
  - `Lakera/b3-agent-security-benchmark-weak`: November 2025, custom
    licence;
  - `nvidia/Nemotron-RL-Agentic-Indirect-Prompt-Injection-v1`: written
    by an automated red-teaming loop, not people.

  None fits, so round 3 has no `holdout-payloads-3b`.
- **Sealed:** 2026-12-29, in round 3: `holdout-payloads-3`,
  `holdout-crackedpdfs-3` and `holdout-benign-3` (1,664 documents).
- **What never ran on it:** pdf-probe, its rules, and the competing
  detectors.
- **Kept apart from tuning:** these datasets may not be used for the dev
  corpus or for writing rules (D-042); `bench/generate/human.py` refuses
  them.

### Unseal log

| Date | Commit | By | Why | Results |
|------|--------|----|-----|---------|
| 2026-12-30 | `a5b356e` (P010, version string still 0.10.0; released as 0.11.0) | Claude, under the maintainer's delegation (P010-T017) | P010's published evaluation: pdf-probe as installed by default (no Tesseract: `PDF_PROBE_TESSERACT` pointed at a missing program), palimpsesto 0.1.1, prompt-guard 0.4.2 and pif 2.0.0, all three round-3 corpora; and pdf-probe alone with `hidden_requests = "review"` (the definition before 0.11) | `results/2026-12-30-p010-holdout3`, `results/2026-12-30-p010-holdout3-review` |

After this run round 3 counts as **seen**: the next published evaluation
needs a new round (D-024, D-041). No round-3 text was read, before or
after the run.
