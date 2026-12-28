# `.orc` Workflows Versus A Single Agent Call

The canonical [best-of-N workflow](workflows/best_of_n.orc) is frozen at
target 2.35. Run its commands below with `v0.2.1`. The current tests use a
[separate copy](../../tests/fixtures/workflow_lisp/current_examples/best_of_n.orc)
with only the target header changed to 2.41.

The canonical [reviewed change workflow](workflows/reviewed_change.orc)
targets 2.41. Its independent review loop preserves READY, ESCALATED and
UNRESOLVED outcomes, provider models, revision ordering and the three-round
limit. Public tests compile this source unchanged and check interrupted
and completed resume with deterministic providers. The accepted comparison
against the prior 2.28 source is historical evidence.

## Run the maintained best-of-N workflow

The canonical [`best_of_n.orc`](workflows/best_of_n.orc) targets evaluated
execution 2.35. Its `best-of-n` entry maps candidates serially, with a maximum
of eight, then asks the judge to select one. The existing
[`best_of_n.providers.json`](workflows/best_of_n.providers.json) binds the
implementers to `claude_unrestricted_workspace` and the judge to
`codex_unrestricted_workspace`.

Start with a clean base repository and create one independent clone per
candidate under a temporary working root. From a shell with the project Python
environment active:

```bash
REPO=/absolute/path/to/agent-orchestration
BASE_REPO=/absolute/path/to/clean/base-repository
WORK=$(mktemp -d)
mkdir -p "$WORK/candidates"
for name in alpha beta gamma delta; do
  git clone --no-hardlinks "$BASE_REPO" "$WORK/candidates/$name"
done
cat > "$WORK/inputs.json" <<'JSON'
{
  "task": "Fix add in calc.py so that it returns the sum.",
  "intent": "add returns a + b",
  "repos": ["candidates/alpha", "candidates/beta", "candidates/gamma", "candidates/delta"]
}
JSON

cd "$WORK"
export PYTHONPATH="$REPO${PYTHONPATH:+:$PYTHONPATH}"
SOURCE="$REPO/experiments/orc_vs_single_call/workflows/best_of_n.orc"
SOURCE_ROOT="$REPO/experiments/orc_vs_single_call/workflows"
PROVIDERS="$REPO/experiments/orc_vs_single_call/workflows/best_of_n.providers.json"
python -B -m orchestrator compile "$SOURCE" --entry-workflow best_of_n::best-of-n \
  --source-root "$SOURCE_ROOT" --provider-externs-file "$PROVIDERS"
python -B -m orchestrator run "$SOURCE" --entry-workflow best_of_n::best-of-n \
  --source-root "$SOURCE_ROOT" --provider-externs-file "$PROVIDERS" \
  --input-file "$WORK/inputs.json" --dry-run
python -B -m orchestrator run "$SOURCE" --entry-workflow best_of_n::best-of-n \
  --source-root "$SOURCE_ROOT" --provider-externs-file "$PROVIDERS" \
  --input-file "$WORK/inputs.json"
RUN_ID=$(python -c 'from pathlib import Path; print(next(Path(".orchestrate/runs").iterdir()).name)')
python -B -m orchestrator resume "$RUN_ID"
python -B -m orchestrator report --run-id "$RUN_ID" \
  --runs-root "$WORK/.orchestrate/runs" --format json
```

Each repository path must exist and point to a separate clone of the same
baseline. The `select-only` entry takes `intent`, ordered `repos`, and ordered
`accounts`; it calls only the judge. The `harness/` directory remains
historical machine-specific experiment provenance.

## Historical Experiment Material

The [September inventory and recorded evidence](../../docs/reports/documentation-history/experiments-orc_vs_single_call-README-history.md#september-experiment-inventory) preserve the original
experiment scope. Frozen results and machine-specific `harness/` scripts are
provenance, not alternate current launchers. Current evaluated replication is
recorded in [E-A](../../docs/reports/2026-10-14-orc-versus-single-call-evaluated.md);
[design lessons](../../docs/orc_workflow_design_lessons.md) retain bounded claims.
