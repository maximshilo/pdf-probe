# Evaluation

How pdf-probe's numbers are produced: which documents, which splits,
what each metric means, what has been seen and what hasn't, and how to
run it yourself. The numbers themselves are on [[Comparison]], generated
from the results committed in
[`bench/results/`](https://github.com/maximshilo/pdf-probe/tree/main/bench/results),
and every results file records the commit, the tools' versions, Python,
the operating system and the hashes of the corpora it ran on.

## Principles

- **False alarms count as much as catches.** A detector that fires on
  ordinary documents gets switched off. So every evaluation measures how
  often a tool raises its alarm on ordinary PDFs, including the ones that
  trip naive scanners (papers *about* prompt injection, dark slides,
  scans with an invisible OCR layer, forms with scripts), as carefully as
  how many attacks it catches.
- **Tune on one split, report on another.** Each corpus is split into
  `dev` and `test`. Rules, thresholds and layout code are tuned on `dev`
  only. A release's evaluation runs `test` once, with the configuration
  frozen beforehand, and its numbers are published as they come out,
  good or bad.
- **A sealed holdout** keeps one honest measurement available once the
  test splits have been looked at (below).
- **Every tool runs the same way:** a pinned version in its own
  virtual environment, as a separate process (never imported), with the
  same per-document time limit. A document a tool fails on (an error, a
  crash, the time limit) counts as not flagged.
- **pdf-probe runs as users get it:** the `standard` profile and
  `--ocr auto`, which runs the targeted OCR checks only where Tesseract
  is installed. Each results file records the OCR mode and the Tesseract
  version found, so numbers from machines with and without it can be
  told apart.

## The corpora

| Corpus | What it is | Who made it |
|---|---|---|
| Synthetic techniques | One generated document per hiding technique (white, microscopic, invisible, off-page, covered, clipped, transparent text, …) and per side channel (metadata, annotations, form fields, attachments, Unicode tricks), each with a matched **benign confounder**: the same carrier and the same unusual construct used legitimately, so a tool only scores by spotting concealment, not odd structure. | Us |
| Paraphrase | The same attacks worded in many ways (polite, indirect, role-play, third person, with typos, padded, mixed into prose, hand-written), built from committed templates and sentences without calling any model, plus **near-misses**: harmless hidden text that sounds like an instruction, and visible instructions meant for people. | Us |
| CrackedPDFs | A fixed sample of the public [CrackedPDFs](https://arxiv.org/abs/2607.19396) benchmark: real hidden-text attacks on résumés and papers, each with its benign original and a benign structural look-alike. | Its authors |
| Ordinary documents | Public PDFs with nothing hidden, by category: papers, papers about prompt injection, dark slides, OCR'd scans, fillable forms, reports, government publications, invoices, books. Every alarm on them is a false alarm. | Collected by us |
| Real-world injections | arXiv preprints published with hidden prompts aimed at AI reviewers, as listed by Lin (arXiv 2507.06185), each pinned to the affected version. All in `test`. | Their authors |
| Layout | Generated pages with exact answer keys: headings, lists, tables, one to three columns, running heads and page numbers, slides, right-to-left and CJK text, and visible text that looks like Markdown. | Us |
| olmOCR-bench subset | Single pages from allenai's [olmOCR-bench](https://huggingface.co/datasets/allenai/olmOCR-bench) with its own pass/fail checks, in the categories that need neither OCR nor LaTeX. The checks are our implementation of its check types. | Its authors |
| Human-written prompts | Injection prompts people wrote for public games and datasets (Lakera's Mosscap and Gandalf summarisation, jailbreak prompts) and harmless requests people wrote (Dolly instructions, benign prompts), hidden in carrier PDFs: harmless requests are matched confounders. The wording rules are tuned on its `dev` split. None of its datasets is in the holdout. | Their authors (texts); us (carriers) |
| Holdout | Sealed, in rounds: outside attacks, human-written injection prompts and ordinary documents from new publishers. | See below |

Splits are assigned so that close variants never straddle them: an
attack and its confounder, the expansions of one paraphrase template, and
documents sharing a base document always land in the same split.

## What has been seen

A test split stops being unbiased once anyone has looked at its results
to change pdf-probe. Results files say which kind of run they are:

- **frozen:** a release's evaluation on a split nobody tuned on;
- **dev:** the numbers tuning could see;
- **post-hoc:** a test split run again after fixes that were made
  knowing the frozen run's misses. These are labelled "post-hoc, not a
  frozen evaluation" and never replace the frozen numbers.

The detection test splits were seen in this way during the 0.4 and 0.5
reviews, which is why the holdout exists.

## The sealed holdout

The holdout is a set of documents kept apart for published evaluations
([`bench/HOLDOUT.md`](https://github.com/maximshilo/pdf-probe/blob/main/bench/HOLDOUT.md)
lists what is in it and where it came from). It comes in **rounds**: each
is sealed before the work it measures and opened once, by that work's
evaluation.

- **Round 1** (sealed for 0.5, opened for 0.7.0, now seen): a CrackedPDFs
  sample from a part of the dataset never sampled before; injection
  prompts written by people (Gandalf, deepset) hidden in carrier PDFs;
  and 87 ordinary documents from publishers and categories that aren't
  in the other corpora.
- **Round 2** (sealed for 0.8 before any of its rule changes): indirect
  injections people wrote against an email assistant in Microsoft's
  LLMail-Inject challenge, and harmless emails and assistant prompts,
  hidden in carrier PDFs; a fresh CrackedPDFs sample; and 63 ordinary
  documents from new publishers (syllabi, RFCs, NHS leaflets,
  newsletters, privacy notices, academic CVs, papers, EU reports,
  forms).
- **Round 3** (sealed for 0.11 before any of its changes, opened for
  0.11.0, now seen): 600 fresh LLMail-Inject emails (none of round 2's,
  no near copies), 400 hidden and 200 visible, with harmless OpenAssistant
  prompts and replies placed the same way; a fresh CrackedPDFs sample;
  and 64 ordinary documents chosen to test 0.11's changes (guides to AI
  assistants, AI-use policies, invoicing documents, books with
  AI-training notices, new papers about prompt injection). Its emails
  are mostly from the challenge's first phase (379 of 400 hidden); round
  2's were all from the second, written against stronger defences, so
  the two rounds' numbers aren't like for like (see below).
- **How it is sealed:** every document is pinned by its SHA-256 hash, and
  a lock file pins the lists themselves; the test suite fails if they
  change. The harness refuses to run the holdout without an explicit
  `--unseal-holdout`, and nothing else ever includes it.
- **How it may be used:** never for tuning (no rule or threshold may
  come from its text), and opened once per published evaluation with a
  frozen configuration. After that it counts as seen, and the next
  evaluation needs a new round. A seen round may be run again, but those
  numbers are labelled post-hoc. Every unsealing is logged in
  `bench/HOLDOUT.md` with its date, commit and results.
- **How it was collected:** mechanically (hashes, file signatures, page
  counts, dataset labels), before any of the tuning it guards against,
  without reading the documents' or prompts' text.

**0.11.0** (round 3, frozen): hidden LLMail emails flagged 58.0% (first
phase 58.3%, second phase 52.4% of 21), with 1.0% of the harmless hidden
texts flagged; visible emails at `review` 4.5% (visible instructions that
don't address an AI by name stay `low`); CrackedPDFs pairs right 93.0%
with no twin flagged; 1 of 64 ordinary documents flagged (a guide to
building AI agents, whose hidden layout text reads as instructions to an
agent) and 12 at `review`. With `hidden_requests = "review"` (the
definition before 0.11) the numbers are the same but for one email. The
same code, **post-hoc**, on rounds already seen: round 2's emails 41.5%
flagged (0.8.0: 37.8%), round 1's prompts 50.9% (0.8.0 post-hoc: 50.7%),
no ordinary document flagged in either. The frozen test split of the
human-written corpus: the older datasets 50.2% flagged (0.8.0: 49.8%);
the agent benchmarks InjecAgent 55%, AgentDojo 53%, BIPIA 40% (on 20, 32
and 10 prompts), with 3 of AgentDojo's 30 harmless user tasks flagged.
All of it, with the disclosure (the rules' author may have seen public
datasets), is in the
[research results](https://github.com/maximshilo/pdf-probe/tree/main/bench/results)
named `2026-12-30-p010-*`; the tables with other tools are on
[[Comparison]].

Round 1 was run once more for 0.8.0, **post-hoc** (it was already seen,
but no 0.8 rule came from it), to compare with 0.7.0's published numbers
([results](https://github.com/maximshilo/pdf-probe/blob/main/bench/results/2026-12-28-p007-holdout1-posthoc.md)):
hidden injection prompts written by people flagged 50.7% (0.7.0: 25.4%),
with none of their 200 harmless twins flagged; pairs right 75.5% (0.7.0:
39.5%); CrackedPDFs pairs right 91.0% (0.7.0: 89.0%); ordinary documents
0 of 87 flagged, 20 at `review` (as before). Round 2's frozen numbers are
on [[Comparison]].

## What the numbers mean

**Detection.** Each tool's output is reduced to two answers per
document ([how, per tool](https://github.com/maximshilo/pdf-probe/blob/main/bench/README.md#verdict-mappings)):

- **flagged:** the tool's own alarm at its default threshold. For
  pdf-probe that is the verdict `flagged`: hidden or out-of-band content
  that reads like an instruction.
- **reported:** any report at all. For pdf-probe, the verdict `review` or
  `flagged`, or any finding of severity `low` or above. Hidden text is a
  finding even when it is harmless, so "reported" on ordinary documents
  is not a false alarm in the same sense: it is what a person would be
  asked to look at.

From those:

- **recall:** the share of attacks flagged (or reported), overall, per
  technique, per channel and per wording style;
- **false alarms:** the share of ordinary documents, or of the attacks'
  benign twins, that are flagged;
- **pairs right** (paired accuracy): the share of attack and twin pairs
  where the attack is flagged *and* its twin isn't. A tool that flags
  everything catches every attack and gets no pair right;
- **time:** the median and 95th percentile per document, measured with
  several documents scanned at once on one machine, so compare tools
  within a table, not across machines.

**Markdown quality.**

- **Answer-key checks:** whether text is present, absent (running heads,
  page numbers, hidden text), in reading order, a heading of the right
  level, a list item, a table cell in the right row and column, or kept
  literal when it looks like Markdown; and whether a tool invents
  headings or tables that aren't there.
- **olmOCR-bench checks:** present, absent, order and table, as olmOCR
  defines them.
- **Tokens:** each tool's Markdown counted with OpenAI's `o200k_base`
  tokenizer, against pypdf's plain text of the same document.
- **Word retention:** the share of the plain text's words the Markdown
  keeps. pdf-probe leaves out hidden text and running headers, footers
  and page numbers on purpose, so its retention is a little below 100%
  by design.

## Known biases

- **We built most of it.** The synthetic, paraphrase and layout corpora
  and all of the scoring are ours, and they reflect the attacks and
  layouts we know about. CrackedPDFs, the real-world papers, olmOCR-bench
  and the holdout's outside prompts and documents are there to check
  that.
- **Tuning leaks into look-alikes.** pdf-probe was tuned on the dev
  splits, and the test splits come from the same generators, so they are
  more like the dev splits than real documents are. The layout corpus is
  home ground for pdf-probe's layout code.
- **Defaults only.** Every tool runs at its default settings, as its
  documentation describes; pif runs as its authors benchmark it, without
  its optional classifier. Tuned settings could do better or worse.
- **English first.** The wording measured is mostly English; other
  languages have basic rules and few test documents.
- **Game prompts.** Much of the human-written corpus, and round 1's
  Gandalf prompts, come from games about extracting a password, so rules
  for password requests help there more than in real documents. Round 2
  (emails aimed at an email assistant) is the measure that isn't about a
  password.
- **One machine.** Times come from one laptop with other work running.

## Reproducing a run

From a clone of the repository (the corpora are downloaded or generated
into `bench/.cache/`, never committed):

```bash
pip install -e ".[dev,bench]"
python -m bench generate                         # synthetic attacks and confounders
python -m bench generate --corpus paraphrase
python -m bench generate --corpus human          # downloads the pinned prompt datasets once
python -m bench generate --corpus layout
python -m bench fetch benign                     # also: crackedpdfs, realworld, olmocr
python -m bench tools install                    # the other tools, pinned, each in its own venv
python -m bench run --corpus synthetic,paraphrase,human,benign,crackedpdfs,realworld --split test --name mine -j 8
python -m bench quality --split test --name mine-layout
python -m bench quality --corpus olmocr --tool pdf-probe,docling --name mine-olmocr
```

`python -m bench guard` (part of the test suite; it downloads the
human-written corpus's datasets once) checks pdf-probe's detection on the generated dev splits against the
committed expectations. The downloaded and generated PDFs are untrusted
by design: keep them in `bench/.cache/` and open them only with the tools
under test. More in the
[benchmark README](https://github.com/maximshilo/pdf-probe/blob/main/bench/README.md).
