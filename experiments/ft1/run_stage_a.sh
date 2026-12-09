#!/usr/bin/env bash
# FT-1 stage A (docs/plans/2026-12-09-ft1-stage-a-plan.md): the one command that starts it.
#
#   FT1_SPEND_AUTHORIZED=yes run_stage_a.sh RUNTIME WORK [--after-limit "<owner's meter reading>"]   paid
#   FT1_REHEARSAL_STANDINS=DIR FT1_REHEARSAL_PLAN=PLAN run_stage_a.sh RUNTIME WORK [--only TASK ...]  rehearsal
#
# RUNTIME is the frozen checkout (a worktree outside the main checkout) whose experiments/ft1 runs; run its own copy
# of this script. WORK holds the agents' trees, the run records and results/readout.{json,md}; the ledger is
# ~/.local/state/ft1-stage-a/ledger.jsonl whatever WORK is. The Python process and everything it starts run under
# `env -i` with HOME, USER, LANG, TERM and a PATH of the CLIs' directories, the Python's and /usr/bin:/bin only, so
# no API key or token of the calling shell (GEMINI_API_KEY among them) reaches any process. stage_a.py then refuses
# unless the plan's ledger (the main checkout's copy) holds an `APPROVE ft1-stage-a` row naming this runtime's
# commit and the kit's caps, the oracle record holds on this runtime, every model has a price row, and the CLIs
# are not stand-ins. A rehearsal runs only stand-ins (their --version says so), reads the plan copy it is given,
# and never runs while FT1_SPEND_AUTHORIZED is set. Exit: 0 nothing left to start, 3 refused here, 4 paused at a
# usage limit (run again with --after-limit after the reset), 5 stopped or refused by stage_a.py.
set -euo pipefail

refuse() { echo "run_stage_a.sh: refused: $*" >&2; exit 3; }
[ $# -ge 2 ] || { echo "usage: FT1_SPEND_AUTHORIZED=yes run_stage_a.sh RUNTIME WORK [--after-limit TEXT]" >&2; exit 2; }
RUNTIME=$(realpath -e "$1") || refuse "no runtime at $1"
WORK=$(realpath -m "$2")
shift 2
KIT=$(cd "$(dirname "$0")" && pwd -P)
[ "$KIT" = "$RUNTIME/experiments/ft1" ] || refuse "run the runtime's own copy: $RUNTIME/experiments/ft1/run_stage_a.sh"
PYTHON=$(command -v "${FT1_PYTHON:-python}") || refuse "no python on PATH"

PASS=()
if [ -n "${FT1_REHEARSAL_STANDINS:-}" ]; then
  [ -z "${FT1_SPEND_AUTHORIZED:-}" ] || refuse "a rehearsal never runs while FT1_SPEND_AUTHORIZED is set"
  BINS=$(realpath -e "$FT1_REHEARSAL_STANDINS") || refuse "no stand-in directory"
  PLAN=$(realpath -e "${FT1_REHEARSAL_PLAN:-}") || refuse "a rehearsal needs FT1_REHEARSAL_PLAN"
  MODE=(--mode rehearsal --plan "$PLAN")
  for name in SEED_SET_STUB_PLAN COMPARE_SANDBOX; do  # the stand-ins' plan and the test sandbox declaration
    [ -z "${!name:-}" ] || PASS+=("$name=${!name}")
  done
else
  [ "${FT1_SPEND_AUTHORIZED:-}" = yes ] ||
    refuse "this starts paid calls; set FT1_SPEND_AUTHORIZED=yes once the plan's ledger holds the approval row"
  CLAUDE=$(command -v claude) || refuse "no claude on PATH"
  CODEX=$(command -v codex) || refuse "no codex on PATH"
  BINS="$(dirname "$(realpath -e "$CLAUDE")"):$(dirname "$CLAUDE"):$(dirname "$CODEX")"
  if NODE=$(command -v node); then BINS="$BINS:$(dirname "$NODE")"; fi
  MODE=(--mode live)
fi

cd "$RUNTIME"
exec env -i "HOME=$HOME" "USER=${USER:-$(id -un)}" "LANG=${LANG:-C.UTF-8}" TERM=dumb DISABLE_AUTOUPDATER=1 \
  "PATH=$BINS:$(dirname "$PYTHON"):/usr/bin:/bin" "PYTHONPATH=$RUNTIME" ${PASS[@]+"${PASS[@]}"} \
  "$PYTHON" -P -m experiments.ft1.stage_a run --runtime "$RUNTIME" --work "$WORK" "${MODE[@]}" "$@"
