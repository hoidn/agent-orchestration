#!/usr/bin/env bash
# L1c of docs/plans/2026-12-09-agent-plan-and-apply-plan.md: L1b's sixteen frozen jobs (jobs_l1b.json) planned by the
# strong planners; no plan is applied and no agent but the planner runs. A copy of run_l1b.sh with its arms, caps,
# ledgers and scratch root changed.
#
#   PLAN_APPLY_SPEND_AUTHORIZED=yes run_l1c.sh RECORDS_ROOT opus|astra JOB_NUMBER...
#
# Spends provider calls on the subscription logins: refuses unless PLAN_APPLY_SPEND_AUTHORIZED is exactly "yes".
# Each (model, job) is claimed once, for good, in $HOME/.local/state/plan-apply-check, so no planning run is retried.
# bin/claude and bin/codex (claude_wrapper.sh, codex_wrapper.sh) count launches per CLI and refuse past 80 each.
# Each run works in a fresh directory /tmp/claude-1000/pal1c/<o|a><n> holding only job.txt, reference.md and
# plan-bindings.json, from `env -i` with models pinned and no key variable; afterwards it moves to
# RECORDS_ROOT/<model>/j<n>. It stops at the first run that exits above 1 or whose planning run ended failed (a
# provider failure or a usage limit), so that run can be read before any other starts.
set -euo pipefail

CAP_USD=2
CALLS_PER_CLI=80
refuse() { echo "run_l1c.sh: refused: $*" >&2; exit 3; }

[ "${PLAN_APPLY_SPEND_AUTHORIZED:-}" = yes ] ||
  refuse "this starts paid planning sessions; set PLAN_APPLY_SPEND_AUTHORIZED=yes once the check is approved"
[ $# -ge 3 ] || { echo "usage: PLAN_APPLY_SPEND_AUTHORIZED=yes run_l1c.sh RECORDS_ROOT opus|astra JOB..." >&2; exit 2; }

KIT=$(cd "$(dirname "$0")" && pwd -P)
CHECKOUT=$(git -C "$KIT" rev-parse --show-toplevel)
RECORDS=$(realpath -m "$1"); MODEL_ARM=$2; shift 2
case "$MODEL_ARM" in
  opus) MODEL=claude-opus-5-5 TAG=o PINNED=claude-opus-5-5;;
  astra) MODEL=gpt-6.2-astra TAG=a PINNED=claude-haiku-5-5;;
  *) refuse "model arm must be opus or astra";;
