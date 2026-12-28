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
