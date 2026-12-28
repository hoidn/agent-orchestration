# Research once, then branch

**Design proposal.** Before sending several workers into the same unfamiliar domain, identify which part of the investigation they would repeat. Do that part once. Share sources and facts. Give each worker a separate question and keep its findings private until the answers come back.

The [two-question example](../plans/2026-12-12-intervention.md#two-questions-from-one-brief)
uses one factual prefix to initialize two fresh sessions. It illustrates
the difference between sharing a research summary and copying a native
session. The prefix and both follow-up prompts still cost tokens.

## A concrete use

For [PtychoPINN](../superpowers/specs/2026-12-11-orc-research-direction-design.md#ptychopinn--which-results-can-we-still-use), suppose the synthetic data law changes. A researcher traces the dataset, measurement geometry, model checkpoints, reference controls and scoring protocol to their source manifests. The researcher records which identities are known and which are missing. Stop before recommending what to retrain.

- The **training** investigator decides which weights can still be used and why.
- The **scoring** investigator identifies which controls, scores and downstream comparisons the changed inputs invalidate.
- For an uncertain shared assumption, give a **fresh checker** the original question and primary source, without the researcher's interpretation or either proposed answer. Ask for one observation that would disprove the assumption. A single writer reconciles the findings.

The two investigators can share the work of locating evidence. They cannot independently corroborate a premise they both inherited. The checker is useful when one wrong premise would invalidate both branches. Skip it for facts already established by the relevant deterministic check.

### What goes into the initial context?

Consider a follow-up to the completed Fly001 v6 comparison. The first worker can trace a common fact once and leave a precise question for each recipient. In the PtychoPINN checkout, start from `.artifacts/ptychovit-v6-2026-10-26/manifest.json` (SHA-256 prefix `0f8022ab9d90`). I checked the referenced JSON files against the digests in that manifest. These are exposed development records.

| Recipient | Evidence available at handoff | Work still to do |
| --- | --- | --- |
| Both | `synthetic_law.dataset_manifest` points to `synthetic/datasets/manifest.json` (`a80ce688bc1e`). The law is `v4-phase-only-unit-amplitude-v6`, scan `fly001-128`. The manifest lists train, validation and ten test sets. | Decide which of these inputs the requested change actually affects. |
| Training | The CNN and Hybrid ResNet identities list identical training and validation hashes. The native PtychoViT request under `training.v6.request` names separately prepared files. | Establish the transformation to those files before extending a conclusion to the third model. A shared law name cannot settle that. |
| Scoring | All ten `controls.*.training_identity` records match the law and point to the corresponding test paths. | Check the relevant input bytes and scoring settings before approving reuse. The JSON check alone leaves those open. |

Across requests, keep stable domain knowledge (where the contracts live, how to trace a control) separate from run facts and the current question. A new display rule can reopen scoring while leaving the training evidence useful. A changed dataset manifest reopens both dependency checks. If only one control's input changes, follow its consumers. If a single native history mixes valid and stale facts, build a fresh session from the still-supported brief. Discard any unsupported conclusion along with its source. The example below sends only common evidence to both workers. Each can follow the references for its own branch.

## Which context should a worker receive?

| Situation | Handoff | Main cost or risk |
| --- | --- | --- |
| Different models, a small set of decisive facts, or a need to inspect and filter the context | Return a typed brief and pass it to each new call with a `:value` fill. | The researcher may omit a clue. Preserve source references and uncertainty. |
| Workers need a rich investigation trail from a compatible native session | Complete a dedicated research session, leave it idle and fork that same source separately for each worker. | Repeated history tokens, inherited assumptions, old paths and provider-specific behavior. |
| A worker must independently test the framing, or its research barely overlaps | Start fresh with the original task and relevant primary material. | Repeated discovery is a deliberate cost of independence. |

Share only when at least two roles need the same background and finding it costs more than distributing and checking it. For small tasks the program can omit the research stage entirely. Let a role's [observed behavior](model_behavior.md) motivate testing how much context it needs. Track whether it checks sources or simply repeats inherited claims.

**A check against real work.** In the 1 October 2026 PtychoPINN Codex logs, two subagents (local starts 10:45 and 11:14) both requested the packaged synthetic inference plan, `examples/README.md` and `ptycho_torch/inference.py`. Their recorded plan outputs share 92 consecutive identical lines (4–95 from the title). The explicit line ranges they requested from the Python file overlapped by just four lines (515–518). Counting shared filenames would miss this difference. Start with a short map of the example, its requirements and where the implementation lives. Let each worker read the relevant code. Check which facts they actually had to rediscover before copying an entire session. The matching excerpt establishes repeated input. The logs cannot establish whether both workers needed to verify it independently or how much a shared brief would save.

## Working shapes in Workflow Lisp

The two entry points below illustrate the handoff. `from_brief` includes the research call in the same workflow. `from_session` begins **after** research, with the actual native session ID supplied by the host. Each worker forks the original source, so the second worker never inherits the first worker's conclusions.

```lisp
(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule shared_research)
  (export from_brief from_session)
  (defrecord Brief (sources List[String]) (facts List[String]) (unknowns List[String]))
  (defrecord Finding (claim String) (evidence String) (unresolved String))

  (defprompt research (:fills (task :text)) -> Brief
    "For {task}, locate the governing sources. Give checkable facts with their source IDs and list unresolved assumptions. Leave decisions to the investigators.")
  (defprompt use_brief (:fills (task :text) (area :text) (brief :value Brief)) -> Finding
    "For {task}, investigate {area}. Verify the decisive fact at its source. Identify any evidence gap. Shared research follows. {brief}")
  (defprompt use_session (:fills (task :text) (area :text)) -> Finding
    "For {task}, investigate {area} using the earlier research. Verify the decisive fact at its source. Identify any evidence gap.")

  (defworkflow from_brief ((task String)) -> List[Finding]
    (let* ((brief (provider-result providers.researcher
                    :model "gpt-6-luna" :effort "medium" :timeout-sec 600
                    :prompt (research :task task))))
      (list/map-effect ((area (list "training" "scoring"))) :max 2 :parallel 2 :workspace area
        (provider-result providers.worker
          :model "gpt-6-luna" :effort "medium" :timeout-sec 600
          :prompt (use_brief :task task :area area :brief brief)))))

  (defworkflow from_session ((task String) (source_session String)) -> List[Finding]
    (list/map-effect ((area (list "training" "scoring"))) :max 2 :parallel 2 :workspace area
      (provider-result providers.worker :fork-session source_session
        :model "gpt-6-luna" :effort "medium" :timeout-sec 600
        :prompt (use_session :task task :area area)))))
```

The module filename is `shared_research.orc`. The stand-in check used `{"providers.researcher":"codex_metered","providers.worker":"codex_metered"}` in `providers.json`, entry `shared_research::from_brief` or `shared_research::from_session`, and existing workspace directories `training/` and `scoring/`. Supply each workspace with the same read-only evidence at stable relative paths, and make the sources available to the researcher. The example returns the two findings. It leaves source validation, the independent check and any corrective action to the enclosing job.

**What was checked.** The 2.40 versions of both entries ran through the public CLI with a local Codex stand-in. One research result reached both worker prompts. In the fork variant, both calls requested the same source ID, created two distinct simulated sessions and left the source unchanged. Each returned its own typed finding. This checks wiring. The stand-in does not establish real recall, quality or cost savings. See [existing native probes](../capability_status_matrix.md) and the [parallel fork example](../../experiments/provider_session_probe/fork_parallel.orc) for the narrower live evidence.

**Retry check.** Let training finish, fail scoring once, then resume. With the brief, the researcher ran once and all three worker attempts received the same fact. With the session, I appended a record to the simulated source before resume, keeping its ID. The run succeeded with training's original result and scoring's new result. Their source receipts showed 84 and 103 bytes and different hashes. A successful run can therefore mix source versions. Use the brief by default when the session might change.

The two-worker retry is a development observation. Its original stand-in and receipts are not part of the repository. To check the underlying [provider contract](../../specs/providers.md#provider-calls-from-an-existing-session), run these [stand-in tests](../../tests/test_provider_fork_session.py) from the repository root.

```sh
pytest -q -p no:cacheprovider tests/test_provider_fork_session.py -k 'test_claude_fork_run or test_committed_fork_is_reused_without_its_source or test_failed_fork_attempt_forks_again_on_resume'
```

They check the source receipt, reuse of a committed result and a new fork after failure. They use a Claude stand-in and leave the source unchanged across retry. To audit a worker pair, compare the `size` and `sha256` fields beside each contributing attempt's `prompt.txt`, including a reused attempt from before the interruption.

## The missing handoff

[Provider calls from an existing session](../../specs/providers.md#provider-calls-from-an-existing-session) accept an ID for Claude, Codex or agy. A fork copies conversational history, leaving the source alone. It does not clone the filesystem. Do not use append for parallel workers. An [Agent initialized from a session](agent_session_fork.md) is a separate unimplemented design. The evaluated frontend [refuses session artifacts and portable context capture](../../orchestrator/workflow_lisp/closed/effects.py). An ordinary typed research result cannot currently expose its own authenticated native session identity to the next step.

This is a narrow use for the proposed immutable `Context.Native` in [Provider Context Values](workflow_lisp_provider_context_values.md). The runtime would return a reference to the completed research session alongside its typed output. The host would bind it to the provider, source identity and exact completed history. Before each fork, establish the same immutable source or refuse stale reuse. Record what each child inherited so a retry cannot silently mix versions. A model-supplied ID or “latest session” lookup would be unsafe. Whether a given provider can pin or restore that exact history is open. A source ID alone is mutable. Test this requirement before adding a new DSL surface.

Until then, use a dedicated, quiescent session with a known ID for the native variant. Before combining results, compare each Claude or Codex fork's launch size and SHA-256 in `session_source.json` with the expected source. Reject mismatches, including on retries. These receipts cannot prevent a concurrent write. agy records file sizes and modification times, which cannot establish history identity. When exact reuse is required and the source cannot be pinned, use the typed brief. A committed step can be reused even if the source later moves. Follow the [fork and invalidation guide](../lisp_workflow_drafting_guide.md#provider-calls-from-an-existing-session) when changing the source. Use only context every recipient is authorized to see. Keep personal session history, credentials, private scoring material and held-out examples out of the source. Separate workspaces prevent ordinary collisions but do not enforce confinement. A copied conversation may still point to writable original paths.

## What would make this worth using?

Measure the repeated work first. Identify shared lookups or repeated artifact reads on matched tasks. Compare independent research, one typed brief and independent forks of the same dedicated preliminary research. Fix primary inputs, worker questions, model and effort, tools and limits. Hold preparation constant across sharing variants, declare the context each arm receives, and charge the full preparation cost to each policy. Include the researcher's latency on the critical path. One coordinator with the same evidence is a useful baseline if the two questions are small.

For each policy track redundant reads, correct reuse decisions, missed disqualifying evidence, errors common to multiple workers, independent corrections, elapsed time, operator effort and priced compute. A shared mistake that survives every worker is a failure even if they agree. Include a development control where one inherited assertion conflicts with its source. Keep that separate from fresh evaluation.

Sharing saves compute only when preparation plus distribution, additional verification and all worker calls cost less than the independent calls at equivalent quality. Every fork can pay for inherited context. The [usage contract](../../specs/providers.md#launches-with-history) treats a Codex fork's thread total as an upper bound when history cannot be separated. Preserve that bound and withhold a savings claim if the uncertainty can reverse it. Qualify the family and evaluator under the [experiment rules](../../AGENTS.md) before any paid quality comparison. This proposal opens no tranche.
