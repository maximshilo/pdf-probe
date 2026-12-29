# Contributing

Thanks for looking at `pdf-probe`. This project is a small, solo-maintained CLI, so the workflow below is intentionally lightweight — but the checks it describes are the ones every change is expected to pass.

For how the codebase itself is organized, see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Setup

Development needs **Python 3.11 or newer**, the same as the package itself. CI tests every supported version (3.11 to 3.14).

Install the package with its dev dependencies, ideally inside a virtualenv:

```bash
pip install -e ".[dev,bench]"
```

This pulls in `pytest`, `pytest-cov`, `black`, `ruff`, `nox`, `pre-commit`, `pyyaml`, and `mypy` on top of the runtime dependencies (`pypdf`, `pypdfium2` and `pillow`). The `bench` extra is kept for the benchmark harness in `bench/`, which currently needs nothing beyond those. The `holdout` extra (`pyarrow`) is only needed to regenerate the sealed holdout's payload corpus.

Then install the git hooks, so formatting and lint run on every commit:

```bash
pre-commit install
```

The hooks are defined once in [`.pre-commit-config.yaml`](.pre-commit-config.yaml), and the same configuration runs locally, in `nox -s lint`, and in CI:

- `ruff` and `black`
- whitespace and line-ending hygiene
- YAML/TOML validation
- `actionlint` and `zizmor` for GitHub Actions workflows
- `mypy` for type checking

Your editor should pick up [`.editorconfig`](.editorconfig) automatically.

## Running checks

Run the full check suite with a single command:

```bash
nox
```

This runs six sessions, each in its own isolated environment:

- `tests`: `pytest` with coverage
- `lint`: every pre-commit hook on all files
- `typecheck`: `mypy` over `pdf_probe` and `bench`, configured in `[tool.mypy]` in `pyproject.toml`. New code must be fully typed; every `# type: ignore` needs an error code and a reason
- `licenses`: the dependency-licence gate
- `consistency`: checks that public-facing facts agree across files
- `bench_guard`: the detection regression guard (below)

A pull request should pass all six.

To auto-fix formatting and lint issues instead of just checking them:

```bash
nox -s format
```

### Keeping the repository consistent

Several facts are written in more than one place. `nox -s consistency`
(`scripts/check_repo_consistency.py`) fails with the exact file to fix when
copies disagree. It covers:

- the version: it is written only in pyproject (the package reads it from
  the installed metadata), and CITATION.cff, SECURITY.md and CHANGELOG must
  agree
- the description and topics across pyproject, `.github/repository.toml`
  and CITATION.cff
- the supported Python versions in pyproject and the CI matrix
- the exit codes in `pdf_probe/exit_codes.py`, the README and the
  wiki's Exit-Codes page
- SHA-pinned actions and workflow permissions
- README badges, and absolute README links (PyPI shows the README too)
- user-facing extras documented in the README and the wiki
- one row per detection technique on the wiki's Coverage page
- brand PNGs versus their SVG sources
- wiki navigation
- issue labels
- community files

List the checks with
`python scripts/check_repo_consistency.py --list-checks`. If your change
adds a new fact that's restated in several places, add a check for it.

CI tests every push and pull request on Ubuntu and Windows across all
supported Python versions. macOS runners are scarce on GitHub (queued jobs
often time out), so macOS is tested on every release and on manual runs:

```bash
gh workflow run tests.yml   # full matrix, including macOS
```

The repository's own GitHub Action (`action.yml`) is tested by `.github/workflows/action-test.yml`, which runs it on two generated PDFs (`.github/scripts/make_action_test_pdfs.py`) whenever the action or the package changes. The pre-commit hook it offers to other repositories is defined in `.pre-commit-hooks.yaml`; try it locally with `pre-commit try-repo . pdf-probe --all-files` in a scratch repository.

