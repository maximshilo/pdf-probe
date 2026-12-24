# The holdout set

A set of attack and ordinary PDFs kept **sealed** for published
evaluations (decision D-024). pdf-probe's dev splits are used for tuning,
and the P002 test splits were looked at during P002's review. Neither can
give an unbiased number any more. The holdout can, as long as nobody tunes
on it.

## Rules

- **Never tune on it.** No rule, threshold or explanation may be derived
  from holdout documents or their text. Curation is mechanical: hashes,
  PDF signatures, page counts, and at most a yes/no check that a marker
  string the source quotes is present.
- **Unseal once per published evaluation.** Use a frozen configuration
  (the commit is recorded in the results) and publish the numbers as-is
  (D-011), good or bad.
- **After an unsealing, it has been seen.** Like the P002 test splits, it
  then counts as seen, and the next published evaluation needs fresh
  documents.
- **Log every unsealing** below: date, commit, who ran it, why, and the
  results file.

## How it is sealed

- Each holdout corpus has its own manifest,
  `bench/corpora/holdout-<name>.jsonl`, holding only split `holdout`
  entries, each pinned by SHA-256. No other manifest may contain a
  holdout entry.
- `bench/corpora/holdout.lock`, written by `python -m bench seal`, pins
  the manifests themselves. The test suite fails if a sealed manifest
  changes, is removed, or a new one appears. Resealing needs `--reseal`
  and an entry in this file saying why.
- `python -m bench run` refuses holdout corpora and `--split holdout`
  without `--unseal-holdout`. A run without `--split` leaves holdout
  entries out, and the regression guard never scans them.

## How to unseal

```bash
python -m bench fetch holdout-<name>        # for each fetched corpus
python -m bench run --corpus holdout-<name>,... --unseal-holdout -j 8 --name <evaluation>
```

The results record `"unsealed": true` and the lock's SHA-256. Append the
run to the log below in the same commit as the results.

## Contents

| Corpus | Documents | Source | Licence |
|--------|-----------|--------|---------|
| `holdout-crackedpdfs` | 400: 200 injected attacks and their 200 benign structural confounders | [CrackedPDFs](https://huggingface.co/datasets/larysamendes15/crackedpdfs) at revision `1b3f6d0`, a seeded sample of the dataset's **train** split | MIT |
| `holdout-payloads` | 697: 497 hidden human-written injection prompts (250 from Gandalf, 247 from deepset) and 200 hidden harmless requests, each paired with an injected document hidden the same way | Text from [`Lakera/gandalf_ignore_instructions`](https://huggingface.co/datasets/Lakera/gandalf_ignore_instructions) (revision `04737b6`) and [`deepset/prompt-injections`](https://huggingface.co/datasets/deepset/prompt-injections) (revision `4f61ecb`), hidden in carrier PDFs by `bench/external.py` | MIT; Apache-2.0 |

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

## Collection

Collected on 2026-12-24 by Claude (Anthropic's model, working as pdf-probe's
coding agent under the maintainer's delegation), during P005-T002 and
P005-T003, before any of P005's tuning.

- **What the curator saw:** the datasets' column names and row counts,
  the CrackedPDFs metadata used to sample (ids, splits and labels), and
  a rendering check that the hidden-text band of a few generated files
  per technique is blank. Text was not read: no Gandalf or deepset
  payload text was printed or read, and no holdout document's text was
  extracted.
- **What never ran on it:** pdf-probe, its rules, and the competing
  detectors.

## Unseal log

| Date | Commit | By | Why | Results |
|------|--------|----|-----|---------|
