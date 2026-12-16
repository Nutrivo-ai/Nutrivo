#!/usr/bin/env bash
# Nightly schema drift: staging's schema must equal the migrations staging has applied. Run from the repo root after
# `supabase link`. A migration on main that staging has not applied yet is pending, not drift (#616: ci on the T-218
# merge went red on an apt mirror, deploy-staging skipped it, and the nightly reported the undeployed migration as
# drift); it is listed as a warning and left out of the diff. Still a failure: a version staging applied that main does
# not have, a change to the schema that no applied migration explains, a failed list or a failed diff.
# Env: SUPABASE (the CLI, default `supabase`), DRIFT_SCHEMAS (default app,ref,private,public).
set -euo pipefail
SUPABASE="${SUPABASE:-supabase}"
SCHEMAS="${DRIFT_SCHEMAS:-app,ref,private,public}"

list="$($SUPABASE migration list --linked)"
# CLI 2.120 prints either JSON ({"migrations":[{"local":…,"remote":…}]}, when it detects an agent) or a table whose rows
# are `Local | Remote | Time` with each value in backticks. Both are read; a version is 14 digits.
if printf '%s' "$list" | grep -q '^[[:space:]]*{'; then
  remote="$(printf '%s\n' "$list" | jq -r '.migrations[] | .remote // empty' | grep -E '^[0-9]{14}$' | sort -u || true)"
else
  remote="$(printf '%s\n' "$list" | awk -F'|' 'NF>=3 { gsub(/[ `]/,"",$2); if ($2 ~ /^[0-9]{14}$/) print $2 }' | sort -u)"
fi
local_versions="$(ls supabase/migrations/*.sql | sed -E 's#.*/([0-9]{14})_.*#\1#' | grep -E '^[0-9]{14}$' | sort -u)"
[ -n "$remote" ] || { echo "::error::no applied migrations read from 'supabase migration list --linked'"; exit 1; }

unknown="$(comm -13 <(printf '%s\n' "$local_versions") <(printf '%s\n' "$remote"))"
if [ -n "$unknown" ]; then
  echo "::error::staging applied migrations that main does not have: $(echo $unknown)"
  exit 1
fi

work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT
cp -R supabase "$work/supabase"
pending="$(comm -23 <(printf '%s\n' "$local_versions") <(printf '%s\n' "$remote"))"
if [ -n "$pending" ]; then
  echo "::warning::migrations on main not yet applied to staging (deploy pending or skipped): $(echo $pending)"
  for v in $pending; do rm -f "$work"/supabase/migrations/"$v"_*.sql; done
fi

diff="$($SUPABASE db diff --linked -s "$SCHEMAS" --workdir "$work")"   # a failed diff fails the script
if [ -n "$(printf '%s\n' "$diff" | grep -v '^--' | grep -v '^$' || true)" ]; then
  echo "::error::staging schema differs from its applied migrations:"
  printf '%s\n' "$diff"
  exit 1
fi
echo "no drift: staging equals its $(printf '%s\n' "$remote" | wc -l | tr -d ' ') applied migrations"
