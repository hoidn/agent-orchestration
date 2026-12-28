# Observability and Status JSON (Normative parts noted)

- Debug mode
  - `--debug` enables verbose logging: substitution traces, dependency resolution details, command construction, environment snapshot (masked), and file ops.
  - Prompt audit: with `--debug`, composed prompt text is written to `logs/<Step>.prompt.txt` with known secret values masked.
  - Provider stdout/stderr stream live to the parent console by default; `--quiet` suppresses that stream, and `--stream-output` is accepted without changing anything (see [the CLI contract](cli.md), "Evaluated execution").

- Execution logs
  - Under `RUN_ROOT/logs/`: `orchestrator.log`, `StepName.stdout` (>8 KiB or JSON parse error), `StepName.stderr` (when non-empty), `StepName.debug` (when enabled).
  - v2.10 provider-session visits also create visit-scoped metadata and optional retained transport spools under `RUN_ROOT/provider_sessions/`.
  - Provider observation writes invocation-local normalized display streams
    and finalized transcripts under `RUN_ROOT/provider-observation/display/`
    and `RUN_ROOT/provider-observation/transcripts/`.
  - v2.17 provider-peer-group visit evidence under `RUN_ROOT/provider-peer-group/`
    was removed with its executor on 2026-11-11 (git tag
    `archive/dead-executors-2026-11-11`).

