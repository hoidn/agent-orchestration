#!/usr/bin/env bash
# Harness evolution, experiment 2 (docs/plans/2026-12-09-harness-evolution-plan.md, section 3): the one command that
# starts the variance and effect pilot.
#
#   HEVO_SPEND_AUTHORIZED=yes run_pilot.sh RUNTIME WORK [--after-limit "<owner's meter reading>"]                 paid
#   HEVO_REHEARSAL_STANDINS=DIR HEVO_REHEARSAL_PLAN=PLAN run_pilot.sh RUNTIME WORK [--cells TASK/PROGRAM/TRIAL ...]
#                                                                                                          rehearsal
#
# FT-1 stage A's launcher (experiments/ft1/run_stage_a.sh) for this kit. RUNTIME is the frozen checkout (a worktree
# outside the main checkout) whose experiments/harness_evolution runs; run its own copy of this script. WORK holds
# the agents' trees, the run records and results/readout.{json,md}; the ledger is ~/.local/state/hevo-e2b/ledger.jsonl
# whatever WORK is. The Python process and everything it starts run under `env -i` with HOME, USER, LANG, TERM and a
# PATH of the CLIs' directories, the Python's and /usr/bin:/bin only, so no API key or token of the calling shell
# reaches any process. The live PATH takes `codex` from $HEVO_CODEX_DIR when set (first on PATH), else the caller's:
# the comparison sandbox admits one Codex version only (experiments/compare/sandbox.py, CODEX_VERSION). pilot.py then
# refuses unless the plan's ledger (the main checkout's copy, else the branch worktree's) holds an `APPROVE hevo-e2b`
# row naming this runtime's commit and the kit's caps, the oracle record holds on this runtime, both models have a
# price row, and the CLIs are not stand-ins. A rehearsal runs only stand-ins (their --version says so), reads the plan
# copy it is given, and never runs while HEVO_SPEND_AUTHORIZED is set. Exit: 0 nothing left to start, 3 refused here,
# 4 paused at a usage limit (run again with --after-limit after the reset), 5 stopped or refused by pilot.py.
set -euo pipefail

refuse() { echo "run_pilot.sh: refused: $*" >&2; exit 3; }
[ $# -ge 2 ] || { echo "usage: HEVO_SPEND_AUTHORIZED=yes run_pilot.sh RUNTIME WORK [--after-limit TEXT]" >&2; exit 2; }
RUNTIME=$(realpath -e "$1") || refuse "no runtime at $1"
WORK=$(realpath -m "$2")
shift 2
KIT=$(cd "$(dirname "$0")" && pwd -P)
[ "$KIT" = "$RUNTIME/experiments/harness_evolution" ] ||
  refuse "run the runtime's own copy: $RUNTIME/experiments/harness_evolution/run_pilot.sh"
PYTHON=$(command -v "${HEVO_PYTHON:-python}") || refuse "no python on PATH"

PASS=()
if [ -n "${HEVO_REHEARSAL_STANDINS:-}" ]; then
  [ -z "${HEVO_SPEND_AUTHORIZED:-}" ] || refuse "a rehearsal never runs while HEVO_SPEND_AUTHORIZED is set"
  BINS=$(realpath -e "$HEVO_REHEARSAL_STANDINS") || refuse "no stand-in directory"
  PLAN=$(realpath -e "${HEVO_REHEARSAL_PLAN:-}") || refuse "a rehearsal needs HEVO_REHEARSAL_PLAN"
  MODE=(--mode rehearsal --plan "$PLAN")
  for name in SEED_SET_STUB_PLAN COMPARE_SANDBOX; do  # the stand-ins' plan and the test sandbox declaration
    [ -z "${!name:-}" ] || PASS+=("$name=${!name}")
  done
else
  [ "${HEVO_SPEND_AUTHORIZED:-}" = yes ] ||
    refuse "this starts paid calls; set HEVO_SPEND_AUTHORIZED=yes once the plan's ledger holds the approval row"
  CLAUDE=$(command -v claude) || refuse "no claude on PATH"
  if [ -n "${HEVO_CODEX_DIR:-}" ]; then
    [ -x "$HEVO_CODEX_DIR/codex" ] || refuse "no executable codex in HEVO_CODEX_DIR=$HEVO_CODEX_DIR"
    CODEX="$HEVO_CODEX_DIR/codex"
  else
    CODEX=$(command -v codex) || refuse "no codex on PATH"
  fi
  BINS="$(dirname "$CODEX"):$(dirname "$(realpath -e "$CLAUDE")"):$(dirname "$CLAUDE")"
  if NODE=$(command -v node); then BINS="$BINS:$(dirname "$NODE")"; fi
  MODE=(--mode live)
fi

cd "$RUNTIME"
exec env -i "HOME=$HOME" "USER=${USER:-$(id -un)}" "LANG=${LANG:-C.UTF-8}" TERM=dumb DISABLE_AUTOUPDATER=1 \
  "PATH=$BINS:$(dirname "$PYTHON"):/usr/bin:/bin" "PYTHONPATH=$RUNTIME" ${PASS[@]+"${PASS[@]}"} \
  "$PYTHON" -P -m experiments.harness_evolution.pilot run --runtime "$RUNTIME" --work "$WORK" "${MODE[@]}" "$@"
