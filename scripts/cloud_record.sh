#!/usr/bin/env bash
# Record the Delhi GTFS-RT feed on a Linux box (e.g. a Claude Code cloud session) and push
# one bronze Parquet file per finished UTC hour to the `recordings` branch on GitHub.
#
#   DTS_API_KEY=... bash scripts/cloud_record.sh preflight   # checks only, ~10 s
#   DTS_API_KEY=... bash scripts/cloud_record.sh run         # record + hourly push (blocks)
#   bash scripts/cloud_record.sh status                      # one-line health summary
#
# Env knobs: DURATION_HOURS (default 72; DURATION_S overrides, for tests), REC_BRANCH (default recordings),
#            PUBLISH_EVERY_S (default 900), POLL_INTERVAL_S (default 15).
# Safe to re-run: the recorder skips nothing it already has, and publishing is idempotent.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
REC_BRANCH="${REC_BRANCH:-recordings}"
DURATION_HOURS="${DURATION_HOURS:-72}"
PUBLISH_EVERY_S="${PUBLISH_EVERY_S:-900}"
export POLL_INTERVAL_S="${POLL_INTERVAL_S:-15}"
FEED_URL="${DTS_VEHICLE_POSITIONS_URL:-https://dts-backend.transportstack.in/api/dataset/otd/get-file?agency=delhi-buses&category=realtime_gtfs&filename=VehiclePositions.pb}"
RAW="data/raw"; BRONZE="data/bronze"; LOGS="data/logs"; WT="$ROOT/../recordings-wt"
PY="python3"
# One id per BOX, not per run -- the name is historical. It is written once and reused, so a
# recorder restarted inside the same container keeps the first run's id and its files imply a
# continuity that isn't there. That is deliberate and must stay: `run` and `publish` are separate
# subcommands and both derive PART from it, so regenerating it per invocation would make a
# standalone `publish` write a second file for an hour the recorder is already writing.
# What it does buy is the thing that matters: a *different* box (a fresh cloud session, the
# laptop) gets a different id, so it can never overwrite hours another one published.
# To tell real runs apart, use the `recorder started` lines in data/logs/cloud_record.log.
mkdir -p data
[ -f data/run_id ] || date -u +%Y%m%dT%H%M%SZ > data/run_id
RUN_ID="$(cat data/run_id)"
PART="part-$RUN_ID.parquet"

log() { echo "$(date -u +%FT%TZ) [cloud_record] $*" | tee -a "$LOGS/cloud_record.log"; }
mkdir -p "$RAW" "$BRONZE" "$LOGS"

setup_python() {
  if command -v uv >/dev/null 2>&1; then
    uv sync -q && PY="uv run --no-sync python"
  else
    # shellcheck disable=SC1091  # the activate script does not exist until the line before
    $PY -m venv .venv-cloud && . .venv-cloud/bin/activate && PY="python"
    pip -q install gtfs-realtime-bindings httpx python-dotenv pyarrow pandas duckdb
  fi
}

preflight() {
  [ -n "${DTS_API_KEY:-}" ] || { echo "FAIL: DTS_API_KEY is not set in the environment"; exit 2; }
  local out code ctype size
  out=$(curl -sS -m 30 -o /tmp/vp_check.pb -H "x-api-key: $DTS_API_KEY" \
        -w "%{http_code} %{content_type} %{size_download}" "$FEED_URL" 2>&1) || {
    echo "FAIL: cannot reach the feed host ($out). Network access probably blocks"
    echo "      dts-backend.transportstack.in: allow it in the cloud environment settings."; exit 3; }
  read -r code ctype size <<<"$out"
  [ "$code" = "200" ] || { echo "FAIL: HTTP $code from feed: $(head -c 200 /tmp/vp_check.pb)"; exit 4; }
  case "$ctype" in *octet-stream*|*protobuf*) ;; *) echo "FAIL: unexpected content-type $ctype"; exit 4;; esac
  echo "OK: feed reachable, HTTP 200, $size bytes"
  git ls-remote --exit-code origin >/dev/null || { echo "FAIL: cannot reach git remote origin"; exit 5; }
  echo "OK: git remote reachable ($(git remote get-url origin))"
  echo "OK: free disk $(df -h . | awk 'NR==2{print $4}')"
}

setup_worktree() {
  git fetch -q origin "$REC_BRANCH" 2>/dev/null || true
  if [ -d "$WT/.git" ] || [ -f "$WT/.git" ]; then return; fi
  if git rev-parse -q --verify "origin/$REC_BRANCH" >/dev/null; then
    git worktree add -q -B "$REC_BRANCH" "$WT" "origin/$REC_BRANCH"
  else  # first run ever: create an orphan branch holding only recordings
    git worktree add -q --detach "$WT"
    ( cd "$WT" && git checkout -q --orphan "$REC_BRANCH" && git rm -rqf . && \
      printf '%s\n' "# Delhi GTFS-RT recordings" "" \
        "Bronze Parquet per UTC hour: \`date=YYYY-MM-DD/hour=HH/part-<run_id>.parquet\` (one file per recording box, reused across restarts;" "read with a glob such as \`date=*/hour=*/*.parquet\` and dedupe on (vehicle_id, vehicle_ts))." \
        "Rows = one vehicle position per feed snapshot (schema: ingest/to_parquet.py on main)." \
        "Recorded by scripts/cloud_record.sh. Hours can be partial if the recorder restarted." \
        > README.md && git add README.md && git commit -qm "recordings: init branch" && \
      git push -q -u origin "$REC_BRANCH" )
  fi
}

