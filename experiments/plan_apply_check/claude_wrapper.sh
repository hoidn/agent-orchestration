#!/bin/sh
# The `claude` of L1. run_l1.sh copies it to bin/claude, first on the planning run's PATH, with the CLI's path in
# PAL1_TARGET, the launch ledger in PAL1_LEDGER and its cap in PAL1_CAP (default 40). In order:
#  1. A claude started from inside a planner session (its shell inherits PAL1_IN_RUN) is refused and logged.
#  2. One of the check's launch slots is claimed (mkdir launch-1 .. launch-<cap>); past the cap the call is refused
#     and logged.
#  3. The launch records its job, cwd, argv and the NAMES of its environment variables (never their values).
#  4. The CLI runs with user-level settings, plugins, hooks, MCP servers and slash commands left out and a per-call
#     ceiling of PAL1_CALL_USD (default USD 0.5), without PYTHONPATH and SEED_SET_WITHHELD (L3: the runtime's path
#     and the staged withheld test's path stay out of every agent's environment).
if [ -n "${PAL1_IN_RUN:-}" ]; then
  echo "$(date -u +%FT%TZ) $*" >> "$PAL1_LEDGER/nested-calls.log"
  echo "pal1: a claude started inside a planner session is refused" >&2
  exit 97
fi
cap=${PAL1_CAP:-40}
n=1
while [ $n -le "$cap" ] && ! mkdir "$PAL1_LEDGER/launch-$n" 2>/dev/null; do n=$((n + 1)); done
if [ $n -gt "$cap" ]; then
  echo "$(date -u +%FT%TZ) job ${PAL1_JOB:-?}: $cap launches used" >> "$PAL1_LEDGER/refused-calls.log"
  echo "pal1: the check's $cap calls are used" >&2
  exit 98
fi
launch=$PAL1_LEDGER/launch-$n
printf 'job=%s\ncwd=%s\nbundle=%s\nstarted=%s\n' "${PAL1_JOB:-?}" "$PWD" "${ORCHESTRATOR_OUTPUT_BUNDLE_PATH:-}" \
  "$(date -u +%FT%TZ)" > "$launch/meta"
printf '%s\n' "$@" > "$launch/argv"
/usr/bin/python3 -c 'import os; print("\n".join(sorted(os.environ)))' > "$launch/env-names"
PAL1_IN_RUN=1
export PAL1_IN_RUN
exec env -u PYTHONPATH -u SEED_SET_WITHHELD "$PAL1_TARGET" --setting-sources project --strict-mcp-config --disable-slash-commands --max-budget-usd "${PAL1_CALL_USD:-0.5}" "$@"
