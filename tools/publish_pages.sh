#!/usr/bin/env bash
# Publish the site + data in DIR (a gh-pages clone) as gh-pages' single commit.
# Needs GH_TOKEN and GITHUB_REPOSITORY (both set inside GitHub Actions).
set -euo pipefail
dir="${1:?usage: publish_pages.sh DIR}"
cp site/index.html site/app.js site/style.css site/manifest.webmanifest site/icon-*.png "$dir/"
touch "$dir/.nojekyll"
cd "$dir"
git config user.name "stock-lows-bot"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
git add -A
if git rev-parse HEAD >/dev/null 2>&1; then git commit -q --amend -m "site data"; else git commit -q -m "site data"; fi
git push -q --force "https://x-access-token:${GH_TOKEN}@github.com/${GITHUB_REPOSITORY}.git" HEAD:gh-pages
