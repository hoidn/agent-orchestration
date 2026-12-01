A run root recorded by the build that `v0.3.0` names (`b0cd5412f`), before the correction of a loop
state that reuses the name of an argument `bind-proc` bound (row bound-argument-loop-state of the
[defect backlog plan](../../../docs/plans/2026-11-13-compiler-and-runtime-defect-backlog-plan.md)).
**Never regenerate it**: it exists to prove that `resume` of a run whose program digest a correction
moved refuses through the digest check (rule 3 of
[Targets and identity](../../../specs/versioning.md#targets-and-identity)).

Recorded on 2026-12-01 from `git archive b0cd5412f`, by
`python -m orchestrator run m.orc --entry-workflow m::run --source-root . --command-boundaries-file commands.json --input k=7`;
no provider. The command `gate` fails while the file `ok` is absent, so the run ended `failed` with
nothing committed. `v0.3.0` compiles `m.orc` to `sha256:0b44f486…` (and resumes the run to 9 once `ok`
exists); `0.4.0` compiles it to `sha256:c003a017…` (value 2).

`runs/<run id>/` is copied to `.orchestrate/runs/`; the lock, the build cache and the call log are not
kept. `tests/test_workflow_evaluated_resume_replay.py` resumes it.
