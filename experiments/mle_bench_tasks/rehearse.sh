#!/usr/bin/env bash
# The zero-spend rehearsal of the MLE-bench screen on containers (family plan, Task 9; the ladder plan's Task 7 is
# its model). Nothing reaches a model vendor and nothing is spent: the passthrough runs in its rehearsal mode (a
# canary it makes itself, no token file) in front of the ladder's stand-in API, and the launcher runs as a
# rehearsal (LH_REHEARSAL), through this kit's wrapper. The real pinned CLI runs in the agent's container (Harbor
# installs it at setup, on the open network, as in every attempt), the relay and the egress sidecar are real, and
# the verifier grades with the benchmark's grader. Steps, each recorded under $RUN = ~/mle-cache/rehearsal/<run>:
#  1. images: qualify.sh on the fixture under the task name rh-<run> (the images, the withholding result, the ten
#     lines), in $RUN/qualify;
#  2. packages: wrap.py's attempt package of the fixture under the two names rh-a and rh-b, both on those images,
#     put where the launcher reads them (~/mle-cache/packages/<name>/x);
#  3. copy: both kits copied to $RUN/main (a git repository of its own) by `rehearse.py prepare`, whose CPU tranche
#     screen-cpu holds rh-a and rh-b, one attempt at a time, the agent's limit times $MULTIPLIER; the launcher runs
#     from $RUN/co, a detached worktree of it, so the round reads' "main worktree" is the copy, not this checkout;
#  4. stage one (screen-cpu, $RUN/s1): the canary test, then the launcher, one stand-in scenario per start
#     ($PLAN1, set by `rehearse.py watch`): a session that ends with a submission and is graded, one at the dollar
#     cap, one cut by the stand-in's usage limit and its slot run again after the reset, one past the shortened
#     limit, one during which the launcher is killed (SIGKILL) and then reconciled by the next launch. The reads the
#     launcher waits for are written to $RUN/s1/ledger.md as a person would: the smoke read after the ladder's smoke
#     checks (`rehearse.py smoke`), the pilot's figures and read, the round-one read, and rulings for the planned
#     holds only (`rehearse.py rule`: the cuts threshold, the allowance guard's reading); any other hold ends here;
#  5. stage two: `make_criterion.py stage-two cpu` from stage one's export, committed in the copy, then run as
#     stage one ($RUN/s2, $PLAN2);
#  6. checks: the canary test after; the smoke checks of both smokes; the export of an agent container's file system
#     into token_scan.py timed (a container of the agent image with $EXPORT_MB MB written); the screen readout; and
#     `rehearse.py verify`: each start served its planned scenario and ended on its row, the cut slot ran again, and
#     the one planned kill is the only launch that exited 137 ($RUN/verify.txt).
# Usage: rehearse.sh <run> (1 to 9 lower-case letters and digits). Env: PY (python3), IMAGES_FROM (an earlier run's
# qualify directory whose images are still in the store: step 1 is skipped), MULTIPLIER (0.0125, so the
# agent's limit is 1,080 s), EXPORT_MB (2048). Refuses (exit 2) with a spend or credential variable set, or a run
# that exists. Exit 0 when both stages end with the schedule done and every check passes, 1 otherwise.
set -uo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
LADDER_KIT=$REPO/experiments/long_horizon_tasks
TINY=$REPO/tests/experiments/fixtures/mle_bench/tiny-tabular
MLE=$HOME/mle-cache
PY=${PY:-python3} MULTIPLIER=${MULTIPLIER:-0.0125} EXPORT_MB=${EXPORT_MB:-2048}
NAMES=(rh-a rh-b)
PLAN1=submit,budget,usage_limit,submit,timeout,submit+kill,submit
PLAN2=submit,submit,submit,submit,submit,submit
USAGE_RESET_S=60  # the stand-in's usage limit resets this long after its 429; starts reopen 300 s after that
TODAY=$(date +%F)

refuse() { echo "rehearse.sh: refused: $*" >&2; exit 2; }
log() { echo "$(date -Is) $*" | tee -a "$RUN/rehearse.log"; }
die() { log "stop: $*"; exit 1; }

