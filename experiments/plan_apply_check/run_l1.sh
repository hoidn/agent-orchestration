#!/usr/bin/env bash
# L1 of docs/plans/2026-12-09-agent-plan-and-apply-plan.md: one `orchestrator plan` run per frozen job; no plan is
# applied and no agent but the planner runs.
#
#   PLAN_APPLY_SPEND_AUTHORIZED=yes run_l1.sh RECORDS_ROOT JOB_NUMBER...
#
# This spends provider calls (claude-haiku-5-5 on the subscription login): it refuses unless
# PLAN_APPLY_SPEND_AUTHORIZED is exactly "yes". Each job number (1 to 8, jobs.json) is claimed once, for good, in
# $HOME/.local/state/plan-apply-check, so no planning run is retried; the bin/claude wrapper (claude_wrapper.sh)
# counts launches there and refuses the forty-first. Each run works in a fresh directory /tmp/claude-1000/pal1/j<n>
# that holds only the job, the reference the planner is given and the bindings file; the process starts from
# `env -i` with the models pinned and no key variable. Afterwards the directory and the run's console output move
# to RECORDS_ROOT/j<n>. It stops at the first run that does not exit 0 or 1.
set -euo pipefail

MODEL=claude-haiku-5-5
CAP_USD=0.5
refuse() { echo "run_l1.sh: refused: $*" >&2; exit 3; }

[ "${PLAN_APPLY_SPEND_AUTHORIZED:-}" = yes ] ||
  refuse "this starts paid $MODEL sessions; set PLAN_APPLY_SPEND_AUTHORIZED=yes once the check is approved"
[ $# -ge 2 ] || { echo "usage: PLAN_APPLY_SPEND_AUTHORIZED=yes run_l1.sh RECORDS_ROOT JOB_NUMBER..." >&2; exit 2; }

KIT=$(cd "$(dirname "$0")" && pwd -P)
CHECKOUT=$(git -C "$KIT" rev-parse --show-toplevel)
RECORDS=$(realpath -m "$1"); shift
CLAUDE=$(readlink -f "$(command -v claude)") || refuse "no claude on PATH"
case "$CLAUDE" in */no_provider/*|*/tests/*) refuse "claude on PATH is a stub: $CLAUDE";; esac
VERSION=$(env -i HOME="$HOME" DISABLE_AUTOUPDATER=1 "$CLAUDE" --version)
PYTHON=/home/ollie/miniconda3/bin/python
STATE=$HOME/.local/state/plan-apply-check
ROOT=/tmp/claude-1000/pal1
mkdir -p "$STATE/launches" "$RECORDS"
mkdir -m 700 -p "$ROOT"
BIN=$ROOT/bin
if [ ! -d "$BIN" ]; then
  mkdir -m 700 "$BIN"
  cp "$KIT/claude_wrapper.sh" "$BIN/claude"
  cp "$CHECKOUT/experiments/thread_m/no_provider/codex" "$BIN/codex"
  chmod 700 "$BIN/claude" "$BIN/codex"
fi

BASE_ENV=(env -i "HOME=$HOME" "USER=${USER:-$(id -un)}" "LANG=${LANG:-C.UTF-8}" TERM=dumb
          "PATH=$BIN:$(dirname "$PYTHON"):/usr/bin:/bin" "PYTHONPATH=$CHECKOUT"
          "PAL1_TARGET=$CLAUDE" "PAL1_LEDGER=$STATE/launches")
MODEL_ENV=("ANTHROPIC_MODEL=$MODEL" "ANTHROPIC_DEFAULT_MODEL=$MODEL" "ANTHROPIC_DEFAULT_HAIKU_MODEL=$MODEL"
           "ANTHROPIC_SMALL_FAST_MODEL=$MODEL" "ANTHROPIC_DEFAULT_SONNET_MODEL=$MODEL"
           "ANTHROPIC_DEFAULT_OPUS_MODEL=$MODEL" "ANTHROPIC_DEFAULT_FABLE_MODEL=$MODEL"
           "CLAUDE_CODE_SUBAGENT_MODEL=$MODEL" CLAUDE_CODE_SUBAGENT_MODEL_FORCE=1
           CLAUDE_CODE_DISABLE_ADVISOR_TOOL=1 CLAUDE_CODE_DISABLE_REFUSAL_FALLBACK=1
           CLAUDE_CODE_DISABLE_CLAUDE_MDS=1 CLAUDE_CODE_DISABLE_AUTO_MEMORY=1 DISABLE_AUTOUPDATER=1)

for n in "$@"; do
  JOB=$("$PYTHON" -c 'import json, sys; print(json.load(open(sys.argv[1]))["jobs"][int(sys.argv[2]) - 1])' \
        "$KIT/jobs.json" "$n")
  [ ! -e "$RECORDS/j$n" ] || refuse "$RECORDS/j$n exists"
  mkdir "$STATE/job-$n" 2>/dev/null || refuse "job $n was already run (slot $STATE/job-$n)"
  WORK=$ROOT/j$n OUT=$ROOT/out-j$n
  mkdir -m 700 "$WORK" "$OUT"
  cp "$KIT/plan-bindings.json" "$WORK/"
  printf '%s\n' "$JOB" > "$WORK/job.txt"
  (cd "$WORK" && PYTHONPATH="$CHECKOUT" "$PYTHON" -c 'import sys
from pathlib import Path
from orchestrator import planning
from orchestrator.cli.commands.plan import REFERENCE
print(planning.reference_text(REFERENCE.read_text(), planning.load_bindings("plan-bindings.json")), end="")' \
    > reference.md)
  echo "j$n $(date -u +%FT%TZ) $(git -C "$CHECKOUT" rev-parse HEAD)" > "$STATE/job-$n/claimed"
  STARTED=$(date +%s)
  set +e
  (cd "$WORK" && "${BASE_ENV[@]}" "PAL1_JOB=$n" "${MODEL_ENV[@]}" \
     "$PYTHON" -m orchestrator plan "$JOB" --max-cost-usd "$CAP_USD" < /dev/null > "$OUT/plan.stdout" 2> "$OUT/plan.stderr")
  EXIT=$?
  set -e
  ENDED=$(date +%s)
  "$PYTHON" -c 'import json, sys; json.dump(dict(zip(sys.argv[2::2], sys.argv[3::2])), open(sys.argv[1], "w"), indent=2)' \
    "$OUT/session.json" job "$n" exit "$EXIT" started "$STARTED" ended "$ENDED" wall_sec "$((ENDED - STARTED))" \
    model "$MODEL" effort high cap_usd "$CAP_USD" claude_path "$CLAUDE" claude_version "$VERSION" \
    commit "$(git -C "$CHECKOUT" rev-parse HEAD)"
  mkdir "$RECORDS/j$n"
  mv "$OUT"/* "$RECORDS/j$n/" && rmdir "$OUT"
  mv "$WORK" "$RECORDS/j$n/work"
  echo "j$n: plan exit $EXIT in $((ENDED - STARTED)) s"
  [ "$EXIT" -le 1 ] || refuse "job $n ended with exit $EXIT; the remaining jobs are not started"
done