CI also checks Markdown links weekly and on pull requests that touch docs (`lychee`; see `.github/workflows/links.yml`). If a link is intentionally unverifiable (e.g. it needs sign-in), add it to [`.lycheeignore`](.lycheeignore).

## Running a subset of tests

Every test module is marked with its category, so you can run one category at a time:

```bash
pytest -m unit          # single classes and functions, plus the scripts/ tooling
pytest -m integration   # extraction, rendering and detectors against generated PDFs
pytest -m e2e           # scan(), the content Markdown and the CLI
pytest -m bench         # the benchmark harness in bench/ (also marked unit)
```

Or select by file or name, as usual:

```bash
pytest tests/test_integration.py -k outline
```

Tests are plain pytest: use `assert`, fixtures from `tests/conftest.py`, and `pytest.mark.parametrize`. Build fixture PDFs in code (see `SamplePdfFactory`); never commit binary PDFs.

## Benchmark harness

`bench/` measures detection quality: recall per concealment technique,
false-positive rate on ordinary PDFs, and latency, for pdf-probe and
competing tools. See [bench/README.md](bench/README.md). Run it from the
repository root:

```bash
python -m bench generate --seed 1234 && python -m bench fetch benign
python -m bench tools install
python -m bench run --corpus synthetic,benign --split dev --name my-change -j 4
```

The wiki's [Comparison](https://github.com/maximshilo/pdf-probe/wiki/Comparison)
page is generated from committed results: edit `bench/comparison.toml`
(the results it uses, and the prose about each tool), then run
`python -m bench comparison` and commit both. `nox -s consistency` fails
if the page was edited by hand or its sources changed without
regenerating it.

`nox -s bench_guard` (part of `nox` and CI) is a fast regression guard: it
generates the synthetic, paraphrase, human-written and obfuscation corpora, scans their
dev splits with `pdf_probe.scan()` and compares recall per technique, style
and dataset, and the confounders' false-positive rates, with
`bench/guard.toml`. Its first run downloads the human-written corpus's
pinned datasets (about 30 MB). Recall may drop by 5 points at most; false
positives may not rise. When a change improves detection, run
`python -m bench guard --update` and commit the new expectations; the diff
shows what changed.

Changes to the wording rules follow [docs/RULES.md](docs/RULES.md): what
the rules are meant to cover, and the rule a new family of rules must pass
on the dev split before it is kept (`python -m bench wording` scores a
rules file in seconds).

Changes to detection must come with a benchmark run in the pull request:
tune on the `dev` split only. Test-split numbers are produced once, with a
frozen configuration. The `holdout` corpora are sealed: they are only ever
run for a published evaluation (`--unseal-holdout`, see
[bench/HOLDOUT.md](bench/HOLDOUT.md)), never while developing. The corpora are untrusted, often adversarial PDFs:
keep them in `bench/.cache/`, and don't open them with anything except the
tools under benchmark.

## Fuzzing

`scripts/fuzz.py` mutates PDFs built by the benchmark's generators and runs
the whole analysis on each, in a worker process:

```bash
nox -s fuzz                          # two minutes
nox -s fuzz -- --seconds 1800 --seed 7
```

It reports Python exceptions that escape pdf-probe's code (other than its
own user-facing errors), detectors that fail into analysis gaps, and
results that break their JSON round trip; pdfium crashes and hangs are
listed too, but the analysis process already contains them. Failing
inputs and a `findings.jsonl` go to `scratch/fuzz/`. A finding gets a
regression test built in code (see `tests/test_robustness.py`), never a
committed PDF. CI fuzzes for two minutes on pull requests and half an hour
every week (`.github/workflows/fuzz.yml`).

## Trying out changes

Put ad-hoc runs and experiments in `scratch/`, which git ignores:

```bash
pdf-probe some.pdf -o scratch/some.md
```

Without `-o`, pdf-probe writes its report next to the input PDF, so running it on a PDF inside the repository would leave an untracked file behind.

