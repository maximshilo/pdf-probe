# Security policy

pdf-probe processes untrusted, potentially adversarial PDFs, and it is meant
to make them safer to hand to AI agents. Security reports are taken
seriously and are always welcome.

## Supported versions

pdf-probe is pre-1.0. Only the latest minor release line receives security
fixes.

| Version | Supported |
|---------|-----------|
| 0.10.x  | ✅        |
| < 0.10  | ❌        |

This covers the PyPI package and, from 0.7.2, the container image
`ghcr.io/maximshilo/pdf-probe`. Its Debian base (Tesseract and the
libraries under it) gets security fixes without a pdf-probe release: a
weekly job rebuilds the latest release's image when the base image has
changed, from the same attested wheel, and tests it before publishing.

| Image tag | What it is |
|-----------|------------|
| `X.Y.Z` | The image the release built; never changes |
| `X.Y.Z-YYYYMMDD` | The same release rebuilt on a newer base, on that date |
| `latest` | The newest of these for the latest release: pull it again to get base fixes |

## Verifying a release

The release workflow builds each release's sdist and wheel once, from the
tagged commit, and publishes the same files to PyPI (by trusted
publishing) and to the GitHub Release. Next to them, the GitHub Release
has `SHA256SUMS`, the checksums of every file, and `pdf_probe-X.Y.Z.cdx.json`,
a CycloneDX SBOM listing the runtime dependencies the wheel was tested with.
All of them carry GitHub build provenance attestations, and the SBOM is
attested for the sdist and wheel.

- **Checksums:** in the folder with the downloads, run
  `sha256sum -c SHA256SUMS --ignore-missing`
  (on macOS, `shasum -a 256 -c SHA256SUMS --ignore-missing`).
- **Provenance:** `gh attestation verify <file> --repo maximshilo/pdf-probe`
  checks that the file was built by this repository's release workflow,
  and shows from which commit.
- **SBOM:** `gh attestation verify <wheel> --repo maximshilo/pdf-probe
  --predicate-type https://cyclonedx.org/bom` checks the SBOM attestation
  for the wheel (or the sdist).
- **Container image:** `gh attestation verify
  oci://ghcr.io/maximshilo/pdf-probe:X.Y.Z --repo maximshilo/pdf-probe`
  checks the image's provenance (likewise a rebuild's tag); every image
  installs the release's own wheel.
- **PyPI:** each file on PyPI shows its attestation under "Verified
  details" on the file's page.
- **Rebuilding:** builds are reproducible. Check out the tag and run
  `nox -s package` with Python 3.12 (what the release builds with; 3.13
  and 3.14 give the same files). `sha256sum -c SHA256SUMS --ignore-missing`
  in `dist/`, with the release's `SHA256SUMS`, then passes. (The SBOM
  isn't rebuilt byte for byte: it lists the dependency versions current
  at the time.)

## Reporting a vulnerability

**Please don't report security vulnerabilities in public issues,
discussions or pull requests.**

Report privately through GitHub's
[private vulnerability reporting](https://github.com/maximshilo/pdf-probe/security/advisories/new).
If you can't use it, email
[maximshilo.dev@gmail.com](mailto:maximshilo.dev@gmail.com) with
"pdf-probe security" in the subject.

Please include:

- the affected version(s) and your environment
- a description of the issue and its impact
- steps to reproduce, ideally a **minimal, synthetic PDF** or a script that
  builds one (never a confidential document)

### What to expect

- **Acknowledgement:** within 7 days.
- **Assessment:** within 14 days, an initial assessment and severity rating
  (CVSS).
- **Fix:** for confirmed issues, a fix or mitigation as fast as severity
  warrants, typically within 30 days for high-severity issues. You'll be
  kept informed along the way.
- **Disclosure:** coordinated through a GitHub Security Advisory, with
  credit to you unless you prefer otherwise.

## Scope

**In scope: vulnerabilities in pdf-probe itself**, for example:

- code execution, file access outside the intended paths, or sandbox escape
  triggered by a crafted PDF
- **report forgery:** content from a PDF altering the structure of
  pdf-probe's report, e.g. creating fake headings, findings or verdicts
- **output injection:** content from a PDF, or its file name, acting on
  whoever reads pdf-probe's output: escape sequences reaching a terminal,
  hidden text reaching an agent through the Markdown, the MCP server or
  the hook (outside the operator's research mode), a forged tag pdf-probe
  would write, or a workflow command in a CI log
- verdict manipulation through a *bug* in pdf-probe, causing a malicious PDF
  to be reported as clean
- resource exhaustion that bypasses pdf-probe's time or size limits
- leaking secrets, such as PDF passwords appearing in logs or output

**Detection gaps are handled publicly.** A concealment or injection
technique that pdf-probe doesn't detect yet is a missing feature, not a
vulnerability. Report it with the
[Detection gap](https://github.com/maximshilo/pdf-probe/issues/new?template=detection_gap.yml)
issue form so it can be tracked and tested openly. The exception: if the
technique is being **actively exploited in the wild**, report it privately
as above.

**Out of scope:**

- vulnerabilities in dependencies that pdf-probe does not expose (report
  those upstream)
- issues that need an already-compromised machine
- social-engineering scenarios
