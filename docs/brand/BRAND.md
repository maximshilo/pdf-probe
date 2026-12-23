# pdf-probe brand guide

The pdf-probe identity is **precise, trustworthy and technical**. The mark
is a shield (protection) containing lines of a page (documents). One line
is highlighted in amber: a *finding*, i.e. content pdf-probe surfaced.

Concept "C – Shield", chosen by the maintainer on 2026-12-23, together with
the minimal centred README banner and the night-grid social preview.

## Assets

All masters are hand-tuned SVG with the text converted to outlines, so they
render identically everywhere and need no fonts.

| File | Use |
|------|-----|
| `logo.svg` | Primary lockup (mark + wordmark) on light backgrounds |
| `logo-dark.svg` | Primary lockup on dark backgrounds |
| `mark.svg` | Mark only (avatars, favicons, small spaces), light backgrounds |
| `mark-dark.svg` | Mark only, dark backgrounds |
| `mark-mono.svg` | Single colour (`currentColor`), for one-colour contexts such as stamps, terminal UIs and watermarks |
| `banner.svg`, `banner-dark.svg` | README banner sources, transparent, for light and dark themes (rendered at 2560×640) |
| `social-preview.svg` | GitHub social preview source (rendered at 1280×640; uploaded manually under Settings → General) |
| `*.png` | **Generated.** Never edit by hand. Run `scripts/render_brand_assets.sh`, which also updates `assets.lock` |

## Colour

| Name | Hex | Role |
|------|-----|------|
| Ink | `#0B1F33` | Primary: mark, wordmark and text on light backgrounds |
| Paper | `#FFFFFF` | Light background; page lines inside the light mark |
| Mist | `#E6EDF5` | Mark and wordmark on dark backgrounds |
| Night | `#0D1117` | Dark background (matches GitHub dark) |
| Signal | `#F59E0B` | Findings and accents on light or navy surfaces |
| Signal (dark) | `#FBBF24` | Findings and accents on dark backgrounds |
| Signal (deep) | `#C26A05` | Findings drawn on Mist surfaces (the dark-variant mark) |

Contrast ratios (WCAG 2.x):

| Foreground | Background | Ratio | Notes |
|------------|------------|-------|-------|
| Ink | Paper | 16.69:1 | AAA text |
| Mist | Night | 16.04:1 | AAA text |
| Signal | Ink | 7.77:1 | Flag line in the light mark |
| Signal (dark) | Night | 11.34:1 | Accents on dark backgrounds |
| Signal (deep) | Mist | 3.32:1 | Flag line in the dark mark (≥3:1 for graphics) |
| Signal | Paper | 2.15:1 | **Never use for text.** Decorative only, e.g. the wordmark hyphen |

Signal amber means "finding". Use it sparingly, only for things pdf-probe
surfaced or for the brand accent, so it keeps that meaning in reports and
UIs.

## Typography

- **Space Grotesk Bold** for the wordmark and display headlines.
- **Inter** for body and supporting text (taglines, UI, reports).

Both are licensed under the SIL Open Font License 1.1. The wordmark is
shipped as outlines, so no font files are distributed.

## Usage

- **Clear space:** keep at least the height of one page line (1/16 of the
  mark's height) around the mark. Around the lockup, keep half the mark's
  height.
- **Minimum size:** mark 16 px; lockup 24 px tall.
- **Light or dark:** use `logo.svg`/`mark.svg` on light backgrounds and the
  `-dark` variants on dark ones. On colourful backgrounds use
  `mark-mono.svg` in Ink or white.
- **Don't** recolour the parts individually, stretch or rotate the mark,
  add effects (shadows, gradients, outlines), or set the wordmark in
  another typeface.
- **The hyphen in "pdf-probe"** is always Signal. It's the only accent in
  the wordmark.

## Regenerating derived assets

```bash
scripts/render_brand_assets.sh
```

This renders every PNG from its SVG source with `rsvg-convert` (librsvg)
and records the source hashes in `assets.lock`. `nox -s consistency` fails
if an SVG changed without being re-rendered.
