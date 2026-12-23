#!/usr/bin/env bash
# Mirror docs/wiki/ into the repository's GitHub wiki.
#
# The wiki is generated output: docs/wiki/ is the only place pages are
# edited (D-015). Run by .github/workflows/wiki-sync.yml; can also be
# pointed at a local bare repository for testing:
#
#   WIKI_URL=/tmp/fake.wiki.git .github/scripts/sync_wiki.sh
#
# Environment:
#   WIKI_URL           wiki git URL (default: https://github.com/$GITHUB_REPOSITORY.wiki.git)
#   GH_TOKEN           token used for HTTPS auth (sent as a header, never in the URL)
#   SOURCE_DIR         directory to publish (default: docs/wiki)
#   SOURCE_SHA         commit being published, recorded in the wiki commit message
set -euo pipefail

source_dir="${SOURCE_DIR:-docs/wiki}"
wiki_url="${WIKI_URL:-https://github.com/${GITHUB_REPOSITORY:?set GITHUB_REPOSITORY or WIKI_URL}.wiki.git}"
source_sha="${SOURCE_SHA:-$(git rev-parse --short HEAD)}"

git_auth=()
if [ -n "${GH_TOKEN:-}" ]; then
    basic="$(printf 'x-access-token:%s' "$GH_TOKEN" | base64 | tr -d '\n')"
    git_auth=(-c "http.https://github.com/.extraheader=AUTHORIZATION: basic $basic")
fi

workdir="$(mktemp -d)"
trap 'rm -rf "$workdir"' EXIT

if ! git "${git_auth[@]}" clone --quiet --depth 1 "$wiki_url" "$workdir/wiki" 2>/dev/null; then
    echo "::error::The wiki repository could not be reached." >&2
    echo "Make sure the wiki is enabled (has_wiki in .github/repository.toml, applied with" >&2
    echo "scripts/github_settings.py --apply). If it still fails, create any page in the" >&2
    echo "repository's Wiki tab once, then re-run this workflow." >&2
    exit 1
fi

rsync -a --delete --exclude '.git' "$source_dir/" "$workdir/wiki/"

cd "$workdir/wiki"
git add -A
if git diff --cached --quiet; then
    echo "Wiki already up to date with $source_dir."
    exit 0
fi
git -c user.name="github-actions[bot]" \
    -c user.email="41898282+github-actions[bot]@users.noreply.github.com" \
    commit --quiet -m "Sync wiki from docs/wiki at ${source_sha}"
git "${git_auth[@]}" push --quiet origin HEAD
echo "Wiki updated from $source_dir at ${source_sha}."