publish() {
  # convert, then copy every *finished* hour (not the current one) into the branch
  $PY -m ingest.to_parquet --raw-dir "$RAW" --out-dir "$BRONZE" >>"$LOGS/to_parquet.log" 2>&1 || {
    log "to_parquet failed (see $LOGS/to_parquet.log)"; return 0; }
  local now_part; now_part="date=$(date -u +%F)/hour=$(date -u +%H)"
  local n=0
  while IFS= read -r f; do
    local part="${f#"$BRONZE"/}"; part="${part%/positions.parquet}"
    [ "$part" = "$now_part" ] && continue
    mkdir -p "$WT/$part"
    if ! cmp -s "$f" "$WT/$part/$PART"; then cp "$f" "$WT/$part/$PART"; n=$((n+1)); fi
  done < <(find "$BRONZE" -name positions.parquet | sort)
  if [ "$n" -gt 0 ]; then
    ( cd "$WT" && git add -A && git commit -qm "recordings: $n hour file(s) up to $(date -u +%FT%H:00Z)" )
    push_retry "$n hour file(s)"
  fi
  # free disk: raw snapshots of hours that are published and older than 2 hours
  local cutoff; cutoff=$(date -u -d '-2 hours' +%F/%H)
  for d in "$RAW"/date=*/hour=*; do
    [ -d "$d" ] || continue
    local dh; dh="$(basename "$(dirname "$d")" | cut -d= -f2)/$(basename "$d" | cut -d= -f2)"
    [[ "$dh" < "$cutoff" ]] && [ -f "$WT/${d#"$RAW"/}/$PART" ] && rm -rf "$d"
  done
  return 0
}

recorder_alive() { [ -f data/recorder.pid ] && kill -0 "$(cat data/recorder.pid)" 2>/dev/null; }

start_recorder() {
  nohup "$PY" -m ingest.recorder --raw-dir "$RAW" --log-file "$LOGS/recorder.log" \
    >>"$LOGS/recorder.stdout.log" 2>&1 &
  echo $! > data/recorder.pid
  log "recorder started pid $(cat data/recorder.pid)"
}

status() {
  local hb="$RAW/_heartbeat.json"
  echo "recorder: $(recorder_alive && echo "alive pid $(cat data/recorder.pid)" || echo DEAD)"
  [ -f "$hb" ] && echo "heartbeat: $(tr -d '\n ' < "$hb")"
  echo "raw hours on disk: $(find "$RAW" -mindepth 2 -maxdepth 2 -type d 2>/dev/null | wc -l)"
  [ -d "$WT" ] && echo "published files: $(find "$WT" -name "*.parquet" | wc -l) (this run: $(find "$WT" -name "$PART" | wc -l)), last commit: $(cd "$WT" && git log -1 --format='%cd %s' --date=iso)"
  echo "disk free: $(df -h . | awk 'NR==2{print $4}')"
}

run() {
  preflight
  setup_python
  setup_worktree
  local end=$(( $(date +%s) + ${DURATION_S:-$((DURATION_HOURS * 3600))} ))
  recorder_alive || start_recorder
  log "recording until $(date -u -d "@$end" +%FT%TZ) (branch $REC_BRANCH)"
  while [ "$(date +%s)" -lt "$end" ]; do
    sleep "$PUBLISH_EVERY_S"
    if ! recorder_alive; then log "recorder died, restarting"; start_recorder; fi
    publish
  done
  kill "$(cat data/recorder.pid)" 2>/dev/null || true
  sleep 2
  # final publish includes the last (partial) hour
  $PY -m ingest.to_parquet --raw-dir "$RAW" --out-dir "$BRONZE" >>"$LOGS/to_parquet.log" 2>&1 || true
  publish_all
  log "done"
}

# Push the worktree's commit, rebasing onto whatever another writer put there first.
# Returns non-zero if every attempt failed, so callers do not log a success that did not happen.
push_retry() {
  local what="$1" i
  for i in 1 2 3 4; do
    if ( cd "$WT" && git push -q origin "$REC_BRANCH" ); then log "pushed $what"; return 0; fi
    log "push failed (try $i), retrying"; sleep $((i * 20))
    ( cd "$WT" && git pull -q --rebase origin "$REC_BRANCH" ) || true
  done
  log "PUSH FAILED after 4 tries: $what is committed locally but not on $REC_BRANCH"
  return 1
}

publish_all() {
  local n=0
  while IFS= read -r f; do
    local part="${f#"$BRONZE"/}"; part="${part%/positions.parquet}"
    mkdir -p "$WT/$part"
    cmp -s "$f" "$WT/$part/$PART" || { cp "$f" "$WT/$part/$PART"; n=$((n+1)); }
  done < <(find "$BRONZE" -name positions.parquet | sort)
  if [ "$n" -gt 0 ]; then
    ( cd "$WT" && git add -A && git commit -qm "recordings: final $n file(s)" )
    # The same retry as the hourly push, and for a better reason: this is the last partial hour,
    # and if it does not land nothing will push it later. Another writer can be on this branch --
    # the laptop's own compaction task also pushes here -- so a rejected push is expected, not
    # exceptional, and a rebase is the whole fix.
    push_retry "final $n file(s)"
  fi
}

case "${1:-run}" in
  preflight) preflight ;;
  run) run ;;
  status) status ;;
  publish) setup_python; setup_worktree; publish ;;
  *) echo "usage: $0 preflight|run|status|publish"; exit 1 ;;
esac
