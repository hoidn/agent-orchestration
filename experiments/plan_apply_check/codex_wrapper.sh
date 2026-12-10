#!/bin/sh
# The `codex` of L1b and L2. The launcher copies it to bin/codex, first on the run's PATH, with the CLI's path in
# PAL1_CODEX_TARGET, the launch ledger in PAL1_CODEX_LEDGER and its cap in PAL1_CODEX_CAP. In order:
#  1. A codex started from inside an agent session (its shell inherits PAL1_IN_RUN) is refused and logged.
#  2. Only `codex exec` is passed on; any other subcommand is refused.
#  3. One launch slot is claimed (mkdir launch-1 .. launch-<cap>); past the cap the call is refused and logged.
#  4. The launch records its job, cwd, argv and the NAMES of its environment variables (never their values).
#  5. The CLI runs without the user's config.toml (no MCP servers, hooks or plugins) and with sub-agents off, so
#     every request is the model the template names, without PYTHONPATH and SEED_SET_WITHHELD (L3).
if [ -n "${PAL1_IN_RUN:-}" ]; then
  echo "$(date -u +%FT%TZ) codex $*" >> "$PAL1_CODEX_LEDGER/nested-calls.log"
  echo "pal1: a codex started inside an agent session is refused" >&2
  exit 97
fi
if [ "${1:-}" != exec ]; then
  echo "$(date -u +%FT%TZ) codex $*" >> "$PAL1_CODEX_LEDGER/refused-calls.log"
  echo "pal1: only codex exec is allowed" >&2
  exit 99
fi
shift
cap=${PAL1_CODEX_CAP:?}
n=1
while [ $n -le "$cap" ] && ! mkdir "$PAL1_CODEX_LEDGER/launch-$n" 2>/dev/null; do n=$((n + 1)); done
if [ $n -gt "$cap" ]; then
  echo "$(date -u +%FT%TZ) job ${PAL1_JOB:-?}: $cap launches used" >> "$PAL1_CODEX_LEDGER/refused-calls.log"
  echo "pal1: the check's $cap codex calls are used" >&2
  exit 98
fi
launch=$PAL1_CODEX_LEDGER/launch-$n
printf 'job=%s\ncwd=%s\nbundle=%s\nstarted=%s\n' "${PAL1_JOB:-?}" "$PWD" "${ORCHESTRATOR_OUTPUT_BUNDLE_PATH:-}" \
  "$(date -u +%FT%TZ)" > "$launch/meta"
printf '%s\n' exec "$@" > "$launch/argv"
/usr/bin/python3 -c 'import os; print("\n".join(sorted(os.environ)))' > "$launch/env-names"
PAL1_IN_RUN=1
export PAL1_IN_RUN
exec env -u PYTHONPATH -u SEED_SET_WITHHELD "$PAL1_CODEX_TARGET" exec --ignore-user-config -c agents.enabled=false "$@"