## Code style

- Formatting: `black`, line length 100 (`pyproject.toml`'s `[tool.black]`).
- Linting: `ruff`, rules `E`, `F`, `W`, `I`, `UP`, `B` (`pyproject.toml`'s `[tool.ruff]`).
- Always pass an explicit `encoding` when opening files or text pipes (`read_text`, `write_text`, `open`, `subprocess.run(text=True)`). Windows doesn't default to UTF-8, and the test suite fails on implicit-encoding I/O (`PYTHONWARNDEFAULTENCODING=1` in nox and CI).
- No inline comments unless they capture a non-obvious *why* (a constraint, an invariant, a workaround) — see the existing modules for the expected level of documentation in docstrings vs. comments.
- New behavior should come with test coverage in the matching category (unit for a single class or function, integration for extraction or a detector against PDFs built in code, end-to-end for `scan()` and the CLI). A new detection technique also gets a synthetic recipe with a matched benign confounder in `bench/generate/techniques.py` — see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#testing) for how the test suite is organized.

## Dependencies and licensing

pdf-probe is Apache-2.0 and only depends on permissively licensed code.
`nox -s licenses` (part of the default `nox` run and CI) installs pdf-probe
with every runtime extra and checks each distribution in the dependency
closure against the allowlist in [`licenses.toml`](licenses.toml).

- **Never added:** GPL, AGPL, or non-commercial licences (this rules out
  PyMuPDF/pymupdf4llm, MinerU and Marker).
- **Fails the check:** a dependency whose licence can't be determined.
- **Not covered:** development-only tools in the `dev` extra, because they
  aren't distributed. The `bench` extra is checked like a runtime extra.
  Competing detectors that the benchmark runs live in their own virtualenvs
  and are never dependencies (pif is AGPL).
- **Exceptions:** if you genuinely need a dependency outside the allowlist,
  add an `[exceptions]` entry with a justification to `licenses.toml` and
  explain it in your PR.

## Changelog

User-facing changes (bug fixes, new flags, behavior changes) should get an entry under `## [Unreleased]` in [CHANGELOG.md](CHANGELOG.md), following [Keep a Changelog](https://keepachangelog.com/) conventions.

## Submitting a change

1. Make sure `nox` passes.
2. Update the docs that describe what you changed:
   - `README.md` and the wiki pages in `docs/wiki/` for user-facing behaviour
   - `docs/ARCHITECTURE.md` for internal structure

   The GitHub wiki is generated from `docs/wiki/` on every merge to `main`.
   Edit it there, never in the wiki UI.
3. Add a `CHANGELOG.md` entry for anything user-visible.
4. If you edit brand imagery, change the SVG in `docs/brand/` and run
   `scripts/render_brand_assets.sh` (see [BRAND.md](docs/brand/BRAND.md)).
5. Open a pull request describing the change and why it's needed. The
   template's checklist includes running the CLI on a real PDF when output
   or behaviour changes.

## Releasing (maintainers)

Releases are cut from `main` and fully automated after the tag is pushed:

1. Bump the version in `pyproject.toml`, the only place it is defined.
   Then make `CITATION.cff` (`version`, `date-released`), the supported
   versions in `SECURITY.md`, and the `CHANGELOG.md` section
   `## [X.Y.Z] - YYYY-MM-DD` agree. Leave `[Unreleased]` empty and update
   the compare links at the bottom of the changelog. `nox -s consistency`
   checks all of this.
2. Create an annotated tag `vX.Y.Z` on the release commit and push it.
3. `.github/workflows/release.yml` then:
   - runs the **full** test matrix, including macOS; nothing is published
     unless it passes
   - verifies the tag matches the package version
   - runs `nox -s package` (below), which builds the sdist and wheel and
     writes `release/SHA256SUMS` and the SBOM `release/pdf_probe-X.Y.Z.cdx.json`
   - attests the build provenance of all four files, and the SBOM for the
     sdist and wheel
   - publishes a GitHub Release with the four files, whose notes come from
     the changelog section (`scripts/changelog_section.py`)
   - publishes the sdist and wheel to PyPI by trusted publishing (job
     `pypi`, environment `pypi`, no API token), with attestations
   - builds the container image from the release's wheel (job `image`),
     smoke-tests it with `scripts/container_check.py`, pushes it for
     `linux/amd64` and `linux/arm64` to `ghcr.io/maximshilo/pdf-probe`
     as `X.Y.Z` and `latest`, and attests its provenance

`nox -s package` (also a CI job) builds the sdist and wheel twice and stops
unless the two builds are identical, runs `twine check --strict`, installs
the wheel in a fresh virtual environment, runs `pdf-probe --version` and
`pdf-probe doctor`, and writes the SBOM of that environment (CycloneDX,
`cyclonedx-py`) and `SHA256SUMS` (`scripts/release_files.py`) to
`release/`: run it before tagging. How users check a release is in
[SECURITY.md](SECURITY.md#verifying-a-release). One-time setup for PyPI: a pending trusted publisher on
pypi.org (project `pdf-probe`, owner `maximshilo`, repository `pdf-probe`,
workflow `release.yml`, environment `pypi`) and a `pypi` environment in
the repository's settings. After the first image is pushed, make the
`pdf-probe` package on GHCR public and link it to the repository (the
package's settings page); later pushes keep that.

Between releases, `.github/workflows/image-refresh.yml` (weekly, or by
hand) compares the published image's base (its
`org.opencontainers.image.base.name` label, pinned by digest) with the
current base image. When the base has changed, it rebuilds the latest
release's image: the release tag's Dockerfile with the new base digest,
and the release's wheel, checked against its `SHA256SUMS` and
attestation. It smoke-tests the result, pushes it as `X.Y.Z-YYYYMMDD`
and `latest`, and attests it. `X.Y.Z` itself never changes.

To try the image locally, `docker build -t pdf-probe:dev .` builds it
from your checkout and `python scripts/container_check.py pdf-probe:dev`
runs the same smoke test as CI (the `container` job in `tests.yml`): a
scan with no network, a read-only root and the calling user, and
`doctor` finding Tesseract.

### Reproducible builds

Two builds of the same commit are byte-identical, so anyone can check that
a published file came from the tagged source. Three things make it so:

- the build backend is hatchling, which sorts archive entries and
  normalises their owners and permissions;
- `nox -s package` sets `SOURCE_DATE_EPOCH` to the commit's time, so every
  file in the sdist and wheel is dated by the commit, not the build;
- `build-constraints.txt` pins the backend and its dependencies exactly
  (passed as `PIP_CONSTRAINT` to the isolated build), so a rebuild years
  later uses the same tools. Raise these pins on purpose, in their own
  commit, and check `nox -s package` still passes.

Python 3.12 to 3.14 build identical files; 3.15 compresses the sdist
differently. The release builds with Python 3.12. If `nox -s package`
reports that two builds differ, something in the build depends on the
time, the machine or randomness: compare the two archives' members to
find it.

To create a release for an older tag that has none, run
`scripts/backfill_release.sh vX.Y.Z`. It prints what it would do; add
`--yes` to actually create it.

## Repository settings (maintainers)

GitHub settings are managed as code in
[`.github/repository.toml`](.github/repository.toml): the About text and
topics, features, merge options, security toggles, labels and rulesets.
Change them by editing that file, never only in the GitHub UI:

```bash
python scripts/github_settings.py           # dry run: shows what differs
python scripts/github_settings.py --apply   # applies, then verifies (retrying through GitHub API lag)
```

The `description` must match `pyproject.toml`, and every pyproject
`keywords` entry must also be a topic. The social preview image is the one
setting without an API; upload `docs/brand/social-preview.png` manually
under Settings → General.
