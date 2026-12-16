#!/usr/bin/env bash
# CI: start the local Supabase stack. Usage: supabase-start.sh db start | supabase-start.sh start -x studio,...
#
# A runner sometimes refused the start with "failed to bind host port for 0.0.0.0:54322 ... address already in use"
# while nothing listened on 54320-54329 (#593, #597). The stack's ports lie inside Linux's ephemeral port range
# (32768-60999 by default), so an outbound connection, such as one of the image pulls the start makes just before
# binding, can be given 54322 as its local port. It shows as ESTABLISHED or TIME_WAIT, not LISTEN, and TIME_WAIT lasts
# about 60 s, so a quick retry can hit it again. So:
# 1. Reserve 54320-54329 from the ephemeral range before anything starts (appended to what is already reserved).
# 2. On a failure, log every socket on those ports in any state, the containers and the networks. Then stop the
#    stack, remove leftover supabase_* containers and networks, wait for the ports to free, and retry with backoff.
#    At most 3 attempts.
set -uo pipefail
cd "$(dirname "$0")/../.."

PORTS_LO=54320 PORTS_HI=54329
ATTEMPTS=3
BACKOFF=${SUPABASE_START_BACKOFF:-10}       # seconds; attempt n waits n × BACKOFF after the ports free
FREE_WAIT=${SUPABASE_START_FREE_WAIT:-90}   # seconds to wait for sockets on the ports to go (TIME_WAIT is about 60)

reserve_ports() {
  local f=/proc/sys/net/ipv4/ip_local_reserved_ports cur
  [ -r "$f" ] || return 0
  cur=$(cat "$f")
  if sudo -n sysctl -q -w "net.ipv4.ip_local_reserved_ports=${cur:+$cur,}$PORTS_LO-$PORTS_HI"; then
    echo "reserved ports now: $(cat "$f") (ephemeral range: $(cat /proc/sys/net/ipv4/ip_local_port_range))"
  else
    echo "::warning::could not reserve $PORTS_LO-$PORTS_HI from the ephemeral port range; continuing"
  fi
}

port_sockets() { sudo -n ss -Htanp "( sport >= :$PORTS_LO and sport <= :$PORTS_HI )" 2>/dev/null; }

diagnose() {
  echo "sockets on $PORTS_LO-$PORTS_HI, any state:"
  port_sockets || true
  echo "containers:"; docker ps -a --format '{{.Names}} {{.Status}} {{.Ports}}' || true
  echo "networks:"; docker network ls --filter name=supabase || true
}

clean() {
  supabase stop --no-backup || true
  docker ps -aq --filter name=supabase_ | xargs -r docker rm -f || true
  docker network ls -q --filter name=supabase_ | xargs -r docker network rm || true
}

wait_ports_free() {
  local waited=0
  while [ -n "$(port_sockets)" ]; do
    if [ "$waited" -ge "$FREE_WAIT" ]; then
      echo "::warning::sockets still on $PORTS_LO-$PORTS_HI after ${FREE_WAIT}s"
      return 1
    fi
    sleep 1; waited=$((waited + 1))
  done
  echo "ports $PORTS_LO-$PORTS_HI free after ${waited}s"
}

reserve_ports
for attempt in $(seq 1 "$ATTEMPTS"); do
  supabase "$@" && exit 0
  echo "::warning::supabase $* failed (attempt $attempt of $ATTEMPTS)"
  diagnose
  clean
  if [ "$attempt" -lt "$ATTEMPTS" ]; then
    wait_ports_free || true
    sleep $((attempt * BACKOFF))
  fi
done
echo "::error::supabase $* failed $ATTEMPTS times; the diagnostics above show what held the ports"
exit 1
