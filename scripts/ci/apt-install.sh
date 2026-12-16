#!/usr/bin/env bash
# Installs Ubuntu packages on a GitHub runner without letting a third-party apt source fail the job (#616: on 15 Dec
# packages.microsoft.com answered 403 to `apt-get update`, the ci load job went red and the T-218 migration never
# reached staging). `apt-get update` exits non-zero when any one source fails, even after the Ubuntu indexes we need
# were fetched, so it is retried and then only warned about; the install itself is retried and still fails the step.
# Usage: bash scripts/ci/apt-install.sh <package>...
set -uo pipefail
[ "$#" -gt 0 ] || { echo "usage: $0 <package>..." >&2; exit 2; }
SUDO=""; [ "$(id -u)" -eq 0 ] || SUDO="sudo"
ATTEMPTS="${APT_ATTEMPTS:-3}"; PAUSE="${APT_PAUSE:-10}"

for i in $(seq 1 "$ATTEMPTS"); do
  if $SUDO apt-get update; then break; fi
  if [ "$i" -lt "$ATTEMPTS" ]; then sleep "$PAUSE"
  else echo "::warning::apt-get update failed $ATTEMPTS times; installing from the indexes that were fetched"; fi
done

for i in $(seq 1 "$ATTEMPTS"); do
  if $SUDO apt-get install -y "$@"; then exit 0; fi
  [ "$i" -lt "$ATTEMPTS" ] && sleep "$PAUSE"
done
echo "::error::apt-get install $* failed $ATTEMPTS times"
exit 1
