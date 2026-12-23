#!/usr/bin/env bash
# Create a GitHub Release for an existing tag, using its CHANGELOG section as
# the notes. Outward-facing, so it only prints what it would do unless --yes
# is given. Backfilled releases carry notes only (no rebuilt artifacts) and
# are never marked "Latest".
#
# Usage: scripts/backfill_release.sh v0.2.0 [--yes]
set -euo pipefail

tag="${1:?usage: backfill_release.sh <tag> [--yes]}"
confirm="${2:-}"
script_dir="$(cd "$(dirname "$0")" && pwd)"
notes="$(mktemp)"
trap 'rm -f "$notes"' EXIT

python3 "$script_dir/changelog_section.py" "${tag#v}" > "$notes"

if gh release view "$tag" >/dev/null 2>&1; then
    echo "A release for $tag already exists; nothing to do."
    exit 0
fi

cmd=(gh release create "$tag" --verify-tag --latest=false --title "$tag" --notes-file "$notes")
echo "Would run: ${cmd[*]}"
echo "--- release notes ---"
cat "$notes"
echo "---------------------"

if [ "$confirm" != "--yes" ]; then
    echo "Dry run only. Re-run with --yes to create the release."
    exit 0
fi
"${cmd[@]}"
