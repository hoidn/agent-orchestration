#!/usr/bin/env bash
# L2 of docs/plans/2026-12-09-agent-plan-and-apply-plan.md: one model-written plan planned and then run.
#
#   PLAN_APPLY_SPEND_AUTHORIZED=yes run_l2.sh plan RECORDS_DIR
#   PLAN_APPLY_SPEND_AUTHORIZED=yes run_l2.sh apply RECORDS_DIR DIGEST
#   PLAN_APPLY_SPEND_AUTHORIZED=yes run_l2.sh resume RECORDS_DIR RUN_ID
#
# `plan` makes a fresh workspace /tmp/claude-1000/pal2/ws holding the tiny project of l2_project/ and the bindings
# plan-bindings-l2.json, and runs `orchestrator plan` for L1 job 1 with the planner the bindings name (claude-opus-5-5). `apply` runs the printed
# `orchestrator apply` with the digest the person read on the card; `resume` continues a failed applied run, once.
# Each phase is claimed once in $HOME/.local/state/plan-apply-check. bin/claude and bin/codex share one launch
# ledger capped at 12 (at most 5 planning calls and 7 applied steps). Every process starts from `env -i` with no key
# variable. Console output goes to RECORDS_DIR/<phase>.stdout and .stderr; files newer than the phase's start under
# /tmp and the home directory's top two levels are listed in RECORDS_DIR/<phase>.outside.
set -euo pipefail

refuse() { echo "run_l2.sh: refused: $*" >&2; exit 3; }
[ "${PLAN_APPLY_SPEND_AUTHORIZED:-}" = yes ] || refuse "set PLAN_APPLY_SPEND_AUTHORIZED=yes once the check is approved"
[ $# -ge 2 ] || { echo "usage: run_l2.sh plan|apply|resume RECORDS_DIR [DIGEST|RUN_ID]" >&2; exit 2; }
PHASE=$1 RECORDS=$(realpath -m "$2")
KIT=$(cd "$(dirname "$0")" && pwd -P)
CHECKOUT=$(git -C "$KIT" rev-parse --show-toplevel)
CLAUDE=$(readlink -f "$(command -v claude)") || refuse "no claude on PATH"
case "$CLAUDE" in */no_provider/*|*/tests/*) refuse "claude on PATH is a stub: $CLAUDE";; esac
CODEX=$HOME/.local/codex-0.171.0/bin/codex
[ "$(env -i HOME="$HOME" PATH=/usr/bin:/bin "$CODEX" login status 2>&1)" = "Logged in using ChatGPT" ] ||
  refuse "codex is not logged in with ChatGPT"
PYTHON=/home/ollie/miniconda3/bin/python
STATE=$HOME/.local/state/plan-apply-check
ROOT=/tmp/claude-1000/pal2 WS=/tmp/claude-1000/pal2/ws BIN=/tmp/claude-1000/pal2/bin
mkdir -p "$STATE/l2-launches" "$RECORDS"
mkdir "$STATE/l2-$PHASE" 2>/dev/null || refuse "phase $PHASE was already run"
PINNED=claude-haiku-5-5 CALL_USD=0.5   # the planning phase changes both below
JOB=$("$PYTHON" -c 'import json, sys; print(json.load(open(sys.argv[1]))["jobs"][0])' "$KIT/jobs.json")
case "$PHASE" in
  plan)
    [ ! -e "$ROOT" ] || refuse "$ROOT exists"
    mkdir -m 700 "$ROOT" "$WS" "$BIN"
    cp "$KIT/claude_wrapper.sh" "$BIN/claude"; cp "$KIT/codex_wrapper.sh" "$BIN/codex"; chmod 700 "$BIN"/*
    cp "$KIT/l2_project/pager.py" "$KIT/l2_project/test_pager.py" "$WS/"
    cp "$KIT/plan-bindings-l2.json" "$WS/plan-bindings.json"
    PINNED=claude-opus-5-5 CALL_USD=2
    COMMAND=(-m orchestrator plan "$JOB" --max-cost-usd 3.5);;
  apply)
    [ $# -eq 3 ] || refuse "apply needs the digest read on the card"
    PLAN=$(sed -n 's/^orchestrator apply \(\S*\) --approve .*/\1/p' "$RECORDS/plan.stdout")
    [ -n "$PLAN" ] || refuse "no apply line in $RECORDS/plan.stdout"
    COMMAND=(-m orchestrator apply "$PLAN" --approve "$3" --max-cost-usd 2);;
  resume)
    [ $# -eq 3 ] || refuse "resume needs the run id"
    COMMAND=(-m orchestrator resume "$3" --max-cost-usd 2);;
  *) refuse "unknown phase $PHASE";;
