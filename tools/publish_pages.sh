#!/usr/bin/env bash
# Publish the site + data in DIR (a gh-pages clone) as gh-pages' single commit.
#
#   publish_pages.sh DIR          nightly/weekly: DIR/data is the whole truth; force-push it.
#   publish_pages.sh DIR SRC      day loop: refresh DIR from gh-pages first, then lay only SRC's
#                                 lists + status on top, so files another run published since
#                                 DIR was cloned (e.g. a late nightly's charts) are kept.
#
# The nightly/weekly form pushes to GITHUB_REPOSITORY with GH_TOKEN (both set in Actions); the
# day-loop form pushes to DIR's own origin.
set -euo pipefail
dir="${1:?usage: publish_pages.sh DIR [SRC]}"
src="${2:-}"
here="$(pwd)"
[ -n "$src" ] && src="$(cd "$src" && pwd)"

commit() {
  cp "$here"/site/index.html "$here"/site/app.js "$here"/site/style.css "$here"/site/manifest.webmanifest "$here"/site/icon-*.png .
  touch .nojekyll
  git config user.name "stock-lows-bot"
  git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
  git add -A
  if git rev-parse HEAD >/dev/null 2>&1; then git commit -q --amend -m "site data"; else git commit -q -m "site data"; fi
}

cd "$dir"
if [ -z "$src" ]; then
  commit
  git push -q --force "https://x-access-token:${GH_TOKEN}@github.com/${GITHUB_REPOSITORY}.git" HEAD:gh-pages
  exit 0
fi

for attempt in 1 2 3; do
  git fetch -q --depth 1 origin gh-pages
  base="$(git rev-parse FETCH_HEAD)"
  git reset -q --hard "$base"
  mkdir -p data
  cp "$src"/status.json data/
  cp "$src"/lows-*.json data/ 2>/dev/null || true
  commit
  # Only replace the commit we just built on; if someone pushed in between, start over.
  if git push -q --force-with-lease="gh-pages:$base" origin HEAD:gh-pages; then exit 0; fi
  echo "gh-pages moved while publishing; retrying ($attempt)" >&2
  sleep 5
done
exit 1
