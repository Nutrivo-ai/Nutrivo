#!/usr/bin/env bash
# Wait while a run of another workflow that started before this run is still in progress, so the nightly suite and a
# staging deploy never touch staging at the same time (a deploy switching the Vercel alias mid-test failed the nightly
# of 6 Dec 2026, #458). Whichever attempt started first goes first: this run waits only for runs of the other workflow
# that are not completed (queued, waiting, pending or in progress) and whose current attempt started before this one
# (run_started_at, which GitHub resets on a re-run; created_at keeps the first attempt's time), the lower run id first
# on a tie. So two runs can never wait for each other. After max_minutes it carries on with a warning rather than fail
# or wait forever. A failed lookup while waiting is retried at the next interval; only after 5 in a row does it carry
# on, with a warning.
# A GitHub concurrency group is not used on purpose: it keeps one pending run per group, and a newer one cancels it.
#
# Usage: scripts/deploy/wait-for-earlier-runs.sh <workflow file, e.g. deploy-staging.yml> <max minutes>
# Needs GH_TOKEN (actions: read), GITHUB_REPOSITORY and GITHUB_RUN_ID, as every Actions job has.
set -euo pipefail
workflow="$1"
max_minutes="$2"
interval="${WAIT_INTERVAL_SECONDS:-60}"

mine="$(gh api "repos/$GITHUB_REPOSITORY/actions/runs/$GITHUB_RUN_ID" --jq .run_started_at)"
deadline=$(( $(date +%s) + max_minutes * 60 ))
# Runs of $workflow that are not completed and whose current attempt started before this one (the lower id on a tie).
filter="[.workflow_runs[] | select(.id != $GITHUB_RUN_ID and .status != \"completed\"
          and (.run_started_at < \"$mine\" or (.run_started_at == \"$mine\" and .id < $GITHUB_RUN_ID)))
         | .html_url] | join(\" \")"
failures=0
while :; do
  # No status filter: GitHub's filter takes one status, and a queued or waiting run is as much in the way.
  if ! earlier="$(gh api "repos/$GITHUB_REPOSITORY/actions/workflows/$workflow/runs?per_page=50" --jq "$filter")"; then
    failures=$((failures + 1))
    echo "::warning::lookup of $workflow runs failed ($failures)"
    if [ "$failures" -ge 5 ]; then echo "::warning::giving up after 5 failed lookups, carrying on"; exit 0; fi
    sleep "$interval"
    continue
  fi
  failures=0
  if [ -z "$earlier" ]; then
    echo "no earlier $workflow run queued or in progress"
    exit 0
  fi
  if [ "$(date +%s)" -ge "$deadline" ]; then
    echo "::warning::still in progress after $max_minutes min, carrying on: $earlier"
    exit 0
  fi
  echo "waiting for $earlier"
  sleep "$interval"
done