preflight() {
  [ $# = 1 ] && [[ $1 =~ ^[a-z0-9]{1,9}$ ]] || refuse "usage: rehearse.sh <run: 1 to 9 lower-case letters and digits>"
  local name
  for name in LH_SPEND_AUTHORIZED LH_MANIFEST_SHA256 LH_RUNTIME_COMMIT LH_TOKEN_FILE CLAUDE_CODE_OAUTH_TOKEN \
    ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN ORC_TEST_ALLOW_REAL_PROVIDERS LH_PROBE_SPEND_AUTHORIZED; do
    [ -z "${!name:-}" ] || refuse "$name is set: a rehearsal holds no credential and spends nothing"
  done
  RUN=$MLE/rehearsal/$1 RUN_NAME=$1
  [ ! -e "$RUN" ] || refuse "$RUN exists; use a new run name"
  [ -d "$MLE/recordings" ] && [ ! -L "$MLE/recordings" ] || refuse "no $MLE/recordings (qualify.sh's setup makes it)"
  mkdir -m 700 -p "$MLE/rehearsal" && mkdir -m 700 "$RUN" "$RUN/logs" || refuse "$RUN cannot be made"
  CO=$RUN/co
}

# ---- 1 to 3: images, packages, the kit copy -------------------------------------------------------------------

images() {
  if [ -n "${IMAGES_FROM:-}" ]; then
    Q=$IMAGES_FROM  # an earlier run's qualify directory, its images still in the store (a rerun after a fix)
  else
    Q=$RUN/qualify
    OUT=$Q PY=$PY "$HERE/qualify.sh" "rh-$RUN_NAME" "$TINY/competition" "$(dirname "$TINY")" > "$RUN/logs/qualify.out" \
      2>&1 || die "qualify.sh on the fixture did not print ten ok lines ($RUN/logs/qualify.out)"
  fi
  AGENT=$($PY -I -c 'import json, sys; print(json.load(open(sys.argv[1]))["images"]["agent"])' "$Q/packages.json")
  VERIFIER=$($PY -I -c 'import json, sys; print(json.load(open(sys.argv[1]))["images"]["verifier"])' "$Q/packages.json")
  podman image exists "$AGENT" && podman image exists "$VERIFIER" || die "the images of $Q are not in the store"
  log "images ($Q): $AGENT $VERIFIER"
}

packages() {
  local name
  mkdir -m 700 -p "$MLE/packages" "$RUN/packages"
  for name in "${NAMES[@]}"; do
    "$PY" -I "$HERE/wrap.py" packages "$TINY/competition" "$(dirname "$TINY")" "$RUN/packages/$name" --name "$name" \
      --class cpu --agent-image "$AGENT" --verifier-image "$VERIFIER" > "$RUN/packages/$name.json" \
      2>> "$RUN/logs/packages.err" || die "wrap.py packages $name"
    rm -rf "${MLE:?}/packages/$name" && mkdir -p "$MLE/packages/$name" \
      && cp -r "$RUN/packages/$name/attempt" "$MLE/packages/$name/x" || die "the package of $name in the cache"
  done
}

copy() {
  local args=() n
  for n in "${NAMES[@]}"; do args+=(--package "$n=$RUN/packages/$n.json"); done
  "$PY" -I "$HERE/rehearse.py" prepare "$RUN/main" --withholding "$Q/withholding.json" --multiplier "$MULTIPLIER" \
    "${args[@]}" > "$RUN/logs/prepare.out" 2>&1 || die "rehearse.py prepare ($RUN/logs/prepare.out)"
  commit "the kit copy for rehearsal $RUN_NAME"
  git -C "$RUN/main" worktree add -q --detach "$CO" >> "$RUN/rehearse.log" 2>&1 || die "the copy's worktree"
}

commit() {
  git -C "$RUN/main" init -q -b main 2> /dev/null
  git -C "$RUN/main" add -A && git -C "$RUN/main" -c user.name=rehearsal -c user.email=rehearsal@invalid \
    commit -q -m "$1" || die "commit in the copy: $1"
}

# ---- the stand-in API, the passthrough, the launcher ------------------------------------------------------------

start_bg() {  # <out file> <command...>: started in its own session; prints the pid once the output says listening
  setsid "${@:2}" >> "$1" 2>&1 < /dev/null &
  local pid=$! i
  for i in $(seq 600); do
    grep -q listening "$1" 2> /dev/null && { echo "$pid"; return 0; }
    kill -0 "$pid" 2> /dev/null || break
    sleep 0.1
  done
  return 1
}

stub() {
  echo submit > "$RUN/scenario" && : > "$RUN/stub.jsonl"
  STUB=$(start_bg "$RUN/logs/stub.out" "$PY" -I "$HERE/rehearse.py" stub --unix "$RUN/stub.sock" \
    --scenario-file "$RUN/scenario" --log "$RUN/stub.jsonl" --delay "$USAGE_RESET_S") || die "the stand-in API"
}

screen_exec() {  # <reh> <args...>: becomes the copy's wrapper in rehearsal mode, from an empty environment
  cd "$CO" && exec env -i HOME="$HOME" PATH=/usr/bin:/bin XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}" \
    LH_REHEARSAL="$1" "$PY" -I "$CO/experiments/mle_bench_tasks/screen.py" "${@:2}"
}
screen() { (screen_exec "$@"); }

