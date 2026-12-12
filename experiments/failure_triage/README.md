# Follow up a local pytest failure batch

Run on a trusted candidate and baseline checkout with the Python environment used to
run the suite. Each checkout must be clean. Supply the original suite umask and
worker count once. The input log must contain one completed plain-text pytest
short summary with 1–100 distinct failed test node IDs under `tests/`.

From the repository root, stage one private workspace per batch. Set `LOG`,
`CANDIDATE` and `BASE` to absolute paths and `MASK` to the original umask
(`0002` or `0077`). The example uses the repository's 16 workers.

```sh
repo=$PWD
stage=$(mktemp -d)
cp experiments/failure_triage/{triage.orc,commands.json,triage.py,triage_report.py} "$stage/"
python - "$stage" "$LOG" "$CANDIDATE" "$BASE" "$MASK" <<'PY'
import json
from pathlib import Path
import sys

stage, log, candidate, base, mask = sys.argv[1:]
inputs = dict(log=log, candidate=candidate, base=base, mask=mask,
              workers=16, output=str(Path(stage) / "evidence"))
(Path(stage) / "inputs.json").write_text(json.dumps(inputs))
PY
cd "$stage"
export PYTHONPATH="$repo"
python -m orchestrator run triage.orc --dry-run
python -m orchestrator run triage.orc --no-chat
```

For each original failure the workflow first runs that node in isolation under
0002. For a 0077 batch it then tests the candidate under 0077 and checks the
same mask on baseline for nodes that failed the restrictive replay. For a 0002
batch it checks baseline isolation, runs the original selectors as an xdist
group on the candidate, and runs the same group on baseline if the candidate
group had a failure. A grouped replay runs only the named selectors. Timing and
full-suite load can differ from the original run.

The workflow returns the path of a receipt in `evidence/receipt-*.json`.
Each case preserves the original selector and links to its observations.
An empty report path marks a comparison the workflow did not need. Each probe
records the checkout commit, argv, umask, worker count, exit status, raw log and
per-node pytest phases. Publication checks their digests. The original log
stays in the evidence directory. A passed retry leaves the original failure
open if no follow-up reproduces it.

Missing tests, skips, setup or teardown errors, unexpected reports, a changed
checkout or a provider guard hit stop the run. The failed attempt and captured
logs are available under the private workspace. Use
`python -m orchestrator resume RUN_ID` from that workspace to continue after
restoring the recorded inputs.
