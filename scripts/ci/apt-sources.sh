#!/usr/bin/env bash
# CI: drop the GitHub runner image's packages.microsoft.com apt sources before anything runs `apt-get update`
# (our own installs and `playwright install --with-deps`). Nothing we install comes from them, and when that host
# answers 403 the update aborts with "no longer signed" and fails the step (#620: the staging smoke never ran).
# apps/web's `e2e` and `load` scripts call it under CI (make smoke, acceptance-staging, e2e-ci, load); a workflow step
# that runs apt itself calls it first. Idempotent; a no-op where no such source exists.
# Usage: bash scripts/ci/apt-sources.sh
set -euo pipefail
shopt -s nullglob
for f in /etc/apt/sources.list.d/*.list /etc/apt/sources.list.d/*.sources; do
  if grep -q 'packages\.microsoft\.com' "$f"; then
    echo "apt-sources: removing $f (packages.microsoft.com)"
    sudo rm -f "$f"
  fi
done