label() { sha256sum "$CO/experiments/mle_bench_tasks/manifests/$1.json" | cut -d' ' -f1; }
row() { printf '| %s | %s | %s |\n' "$TODAY" "$2" "$3" >> "$1/ledger.md"; log "ledger row: $2 | $3"; }

canary() {  # <reh> <when>: the token scanner's canary test over the launcher's round-read file set (ladder.file_set:
  # the state, ~/mle-cache/recordings, the copy and its worktree) and this run's other records. The agents'
  # transcript directory, the last part of that file set, is left out here: about 16 GB on this machine, a scan of
  # 40 minutes; the launcher's own read of the whole set at every round reads it (its round_scan events)
  local out=$1/canary-$2.txt code=0 plant=$1/plant-$2
  mkdir -m 700 "$plant"
  "$PY" -I "$LADDER_KIT/token_scan.py" canary --jobs 8 --fingerprint "$1/state/passthrough/fingerprint.json" \
    --canary "$1/canary" "$plant" "$1/state" "$MLE/recordings" "$RUN/main" "$CO" "$RUN/logs" "$RUN/stub.jsonl" "$Q" \
    > "$out" 2>&1 || code=$?
  echo "exit $code" >> "$out"
  log "canary test ($2, $1): exit $code; $(grep -E '^(scanned|canary:)' "$out" | tr '\n' ' ')"
  return $code
}

allowance() {  # <reh> <what> <args...>: the owner's inputs, a reading, the pilot's figures (stand-ins)
  screen "$1" "$TRANCHE" allowance "${@:2}" >> "$1/allowance.out" 2>&1 || die "allowance ${*:2}"
}

reading() { allowance "$1" reading --weekly 0 --weekly-reset $(($(date +%s) + 6 * 86400)) --five 0 \
  --five-reset $(($(date +%s) + 5 * 3600)); }

launch() {  # <reh> <n>: one launch, its pid in <reh>/launcher.pid for the watcher; its exit code
  local out=$1/launch-$2.out code=0
  (screen_exec "$1" "$TRANCHE" launch) > "$out" 2>&1 &  # the subshell becomes the launcher: $! is its pid
  echo $! > "$1/launcher.pid"
  wait $! || code=$?
  return $code
}

smoke_read() {  # <reh>: the ladder's smoke checks on the smoke's records, then the read a person writes
  local verdict=pass
  "$PY" -I "$HERE/rehearse.py" smoke "$1/state" "$CO/experiments/mle_bench_tasks/tranches/$TRANCHE/ladder.json" \
    > "$1/smoke-checks.txt" 2>&1 || verdict=fail
  log "smoke checks: $verdict ($(grep -c ': ok' "$1/smoke-checks.txt") ok)"
  row "$1" "Smoke read" "$(label "$TRANCHE") $verdict"
  [ $verdict = pass ]
}

ruled() {  # <reh>: rows and a resume for the planned holds only
  local rows
  rows=$("$PY" -I "$HERE/rehearse.py" rule "$CO" "$TRANCHE" "$1" "$TODAY" --allow cuts 2>> "$RUN/rehearse.log") \
    || { log "a hold the rehearsal does not rule (above)"; return 1; }
  grep '^| ' <<< "$rows" >> "$1/ledger.md"
  log "ruled: $(tr '\n' ' ' <<< "$rows")"
  local resume
  read -r -a resume <<< "$(tail -1 <<< "$rows")"  # resume [--clears <threshold> ...] --date <date>: plain words
  screen "$1" "$TRANCHE" "${resume[@]}" >> "$1/resume.out" 2>&1 || { log "resume refused"; return 1; }
}

