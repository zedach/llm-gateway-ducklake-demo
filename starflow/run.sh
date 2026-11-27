#!/bin/sh
# Run the three transforms, then repeat every STARFLOW_INTERVAL_SEC seconds.
#   run.sh          the loop (the container's entrypoint)
#   run.sh once     a single cycle; exits with its status
#   run.sh health   exit 0 if a cycle succeeded within the last 3 intervals (the healthcheck)
#
# The project is mounted read-only at /project-src. Starflow writes into its project folder
# (build files, and it may rewrite metadata files), so each cycle runs on a fresh copy in /tmp:
# the repository's files are never modified, and edits to them apply from the next cycle.
set -u
INTERVAL="${STARFLOW_INTERVAL_SEC:-120}"
TASKS="analytics.daily_team_spend,analytics.budget_burn,analytics.cost_anomalies"
SRC="${STARFLOW_PROJECT_SRC:-/project-src}"
WORK=/tmp/starflow-project
LOCK=/tmp/starflow-cycle.lock
MARKER=/tmp/starflow-cycle-ok

cycle() {
  # One cycle at a time: `run.sh once` waits for the loop's cycle to end (TRUNCATE + INSERT
  # from two cycles interleaved would double the rows).
  while ! mkdir "$LOCK" 2>/dev/null; do sleep 1; done
  rm -rf "$WORK" && mkdir -p "$WORK" && cp -R "$SRC/." "$WORK/"
  ref_date="$(date -u +%Y-%m-%d)"
  (cd "$WORK" && SL_ROOT="$WORK" /app/starlake.sh transform --name "$TASKS" --options "ref_date=$ref_date")
  status=$?
  rmdir "$LOCK"
  echo "[starflow] cycle ref_date=$ref_date status=$status"
  # Healthcheck marker: its age is the time since the last successful cycle.
  if [ "$status" -eq 0 ]; then touch "$MARKER"; fi
  return $status
}

case "${1:-}" in
  once)
    cycle
    exit $?
    ;;
  health)
    [ -f "$MARKER" ] || exit 1
    age=$(( $(date +%s) - $(date -r "$MARKER" +%s) ))
    [ "$age" -le $(( 3 * INTERVAL )) ]
    exit $?
    ;;
esac

# The container's /tmp survives a restart: a lock or marker left by a stop mid-cycle is stale,
# since no cycle can be running before this loop starts.
rmdir "$LOCK" 2>/dev/null
rm -f "$MARKER"
while true; do
  cycle || true
  sleep "$INTERVAL"
done