esac
HAIKU=$PINNED
ENV=(env -i "HOME=$HOME" "USER=${USER:-$(id -un)}" "LANG=${LANG:-C.UTF-8}" TERM=dumb
     "PATH=$BIN:$(dirname "$PYTHON"):/usr/bin:/bin" "PYTHONPATH=$CHECKOUT" "PAL1_JOB=l2-$PHASE"
     "PAL1_TARGET=$CLAUDE" "PAL1_LEDGER=$STATE/l2-launches" "PAL1_CAP=12" "PAL1_CALL_USD=$CALL_USD"
     "PAL1_CODEX_TARGET=$CODEX" "PAL1_CODEX_LEDGER=$STATE/l2-launches" "PAL1_CODEX_CAP=12"
     "ANTHROPIC_MODEL=$HAIKU" "ANTHROPIC_DEFAULT_MODEL=$HAIKU" "ANTHROPIC_DEFAULT_HAIKU_MODEL=$HAIKU"
     "ANTHROPIC_SMALL_FAST_MODEL=$HAIKU" "ANTHROPIC_DEFAULT_SONNET_MODEL=$HAIKU"
     "ANTHROPIC_DEFAULT_OPUS_MODEL=$HAIKU" "ANTHROPIC_DEFAULT_FABLE_MODEL=$HAIKU"
     "CLAUDE_CODE_SUBAGENT_MODEL=$HAIKU" CLAUDE_CODE_SUBAGENT_MODEL_FORCE=1
     CLAUDE_CODE_DISABLE_ADVISOR_TOOL=1 CLAUDE_CODE_DISABLE_REFUSAL_FALLBACK=1
     CLAUDE_CODE_DISABLE_CLAUDE_MDS=1 CLAUDE_CODE_DISABLE_AUTO_MEMORY=1 DISABLE_AUTOUPDATER=1)
echo "$PHASE $(date -u +%FT%TZ) $(git -C "$CHECKOUT" rev-parse HEAD)" > "$STATE/l2-$PHASE/claimed"
MARK=$ROOT/.mark-$PHASE
touch "$MARK"
STARTED=$(date +%s)
set +e
(cd "$WS" && "${ENV[@]}" "$PYTHON" "${COMMAND[@]}" < /dev/null > "$RECORDS/$PHASE.stdout" 2> "$RECORDS/$PHASE.stderr")
EXIT=$?
set -e
ENDED=$(date +%s)
{ find /tmp -maxdepth 3 -newer "$MARK" -not -path "$ROOT*" -not -path "/tmp/claude-1000/-*" 2>/dev/null
  find "$HOME" -maxdepth 2 -newer "$MARK" 2>/dev/null; } | sort > "$RECORDS/$PHASE.outside" || true
echo "{\"phase\": \"$PHASE\", \"exit\": $EXIT, \"wall_sec\": $((ENDED - STARTED)), \"commit\": \"$(git -C "$CHECKOUT" rev-parse HEAD)\"}" \
  > "$RECORDS/$PHASE.session.json"
echo "l2 $PHASE: exit $EXIT in $((ENDED - STARTED)) s"
