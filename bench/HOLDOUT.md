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

_Filled in when the set is collected (P005-T002, P005-T003)._

## Collection

_Who collected the set, when, from where, and what the curator saw.
Filled in by P005-T002 and P005-T003._

## Unseal log

| Date | Commit | By | Why | Results |
|------|--------|----|-----|---------|