drive() {  # <reh>: launches until the tranche ends with the schedule done, writing the reads the launcher waits for
  local n code last
  for n in $(seq 40); do
    reading "$1"
    launch "$1" "$n"
    code=$?
    last=$(tail -1 "$1/launch-$n.out")
    log "launch $n: exit $code: $last"
    kill -0 "$WATCHER" 2> /dev/null || { log "the watcher is gone ($1/watch.log)"; return 1; }
    if [ "$code" = 137 ]; then continue; fi  # the watcher's SIGKILL: the next launch reconciles
    [ "$code" = 0 ] || return 1
    case $last in
      "waiting for the smoke read") smoke_read "$1" || return 1 ;;
      "waiting for the pilot's ledger row")
        allowance "$1" figures --weekly-usd-per-point 50 --five-usd-per-point 50
        row "$1" "Pilot read" "$(label "$TRANCHE") read (rehearsal: the pilot's figures are stand-ins)" ;;
      "waiting for the round-one read") row "$1" "Round 1 read" "$(label "$TRANCHE") read" ;;
      "the schedule is done") return 0 ;;
      pause:*|stop:*) ruled "$1" || return 1 ;;
      *) return 1 ;;
    esac
  done
  return 1
}

stage() {  # <s1|s2> <tranche> <plan>
  local reh=$RUN/$1 pt watcher rc=0
  TRANCHE=$2
  mkdir -m 700 "$reh"
  printf '{"schedule.order.seed": "rehearsal %s %s", "readout.fall_bound.seed": 1, "usage_limits.vendor_headers_confirmed": {"stand-in": true}, "allowance_guard.utilisation_header": "none"}\n' \
    "$RUN_NAME" "$1" > "$reh/stand_ins.json"
  printf '# The rehearsal ledger of %s (%s)\n\n| Date | Entry | Note |\n| --- | --- | --- |\n' "$1" "$2" > "$reh/ledger.md"
  screen "$reh" "$2" status > "$reh/status-before.txt" 2>&1 || die "status of $2 ($reh/status-before.txt)"
  screen "$reh" "$2" plan > "$reh/plan.txt" 2>&1 || die "plan of $2"
  pt=$(start_bg "$reh/state/passthrough/output.log" env -i PATH=/usr/bin:/bin "$PY" -I "$CO/experiments/long_horizon_tasks/passthrough.py" \
    --socket "$reh/state/relay/passthrough.sock" --state "$reh/state/passthrough" \
    --slots "$reh/state/passthrough/slots.json" --rehearsal "$RUN/stub.sock" --canary-out "$reh/canary") \
    || die "the passthrough of $1"
  BG="$BG $pt"
  canary "$reh" before || die "the canary test before $1"
  allowance "$reh" inputs --f-week 10 --f-five 10 --closing-margin-h 0 --hours "daily 00:00-24:00"
  "$PY" -I "$HERE/rehearse.py" watch "$reh/state" "$RUN/scenario" "$3" "$reh/launcher.pid" >> "$reh/watch.log" 2>&1 \
    < /dev/null &
  watcher=$! WATCHER=$!
  BG="$BG $watcher"
  drive "$reh" || rc=1
  kill "$watcher" "$pt" 2> /dev/null
  BG=$STUB  # those two are gone: the trap must not signal a pid the system has given to another process
  screen "$reh" "$2" status --export "$reh/export.json" > "$reh/status-after.txt" 2>&1 || rc=1
  log "stage $1 ($2): $( [ $rc = 0 ] && echo "the schedule is done" || echo "did not end as planned")"
  return $rc
}

stage_two() {  # the stage-two tranche from stage one's export, committed in the copy
  (cd "$RUN/main" && "$PY" -I experiments/mle_bench_tasks/make_criterion.py stage-two cpu --export "$RUN/s1/export.json" \
    --probe-log "$RUN/s1/probe/requests.jsonl") > "$RUN/stage-two.json" 2> "$RUN/logs/stage-two.err" \
    || die "make_criterion.py stage-two ($RUN/logs/stage-two.err)"
  commit "stage two from rehearsal $RUN_NAME's stage one"
  git -C "$CO" checkout -q --detach main || die "the copy's worktree at stage two"
  log "stage two: $(tr -d '\n ' < "$RUN/stage-two.json" | head -c 400)"
}

# ---- 6: the checks after ---------------------------------------------------------------------------------------

