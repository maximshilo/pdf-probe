# Security policy

pdf-probe processes untrusted, potentially adversarial PDFs, and it is meant
to make them safer to hand to AI agents. Security reports are taken
seriously and are always welcome.

## Supported versions

pdf-probe is pre-1.0. Only the latest minor release line receives security
fixes.

| Version | Supported |
|---------|-----------|
| 0.6.x   | ✅        |
| < 0.6   | ❌        |

## Verifying a release

Every release's sdist and wheel are built once by the release workflow,
which attests their build provenance on GitHub; the same files are
published to PyPI by trusted publishing, with attestations. Check a
download with `gh attestation verify <file> --repo maximshilo/pdf-probe`.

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