- Provider observation (v2.16)
  - Ordinary provider observation is attempted by default at both workflow and
    provider executor boundaries. One private run-scoped tmux server owns
    unique, non-reused panes with a 1:1 invocation-to-pane relationship.
  - Ordinary manager creation, pane allocation, append, health, finalization,
    and teardown failures are best-effort observability failures and cannot
    change provider transport, timeout, metadata, bundle, or result semantics.
  - Pi JSON/RPC uses the same activity, message counts and usage views. Pi tool
    notices contain bounded names/status only; thinking, arguments and results
    are omitted. Only `agent_settled` completes Pi work; RPC prompt acceptance
    alone does not. Headless usage sums unique assistant completions per launch;
    TUI usage remains incomplete ([providers](providers.md#pi-transport-and-sessions)).
  - Session-aware panes mirror normalized assistant text, never raw session
    JSONL. Claude, Codex and `agy` transports additionally display bounded
    tool-activity notices as events arrive: `→ <tool> <summary>` when the call
    starts (`→ <tool>` without a summary), nothing when it succeeds (Codex also
    prints nothing for a call that ends without a status), and
    `✗ <tool> failed` when it ends with an error status. The summary is one line naming
    what the call works on: the first non-empty string argument under
    `command`, `commandline`, `cmd`, `file_path`, `filepath`, `path`,
    `pattern`, `query`, `url` or `description` (keys compared
    case-insensitively, in that order), else the first non-empty string
    argument, with newlines, tabs and control characters escaped as for the
    terminal, the home directory of the user running the orchestrator written
    `~` wherever it occurs, and cut to 80 characters, the last of which is `…`
    when it is cut; it is omitted when the call offers no string argument. A failure the transport itself reports is one more
    notice, `Provider error: <message>`, escaped the same way and cut to 120
    characters: a Claude `result` with `is_error` true (its `result` text, else
    its `subtype`), an `agy` `result` whose `status` is not `SUCCESS` (its
    `error`), and a Codex `error` event (its `message`) or `turn.failed` (its
    `error.message`); a Codex failure that sends both shows the message once.
    Tool results, update bodies, full command bodies beyond
    the cut and thinking/reasoning payloads are omitted. The summary
    supersedes, by owner decision of 2026-11-29 (design
    [run visibility](../docs/design/run_operator_visibility.md#live-output),
    V3), the omission of arguments this contract had; a summary can carry a
    secret, so the stream is labelled as unmasked provider output wherever
    the dashboard links it. The same text and notices appear on the parent
    console unless `--quiet` is given (labelled per item inside a parallel
    map, see [the CLI contract](cli.md)), and in the attempt's `activity.txt`
    for every provider call and agent turn whose stdout is a Claude, Codex or
    `agy` transport, whether or not the console is quiet: the readable stream
    of the call ([state](state.md#attempt-directories)). In that file each
    notice and each whole Claude or Codex message starts a line of its own
    (the deltas of an `agy` reply stay joined), and it is written before the
    console, so a failed console write never drops it. A call with a
    plain-text stdout has no second file: its `stdout.txt` is its readable
    stream. OMP calls, phased providers and confined run-reference leaves have
    no `activity.txt`. An operator message offered to an open-input call
    (`orchestrator message`, [CLI](cli.md)) adds one line
    `Operator (<by>): <text>` to the readable stream, and to the console
    unless `--quiet`, after the runtime wrote it to the call's input and
    recorded its outcome: one terminal-safe line, a newline in the text shown
    as `\n`, so the entry is never confused with a tool notice; the CLI's
    re-emission of the message is not printed again. A line a person
    submits in the terminal of an interactive task turn (`run --chat`,
    [providers](providers.md#interactive-task-turns-run---chat)) adds one line
    `Operator (terminal): <text>` to `activity.txt` only, in the same
    terminal-safe form, once and in the order the CLI stored it, written
    while the turn's end rule polls on Claude, Codex and Pi. For `agy` the
    record counts submissions without displaying their text. Notices use the same session identity eligibility and
    terminal sanitization as assistant text; an unknown/malformed activity
    payload or display callback failure does not change transport
    validation. Activity is separate from normalized assistant
    stdout and never enters a workflow result. Pane bytes and transcripts remain
    display evidence; parsers and result validation continue to consume the
    authoritative provider transport and declared output bundle.
  - Live tmux socket and target values are process-local. They never enter
    workflow values, `state.json`, stable status records, checkpoints, or
    resume selection.
  - An evaluated run whose checked program contains `agent`/`agent_turn`
    effects constructs the run-scoped observation manager best-effort;
    evaluated runs of programs without agents keep observation disabled as
    before, so 2.35–2.37 behaviour is unchanged: observation is enabled only
    where an agent instance needs a durable view. Within an agent-bearing
    run, ordinary `provider-result` effects keep the one-invocation/one-pane
    contract.
  - Each agent instance owns one logical read-only view: every turn of that
    agent appends to the same pane and transcript, with
    `--- turn <identity> attempt <n> ---` and `--- idle ---` boundary lines;
    invoking the agent again never opens a second pane. If an agent's view
    cannot open, that agent stays unobserved for the rest of the process: its
    turns never fall back to ordinary per-invocation panes and the open is not
    retried each turn. View files are unique per process, so a resumed run
    opens fresh views beside the earlier ones. Attach is read-only
    (`tmux -S <socket> attach -r -t <session>`); the session is logged once per
    run at manager creation and each agent view's socket and pane target are
    logged when that view opens. They are transient: a runtime restart may
    allocate a different pane/socket for the same logical agent, and targets
    never enter `Agent`, the memo or `state.json`.
  - The agent view is derived from invocation-local streams and can never
    authorize, reconcile or dispatch a turn; every observation failure is
    best-effort. Parallel workers keep observation disabled.
  - Agent result-validation diagnostics, derived state and reports use only
    logical agent identity and safe code, without raw provider/result detail,
    exit information or violations ([State](state.md#memo-records)); ordinary
    provider failure diagnostics retain their existing detail.

- Provider peer-group evidence (v2.17): its executor, adapter pane lifecycle
  and message ledgers were removed on 2026-11-11 (git tag
  `archive/dead-executors-2026-11-11`); see the
  [salvage record](../docs/design/live_provider_supervision_and_peers_salvage.md).

- Error context (normative)
  - On step failure, record message, exit code, tails of stdout/stderr, and error context details (undefined variables, missing deps, substituted command, missing secrets, etc.).
  - v1.5 gate failures use `error.type: "assert_failed"` and `exit_code: 3`.
  - v1.6 typed predicate resolution/evaluation failures use `error.type: "predicate_evaluation_failed"` with structured predicate context.
  - v1.8 cycle guards use `error.type: "cycle_guard_exceeded"` with structured context (`guard`, `limit`, `observed`, `step`).

- Progress and metrics
  - Optional `--progress` renders `[n/N] StepName: Running (Xs)...` and loop progress `[i/total]`.
  - State includes timing metrics: step duration, provider time, wait duration, file I/O counts where applicable.
  - Active runtime may be derived from run-level executor sessions in `state.runtime_observability`. Active runtime is the sum of closed executor-session durations plus the age of a currently live executor session whose process identity can be confirmed. It excludes time between a stopped, interrupted, or abandoned executor process and a later resume process.
  - Active runtime is observability-only. It must not drive `when`, `assert`, `goto`, retry, provider timeout, or workflow deadline behavior unless a future control-flow spec explicitly defines such behavior.
  - Advisory agent summaries:
    - `--step-summaries` may emit deterministic summary snapshots and agent-drafted Markdown under the execution root that produced them. Top-level steps write under `RUN_ROOT/summaries/`; reusable-call steps may write detailed records under `RUN_ROOT/call_frames/<frame>/summaries/`.
    - `--summary-profile basic` preserves the legacy factual per-step summary behavior.
    - `--summary-profile phase-performance` emits summaries for provider-like steps and phase boundaries, including advisory performance judgments.
    - `--live-agent-notes` may enable a runtime-side observer that reads a bounded tail of the current tmux pane output, calls a configured note provider at a throttled interval, and writes `RUN_ROOT/summaries/live-current-step.md` plus `RUN_ROOT/summaries/live-current-step.json`. The default live-note provider is `claude_haiku_summary`. Provider-session transport may be used as a fallback when tmux pane capture is unavailable.
    - `RUN_ROOT/summaries/` is the user-facing summary hub for the whole run. It contains an aggregate `index.json`, plus generated `README.md` and `run-summary.md` navigation files that link to detailed summaries across call frames.
    - Summary files, live-note files, summary indexes, `README.md`, and `run-summary.md` are observability artifacts only. They are not workflow artifacts, are not published through artifact lineage, and must not drive routing, retries, assertions, or status reconciliation.
    - Phase boundaries are currently reusable `call` steps and `repeat_until` frames.

- Trace context
  - Steps may include trace IDs in commands using variable substitution.

- Status JSON (normative schema; orchestrator does not consume)
  - Recommended path: `artifacts/<agent>/status_<step>.json`.
  - Example fields: `schema: "status/v1"`, `correlation_id`, `agent`, `run_id`, `step`, `timestamp`, `success`, `exit_code`, `outputs[]`, `metrics{}`, `next_actions[]`, `message`.
  - All file paths within a status JSON must be relative to WORKSPACE.

Orchestrator interaction: The orchestrator does not consume or act on status
JSON files. They are for observability and external tooling only; control flow
derives solely from the validated `.orc` executable and `state.json`.

- Status/report surfaces
  - `report` and the dashboard read evaluated runs only: the checked authority
    (`run.json`, `closed_program.json`, `memo.jsonl`, and the
    `closed_program.<digest>.json` its `rebased` records name) and the view
    derived from it, without reopening the workflow source. (The dashboard's
    Source tab shows one source file as text; that file is no input of the
    view, and the [readers](cli.md#evaluated-readers) say when it is read.)
    For a run with
    several programs both list the view's `programs` (markdown `## Programs`,
    the dashboard's Programs section) and each row's `program`. The view reads nothing under
    `effects/`; `report` additionally reads only `attempt-<n>/usage.json` of
    provider-class steps, or of the attempts a row's `metered_attempts` lists
    ([usage](#report-usage)), whether a row in flight has an
    `activity.txt`, the type, size and modification time of a running row's
    `stdout.txt`, `stderr.txt` and `result.json` (its `last_output_at`), and the message and outcome files of a provider-class
    row's `messages/` ([operator messages](#operator-messages)), never a
    recipe, prompt, stdout or result file. A run directory with a
    `state.json` entry and no evaluated authority was written by the retired
    runtime; both refuse it with `workflow_execution_profile_retired` and the
    git tag `archive/retired-run-readers-2026-11-11` that keeps the old readers (see
    [the CLI contract](cli.md#evaluated-readers)). Its `state.json` is not read
    beyond the view-hint check.
  - <a id="report-markdown"></a>`report` markdown prints the inputs as fenced
    JSON; an `## In Flight` section lists every step running, settling or
    suspended, in start order, each with its number in `## Steps`, label,
    elapsed time so far, attempt, for a running step its last output
    (`last output <duration> ago`, or `no output yet`; the snapshot's
    `last_output_at`, [readers](cli.md#evaluated-readers)) and the path of its readable stream
    (after the word `stream`, in backticks: its `activity.txt`, else its
    `stdout.txt`), and, for a call whose task turn runs in a terminal
    ([providers](providers.md#interactive-task-turns-run---chat)) and has no
    `interactive-turn.json` yet, the command that attaches to type into it,
    built from its `interactive.json` (after the word `terminal`, in backticks;
    the snapshot's `terminal`); `report` reads no other attempt file for it; `## Steps` has one count line per
    parallel map (`map <name> over <binder>: <n> items — <count> <status>,
    ...`), then one table row per effect (number, label, status, duration or
    elapsed time, produced files; the status of a failed step whose next
    attempt waits to start by itself, the snapshot's `retry_at`
    ([State](state.md#memo-records)), reads `failed, retry at <YYYY-MM-DD HH:MM:SS UTC>`, and
    such a step is not in flight, so it has no last output), then each effect's details, which carry
    the canonical identity and the source position. Labels, `call` and
    durations are those of the [readers](cli.md#evaluated-readers).
    `report --format json` is the snapshot, whose steps carry `call` when
    the replay reached them; `run.current_step` is the most recent start.
  - Dashboard status projection is advisory and read-only: it shows the derived
    view's status and never writes to a run directory, except the one operator
    message file a post from the Chat tab creates under `dashboard --write`
    ([CLI](cli.md)).
  - A failed step whose next attempt waits to start by itself shows its error code and `retry at <time>` on its
    dashboard row, the time local as the run's start time is shown (`HH:MM`, with the date on another day; the
    exact time is the element's title); its run stays running, not among the runs that need attention.
  - Dashboard run identity is the resolved workspace root plus the scanned run directory name. `state.run_id` is display metadata and mismatch context only.
  - Dashboard pages refresh by page-level meta refresh only: the run list while a listed run is running or settling, and the run page of such a run, every 5 seconds; a page whose run has ended does not refresh, and no query parameter changes this ([readers](cli.md#evaluated-readers)). Refresh adds no background worker and no route-triggered state change.
  - Dashboard file previews are observability views over existing artifacts and logs only; missing prompt audits, stdout/stderr spill files, provider-session files, and backups are display states rather than run failures.
  - Step snapshots may include normalized `output.outcome` fields when present in `state.json`.
  - The normalized outcome surface is intended for human-readable reports and typed routing; it does not replace the underlying `status`, `exit_code`, or `error` fields.
  - v1.7 scalar bookkeeping steps report distinct kinds (`set_scalar`, `increment_scalar`) and expose their local produced values through the normal `output.artifacts` surface.
  - v1.8 status/report snapshots expose workflow-level `transition_count` / `max_transitions` and step-level `visit_count` / `max_visits` when present.
  - When a top-level step name is revisited, step snapshots may expose:
    - `visit_count`: total top-level visit count from `state.step_visits`
    - `current_visit_count`: visit ordinal of the in-flight `current_step` when that step name is currently running
    - `last_result_visit_count`: visit ordinal recorded on the latest persisted result at `steps.<StepName>`
  - v2.0 status/report snapshots may expose `step_id` alongside display `name`; display names remain the human-facing label, while `step_id` is the durable lineage/resume identity.
  - v2.1 status/report snapshots may expose `bound_inputs`, `workflow_outputs`, and any run-level workflow-boundary `error` object.
  - Target 2.38 confined-child cleanup projection:
    evaluated views and reports include `run_ref_cleanup`, exposed as
    `run.run_ref_cleanup` in report JSON, whenever pending obligations exist,
    and omit it otherwise. It is an array ordered by coordinator `identity`
    and `attempt`; each entry has those existing coordinates,
    `status: "pending"`, and `error`, either `null` when no cleanup outcome is
    durable or the latest durable cleanup diagnostic as `{code, message}`;
    when cleanup moved a replacement, its message includes the preserved
    private location. Markdown renders the same pending obligations and
    reasons. The projection comes from validated coordinator ledger
    authority, never from `state.json`; readers neither repair nor execute
    cleanup. Cleanup does not change the workflow terminal, suppress outputs
    or populate the run-level error. No completed cleanup history is required
    in this projection. Rendering the report is not a full revalidation of
    export bytes; settlement and resume retain that responsibility.
  - <a id="report-usage"></a>Token usage and cost (`report`). Each
    provider-class step (`provider`, `provider_phased`, `agent_turn`,
    `run_ref`) has `usage`, summed over all its attempts (`attempt-1` to its
    latest, beside its `result_path`), and the run has `run.usage`, the same sum
    over every such step's attempts plus `price_table: {source, date}` of the
    table used. A row whose attempts are partly provider-class and partly not
    (its identity changed class across a `rebased` record; State, "Derived
    view") carries `metered_attempts` and sums exactly those attempts, whatever
    its latest class, so a cut refunds nothing:
    `{"tokens": {"input", "output", "cache_read", "cache_write"} | null,
    "cost_usd": float | null, "attempts": n, "unknown_attempts": k,
    "partial": bool, "upper_bound": bool, "models": {"served": [...], "requested": [...]}}`. Other steps, except a row with `metered_attempts`, have no `usage`; a run with no
    provider-class step has no `run.usage` key and its markdown no `## Usage`
    section.
    - Unknown attempts: an attempt whose `usage.json` is absent (killed before
      writing it, still running, or recorded before `usage.json` existed, so
      a run recorded before metering shows `unknown` for every provider step),
      not a readable regular file, `unknown`, or not well-formed `reported`
      usage counts in `unknown_attempts`, never as zero. A `run_ref` step's
      attempts always do, since its child run's spend is in the child's own
      report.
    - `tokens` sums the reported attempts; null when none reported.
    - `cost_usd` is the list-price equivalent at the table's ordinary rates
      (`pricing.priced`), summed over the attempts that can be priced: an
      attempt whose model has no rates adds nothing, and a reported attempt
      with no token rows but a positive `reported_cost_usd` (Claude's `result`
      line with an empty `modelUsage`) adds that cost, as the spend cap does.
      It is null only when no attempt could be priced, or when the sum leaves
      the float range (JSON never carries `Infinity` or `NaN`). The ordinary
      rates understate a request priced at a model's `long_context` tier; the
      spend cap prices conservatively instead (the larger of the CLI's cost
      and the highest tier, [providers](providers.md#metered-templates-and-usage)),
      so the two figures differ by design.
    - `partial` is true when the figures are a lower bound: some attempt is
      unknown, unpriced, priced from `reported_cost_usd` alone, or its usage
      is `complete: false` for a reason other than an upper bound.
      For a [Codex `/review`](providers.md#native-provider-commands) with
      reported counts, the attempt's `usage.json` carries
      `reason: "codex_review"`. Even zero outer-turn counters make the
      report partial because nested usage is unavailable.
    - `upper_bound` is true when some attempt's figures overstate its own
      usage: `reason: "includes_session_history"`, a session total that
      includes a forked or resumed session's earlier history
      ([providers](providers.md#launches-with-history)).
    - `models` lists, sorted, the model ids the attempts' reported rows name
      (`served`; a Codex row names the requested model, since its stream does
      not name one) and the attempts' `requested_model` values (`requested`).
    - Markdown prints a step's `usage` line and a `## Usage` section with the
      run total and the table's source and date: `unknown` when no attempt
      reported, `cost_usd unknown` when nothing could be priced, a leading `≥`
      on partial figures, a leading `≤` on upper-bound ones and `~` when both
      (`usage.usage_bound`), the last two with a note that they include a
      session's earlier history, and never `0` for an unmetered step. The
      dashboard's usage figure and the edit plan's cost of a cancelled step
      carry the same mark (and the dashboard the same note). A `model` line
      follows each `usage` line and the total: the served ids (`unknown` when
      none was reported), then `(requested ...)` when a requested id is not
      among them; no line when neither is known.
    - `usage` is a view of the attempt files, not memo authority
      ([providers](providers.md#metered-templates-and-usage)).
    `report` on a fork's run root ([CLI](cli.md#run-fork-and-tune-prototype)) counts the
    attempts the fork inherited from its parent before the forked step together with its own; a fork's own
    attempts and cost are those `orchestrator.cli.commands.fork.own_usage` reads.
  - <a id="operator-messages"></a>Operator messages (`report`, design
    [dashboard_chat](../docs/design/dashboard_chat.md#operator-messages) O6).
    A provider-class step whose attempts have message files
    ([state](state.md#attempt-directories)) carries `operator_messages`, one
    entry per such attempt, `{"attempt", "offered", "offer_failed",
    "recorded"}`, and the run `run.operator_messages`, the totals
    `{"offered", "offer_failed", "recorded"}`. A message's state is its
    outcome file's; without one it is `recorded`, or `offer_failed` (reason
    `call_ended`) when its attempt is not the step's latest, the step is not
    running, or the run's writer is gone. Markdown prints, in the step's
    details, ``- operator messages: `N offered, M offer_failed (attempt K)` ``
    per attempt (`, R recorded` added when R is not 0). A step without message
    files, and a run without any, carries neither key and prints no line, so
    the report of a run recorded before operator messages is unchanged. The
    counts are a view of the attempt files, not memo authority: a run copied
    without its attempt directories loses them. Likewise a provider-class step
    with an interactive task turn's `interactive-turn.json`
    ([state](state.md#attempt-directories)) carries `typed_in_terminal`,
    `[{"attempt", "typed"}]`, the lines a person submitted in the terminal, and
    markdown prints ``- typed in the terminal: `N (attempt K)` `` for each
    count above 0; a run without such a file carries no key and prints no line.
  - The executor-session accounting fields (`run.active_runtime_ms` and its
    siblings) and the v2.10 `provider_attempt_interrupted_rerun` and
    `output.provider_session` projections came from the retired-run report;
    `report` no longer produces them (kept at the git tag `archive/retired-run-readers-2026-11-11`).
  - v2.11 adjudicated provider snapshots: no step of this kind can be produced since its
    executor was removed on 2026-11-12 (see the
    [salvage record](../docs/design/trial_and_adjudication_salvage.md)).
  - v2.16 provider-supervision and v2.17 provider-peer-group snapshots: no
    step of either kind can be produced since their executors were removed on
    2026-11-11 (see the
    [salvage record](../docs/design/live_provider_supervision_and_peers_salvage.md)).
  - Target-2.23 phased recovery may expose only its bounded named diagnostic,
    recovery family/mismatch class, and old/new visit coordinates. Prompt, ledger,
    and partial result content remain sidecar evidence and never report authority.
    The v2.11 adjudication recovery was removed with its executor on 2026-11-12.

- Workflow monitor notifications
  - `orchestrator monitor` is a read-only observer over configured workspace roots. It enumerates run directories under `.orchestrate/runs/` and must not mutate `state.json`, reconcile run status, resume runs, kill processes, or execute workflow control.
  - Monitor event kinds are:
    - `SUSPENDED`: an evaluated authoritative view has an active durable host request; this intentional stop takes precedence over crash classification, regardless of whether a writer still holds the lock.
    - `COMPLETED`: persisted `state.status` is `completed`.
    - `FAILED`: persisted `state.status` is `failed`.
    - `CRASHED`: persisted `state.status` is `running`, and run-local process metadata confirms the original process identity is no longer alive.
    - `STALLED`: persisted `state.status` is `running`, and the active execution cursor heartbeat or fallback `state.updated_at` is older than the configured stale threshold.
    - For evaluated authority (profile `evaluated_execution.v1`) the monitor selects the checked header/program/memo route independently of `state.json`, even when that derived file is missing or malformed. It reconstructs the view with the writer lock (`run.lock`): `CRASHED` is that view's `interrupted` status (no writer holds `run.lock` and the run has not ended). `STALLED` is a `running` view in which a running step's attempt has produced output (its `last_output_at`, [readers](cli.md#evaluated-readers), is not null) and none for longer than `stale_after_seconds`; the event names that step and attempt and its reason reads `quiet for <duration>`. One scan reports one stall per run, the attempt quiet longest; a later stall of another attempt or step is reported once the earlier attempt ends or writes output. An attempt with no output yet is never stalled; a run that is quiet for that long is not necessarily hung, and a silent call is bounded only by its `:timeout-sec`. A failure that is retried inside the run is no event: the run stays `running`, and during the wait no attempt of that step runs, so none is reported quiet; `FAILED` follows the failed terminal once retries end. The state-file, process-identity and heartbeat rules apply only to historical flat-route runs. Malformed evaluated authority surfaces a read error and never falls back to historical state.
  - Freshness classification must prefer the deepest active execution cursor heartbeat, including heartbeats in running reusable call frames, over root `state.updated_at`.
  - A live PID alone is not sufficient process identity. When process identity cannot be confirmed, the monitor must fall back to heartbeat/stale classification rather than suppressing notifications.
  - The notification ledger is external to watched repositories by default and de-duplicates by resolved workspace path, run directory id, and event kind; `SUSPENDED` additionally includes exact `request_id`, so sequential requests notify separately and repeated scans do not; `STALLED` of an evaluated run additionally includes the step and attempt, so a stall of one attempt notifies once and a stall of another attempt or step of the same run, once a scan reports it, notifies separately. Existing event keys and ledger entries retain their meaning.
  - Email bodies must use bounded run-local log previews, exclude prompt audits and provider-session transport logs by default, and redact configured SMTP secrets plus simple secret-looking key/value lines.
  - Every command an email suggests (`report`, `resume`, and for `SUSPENDED` the `input get`, `input answer` and `input cancel` shapes) is one line `- cd <workspace> && python -m orchestrator ...`, where `<workspace>` is the monitored workspace as an absolute path quoted for the shell, so it runs from any directory.
  - v2.2 lowered structured-control nodes appear in snapshots as ordinary top-level entries:
    - branch markers use kind `structured_if_branch`
    - statement join nodes use kind `structured_if_join`
    - join-node `output.error` / `output.artifacts` / `output.debug.structured_if` show selected-branch materialization status
  - v2.6 lowered enum-branching nodes appear in snapshots as ordinary top-level entries:
    - case markers use kind `structured_match_case`
    - statement join nodes use kind `structured_match_join`
    - join-node `output.error` / `output.artifacts` / `output.debug.structured_match` show selected-case materialization status
  - v2.7 structured loop nodes appear in snapshots as ordinary top-level entries with kind `repeat_until`.
    - the loop frame keeps the authored step name
    - `output.artifacts` exposes the latest materialized loop-frame outputs
    - `output.debug.structured_repeat_until` may expose `current_iteration`, `completed_iterations`, `condition_evaluated_for_iteration`, and `last_condition_result`
  - v2.3 status/report snapshots may expose `run.finalization` bookkeeping and render lowered finalization steps as ordinary top-level entries with kind `finally`.
  - When finalization is present, `run.workflow_outputs` stays empty until cleanup completes successfully; failed cleanup reports `workflow_outputs_status: suppressed|failed` in `run.finalization`.
  - v2.5 reusable-call surfaces:
    - outer call steps render as ordinary top-level entries with kind `call`
    - outer call-step results may expose `output.call` metadata including `call_frame_id`, import alias, callee workflow file, bound inputs, export status, and exported-output provenance
    - nested callee execution is persisted under `state.call_frames` without changing the caller-visible outer step key
    - caller-visible exported outputs remain absent until callee body and callee finalization both succeed
    - report/debug surfaces may show secondary provenance for exported call outputs, but the caller-visible producer remains the outer call step

- Reusable-call diagnostics
  - Frontend/build-facing failures should distinguish:
    - unknown import alias
    - caller/callee version mismatch
    - missing required `with:` bindings
    - missing or colliding reusable-workflow write-root bindings
    - source-asset path traversal outside the imported workflow source tree
  - Runtime-facing failures should distinguish:
    - `call_failed` outer-step failures when the callee run fails
    - callee output export contract failures
    - callee finalization failure with exports suppressed
    - call-frame resume/export state when a run is interrupted mid-call

<a id="target-225-trial-observability"></a>

## Target 2.25 Trial Observability (Historical)

The trial executor, its run-owned sidecars and its projections were removed on 2026-11-12. Its
packages are kept at git tag `archive/dead-executors-2026-11-11`; the last tree with the
whole runtime is commit `08cdd59b`. See the
[salvage record](../docs/design/trial_and_adjudication_salvage.md).
`report` and the dashboard refuse a retained trial run with
`workflow_execution_profile_retired`; the old state-only report is kept at the git tag
`archive/retired-run-readers-2026-11-11`.

## Workflow Lisp Judgment Views (Historical)

The read-only judgment views that `report` derived from the old runtime's
state (the `judgment_views` JSON sibling and the Markdown `Judgment views`
section) are removed: they read only runs the retired runtime wrote, which
`report` now refuses. No evaluated producer supplies their inputs. The
contract and its implementation are kept at the git tag
`archive/retired-run-readers-2026-11-11`
(`specs/observability.md` and `orchestrator/workflow/judgment_views.py` there).

## Error Context (shape)

On step failure, record a structured error object similar to:

```json
{
  "error": {
    "message": "Command failed with exit code 1",
    "exit_code": 1,
    "stdout_tail": ["last", "10", "lines"],
    "stderr_tail": ["error", "messages"],
    "context": {
      "undefined_vars": ["${context.missing}"],
      "failed_deps": ["data/required.csv"],
      "substituted_command": ["cat", "data/file_20250115.csv"]
    }
  }
}
```

## Progress and Metrics

- `--progress` renders `[n/N] StepName: Running (Xs)...` and loop progress `[i/total]`.
- State includes: step duration, wait duration, provider time, and file I/O metrics where applicable.

## Evaluated occurrence history

For ordinary text the committed inline string is the result even if
`result.json` is absent. The attempt's reserved locator does not establish
a bundle. Preserve exact values in machine-readable authority and escape
untrusted controls for display. Progress, activity and recorded exchanges
cannot replace a result. See [text and recovery](state.md#text-results-and-agent-recovery).

The evaluated `live_sessions.project(run)` reader uses the same captured
header, checked programs and complete memo prefix as the existing evaluated
view. It returns the current program digest, the prefix byte boundary, run
status, occurrence nodes and logical agent sessions. The `steps` view continues
to show the latest start for each effect identity.

Occurrence history includes every durably started attempt. It preserves its
program revision, checked activation path, recorded source origin, result or
failure reference and any later invalidation. A cut can invalidate a completed
attempt while leaving the recorded outcome readable. Source selections can
point to expressions with recorded origins that were never reached. Shared
origins link to the checked sites and attempts that use them. Agent session
ordering and predecessor links come from committed turn proofs. Missing
relationships stay unknown. Recorded source origins describe positions
in the checked program. The ordinary navigator and control submissions
use this history even when an editable run has a private companion.

For an editable run, the private `project` and `resolve` readers can also
return authored expression selections from the current revision's checked
companion. These selections share the pinned file bytes and read the selected
range on demand. They confer no editing authority. If the companion
is missing or the frontend is unavailable, both readers omit authored
selections and keep recorded history and its keys available.

The private full-prefix planner for an editable run binds its preview to the
complete journal byte length and digest, the checked candidate and the C10
token. It reports the retained commits and their known costs, possible
future sites, any enclosing idle lead with its current predecessor, and
the next reachable effect identities. The dispatch preview can look through
a deterministic scope transition while the reuse proof stays at the held
admission. A pending transition can appear alongside known dispatches
from other branches. The preview reports no further dispatch when
evaluation can finish without another effect. Future sites are checked
locations, including repeated sites whose next activation is unknown.
The first conflict names the affected
occurrence when available. A refusal leaves the journal, source and program
untouched. No preview grants dispatch or publication rights.

After a confirmed switch the reader resolves prior attempts against the
program in force when each was reserved. An enclosing lead can keep its
session and predecessor while the writer issues new controls. Select
again before steering or starting another turn. The same program digest
can recur at a different journal offset. Each switch still has a distinct
occurrence. See [recovery](../docs/runtime_execution_lifecycle.md#resume)
if confirmation was interrupted.

`resolve(run, selection, "inspect")` requires one exact match. Keys bind the
checked header and scoped run location to a revision occurrence and node
identity. Other effects' progress does not rotate a key. A supplied workspace
must resolve to a directory and agree with the recorded result locator and any
workspace inferred from the run location. For an older run without a result
locator, the conventional `WORKSPACE/.orchestrate/runs/RUN` layout identifies
its workspace. An external state directory can leave the original workspace
ambiguous. With a recorded external result locator, every reader uses the
same scoped run location and checked header. A supplied workspace is checked
against that locator separately. For older runs without a locator or an
inferable workspace, a supplied directory serves as client context for the key.
Unreadable evaluated authority refuses inspection. A projection can show
offered controls but grants no authority. Reading it never dispatches,
resumes or repairs a run.

For a provider or agent attempt, `live_sessions.exchange(run, selection)`
checks the [recorded exchange](state.md#recorded-exchanges) through the
same pinned run directory. It returns display text, omissions and status.
Show the omissions even for `verified` text. A `truncated` section was
omitted in full. For `missing`, `corrupt` or `unavailable`, report that
status without opening the current provider session. A missing attachment
does not invalidate an otherwise verified result. Treat displayed text as
sensitive even after redaction.

The [terminal navigator](cli.md#joining-an-existing-run) distinguishes
viewing a recorded exchange from opening a private Pi conversation.
An offer depends on the exact verified head at selection and use.
Browsing never starts a clone. Fork usage belongs to the terminal
conversation and is absent from run totals, history and replay.

## Evaluated Host-Input Observation (Target 2.40)

Checked program/header and memo own request/report/dashboard meaning. Pending
readers validate complete answer/reply contracts and active lineage against
the checked request site without source compilation, repair or publication.
Missing/stale request view files are harmless; malformed evaluated authority
fails closed rather than falling back to historical readers.

A durable suspension projects `status: suspended` before generic running or
no-writer/interrupted states, even while its publisher holds the lock. No
terminal is appended. `pending_host_input` is the frozen payload plus effect
`identity`, `attempt`, conventional `result_path` and observational
`deadline_elapsed` while a request is suspended; the field is absent otherwise.
It includes exact request ID, rendered question,
answer/reply contracts, evidence paths/hashes and frozen deadline. A deadline
elapsed in wall-clock time is not a committed `EXPIRED` result; only resume
writes expiration. Host answer/cancel commits leave the run `interrupted`,
requiring explicit resume, and committed request effect rows expose typed
`value`, `host_reply` provenance and `host_settlement` attribution. Exact fields
are owned by [State](state.md#evaluated-durable-host-input-target-240).

Reports and dashboard remain read-only (the dashboard but for the operator message file a post
creates under `dashboard --write`) and expose no settlement endpoints.
Runtime workflow attribution for Python-authored runs is the retained generated
`.orc` in `workflow_file`; effect/request and reply attribution use the ordinary
evaluated rows. The original Python declaration/line lives in the retained
supplementary `source-map.json` and initial mapped compiler diagnostics, not a
new runtime source-map reader or execution authority.

Monitor `SUSPENDED` email includes request ID, deadline and inspection,
answer/cancel and resume command shapes. It excludes question/evidence bodies,
attestation strings and suspension log previews. The monitor never settles,
expires or resumes the run and uses existing delivery configuration; there is
no notification daemon or selected live-mail acceptance requirement.

## Observation projection

Evaluated views and `report` expose `observations` only for checked journal
activations. Each row names the source/reviewer, cap, ordered visits and status
(`review_incomplete`, `failed` or `completed`); each visit carries ordinal,
final flag, ordinary effect status, `provisional`, and its committed `value` or
failure `error`. Once the final visit and earlier visits settle, the group is
completed and its reviews cease being provisional. An empty committed string
is a valid finding, never a failure surrogate. A closed source exposes its
`source_result` even when review fails. Markdown reports show the same data.
These fields are derived views, not scheduling or settlement authority.

Scoped Codex and Pi assistant progress and tool names, plus coordinator-owned
source attempt boundaries and outcomes, feed observation;
raw tool outputs/arguments, private reasoning, operator input and unrelated
sessions do not. Evidence carries source effect/attempt and coordinator sequence,
with explicit omissions and recovery gaps. Shared progress can contain sensitive
prose. Current file reads can race with the writer.

## Managed live controls (target 2.40)

The JSON report for a run with checked interactions includes `run.live`
at the same memo frontier as its steps and outputs. The writer checks
availability against that frontier. A lost writer, mismatched frontier or
unavailable listener leaves `generation` null and `actions` empty.
A control key belongs to its writer generation. Retired targets expose
inspection only. An open question or idle lead remains visible with the
retirement reason and no mutation grant. A queued operator submission at
2.41 matches its reservation by writer generation as well as scope,
predecessor, nonce and prompt, including after writer exit. The live CLI verifies the
caller’s workspace against the writer’s actual workspace, including when
sibling workspaces share an external relative locator. The report never carries
the listener address, native session locator, native turn ID, provider
request ID, raw question evidence or delivery proof.

- `turns` associates each bound turn's `key` with its stable occurrence
  `selection`, concrete `activation`, `attempt`, `status` and effective lead
  `route`. The `steer` action requires the active transport's capability.
- `requests` includes `key`, the turn's `target` key, ordered `questions`
  with `id`, `prompt`, `options` and `free_text`, the Unix time `deadline`,
  `route`, current `responder`, route `generation` and `delivery`. A handoff
  advances the route generation and rotates the answer key. Question text
  uses the [exchange display rules](#evaluated-occurrence-history) for
  terminal controls, private identifiers and recognizable sensitive text.
  The JSON report preserves literal safe IDs and options, including `&`
  and angle brackets. It uses `null` for an omitted ID or option, preserving
  its position. A display omission cannot serve as an answer.
- `scopes` lists `key`, the stable lead `selection`, the logical `scope` and
  `agent`, and the expected `predecessor` occurrence selection for a lead
  conversation. Its `status` is `unopened` until a program turn commits,
  `busy` during active or queued work, `idle` when available, or `closed`.
  An unconfirmed open scope without writer contact has status `unknown`.
- `deliveries` lists `target`, `action` and latest checked `disposition`,
  with `nonce` for owner submissions. Only `acknowledged` establishes
  delivery. An `offered` action can remain uncertain after writer loss.
- `actions` lists the available controls on each turn, request or scope.
  An unavailable control carries `write_exclusion`. `recovery` describes
  whether to inspect, resume, refresh or consider a fresh run.

The [CLI](cli.md#managed-live-controls-target-240) rechecks authority when
the writer dequeues each command. Managed step rows carry `managed: true`
and the current attempt's `selection`. A projection includes the same
checked controls and annotates each managed occurrence with available
actions. The writer checks the complete action key on submission.
They omit legacy message counts and terminal attachments. A responder
service step exposes its status and delivery evidence without the raw answer
or an answer preview. Workflow results retain their checked values. The
dashboard can show managed activity and history with read-only access.

## Readiness checks (target 2.40)

For each reached `when-ready` activation, the checked JSON report includes
one `run.waits` entry and the live projection includes the same entry in
`run.live.waits`. It gives the current predicate `activation`, frozen
`condition`, one-based `ordinal`, `remaining` checks and `last_decision`
as a Boolean, `missing` or null before the first decision. A positive
decision sets `remaining` to zero. A pending deadline carries `boot` and
`deadline_ms` in elapsed milliseconds. Both are null otherwise.
The report and exchange display omit the private snapshot bytes and
the original terminal JSON spelling. The
[timing journal](state.md#elapsed-deadline-records) supplies these fields
without reading current evidence files or consulting a clock.

For each reached periodic timer, the checked JSON report includes a
`run.timers` entry with the concrete `activation`, `source`, `interval_ms`,
`remaining` start budget and `closed` flag. Its `visits` give each
`ordinal`, elapsed `slot` and outcome variant, or null while settlement
is pending. The report omits frozen observation bytes, native target keys
and action text from this projection. Normal checked workflow results
retain their declared fields.
