"""The numbers of retry inside a run (design run_retry RT8), in one place for the parser, the runtime and the reducer.

Standard library only, so the command-line parser can read it without loading the runtime.
"""

DEFAULT_DELAY_MS = 30_000           # `--retry-delay` when it is not given
MAX_DELAY_MS = 86_400_000           # one day: the largest `--retry-delay`
MAX_RETRIES = 100                   # the largest `--max-retries`, so a call that always fails ends
LAST_TIME = 253_402_300_799         # 9999-12-31T23:59:59Z, the last Unix time a reader can show