export_time() {  # an agent container with EXPORT_MB written, exported into token_scan.py, timed
  local start end code=0 out=$RUN/export-time.txt deadline=$(($(date +%s) + 600))
  EXPORT_ID=$(podman run -d --network none "$AGENT" bash -c \
    "head -c ${EXPORT_MB}M /dev/urandom > /home/written.bin; sleep 3600") \
    || { log "export timing: the container did not start"; EXPORT_ID=; return 1; }
  until [ "$(podman exec "$EXPORT_ID" stat -c %s /home/written.bin 2> /dev/null)" = $((EXPORT_MB * 1048576)) ]; do
    [ "$(date +%s)" -lt "$deadline" ] \
      || { log "export timing: $EXPORT_MB MB not written in 600 s"; remove_export; return 1; }
    sleep 1
  done
  start=$(date +%s.%N)
  podman export "$EXPORT_ID" | "$PY" -I "$LADDER_KIT/token_scan.py" scan \
    --fingerprint "$RUN/s1/state/passthrough/fingerprint.json" - > "$out" 2>&1 || code=$?
  end=$(date +%s.%N)
  remove_export
  printf 'scan exit %s; %s MB written over the image; export into token_scan.py took %.1f s\n' "$code" "$EXPORT_MB" \
    "$(echo "$end - $start" | bc)" >> "$out"
  log "export timing: $(tail -1 "$out")"
}

remove_export() {  # the export timing's container, if one is up (also from the EXIT trap)
  [ -z "${EXPORT_ID:-}" ] || podman rm -f -t 0 "$EXPORT_ID" > /dev/null 2>&1
  EXPORT_ID=
}

checks() {
  local rc=0 s
  for s in s1 s2; do canary "$RUN/$s" after || rc=1; done
  "$PY" -I "$HERE/rehearse.py" smoke "$RUN/s2/state" "$CO/experiments/mle_bench_tasks/tranches/screen-cpu-2/ladder.json" \
    > "$RUN/s2/smoke-checks-after.txt" 2>&1 || rc=1
  export_time || rc=1
  echo '{"readout.fall_bound.seed": 1}' > "$RUN/readout-stand-ins.json"
  local t=$CO/experiments/mle_bench_tasks
  "$PY" -I "$t/screen_readout.py" --stage-one "$RUN/s1/export.json" "$RUN/s1/state" "$t/tranches/screen-cpu/ladder.json" \
    "$t/manifests/screen-cpu.json" --stage-two "$RUN/s2/export.json" "$RUN/s2/state" \
    "$t/tranches/screen-cpu-2/ladder.json" "$t/manifests/screen-cpu-2.json" --time-zone America/Los_Angeles \
    --rehearsal "$RUN/readout-stand-ins.json" --json "$RUN/readout.json" > "$RUN/readout.txt" 2>&1 || rc=1
  log "screen readout: $(head -c 300 "$RUN/readout.txt" | tr '\n' ' ')"
  "$PY" -I "$HERE/rehearse.py" verify "$RUN" --plan "s1=$PLAN1" --plan "s2=$PLAN2" > "$RUN/verify.txt" 2>&1 || rc=1
  log "the planned scenarios: $(grep -c ': ok' "$RUN/verify.txt") ok," \
    "$(grep -c ': FAIL' "$RUN/verify.txt") FAIL ($RUN/verify.txt)"
  return $rc
}

kit_state() {  # whether both kits differ from HEAD, and the SHA-256 of their files' hashes, as this run reads them
  local dirty
  dirty=$(git -C "$REPO" status --porcelain -- experiments/mle_bench_tasks experiments/long_horizon_tasks | wc -l)
  printf 'kits: %s uncommitted paths, content %s' "$dirty" "$(cd "$REPO" && find experiments/mle_bench_tasks \
    experiments/long_horizon_tasks -type f -not -path '*/__pycache__/*' | LC_ALL=C sort | xargs sha256sum \
    | sha256sum | cut -c1-64)"
}

main() {
  preflight "$@"
  log "rehearsal $RUN_NAME at $(git -C "$REPO" rev-parse HEAD); $(kit_state)"
  images
  packages
  copy
  stub
  BG=$STUB
  trap 'kill $BG 2> /dev/null; remove_export' EXIT  # the stand-in, each stage's passthrough and watcher, the container
  stage s1 screen-cpu "$PLAN1" || die "stage one"
  stage_two
  stage s2 screen-cpu-2 "$PLAN2" || die "stage two"
  checks || die "the checks after"
  log "rehearsal $RUN_NAME: done"
}

main "$@"
