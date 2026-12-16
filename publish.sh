#!/usr/bin/env bash
# Publish the current landing build (~/slimdesign-landing/web/dist) to GitHub Pages
# (https://jaivial.github.io/slimdesign-site/). Run after a successful landing build.
set -euo pipefail
src=$HOME/slimdesign-landing/web/dist
site=$(cd "$(dirname "$0")" && pwd)
[ -f "$src/index.html" ] || { echo "no build at $src" >&2; exit 1; }
cd "$site"
git pull -q --ff-only
find . -mindepth 1 -maxdepth 1 ! -name .git ! -name README.md ! -name publish.sh ! -name .nojekyll -exec rm -rf {} +
cp -a "$src/." .
touch .nojekyll
git add -A
if git diff --cached --quiet; then echo "nothing to publish"; exit 0; fi
git commit -qm "Publish landing build $(date -Is)"
git push -q
echo "published: https://jaivial.github.io/slimdesign-site/"
