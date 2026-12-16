#!/usr/bin/env bash
# CI: drop the GitHub runner image's packages.microsoft.com apt sources before anything runs `apt-get update`
# (our own installs and `playwright install --with-deps`). Nothing we install comes from them, and when that host
# answers 403 the update aborts with "no longer signed" and fails the step (#620: the staging smoke never ran).
# Called by deploy-staging's smoke step before `playwright install --with-deps`, and by apps/web's `e2e` and `load`
# scripts under CI. Workflow steps that run apt-get directly (ci, nightly) do not call it yet (#616 wires those). Idempotent; a no-op where no such source exists.
# Usage: bash scripts/ci/apt-sources.sh
set -euo pipefail
shopt -s nullglob
for f in /etc/apt/sources.list.d/*.list /etc/apt/sources.list.d/*.sources; do
  if grep -q 'packages\.microsoft\.com' "$f"; then
    echo "apt-sources: removing $f (packages.microsoft.com)"
    sudo rm -f "$f"
  fi
done