esac
CLAUDE=$(readlink -f "$(command -v claude)") || refuse "no claude on PATH"
case "$CLAUDE" in */no_provider/*|*/tests/*) refuse "claude on PATH is a stub: $CLAUDE";; esac
CODEX=$HOME/.local/codex-0.171.0/bin/codex
[ -x "$CODEX" ] || refuse "no pinned codex at $CODEX"
LOGIN=$(env -i HOME="$HOME" PATH=/usr/bin:/bin "$CODEX" login status 2>&1 || true)
[ "$MODEL_ARM" != astra ] || [ "$LOGIN" = "Logged in using ChatGPT" ] || refuse "codex login status: $LOGIN"
VERSIONS="claude $(env -i HOME="$HOME" DISABLE_AUTOUPDATER=1 "$CLAUDE" --version); $(env -i HOME="$HOME" PATH=/usr/bin:/bin "$CODEX" --version)"
PYTHON=/home/ollie/miniconda3/bin/python
STATE=$HOME/.local/state/plan-apply-check
ROOT=/tmp/claude-1000/pal1c
mkdir -p "$STATE/l1c-launches-claude" "$STATE/l1c-launches-codex" "$RECORDS/$MODEL_ARM"
mkdir -m 700 -p "$ROOT"
BIN=$ROOT/bin
if [ ! -d "$BIN" ]; then
  mkdir -m 700 "$BIN"
  cp "$KIT/claude_wrapper.sh" "$BIN/claude"
  cp "$KIT/codex_wrapper.sh" "$BIN/codex"
  chmod 700 "$BIN/claude" "$BIN/codex"
fi

BASE_ENV=(env -i "HOME=$HOME" "USER=${USER:-$(id -un)}" "LANG=${LANG:-C.UTF-8}" TERM=dumb
          "PATH=$BIN:$(dirname "$PYTHON"):/usr/bin:/bin" "PYTHONPATH=$CHECKOUT"
          "PAL1_TARGET=$CLAUDE" "PAL1_LEDGER=$STATE/l1c-launches-claude" "PAL1_CAP=$CALLS_PER_CLI"
          "PAL1_CALL_USD=$CAP_USD" "PAL1_CODEX_TARGET=$CODEX" "PAL1_CODEX_LEDGER=$STATE/l1c-launches-codex" "PAL1_CODEX_CAP=$CALLS_PER_CLI")
HAIKU=$PINNED   # the model every Claude Code model variable is pinned to: the planner's own on the opus arm
MODEL_ENV=("ANTHROPIC_MODEL=$HAIKU" "ANTHROPIC_DEFAULT_MODEL=$HAIKU" "ANTHROPIC_DEFAULT_HAIKU_MODEL=$HAIKU"
           "ANTHROPIC_SMALL_FAST_MODEL=$HAIKU" "ANTHROPIC_DEFAULT_SONNET_MODEL=$HAIKU"
           "ANTHROPIC_DEFAULT_OPUS_MODEL=$HAIKU" "ANTHROPIC_DEFAULT_FABLE_MODEL=$HAIKU"
           "CLAUDE_CODE_SUBAGENT_MODEL=$HAIKU" CLAUDE_CODE_SUBAGENT_MODEL_FORCE=1
           CLAUDE_CODE_DISABLE_ADVISOR_TOOL=1 CLAUDE_CODE_DISABLE_REFUSAL_FALLBACK=1
           CLAUDE_CODE_DISABLE_CLAUDE_MDS=1 CLAUDE_CODE_DISABLE_AUTO_MEMORY=1 DISABLE_AUTOUPDATER=1)

for n in "$@"; do
  JOB=$("$PYTHON" -c 'import json, sys; print(json.load(open(sys.argv[1]))["jobs"][int(sys.argv[2]) - 1]["job"])' \
        "$KIT/jobs_l1b.json" "$n")
  DEST=$RECORDS/$MODEL_ARM/j$n
  [ ! -e "$DEST" ] || refuse "$DEST exists"
  mkdir "$STATE/l1c-$MODEL_ARM-job-$n" 2>/dev/null || refuse "$MODEL_ARM job $n was already run"
  WORK=$ROOT/$TAG$n OUT=$ROOT/out-$TAG$n
  mkdir -m 700 "$WORK" "$OUT"
  cp "$KIT/plan-bindings-l1c-$MODEL_ARM.json" "$WORK/plan-bindings.json"
  printf '%s\n' "$JOB" > "$WORK/job.txt"
  (cd "$WORK" && PYTHONPATH="$CHECKOUT" "$PYTHON" -c 'from orchestrator import planning
from orchestrator.cli.commands.plan import REFERENCE
print(planning.reference_text(REFERENCE.read_text(), planning.load_bindings("plan-bindings.json")), end="")' \
    > reference.md)
  echo "$MODEL_ARM j$n $(date -u +%FT%TZ) $(git -C "$CHECKOUT" rev-parse HEAD)" > "$STATE/l1c-$MODEL_ARM-job-$n/claimed"
  STARTED=$(date +%s)
  set +e
  (cd "$WORK" && "${BASE_ENV[@]}" "PAL1_JOB=$MODEL_ARM-$n" "${MODEL_ENV[@]}" \
     "$PYTHON" -m orchestrator plan "$JOB" --max-cost-usd "$CAP_USD" < /dev/null > "$OUT/plan.stdout" 2> "$OUT/plan.stderr")
  EXIT=$?
  set -e
  ENDED=$(date +%s)
  "$PYTHON" -c 'import json, sys; json.dump(dict(zip(sys.argv[2::2], sys.argv[3::2])), open(sys.argv[1], "w"), indent=2)' \
    "$OUT/session.json" job "$n" arm "$MODEL_ARM" exit "$EXIT" started "$STARTED" ended "$ENDED" \
    wall_sec "$((ENDED - STARTED))" model "$MODEL" effort high cap_usd "$CAP_USD" versions "$VERSIONS" \
    commit "$(git -C "$CHECKOUT" rev-parse HEAD)"
  mkdir -p "$DEST"
  mv "$OUT"/* "$DEST/" && rmdir "$OUT"
  mv "$WORK" "$DEST/work"
  echo "$MODEL_ARM j$n: plan exit $EXIT in $((ENDED - STARTED)) s"
  [ "$EXIT" -le 1 ] || refuse "$MODEL_ARM job $n ended with exit $EXIT; the remaining jobs are not started"
  ! grep -q "^ended   failed" "$DEST/plan.stderr" || refuse "$MODEL_ARM job $n: the planning run failed; read it first"
done
