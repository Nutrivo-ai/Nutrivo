#!/usr/bin/env bash
# The Render one-off job of nutrivo-load-staging (render.yaml, scripts/load/Dockerfile): the staging load test from
# Frankfurt. nightly.yml's staging-load starts it through scripts/load/render_run.py with a nonce, then reads the report
# this prints back from the job's logs. Usage: render-job.sh <nonce>
# Without a nonce (the cron job's own yearly schedule, or "Trigger Run" in the dashboard) it does nothing: staging is
# loaded only when the nightly asks.
set -uo pipefail
NONCE="${1:-}"
cd "$(dirname "$0")/../.."
if [ -z "$NONCE" ]; then
  echo "nutrivo-load-staging: the load runs only when nightly.yml's staging-load starts it (scripts/load/render_run.py)"
  exit 0
fi
echo "nutrivo-load-staging: commit ${RENDER_GIT_COMMIT:-unknown}, instance ${RENDER_INSTANCE_ID:-unknown}"
status=0
# The canonical names, as the GitHub job's Infisical step gives them (config/secret-aliases.env).
scripts/env/with-aliases.sh bash scripts/load/run.sh staging || status=$?
# The report goes to the logs whatever the result: a failed budget must still be read in the nightly.
python3 scripts/load/render_run.py emit --nonce "$NONCE" --reports reports || status=1
exit "$status"
