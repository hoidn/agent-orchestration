#!/usr/bin/env bash
# Experiment 1 of the harness-evolution plan (docs/plans/2026-12-09-harness-evolution-plan.md, section 2), the
# proposer smoke: the one command that starts it.
#
#   HEVO_SPEND_AUTHORIZED=yes run_proposer.sh RUNTIME WORK --scope first5|rest [--after-limit TEXT]        paid
#   HEVO_REHEARSAL_STANDINS=DIR HEVO_REHEARSAL_PLAN=PLAN run_proposer.sh RUNTIME WORK --scope ... [--only A ...]
#                                                                                                      rehearsal
#
# RUNTIME is the frozen checkout (a worktree of this branch outside the main checkout) whose kit runs; run its own
# copy of this script. WORK holds the frozen inputs (`smoke inputs`), the calls' workspaces and results/; the ledger is
# ~/.local/state/hevo-e1/ledger.jsonl whatever WORK is. The Python process and everything it starts run under
# `env -i` with HOME, USER, LANG, TERM, DISABLE_AUTOUPDATER, PYTHONPATH and a PATH of the CLIs' directories, the
# Python's and /usr/bin:/bin only, so no API key or token of the calling shell reaches any process. HEVO_CODEX_DIR,
# when set, names the directory whose `codex` is used in place of the caller's. smoke.py then refuses unless the
# plan's ledger holds an `APPROVE hevo-e1 scope=<scope>` row naming this runtime's commit and the kit's caps, every
# author's price row exists, the CLIs are not stand-ins, `codex login status` reports a ChatGPT login and the inputs
# match their manifest. A rehearsal runs only stand-ins (their --version says so), reads the plan copy it is given,
# and never runs while HEVO_SPEND_AUTHORIZED is set. Exit: 0 nothing left to start, 3 refused here, 4 paused at a
# usage limit (run again with --after-limit after the reset), 5 stopped or refused by smoke.py.
set -euo pipefail

refuse() { echo "run_proposer.sh: refused: $*" >&2; exit 3; }
[ $# -ge 2 ] || { echo "usage: HEVO_SPEND_AUTHORIZED=yes run_proposer.sh RUNTIME WORK --scope first5|rest" >&2; exit 2; }
RUNTIME=$(realpath -e "$1") || refuse "no runtime at $1"
WORK=$(realpath -m "$2")
shift 2
KIT=$(cd "$(dirname "$0")" && pwd -P)
[ "$KIT" = "$RUNTIME/experiments/harness_evolution/proposer" ] ||
  refuse "run the runtime's own copy: $RUNTIME/experiments/harness_evolution/proposer/run_proposer.sh"
PYTHON=$(command -v "${HEVO_PYTHON:-python}") || refuse "no python on PATH"

if [ -n "${HEVO_REHEARSAL_STANDINS:-}" ]; then
  [ -z "${HEVO_SPEND_AUTHORIZED:-}" ] || refuse "a rehearsal never runs while HEVO_SPEND_AUTHORIZED is set"
  BINS=$(realpath -e "$HEVO_REHEARSAL_STANDINS") || refuse "no stand-in directory"
  PLAN=$(realpath -e "${HEVO_REHEARSAL_PLAN:-}") || refuse "a rehearsal needs HEVO_REHEARSAL_PLAN"
  MODE=(--mode rehearsal --plan "$PLAN")
else
  [ "${HEVO_SPEND_AUTHORIZED:-}" = yes ] ||
    refuse "this starts paid calls; set HEVO_SPEND_AUTHORIZED=yes once the plan's ledger holds the approval row"
  CLAUDE=$(command -v claude) || refuse "no claude on PATH"
  if [ -n "${HEVO_CODEX_DIR:-}" ]; then
    CODEX="$(realpath -e "$HEVO_CODEX_DIR")/codex"
    [ -x "$CODEX" ] || refuse "no executable codex in HEVO_CODEX_DIR=$HEVO_CODEX_DIR"
  else
    CODEX=$(command -v codex) || refuse "no codex on PATH"
  fi
  AGY=$(command -v agy) || refuse "no agy on PATH"
  BINS="$(dirname "$CODEX"):$(dirname "$(realpath -e "$CLAUDE")"):$(dirname "$CLAUDE"):$(dirname "$AGY")"
  if NODE=$(command -v node); then BINS="$BINS:$(dirname "$NODE")"; fi
  for pair in "claude=$CLAUDE" "codex=$CODEX" "agy=$AGY"; do  # the allowlisted PATH finds the CLIs resolved above
    found=$(PATH="$BINS" command -v "${pair%%=*}") && [ "$(realpath -e "$found")" = "$(realpath -e "${pair#*=}")" ] ||
      refuse "the launch PATH resolves ${pair%%=*} to ${found:-nothing}, not ${pair#*=}"
  done
  MODE=(--mode live)
fi

cd "$RUNTIME"
exec env -i "HOME=$HOME" "USER=${USER:-$(id -un)}" "LANG=${LANG:-C.UTF-8}" TERM=dumb DISABLE_AUTOUPDATER=1 \
  "PATH=$BINS:$(dirname "$PYTHON"):/usr/bin:/bin" "PYTHONPATH=$RUNTIME" \
  "$PYTHON" -P -m experiments.harness_evolution.proposer.smoke run --runtime "$RUNTIME" --work "$WORK" "${MODE[@]}" "$@"
