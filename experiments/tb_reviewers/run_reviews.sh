#!/usr/bin/env bash
# TB reviewers P1, Part A (docs/plans/2026-12-09-tb-reviewers-p1-plan.md): the one command that starts it.
#
#   TBP1_SPEND_AUTHORIZED=yes run_reviews.sh RUNTIME WORK --scope smoke|part-a [--width N] [--after-limit TEXT]   paid
#   TBP1_REHEARSAL_STANDINS=DIR TBP1_REHEARSAL_PLAN=PLAN run_reviews.sh RUNTIME WORK --scope ... [--archives DIR]  rehearsal
#
# RUNTIME is the frozen checkout whose experiments/tb_reviewers runs; run its own copy of this script. WORK holds the
# call records (calls/<scope>/), the blobs they share and results/; the ledger is ~/.local/state/tb-p1/ledger.jsonl
# whatever WORK is. The Python process and every CLI it starts run under `env -i` with HOME, USER, LANG, TERM,
# DISABLE_AUTOUPDATER and a PATH of the three CLIs' directories (the pinned Codex 0.171.0 first when installed), node's,
# the Python's and /usr/bin:/bin, so no API key or token of the calling shell reaches any process. reviews.py then
# refuses unless the plan's ledger in RUNTIME holds an `APPROVE tb-p1` row for the scope naming a commit from which the
# kit is unchanged, and no STOP row; no CLI may be a stand-in and `codex login status` must report a ChatGPT login.
# A rehearsal runs only stand-ins (their --version says so), reads the plan copy it is given, may set TBP1_STATE (its
# ledger directory), and never runs while TBP1_SPEND_AUTHORIZED is set.
# Exit: 0 nothing left to start, 3 refused, 4 paused at a usage limit (run again with --after-limit after the reset),
# 5 stopped.
set -euo pipefail

refuse() { echo "run_reviews.sh: refused: $*" >&2; exit 3; }
[ $# -ge 2 ] || { echo "usage: TBP1_SPEND_AUTHORIZED=yes run_reviews.sh RUNTIME WORK --scope SCOPE" >&2; exit 2; }
RUNTIME=$(realpath -e "$1") || refuse "no runtime at $1"
WORK=$(realpath -m "$2")
shift 2
KIT=$(cd "$(dirname "$0")" && pwd -P)
[ "$KIT" = "$RUNTIME/experiments/tb_reviewers" ] ||
  refuse "run the runtime's own copy: $RUNTIME/experiments/tb_reviewers/run_reviews.sh"
PYTHON=$(command -v "${TBP1_PYTHON:-python}") || refuse "no python on PATH"

PASS=()
if [ -n "${TBP1_REHEARSAL_STANDINS:-}" ]; then
  [ -z "${TBP1_SPEND_AUTHORIZED:-}" ] || refuse "a rehearsal never runs while TBP1_SPEND_AUTHORIZED is set"
  BINS=$(realpath -e "$TBP1_REHEARSAL_STANDINS") || refuse "no stand-in directory"
  PLAN=$(realpath -e "${TBP1_REHEARSAL_PLAN:-}") || refuse "a rehearsal needs TBP1_REHEARSAL_PLAN"
  MODE=(--mode rehearsal --plan "$PLAN")
  [ -z "${TBP1_STATE:-}" ] || PASS+=("TBP1_STATE=$TBP1_STATE")
else
  [ "${TBP1_SPEND_AUTHORIZED:-}" = yes ] ||
    refuse "this starts paid calls; set TBP1_SPEND_AUTHORIZED=yes once the plan's ledger holds the approval row"
  PINNED="$HOME/.local/codex-0.171.0/bin/codex"
  if [ -x "$PINNED" ]; then CODEX=$PINNED; else CODEX=$(command -v codex) || refuse "no codex on PATH"; fi
  CLAUDE=$(command -v claude) || refuse "no claude on PATH"
  AGY=$(command -v agy) || refuse "no agy on PATH"
  BINS="$(dirname "$CODEX"):$(dirname "$CLAUDE"):$(dirname "$AGY")"
  if NODE=$(command -v node); then BINS="$BINS:$(dirname "$NODE")"; fi
  MODE=(--mode live)
fi

cd "$RUNTIME"
exec env -i "HOME=$HOME" "USER=${USER:-$(id -un)}" "LANG=${LANG:-C.UTF-8}" TERM=dumb DISABLE_AUTOUPDATER=1 \
  "PATH=$BINS:$(dirname "$PYTHON"):/usr/bin:/bin" "PYTHONPATH=$RUNTIME" ${PASS[@]+"${PASS[@]}"} \
  "$PYTHON" -P -m experiments.tb_reviewers.reviews run --runtime "$RUNTIME" --work "$WORK" "${MODE[@]}" "$@"
