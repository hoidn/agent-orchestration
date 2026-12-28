# CLI Contract (Normative)

## Executable support boundary

The owner selected retirement of the flat executor on 2026-10-13. This
contract describes the implemented cutoff candidate; [gate R and its
closeout](../docs/reports/2026-10-13-best-of-n-and-executor-retirement-closeout.md)
own qualification and delivery, not a published package-version claim.

Only evaluated entries at the current target, 2.41, are executable, with the
existing admission and qualification limits of its capabilities (bounded
parallel map, command-only confined run-ref, agent sessions, procedure
authoring, ordinary text, bounded phased provider delivery and durable host input).
See [versioning](versioning.md#version-gating-summary).
`compile`, `run` and `run --dry-run` reject entry targets through 2.40 with
`workflow_execution_target_retired`, exit 2, before build/run publication or
execution locks. For 2.35–2.40 the message names the guide's
[migration section](../docs/lisp_workflow_drafting_guide.md#migrating-from-an-older-target)
and the [recovery build](versioning.md#targets-and-identity) for that target. The captured compiled entry is checked again before
publication. Source admission also rejects every dependency header other than
2.41 from compilation, typed import, REPL loading/type queries and LSP
analysis. The syntax/import diagnostic is `target_dsl_unsupported` at the
unsupported module header; existing public old-entry retirement refusal keeps
its precedence and exit 2. No automatic header conversion or diagnostic-only
legacy compiler is available. Evaluated path
children obey the same entry boundary; retired flat/staged child execution
has no fallback.

`resume` (including `--force-restart` and `--repair`) and `invalidate` reject
historical workflow profiles with `workflow_execution_profile_retired`, exit
2, before locks or run-state mutation. `prompt run` in every generation or
scaffold mode and both `prompt import` branches reject with
`prompt_execution_retired`, exit 2, before scaffold/run/session writes or
effects. Native `prompt resume [--in-place]` remains an independent,
compiler-free continuation of an existing linked session.

A run recorded at target 2.35–2.40 is read-only. `report`, the dashboard and
the monitor read it, and `resume`, `invalidate`, `input answer`/`cancel` and
REPL attach refuse it with `run_target_retired`
([targets and identity](versioning.md#targets-and-identity)).
The matching tag is `v0.2.1` for 2.35–2.39 and the local
`archive/last-2.40-b014f8486` for 2.40. The recorded target also gates plan
acceptance, editor connections, steering, live answers, messages, forks
and other run mutations. Terminal, browser and monitor controls allow
inspection only, even when a question or a lead appears active. Permitted
`input get` and history reads remain available. A direct execution or
publication API cannot create or replace authority or a cached view for a
retired program.

The target-2.25 trial CLI/compile-and-run SDK, old `WorkflowExecutor` and flat
lowerer execution APIs, ES/research trial execution, generic workflow watchdog
execution and flat `explain`/IR views are selected for retirement; no replacement
port is selected. `explain` refuses with `workflow_explain_retired`, exit 2,
before source/build/export reads or writes; `compile --diagnostics-json`
remains available for current source validation. Parser/types, admitted closed compilation, REPL/LSP
inspection admit only source graphs at 2.41. Shared provider/read
services retain their current consumers. A stale old-target LSP snapshot must
not supply callables after floor refusal; static recovery is not legacy
analysis. Imported typed-program/bundle objects must obey the same source-target
floor rather than bypassing it through a Python or manifest door.
Current compiler/build calls expose no `lowering_route` selector; retained
artifact schema fields cannot select historical compilation. LSP evaluated
semantic qualification remains **OPEN_NOT_WAIVED**, independently of the floor.
Historical `input get` reads retained evidence without compiling source or
rewriting it. `report` and the dashboard read evaluated runs only and refuse a
run written by the retired runtime with `workflow_execution_profile_retired`
(see the [readers](#evaluated-readers)); the old readers are kept at the git
tag `archive/retired-run-readers-2026-11-11`. Original run data is preserved. Recovery
requires the exact complete release/environment qualified for the particular
family; preserved source or a package pin alone is no universal recovery
guarantee ([retirement policy](../docs/design/workflow_lisp_executor_retirement.md#7-recovery-policy-and-one-deletion-gate)).

## Provider access migration

**Warning phase.** Ordinary evaluated provider dispatch gives the provider
host access and prints a `[provider_host_access]` notice to stderr before first
launch of each template in the invocation, including under `--quiet`. The
notice also covers agent turns, observers, session forks and interactive turns.
For an interactive `agy` turn, it precedes the provider CLI's version probe.
`run`, `resume`, `py run`, REPL `:run`, `plan`, `apply`, reviews, run forks and
tuning use the same dispatch warning. Review and fork children emit it before
launch and their parent relays it as it reads the child's stderr. Tuning prints
`[tune_provider_host_access]` with potential templates before starting a trial
or confirmation and keeps the child's dispatch warnings in its merged log.
Replay and inspection that launch no provider emit no warning. Ordinary shell
commands retain host access. `run --dry-run` and
`py run --dry-run` list potential provider templates in the checked entry and
describe ordinary command access on a separate stderr line, without launching
effects. A provider launched inside an ordinary command is outside this
warning, as are trusted Python authoring imports and native `prompt resume`.
The [threat model](security.md#provider-access-threat-model) explains what
providers can read and change. The environment-manifest command prepares
evidence for isolated launches.

**Designed enforcement.** The proposed 0.6.0 release enforces the following
rules even if no live provider has qualified. [Versioning](versioning.md#targets-and-identity)
still governs which runs can resume.

| Request at enforcement | Operator decision |
| --- | --- |
| New provider run, no flag | Require the machine policy or the user's default isolation policy. If neither exists, refuse before any effect and explain both options. |
| `--provider-isolation-policy PATH` | Require a valid external policy and a qualified isolated profile. |
| `--allow-unrestricted-providers` | Permit host dispatch within this invocation only. Keep the warning and record the mode. |
| Isolated resume | Reopen the recorded inputs and revalidate the [isolated run](providers.md#provider-access-decision) before replay. Refuse changed or missing evidence and host requests. |
| Host or legacy provider resume | A validated completed replay needs no consent and preserves saved run state. Continuing requires fresh host consent before any new effect, journal repair or plan acceptance. |
| Inspection or command-only execution | Read-only inspection needs no consent. Ordinary commands retain host permissions, even when they invoke tools themselves. An explicit isolation request rejects commands. |

**Consent.** Accept access options only at the trusted outer `run` or
`resume` entry. Refuse abbreviations, repetitions and conflicts. Scope
host consent in memory to that run and its checked program, including
retries within this invocation. Repeating a previously invalidated host
effect needs fresh consent.

Never insert the flag into saved recipes, executable logs or recovery
suggestions. A workflow, provider alias, local config, dashboard request or
`--accept-changes` token cannot grant access. Refuse indirect provider
dispatch until separately qualified, including automatic resume in a new
process. Trusted Python imports and native `prompt resume` remain outside
the evaluated boundary.

**Lookup.** For provider execution check the administrator-controlled
`/etc/orchestrator/provider-isolation.json` first, including on resume and
before each dispatch. If present it is mandatory and forbids host provider
dispatch or any other policy. Otherwise an explicit option wins even over a broken
unused user default. For a new provider run with neither option, look up
`.config/orchestrator/provider-isolation.json` under the effective user's
account database home. Ignore inherited home and config variables.
Only confirmed absence permits skipping the machine policy. Refuse any
invalid selected configuration.

An isolated resume uses the recorded canonical absolute policy path, never
a newly discovered default. A supplied policy must match it.

Access preflight refusals exit 2, identify the unmet condition and leave
saved runs unchanged. Completed replay and access checks still require
the [execution locks](#workspace-execution-ownership) in
[preflight order](#resume-preflight-precedence). Their reserved files
must be writable. The workspace owner ID may change and a missing
`run.lock` may be created. Neither operation changes the run's authority,
journal, attempts or views.

`run --dry-run` checks the same rules, reports the
mode or refusal and identifies host commands separately without dispatch
or saved consent. Isolation closes input by default and rejects `--chat`,
including on dry runs.

<a id="python-authoring"></a>

## Python authoring frontend

`orchestrator py build <workflow.py>`, `orchestrator py check <workflow.py>`
and `orchestrator py run <workflow.py>` generate ordinary Workflow Lisp source
and use its existing compiler and evaluated runtime. Ordinary `run` continues
to require `.orc`; authored YAML and retired execution profiles remain refused.
The [Python frontend design](../docs/design/python_workflow_frontend.md) owns
typed declaration, tracing and generation rules; the
[authoring guide](../docs/python_workflow_drafting_guide.md) provides a local
command-only recipe.

All three commands accept `--entry-workflow`, repeatable `--source-root`,
`--provider-externs-file`, `--prompt-externs-file`,
`--command-boundaries-file`, `--imported-workflow-bundles-file`, and `--frozen`.
An explicit entry selects an exported workflow; a single exported workflow may
be selected implicitly. An absent manifest flag takes the file beside the
source, as for `run` (frontend flags, below); no other binding is implicit. The generated
target is 2.41. A module's `TARGET` defaults to it, and any other value refuses
at the generated header (`target_dsl_unsupported`).
Python source cannot widen admission or qualification.
For native `ask`, `HostReply[A]` and `host_input`,
settlement uses the [host-input commands](#evaluated-host-input-target-240)
and ordinary resume. There is no `py resume`.

Build/check print JSON containing the retained generated `source_path`,
`source_root`, `source_map_path`, `snapshot_path`, selected `entry_workflow`,
`build_key`, `program_digest` and closed-program artifact path. They do not
execute runtime effects or create a workflow run. Successful build and run
may update the entry's pin after compilation; check never updates it.
Frozen mode requires a prior pin and refuses changed captured sources or
configuration without replacing it. Failed generation/compilation cannot
replace a successful pin or overwrite a retained snapshot.

Python import and tracing execute trusted local code with the caller's
permissions, including in check/frozen mode. Runtime-effect suppression does
not suppress build-time Python IO; this is neither a sandbox nor a hermetic
dependency lock. Generated snapshots retain captured source and binding inputs;
runtime command closures and workspace inputs retain existing freshness rules.

`py run` accepts ordinary run inputs/options and forwards the retained `.orc`
entry, ordered roots and manifests to `run_workflow`. The ordinary workspace
lock, input/result validation, output contract and exit 0/1/2 semantics apply.
Authoring, compilation and frozen refusal exit 2. Saved run recipes refer to
retained generated source. Ordinary `resume <run_id>` does not import Python;
existing checked-program drift and memo-reuse contracts remain authoritative.
The API selects a source file with `build(source_file, entry_workflow=...,
workspace_root=..., ...)`, and exposes `check`, `run` and `PythonBuildResult`.
`build`, `check` and `run` take the manifests as the keywords
`provider_externs_file`, `prompt_externs_file`, `command_boundaries_file` and
`imported_workflow_bundles_file`; when one of the first three is absent, the
`providers.json`, `prompts.json` or `commands.json` beside the source is used,
as the commands do. An explicit keyword wins, nothing is printed, and `run()`
does not read `inputs.json`.
Immutable snapshots live beneath `.orchestrate/python/`. Original Python
locations in `source-map.json` supplement generated `.orc` diagnostics; runtime
reports and request/effect identity retain ordinary evaluated attribution.

## Workspace execution ownership

Only one admitted evaluated run may execute in a workspace at a time.
`run` and `resume` acquire a workspace lock before execution-state mutation.
Retired-target/profile refusals above precede locks. A competing invocation is
refused with `workspace_run_already_active`, naming the active run, and exits
2. Exit 2 means refusal before execution or a compile/validation error; read
the diagnostic code to distinguish them. Exit 1 is a workflow that ran and
failed. Changing `--state-dir` does not bypass this rule. Nested workflow
calls belong to their root run; run-reference children own separate clone
workspaces. `prompt resume` (including a provider launched with `--in-place`),
`input get`, `report` and `dashboard` take no workspace execution lock.
`input answer`/`cancel` take only the run writer lock and never continue execution.
`invalidate` takes only the admitted run's writer lock
([Evaluated execution](#evaluated-execution-target-235)).

The workspace is the physical current directory: a path that reaches it through
a symbolic link names the same workspace. The lock is an exclusive `flock` on
`.orchestrate/workspace.lock`, which records the owner's run ID as metadata. A
starter holds `.orchestrate/workspace.guard` while it takes the lock and
records its ID, so a refusal names the current owner. A starter waits at most
5 seconds for the guard; if another starter still holds it, the request is
refused with `workspace_run_already_active` and a message that the guard is
held. Exclusion assumes a local filesystem. On NFS, `flock` is emulated with
byte-range locks on the server, and with `local_lock=flock` or
`local_lock=all` it excludes only processes on one host.

The operating system releases ownership when execution returns (including
failure or suspension) or the process dies. Retained lock metadata is not
authority: a dead process's lock file does not prevent a later run. Lock files
are not removed on release. `--dry-run` neither acquires nor requires this
lock. Existing per-run writer locks still coordinate mutation of a run;
read-only reporting remains available. When another process holds a run's
writer lock, `run` and `resume` refuse with `run_already_active` and exit 2, as
for `workspace_run_already_active`. Concurrent execution requires separate
workspaces. Result bundle paths and persisted result identities are unchanged.

An admitted `run` or `resume` started from inside an active run (by one of its
command steps or providers) in that run's workspace is a competing invocation
and is refused the same way; only nested workflow calls belong to the root run.
Execution in separate workspaces must still satisfy the admission boundary;
this locking rule does not retain workflow supervision or watchdog execution.

- Commands
  - `orchestrate run <workflow.orc> [--context k=v ...] [--context-file path] [--input name=value ...] [--input-file path] [--clean-processed] [--archive-processed <dst>]`
    - `--dry-run` builds and binds an admitted evaluated entry without executing
      effects; retired targets refuse before publication.
    - `--editable` pins the checked Lisp source graph for this run, independently
      of `--join`. The run retains entry, imported module, standard library
      and typed producer sources. An unpinnable source refuses before dispatch.
      A dry run publishes no source revision.
    - `--join` starts the executor in a separate session and attaches a
      [navigator](#launching-and-joining-a-run).
  - `orchestrate resume <run_id>`
    - The evaluated memo/profile recovery and preflight contract below applies.
      Retired profiles, and runs recorded at target 2.35–2.40
      (`run_target_retired`), refuse before locks, source rebuild or mutation; historical
      session/supervision/peer/phased/adjudicated recovery is not admitted.
  - `orchestrate input get <run_id> [--state-dir <runs-root>]`
    - Prints the current root host-request record. It does not resume or
      mutate execution.
  - `orchestrate input answer <run_id> <request_id> --value <JSON> --by <principal> [--attestation <string>] [--accept-changed-evidence] [--state-dir <runs-root>]`
    - Settles an evaluated target-2.41 request; see [host input](#evaluated-host-input-target-240). `--text` is retired.
  - `orchestrate input cancel <run_id> <request_id> --by <principal> [--attestation <string>] [--accept-changed-evidence] [--state-dir <runs-root>]`
    - Records a typed cancellation without continuing the workflow. Historical
      profile answer/cancel still refuses `workflow_execution_profile_retired`
      before locks/writes. [Historical state](state.md#durable-host-input-state-and-recovery)
      remains unchanged. `input get` prints the pending evaluated request or
      retained historical request as JSON (exit 0); absent/invalid request exits 2.
  - `orchestrator join RUN [--state-dir DIR] [--select KEY]`
    - Inspect an existing run or interact with an exact managed occurrence from a terminal.
      See [the navigator](#joining-an-existing-run).
  - `orchestrator message <run_id> <text> [--step <identity>] [--by <name>] [--state-dir <runs-root>]`
    - Sends `<text>` to the live attempt of an ordinary call launched with its input open (`run` or `resume` without `--no-chat`)
      ([design](../docs/design/dashboard_chat.md#operator-messages) O1 to O3): it creates one message file in
      the attempt's `messages/` ([state](state.md#attempt-directories)), and the run's own process writes the
      text to the call's input as one user message and records the outcome. Without `--step` it addresses the
      only row in flight whose attempt has `messages/` and no `messages/closed`. `--by` is the sender's name
      recorded with the message and shown in the readable stream (default: the login name); it is attribution,
      not proof. The text is UTF-8 without NUL, at most 8,000 bytes; the name at most 200 bytes; an attempt
      takes at most 100 messages. The command takes no lock; whoever may write in the run directory may send.
    - It waits up to 10 seconds for the outcome and prints one line on stdout,
      `message NNNN to <identity> (attempt K): <state>`: `offered` (the run wrote it to the call's input;
      nothing says it was read), `offer_failed (<reason>)` with the reason `input_closed`, `stream_unreadable`,
      `write_failed` or `call_ended`, or `recorded (the run has not answered yet)`. It exits 0 for `offered`
      and 1 otherwise.
    - A known limit: the command checks `messages/closed` before it creates the file, so a message created
      after the run's last look at the directory gets no outcome. The command prints `recorded` and exits 1,
      and readers (`report`, the Chat tab) show it as `offer_failed (call_ended)` once the attempt has ended.
      Such a message is never shown as `offered`, and no message is delivered more than once.
    - A refusal writes nothing, prints one stderr line `message: [<code>] <detail>` and exits 1:
      `unknown_run`; `call_not_running` (the run's writer does not hold the run lock, or the step is not in
      flight); `unknown_step`; `no_open_input` (the step's attempt has no `messages/`, or one the command cannot
      open, such as one whose mode was changed); `input_closed` (its
      `messages/closed` exists); `no_call_accepts_messages` and `several_calls_accept_messages` (which names
      every such step) without `--step`; `message_invalid` (a text or name over its limit, not UTF-8 or
      holding NUL); `too_many_messages`.
  - `orchestrate report [--run-id <id>] [--runs-root <dir>] [--format md|json] [--output <path>] [--price-table <path>]`
    - Reads evaluated runs only (see the [readers](#evaluated-readers)). Without
      `--run-id` it reports the evaluated run with the greatest directory name;
      retired runs are skipped.
    - Usage: each provider-class step (`provider`, `provider_phased`,
      `agent_turn`, `run_ref`) carries `usage` and the run `run.usage`, summed
      from every attempt's `usage.json` and priced at the ordinary rates of the
      packaged price table, or of the table at `--price-table`; the shape and
      the `unknown` and partial rules are in
      [observability](observability.md#report-usage). A `--price-table` file
      that cannot be read or is not a valid table exits 2 with one stderr line
      `Error: price_table_invalid: <path>: <reason>`, before the run is read.
    - Operator messages: a provider-class step whose attempts have message files carries their counts, and the
      run their totals ([observability](observability.md#operator-messages)).
    - A run directory with a `state.json` entry and no evaluated authority
      (`run.json`, `closed_program.json`, `memo.jsonl`) was written by the
      retired runtime: `report` exits 2 with one stderr line
      `Error: workflow_execution_profile_retired: run <id> was written by the
      retired runtime; ...` that names the tag holding the old readers, prints
      nothing on stdout, and reads nothing of the run beyond the view-hint
      check. A missing run exits 1 with `Error: run not found`.
  - `orchestrate prompt run (--prompt TEXT | --prompt-file PATH) --provider (omp|omp_no_tools|omp_conf|omp_unrestricted_workspace) [--conf PATH] [--model MODEL] [--returns JSON | --output TEXT]`
    - Retired in every default/exact/inferred contract mode: exits 2 with
      `prompt_execution_retired` before reading inputs, inference or writes.
  - `orchestrate prompt run --scaffold PATH`
    - Same refusal before scaffold verification, reservation or execution.
  - `orchestrate prompt resume ID [--in-place]`
    - This foreground command requires fd 0, 1, and 2 to be TTYs before lock
      acquisition or child launch. The default is one full-id fork into a new
      session; `--in-place` resumes the linked primary session. It accepts only
      one exact linked primary OMP journal, holds one per-session lock through
      preflight, child, validation, and one no-replace continuation append, and
      exits 0 on success, 1 on any failed post-start outcome, and 2 on
      grammar errors. The continuation record retains the observed child exit
      code; every post-start outcome publishes exactly one closed record.
  - `orchestrate prompt import ID --provider NAME [--conf PATH] [--model MODEL] [--returns JSON | --output TEXT] [--reuse-run-contract]`
    - Both ordinary import and `--reuse-run-contract` are retired with
      `prompt_execution_retired`, exit 2, before journal/scaffold reads or writes.
  - `orchestrate provider-isolation-environment-manifest --root <absolute-source> --provider-prefix <absolute-prefix> --output <absolute-manifest>`
    - Prospectively validates and canonicalizes one provider rootfs, including
      the runtime-reserved launch shim row, without mutating the source or
      creating a runtime snapshot.
    - Prints the canonical `sha256:<hex>` environment digest and atomically
      publishes the canonical manifest as a new single-link `0600` file.
    - The output parent must already be a real controller-owned, xattr-free
      `0700` directory reached through a trusted ancestor chain. The output
      must not exist, alias the source, overlap the source authority in either
      containment direction, or reuse the basename of any scanned source
      entry.
    - This controller-only authoring command proves the fixed packaged
      shim/interpreter bootstrap closure. It does not launch a provider and
      does not by itself make provider-phase isolation available.
  - `orchestrate dashboard --workspace <root> [--workspace <root> ...] [--host 127.0.0.1] [--port <port>] [--terminal] [--write]`
    - Serves a local dashboard for explicit workspace roots, read-only unless started with `--write`.
    - The dashboard scans `<workspace>/.orchestrate/runs/*/` at request time and keys runs by `(resolved workspace root, run directory name)`. A directory with evaluated authority is rendered from its checked view (see the [readers](#evaluated-readers)); a directory with only a `state.json` entry is a retired run, listed with status `retired` and the `workflow_execution_profile_retired` line, its state never read; a run directory that resolves outside the workspace is listed as `unreadable`; other directories are not listed.
    - The default bind host is `127.0.0.1`; binding to another host is an explicit operator choice.
    - Every request must carry a `Host` header naming `127.0.0.1`, `localhost`, `[::1]` or the bound host, with the bound port (the port may be omitted only on port 80); any other or missing `Host` gets 421 before any route work, so a DNS-rebinding page cannot read the dashboard. With `--host 0.0.0.0` only the loopback names pass, so a LAN client gets 421; to serve a LAN, bind that interface's address.
    - Routes: `/runs`, `/runs/<workspace_id>/<run_dir>` (run page), `.../steps/<identity>` (effect page), `.../state` (derived-view preview) and `.../files/<workspace|run>/<path>` (route-scoped previews, `?raw=1` download); under `--write` also `.../chat/stream?step=<identity>` (the Chat tab's frame) and `POST .../chat/messages` (the message form), below. The summary, live-summary and tmux routes are removed and return 404. Every route below a retired run's page returns 404 with the refusal line.
    - Dashboard routes must not execute `resume`, `report`, tmux, provider CLIs, shell commands, or child processes. Copyable commands are rendered as inert text only; the one exception is the browser terminal's link on the Chat tab (below), a plain anchor to another program's port.
    - Without `--write` every route answers GET only (another method gets the server's own 501, and no route writes), and no response carries the headers or the credential below. With `--write` ([design](../docs/design/dashboard_chat.md#level-2-the-message-box) B1 to B4, S1 to S9):
      - It refuses with the reason on standard error and exit status 2, before it serves or prints anything on standard output, when the address it bound is not a loopback address (the check is on the bound address: `--host localhost` and `--host 127.0.0.2` are served). Remote use is an SSH port forward that keeps the port number, since `Host` and `Origin` name the bound port.
      - At startup it draws a secret (256 random bits, URL-safe base64), keeps it in memory only, and prints under its address, once each, `Dashboard user: orc` and `Dashboard secret: <secret>`. Every GET and POST, on every route, must carry the user `orc` and the secret as HTTP Basic credentials, compared in constant time (another method gets the server's own 501 and reaches no route); any other request gets 401 with `WWW-Authenticate: Basic realm="orc dashboard"`, so the browser asks for them. The `Host` check above runs first. The secret is in no page, no log line, no argument and no file. With `--terminal` too, the terminal keeps its own user and password, and each program takes only its own.
      - Every response, the server's own error responses included, carries `Referrer-Policy: same-origin`, `Cache-Control: no-store` and `Cross-Origin-Resource-Policy: same-origin`. The server's own error pages (400, 414, 501 and the like) also carry the dashboard's content policy and `X-Content-Type-Options: nosniff`, and every answer has a status line and headers: a request line without an HTTP version, which the standard library would answer as HTTP/0.9, gets 400. Without `--write` those error pages are as the standard library makes them. The run page's content policy adds `frame-src 'self'` and `form-action 'self'`; `chat/stream` sends `frame-ancestors 'self'` in place of `'none'`; every other page keeps the policy it has without `--write`, and every page keeps `script-src 'none'`.
      - `POST /runs/<workspace_id>/<run_dir>/chat/messages`, with no query, is the one write; a POST to any other route gets 405. Each of these checks, in order, refuses with 403 and writes nothing: exactly one `Origin` header, `http://` and a loopback name (`127.0.0.1`, `localhost`, `[::1]`) or the bound host with the bound port (a missing or `null` `Origin` is refused); a `Sec-Fetch-Site` header that, when present, is `same-origin` or `none`; `Content-Type: application/x-www-form-urlencoded`, exactly one `Content-Length` of at most 32,768 bytes (form encoding can triple each byte of a message's 8,000) and no `Transfer-Encoding` (the body is read only then); an ASCII body that holds exactly the fields `step`, `attempt`, `token` and `text`, once each, their values UTF-8; and a `token` equal to the HMAC-SHA256, under the secret, of the route, the workspace id, the run directory, the step identity and the attempt. Then the run and the step are looked up among the run's rows (404 for either unknown), and the text goes to the step's attempt the form named through the function behind `orchestrator message`, with `via: "dashboard"` and `by` the dashboard's login; nothing from the request becomes an argument, a path or an environment variable. The answer is `303` to the Chat tab of that step; when nothing was written it adds `&refused=<code>`: `call_ended` when the named attempt is not the row's latest, the row is not in flight or the run is not live (a message never goes to another attempt), `no_open_input`, or the sender's refusal (`input_closed`, `message_invalid`, `too_many_messages`). A message file that cannot be created gets 500.
      - `GET .../chat/stream?step=<identity>` is the page of the Chat tab's frame: the operator messages of the row's attempts with their states, as the Chat tab lists them, then the row's readable stream as the Activity tab reads it (its last 60 lines) in a box laid out as a reversed column that scrolls (`display:flex; flex-direction:column-reverse; overflow-y:auto`), which a browser keeps anchored at its end, so the newest line is in view without a fragment or a script. While the row is in flight it carries `<meta http-equiv="refresh" content="3; url=...">` to the same route with `&size=<the stream's size in bytes>&n=<0 or 1, alternating with each load>` and no fragment, so the address differs from the frame's current one in its query even when the stream did not grow and the browser fetches it again; once the row has ended it carries none and ends with a line that the call has ended (its `data-ended` attribute, `call`) and a link to the Chat tab with `target="_top"`, which reloads the page that holds the frame. A row the run does not have, and any other `chat/` route, get 404.
      - Each request's socket reads and writes wait at most 30 seconds, with and without `--write`: a request that never finishes is closed and logged, and holds no thread. The request log on standard error escapes control characters, as the standard library's own log does, with and without `--write`.
    - Without `--terminal` the `dashboard` command starts no process either. With `--terminal` ([design](../docs/design/dashboard_chat.md#level-3-a-terminal-in-the-browser) X1 to X10) it starts one `ttyd` at startup, before it serves, and ends it when it exits; a request to the terminal's port, which is not a dashboard route, can start tmux and, after the operator's answer, the provider CLI command the Chat tab displays, or attach a read-write tmux client to the pane of a live interactive task turn, which holds that call's turn while it is attached. The dashboard's own routes are unchanged: GET only and read-only without `--write`, and no script.
      - It refuses with the reason on standard error and exit status 2, before it serves, when the address the dashboard bound is not a loopback address, when `ttyd` or `tmux` is not on `PATH` (the message names the missing one), or when `ttyd` has not started within 5 seconds (it counts as started when a GET of its base path answers 401 with `realm="ttyd"` and the process is alive).
      - `ttyd` runs with `-d 1 -i lo -p <port> -b /<path> -c orc:<password> -O -a -W -t disableLeaveAlert=true -t disableReconnect=true -t titleFixed=<title>`, then the dashboard's interpreter with `-P -m orchestrator.dashboard.terminal` and the resolved workspace roots as one JSON list. The port is a free loopback port; the password (256 random bits, URL-safe base64) and the path (32 hexadecimal digits) are new at every launch. Its environment is the dashboard's without `ORCHESTRATOR_OUTPUT_BUNDLE_PATH`, `CLAUDECODE`, `CLAUDE_PID`, `CLAUDE_EFFORT` and every variable whose name starts with `CLAUDE_CODE_`, with `PYTHONPATH` set to the parent directory of the dashboard's `orchestrator` package; its standard error is the dashboard's. It is started from the main thread with the parent-death signal, so it ends with the dashboard however the dashboard ends.
      - At startup, under the dashboard's address, standard output carries once each: `Terminal listening on http://127.0.0.1:<port>/`, `Terminal user: orc`, `Terminal password: <password>`, and a sentence that every account on the machine can read the password and path in the process list. The path is printed nowhere: it is in the terminal links only. On a normal exit and on Ctrl-C the dashboard ends `ttyd` and prints the commands that list and end the sessions: `tmux -L orc-chat ls`, `tmux -L orc-chat kill-session -t =<name>`, `tmux -L orc-chat kill-server`. There is no signal handler.
      - The terminal's wrapper, `python -P -m orchestrator.dashboard.terminal <roots> <workspace id> <run directory> <step digest>`, parses no options and takes exactly three request values, each matching `[A-Za-z0-9._-]{1,128}`, the digest 32 lowercase hexadecimal digits (the first 32 of the SHA-256 of the step identity); its input must be a terminal. It finds the run among the roots as the dashboard does, the row by its digest, and takes the row's command from the Chat tab's own function, under two reasons only: `interactive` when the function gives the row its attach lines (the attach, below), and `call_ended`; for `call_ended` the call's recorded launch directory (the directory the Chat tab displays, which may lie outside the workspace root when the call's `:workspace` names one) must be an absolute path that resolves to itself, with no component a symlink, a directory, and must not end in `;` (tmux reads a trailing `;` as the end of a command). When it lies outside the run's workspace root the question says so on its directory line: `in <directory> (outside the run's workspace)`. A refusal prints one line `orc-chat: refused: <code>` (`arguments`, `not_a_terminal`, `unknown_run`, `unknown_step`, `launch_directory`, `no_tmux` when no absolute entry of `PATH` holds `tmux`, `no_terminal` for an `interactive` row without its attach lines or whose reservation's `tmux.sock` is not a socket, the row's reason code, or `call_live` for a live call that accepts messages) and exits 2. For an `interactive` row with its attach lines it checks that the reservation's `tmux.sock` is a socket, discards pending input and replaces itself with the type line, `tmux -S /tmp/<namespace>/tmux.sock attach -t <namespace>:provider-interactive`, word for word with `tmux` resolved to an absolute path among the absolute entries of `PATH`: it asks nothing, enters no directory, starts no session, has removed its `PYTHONPATH` and leaves `TMUX` as it is. Its client is read-write, so it holds the call's turn until it detaches or is hung up ([providers](providers.md#interactive-task-turns-run---chat)). The rest of this paragraph is the ended row's. When the tmux server `orc-chat` has no session of the row's name it discards pending input, prints the command, its directory and what it means, and reads one line: only `y` goes on (a declined question exits 1 and starts nothing). It resolves `tmux` to an absolute path among the absolute entries of `PATH` (an empty or relative entry is skipped) before it enters the launch directory, so a `tmux` in that directory or in the dashboard's working directory is never run; it enters the directory and refuses with `launch_directory` unless the directory it entered is the one it checked (one swapped for a symlink after the check is refused). It has removed its `PYTHONPATH`, and replaces itself with `tmux -L orc-chat new-session -A -s <name> -- env -u ORCHESTRATOR_OUTPUT_BUNDLE_PATH -u <variable> ... sh -c 'cd -P -- "$1" && [ "$(pwd -P)" = "$1" ] || { printf "\n[the launch directory changed; nothing was started; press Enter to close] "; read -r _; exit 2; }; shift; "$@" || { s=$?; printf "\n[exited with status %s; press Enter to close] " "$s"; read -r _; }' sh <directory> <command>`: the launch directory and the command's words are arguments of the fixed script, never joined into a string. The pane enters the directory and checks that it is still that directory (`pwd -P` equals it) before anything starts, since tmux enters it again by path when it starts the pane; when it is not, the pane prints `[the launch directory changed; nothing was started; press Enter to close]`, starts nothing, and ends at Enter. A CLI that exits 0 ends its session; one that exits with another status (127 when it cannot be started) leaves its screen and `[exited with status N; press Enter to close]` until Enter, and the session then ends. The `-u` names are the result locator and a fixed list of the known variables of a Claude Code session (`CLAUDECODE`, `CLAUDE_PID`, `CLAUDE_EFFORT` and the known `CLAUDE_CODE_*` names). No tmux option is set. The session name is `orc-chat-` and 16 hexadecimal digits of the SHA-256 of a JSON array of the resolved workspace root, the run directory name, the step identity and the session id.
  - `orchestrator monitor --config <path> [--once] [--dry-run] [--dry-run-mark-sent] [--ledger <path>]`
    - Monitors explicit workspace roots from the config file and sends email notifications for completed, failed, crashed, or stalled workflow runs.
    - `--once` performs one scan and exits; without it, the monitor polls until interrupted.
    - `--dry-run` renders notifications without SMTP delivery and does not mark them sent by default.
    - `--dry-run-mark-sent` may be used only with `--dry-run`; it updates the ledger after rendering so duplicate suppression can be rehearsed.
    - `--ledger` overrides the default notification ledger path.
    - Exit code `0` means the scan completed and eligible notifications were handled; `1` means config, scan, or delivery failed; `130` means polling was interrupted.
  - Optional/post-MVP: `orchestrate run-step <step_name> --workflow <workflow.orc>`, `orchestrate watch <workflow.orc>`

- Debugging and recovery flags
  - `--debug`, `--progress` (post-MVP), `--trace` (post-MVP), `--dry-run`; `--stream-output` is accepted and changes nothing (provider output streams by default; see [Evaluated execution](#evaluated-execution-target-235))
  - Historical flat observability flags (not read by evaluated execution): `--step-summaries`, `--summary-mode async|sync`, `--summary-provider <name>`, `--summary-timeout-sec <n>`, `--summary-max-input-chars <n>`, `--summary-profile basic|phase-performance`, `--live-agent-notes`, `--live-agent-note-provider <name>`, `--live-agent-note-interval-sec <n>`, `--live-agent-note-timeout-sec <n>`, `--live-agent-note-max-tail-chars <n>`
    - `--summary-profile phase-performance` enables advisory provider-step and phase-boundary summaries with performance judgments. It implies step summaries if `--step-summaries` was not otherwise provided.
    - `--live-agent-notes` enables advisory live notes from bounded tmux pane tails, using `claude_haiku_summary` by default. Provider-session transport may be used as a fallback when tmux pane capture is unavailable. It implies step summaries if `--step-summaries` was not otherwise provided.
  - `--force-restart`, `--repair`, `--backup-state`, `--state-dir <path>`
    (`--force-restart` is refused for evaluated runs; `--repair` and
    `--backup-state` have no evaluated recovery effect. Retired profiles refuse
    regardless of these flags; see [Evaluated execution](#evaluated-execution-target-235))
  - Error handling: `--on-error stop|continue|interactive` (interactive optional/post-MVP)
  - Retries: `--max-retries <n>` (default `0`), `--retry-delay <ms>` (default `30000`): a provider call whose launch failed is tried again inside the run (see Retry under [Evaluated execution](#evaluated-execution-target-235))

- Output control
  - `--quiet`, `--verbose`, `--json` (optional/post-MVP), `--log-level debug|info|warn|error`

- Planned environment defaults (not implemented)
  - `ORCHESTRATE_DEBUG=1`, `ORCHESTRATE_STATE_DIR=/tmp/runs`, `ORCHESTRATE_LOG_LEVEL=debug`, `ORCHESTRATE_KEEP_RUNS=30`
  - These reserved names currently have no CLI effect. Use `run --debug`,
    `run --log-level`, and `run`/`resume --state-dir` for supported controls.
    Automatic retention is not implemented; its deletion and precedence
    contract must be specified before `ORCHESTRATE_KEEP_RUNS` is activated.

- Safety
  - `--clean-processed` and `--archive-processed` are accepted and have no
    effect: evaluated execution neither cleans nor archives a processed
    directory.

## Commands and Examples

The program is `orchestrator`, the installed script; `python -m orchestrator`
runs the same program from a checkout or an environment without the script.
Help and usage name it `orchestrator`, and every command the CLI prints for
the user to run starts with `<launcher>`: `orchestrator` when the installed
script was invoked, or the running interpreter's path, quoted for the shell,
followed by `-m orchestrator` when the module was invoked (see
[the terminal lines](#evaluated-execution-target-235)). The spelling
`orchestrate` elsewhere in this contract names the same program. `--help`
lists the public commands (`run`, `py`, `compile`, `repl`, `resume`,
`invalidate`, `fork`, `tune`, `input`, `live`, `join`, `message`, `report`, `review`,
`dashboard`, `monitor`). The retired and
maintainer commands (`prompt`, `explain`,
`workflow-lisp-route-readiness`, `provider-materialization-submit`,
`provider-isolation-environment-manifest`) and the flags evaluated execution
does not read (see [Evaluated execution](#evaluated-execution-target-235))
are hidden from help and still accepted with their documented behavior. The
peer-group member commands `peer-ready`, `peer-send`, `peer-ack` and
`peer-finish` were removed on 2026-11-11 with their executor (git tag
`archive/dead-executors-2026-11-11`) and get argparse's `invalid choice`.

```bash
# Run an admitted evaluated entry (provider execution changes the workspace)
orchestrator run workflows/examples/plan_review_execute.orc \
  --provider-externs-file workflows/examples/inputs/plan_review_execute/providers.json \
  --input task="Describe the repository architecture"

# Resume failed/interrupted run
orchestrator resume <run_id>

# Render status report for latest run
orchestrator report --format md

# Referee one document with a panel of agents from different vendors (see Review panel)
orchestrator review paper.md

# Serve local dashboard for one or more explicit workspaces
orchestrator dashboard --workspace "$(pwd)" --host 127.0.0.1 --port 8765

# The same, with a browser terminal for an ended call's conversation or a live interactive pane (needs ttyd and tmux)
orchestrator dashboard --workspace "$(pwd)" --terminal

# The same, with the Chat tab's message form (loopback only; the browser asks for the printed secret)
orchestrator dashboard --workspace "$(pwd)" --write

# Monitor configured workspaces once without sending email
orchestrator monitor --config ~/.config/orchestrator/monitor.json --once --dry-run

# Build and bind the same source without executing providers
orchestrator run workflows/examples/plan_review_execute.orc \
  --provider-externs-file workflows/examples/inputs/plan_review_execute/providers.json \
  --input task="Describe the repository architecture" \
  --dry-run
```

### Workflow Lisp trials (target 2.25)

The `trial` command, its `run_trial_entry` SDK and the trial executor were removed on 2026-11-12;
`orchestrate trial` now exits 2 with `invalid choice`. The packages are kept at git tag
`archive/dead-executors-2026-11-11`; the last tree with the whole runtime is commit `08cdd59b`.
See the [salvage record](../docs/design/trial_and_adjudication_salvage.md). `report` and the
dashboard refuse a retained trial run with `workflow_execution_profile_retired`.

### Evaluated execution (target 2.35)

This contract applies to evaluated entries at the current target, 2.41, including the
bounded parallel map, bounded Agent Sessions and command-only confined
run-ref children, procedure authoring, bounded phased provider
delivery and serial typed host input. Procedure authoring itself changes no lifecycle or transport; the
[phased provider contract](providers.md#evaluated-phased-provider-delivery-target-239)
and [attempt-state contract](state.md#evaluated-phased-provider-attempts-target-239)
own the additive phased coordinator, memo commit/settlement and exact-attempt
recovery under the same profile. Use the [phased recipe](../docs/lisp_workflow_drafting_guide.md#authoring-phased-contract-delivery-target-239)
for deterministic public checks; paid-provider qualification remains unselected.
Neither extension changes confinement qualification. See the
[procedure guide](../docs/lisp_workflow_drafting_guide.md#procedure-contracts-at-target-239). The [confined-command recipe](../docs/lisp_workflow_drafting_guide.md#confined-workflow-children-target-238-command-only)
records host/image prerequisites; public confined providers remain closed. W3 changes
authoring, not command/provider IO or the public lifecycle; parallel map
is qualified through this command line with stand-in providers and commands,
and has run once with a real provider ([evaluated design §11](../docs/design/workflow_lisp_evaluated_execution.md#11-parallel-effects)). For Agent Sessions,
[PQ-1a](../docs/reports/2026-10-14-agent-sessions-pq1a-qualification.md) records
deterministic proofs and bounded adapter smokes; the real-provider comparison
(PQ-1c) priced the agent variant at 1.4 to 1.7 times the plain handoff on one four-turn
pattern and made no quality claim ([result](../experiments/pq1c/README.md#result)).
See [versioning](versioning.md#version-gating-summary) for qualification limits.

An entry whose `:target-dsl` is `2.41` selects the evaluated route: `run`
builds the checked closed program, binds inputs and evaluates it on a
memo-backed run (`result_persistence_profile: evaluated_execution.v1`, state
schema `3.0`); `resume` and `invalidate` operate on that run; readers render
its derived view. The run contract is owned by
[State](state.md#evaluated-execution-persistence-profile-target-235) and the
command/provider requests by
[Step IO](io.md#evaluated-command-and-provider-io-target-235); this section
owns the public commands, their flags, the resume precedence and the exit
codes. Availability: implemented; Phase 3 is complete and delivered
at `06130a53` ([closeout report](../docs/reports/2026-10-02-workflow-lisp-evaluated-execution-phase-3-closeout.md)). Owners: `orchestrator/cli/main.py`,
`orchestrator/cli/commands/{run,resume,evaluated,invalidate,compile,report}.py`.
Evidence: `tests/test_workflow_evaluated_cli.py`,
`tests/test_workflow_lisp_closed_program_compile_cli.py`,
`tests/test_workflow_evaluated_resume_replay_boundary.py`,
`tests/test_workflow_evaluated_invalidate.py`,
`tests/test_workflow_evaluated_invalidate_smoke.py` and
`tests/test_workflow_lisp_target_evaluated_execution.py`. Targets through
2.40 are subject to the [retirement boundary](#executable-support-boundary).

```text
orchestrator compile WORKFLOW [--entry-workflow NAME] [--source-root DIR ...]
  [--provider-externs-file JSON] [--prompt-externs-file JSON]
  [--imported-workflow-bundles-file JSON] [--command-boundaries-file JSON]
  [--diagnostics-json]
orchestrator run WORKFLOW [the same frontend flags] [--input NAME=VALUE ...]
  [--input-file JSON] [--state-dir DIR] [--run-ref-root DIR] [--dry-run] [--quiet]
  [--max-cost-usd USD] [--chat | --no-chat | --join] [--editable] [--snapshots DIR]
orchestrator resume RUN_ID [--state-dir DIR] [--run-ref-root DIR] [--accept-changes[=TOKEN]] [--quiet] [--max-cost-usd USD] [--snapshots DIR]
  [--chat | --no-chat]
orchestrator invalidate RUN_ID IDENTITY [--state-dir DIR]
orchestrator report [--run-id RUN_ID] [--runs-root DIR] [--format md|json] [--output PATH]
  [--price-table PATH]
orchestrator repl [WORKFLOW] [the same frontend flags] [--run-id RUN_ID] [--state-dir DIR]
```

- Frontend flags: when `--command-boundaries-file`, `--provider-externs-file`
  or `--prompt-externs-file` is absent, a file named `commands.json`,
  `providers.json` or `prompts.json` in the directory of the source file is
  used, and `using <file> beside <source>` is printed on stderr (not under
  `--quiet`). This applies to `run`, `compile`, `repl` and `py build`,
  `py check` and `py run`; an explicit flag wins. The chosen path is recorded
  in the resume recipe like an explicit flag; `resume` never looks for
  defaults. Likewise, for `run` and `py run`, a file named `inputs.json` beside
  the source is used as the input file only when the command line gives
  neither `--input-file` nor `--input`, with the same `using` line; it is
  recorded in the resume recipe as the input file. A launch that passes any
  input flag never reads it, and the Python function `orchestrator.py.run()`
  never reads it. The Python functions `build`, `check` and `run` apply the
  three manifest defaults, without the `using` line. `compile` and `run` print each compile warning on stderr as a
  rendered diagnostic (`run` not under `--quiet`, `--log-level error`, or
  any level above warnings); `compile` still exits `0` with its JSON on
  stdout, and `--diagnostics-json` output is unchanged.
- Entry selection: without `--entry-workflow`, a module that does not export
  exactly one workflow, or a file without `defmodule`, refuses with
  `entry_workflow_required` (exit `2`). The rendered diagnostic adds one line `note: workflows, in declaration order:
  <names>` naming the workflows `--entry-workflow` accepts (a module's
  exported workflows; when it exports none, as in a file without
  `defmodule`, every workflow of the file by its full name), at most 20,
  followed by `and <n> more` when there are more. A file without workflows
  has no note, and its first line says that the entry module has no
  workflow to select.
- `repl` loads and inspects module declarations/types, launches its entry through public `run`, attaches
  read-only to an evaluated run and evaluates pure expressions over captured
  bindings; see [REPL commands and diagnostics](#workflow-lisp-repl-targets-235-and-236).
- `compile` writes `.orchestrate/build/<build key>/closed_program.json` and
  `manifest.json` (`schema_version: closed-program-build/1`, with
  `build_key`, `program_digest`, `representation`, `target`, `entry_workflow`,
  `sites`, absolute `source_path` and `source_roots`, and `artifact_paths`).
  The manifest is build metadata, not run authority and not a resume recipe.
  The flat-route export flags (`--emit-executable-ir`, `--emit-core-ast`,
  `--emit-runtime-plan`, `--emit-semantic-ir`, `--emit-source-map`,
  `--emit-debug-yaml`) refuse with `workflow_lisp_cli_input_unsupported`.
- Extern targets. `run` checks, after it has built the program and bound
  its inputs and before it creates the run root or launches any provider or
  command, that every `asset_file` prompt and every provider template that a
  provider site of the program uses exists: the prompt file beside a source
  file of the program or of a program it imports (any one of them; a prompt
  that sits beside the wrong source passes here and fails when its call reads
  it, with `asset_file_read_failed`), the template among the built-in provider
  templates. Every provider site of the program counts, including one in a
  branch a given run would not take. This also checks each
  [native command's dispatch route](providers.md#native-provider-commands).
  `run --dry-run` checks the same. The check covers only manifest entries
  used by the program. `compile` checks the source and contracts. `resume`
  checks adapter availability and each new attempt's dispatch route.
  Each missing file or unknown template gives one
  diagnostic at its manifest, naming the externs bound to it:
  `[prompt_asset_missing] prompt extern <name>: asset file <path> does not
  exist beside any source file of the program; searched <directories>` (at most
  five, then `and <n> more`) or
  `[provider_template_unknown] provider extern <name>: <template> is not a
  provider template`; the command exits `2` and leaves no run root (the build
  directory is published, as for any launch refusal). A file prompt's content
  is read when its step runs and stays editable during a run. The provider
  resolves its installed commands at launch.
- `run` builds the same bundle (publishing the build directory), binds
  `--input` overrides over `--input-file` against the fresh program, takes the
  workspace lock, publishes the run authority under the run writer lock and
  evaluates. `--dry-run` builds (still publishing the build directory) and
  binds without a lock or a run root, checks the extern targets (above),
  prints one stderr line
  `checked <entry workflow>  <n> effect sites`, and exits `0`, `2` for a
  compile, binding, extern-target or text route error, or `1` for a missing `--input-file`. `--state-dir DIR` places
  the run at `DIR/RUN_ID` and records its relationship to the workspace as the
  header `result_root`; `--run-ref-root DIR`, or its default, is recorded as
  `run_ref_root`. Provider stdout and stderr are streamed to the process's
  own stdout and stderr while each provider runs, by default; `--quiet`
  suppresses that stream (for `run` and `resume`), and `--stream-output` is
  accepted without changing anything. Inside a parallel map each console line
  of a provider call (its stdout, its stderr, and for a call whose stdout is a
  transport stream the decoded assistant text and tool notices) is written
  whole as `<item> | <line>`, where `<item>` is the item label of the reader
  rows (`r[1]`; for nested maps each enclosing map's, outermost first,
  separated by a space): a partial line waits for its newline and the call's
  last partial line is ended by one. A serial call's console bytes carry no
  prefix. The attempt's `activity.txt` ([state](state.md#attempt-directories))
  is written whether or not the console is quiet. A `print` operator in the program
  writes its JSON line to the same stdout during the attempt's own evaluation;
  `--quiet` does not affect it, and readers never print. Streaming does not change the bytes
  captured in the attempt's `stdout.txt` and `stderr.txt`, nor the result
  delivery channel. The route does not read `--on-error`, `--step-summaries`,
  the `--summary-*` and `--live-agent-*` flags, `--clean-processed` or
  `--archive-processed`; `--backup-state` has no effect, and `--debug`,
  `--verbose` and `--log-level` affect logging only. Outside `--debug`, log
  lines carry no timestamp prefix. The run's workflow
  outputs are the terminal value, as `{"__result__": value}` for a non-object
  value.
- Ordinary result modes. Dry-run prints `[provider_result_mode] IDENTITY | MODE`
  on stderr for each ordinary provider and Agent site, with `text` or
  `checked`. Compile checks the declaration and options. Launch and dry-run
  check all compiled text routes, including untaken branches and all possible
  Agent origins. Each new dispatch rechecks its route. A candidate edit must
  pass launch preflight before a plan or acceptance. A mode-only change
  affects reuse even if both calls return identical strings.
  See [transport limits](providers.md#ordinary-text-delivery).
- Open input. Ordinary text always uses closed input. By default `run`, `py run`, `resume` and the REPL's `:run` launch each eligible ordinary call of
  `claude_unrestricted_workspace`, `agy` or `pi`, and the task launch of a `:delivery :two-turn` call bound to any of these,
  with its standard input kept open as a stream of messages, the prompt as the first input line, and close the
  input when the call's turn (`agy`: its last turn, one per line written; Pi: settlement after all accepted
  prompts are consumed) ends
  ([providers](providers.md#open-input-calls-run---chat)); such an attempt has `messages/`
  ([state](state.md#attempt-directories)). Every other call launches with its input closed. A
  [native command](providers.md#native-provider-commands) stays closed under every chat flag.
  [Managed calls](#managed-live-controls-target-240) use the authenticated writer for owner input.
  The three states for eligible checked calls, the
  same on `run`, `py run`, `resume` and the REPL's `:run`: with neither flag, the calls above open their input and
  every call runs headless; `--chat` given explicitly also lets a `:delivery :two-turn` call choose among three
  launch kinds for its task turn, and print one console line saying which, with a reason code: `interactive`
  (bound to `claude_unrestricted_workspace`, `codex_unrestricted_workspace`, `codex_gpt55_unrestricted_workspace`
  or the built-in `agy`, `pi`, `pi_metered` or `pi_plain`, the task turn runs in its CLI's own terminal in a private tmux server, which the line's
  command attaches to; [providers](providers.md#interactive-task-turns-run---chat)), else `open input` (the
  template opens its input) or `headless` (closed input, including Codex, `pi_metered`, `pi_plain` and an `agy` fork), each
  with the reason the call is not interactive, among them `interactive_task_one_word` for a task of one word on any
  of those templates, `interactive_no_timeout` for `agy` or Pi (no `:timeout-sec`), and for `agy`
  `interactive_store_unsupported`
  (its conversation index is missing, lacks a column the turn reads, or could not be read within about a second)
  and `interactive_fork_session` (a
  `:fork-session` call); a
  call that started interactive and whose client did not take the task (for `agy`, among others, a trust dialog
  shown although the launch directory is trusted for the session, refused at once) prints a second line for its
  fallback. An interactive `agy` turn
  that stalls writes a `[interactive_status_<cause>]` line to the console and to `activity.txt`, once each.
  Without `--chat` no such line is printed. `--no-chat` launches every call with its input closed and never
  interactive; an experiment launcher passes it so that its command lines launch what was calibrated. The choice
  belongs to the invocation: it is not stored, changes no digest and no committed value, and a run started under
  one of the three can be resumed under another. The `resume` lines the runtime prints and the dashboard shows carry
  no flag, so they resume with the default; a run launched with `--no-chat` that must stay closed is resumed with
  `--no-chat` given. The Python SDK `orchestrator.py.run()` goes through the same parser: it opens input by default
  and takes the keyword `chat` (`False` for closed input, `True` for interactive task turns). The calls of a
  run-reference child run launch with their input closed. `orchestrator message` requires a running
  call with an open mailbox. Pi's modes, checked native file and TUI limits are in
  [Pi transport and sessions](providers.md#pi-transport-and-sessions).
- Spend cap. `--max-cost-usd USD` (on `run`, `py run`, `resume` and the
  REPL's `:run`) must be a finite number, zero or more: the parser refuses
  any other value as a usage error (exit `2`). The Python SDK
  `orchestrator.py.run()` takes it as the keyword `max_cost_usd` and applies
  the same check before it builds, raising `ValueError` that names
  `max_cost_usd` and the value. The cap is a limit
  of this invocation only: it is not stored, and a later `resume` without it
  has none. Without the flag no usage is read.
  With it, before the `started` row of a provider, phased provider, agent-turn
  or run-reference effect (an agent turn: where a new attempt would be
  allocated, so a completed pending turn is still recovered), the run stops
  with `spend_cap_unmetered` when that call cannot be metered: its template
  reports no usage (`<name>_plain`, `gemini`, an OMP template or the plain command of a workflow-registered template, which declares no transport; bind the
  built-in name; an agent turn or a `:delivery :two-turn` call is judged by the template's session
  commands, which it launches), it is a
  phased provider step, it is a [Codex `/review`](providers.md#native-provider-commands)
  whose nested usage is unavailable, its model (the step's `:model` or the template
  default) has no complete rates in the packaged price table, or it is a run
  reference, whose child run is not capped. Otherwise the run sums the spend
  of its provider attempts
  ([providers, "Metered templates and usage"](providers.md#metered-templates-and-usage)):
  every attempt with a `usage.json` is counted, pending or not; an attempt
  without one is skipped only while it is pending and was not already pending
  when this invocation began (the invocation records that set once, at its
  start, and reads no clock). Any counted attempt whose usage is unknown,
  `complete: false` (a lower bound, e.g. a killed, timed-out or terminated
  turn; an upper bound, `reason: "includes_session_history"`, is counted
  instead: [launches with history](providers.md#launches-with-history)),
  unpriced or not a regular file, and any attempt without a
  `usage.json` that is not in flight (a call cut off by a kill: its own retry
  stops), stops the run with `spend_cap_unmetered`. Spend at or over the cap stops it with
  `spend_cap_reached`. The cap prices conservatively: an attempt's figure is
  the larger of the CLI's reported cost and the price at the model's highest
  listed tier (a long-context rate where the table has one), so it can stop
  earlier than the list price of short prompts would. Neither refusal writes
  a memo row: the run stops without a terminal and `resume` continues. In a
  parallel batch every item is checked before it starts, so no unmeterable
  item starts and a batch overshoots the cap by at most the metered calls
  already running; command effects and replayed commits are never stopped.
- Retry. `--max-retries N` and `--retry-delay MS` (on `run`, `py run` and
  `resume`) take an integer from `0` to `100` and from `0` to `86400000`
  (one day) respectively; the parser refuses any other value as a usage
  error (exit `2`) that names the flag and its range. The defaults are `0`,
  which turns retry off, and `30000`. The Python SDK's values are held to
  the same ranges. When an effect of class `provider`, including a
  [native command](providers.md#native-provider-commands), fails as
  `provider_exit_nonzero` or `provider_timeout`, the invocation waits and
  then starts the effect's next attempt itself, at most `N` times for one
  effect. The next attempt is made as `resume` makes it after a failed
  attempt: the next ordinal in a new attempt directory, a new `started` row,
  every check a first attempt passes before `started` made again, the input
  resolved again, and the `[effect_rerun]` line; no terminal row is written
  between the attempts, and one attempt stays one dispatch. The wait before
  retry `k` is `min(MS × 2^(k−1), max(MS, 600000))` milliseconds, with no
  randomness. Each attempt gets the call's whole `:timeout-sec`.
  During a wait the invocation retains
  the writer and workspace locks. The waiting branch makes no call.
  Other branches and an already dispatched review may continue. A retry
  has a new destination. A review of the previous attempt cannot send
  input to its replacement. See [managed Codex workers](providers.md#managed-codex-workers)
  for the proof required to classify a failed worker.
  The budget counts the retries this invocation started for an effect. A
  `resume` begins with the whole budget whatever the journal holds, and a run
  stopped under one value can be resumed under another. When the budget is
  used up, or the failure is not one that is retried, the run stops as it
  does without the flags: the failed terminal carries the last attempt's
  code and message, the exit code is `1` and the `resume` line is printed
  once. The policy belongs to the invocation: it is not stored, it changes no
  program digest, effect identity or input part, and the `resume` line the
  runtime prints carries neither flag. The Python SDK
  `orchestrator.py.run()` takes them as the keywords `max_retries` and
  `retry_delay`; a value of zero or less there is no retry, and no wait. A
  run-reference child run is evaluated without retry. What is retried and
  what never is: [providers](providers.md#retry-inside-a-run); among the
  failures never retried are a missing or invalid result, every refusal
  before `started`, a call that must not repeat, an attempt a person took
  part in and, under `--max-cost-usd`, an attempt the cap's check would
  refuse to follow. Command steps are never retried.
- Terminal lines of `run` and `resume`. The command-line `run`, `resume` and
  `py run`, and the REPL's `:run`, print them; the Python SDK
  `orchestrator.py.run()` prints none and leaves the caller's streams
  untouched. Each line is a view of a memo row as it is appended (or of the
  outcome), never authority; columns are separated by two spaces:

  ```text
  run     <run id>  <run root>
  stopped <run id>  <how>  <when>  <n> committed steps  <time> of step time
          <whether the program changed since>
          cd <workspace> && <launcher> resume <run id> [--state-dir DIR]
  start   <identity>  attempt <n>
  commit  <identity>  attempt <n>
  failed  <identity>  attempt <n>  [<code>]
          stderr: <path>
          | <last ten lines of that file>
  retry   <identity>  attempt <n+1> in <duration>
  waiting <identity>  cd <workspace> && <launcher> input get <run id> [--state-dir DIR]
  resume  cd <workspace> && <launcher> resume <run id> [--state-dir DIR]
  ended   <outcome>  <elapsed>  <run root>
  ```

  `<launcher>` is `orchestrator`, or `<interpreter> -m orchestrator` when
  the program was started as a module, where `<interpreter>` is the path of
  the running Python interpreter, quoted for the shell (`python` when that
  path is unknown). `<workspace>` is the run's workspace (the directory the
  command ran in), absolute and quoted for the shell, so the `resume` and
  `waiting` commands run from any directory. All of these lines go to stderr. The
  `run` line comes first, once the run root exists; `resume` prints it before
  its first new effect row or failure, so a preflight refusal's `[code]` line
  stays first. The `stopped` notice follows the `run` line of `run` and `py
  run` (and the REPL's `:run`), before the first effect, when the runs root
  holds an earlier run of the same workflow (the same header
  `workflow_file` and requested `entry_workflow`; a header without
  `resume_request` is not one) that stopped without completing and committed
  at least one step. Of the newest ten such runs by `started_at`, it names
  the newest that is `failed` or `interrupted` (no terminal and no live
  writer) with at least one active commit, however long ago it stopped; a
  `completed` run among them ends the search, so a run before it is not
  named. At most one run is named. `<how>` is `failed [<code>]` or
  `interrupted`, `<when>` the time of its last journal row as
  `YYYY-MM-DD HH:MM:SS UTC`, `<n> committed steps` (`1 committed step`) its
  active commits and `<time> of step time` the sum of their recorded
  durations. For an earlier editable run, the second line explains that
  `resume` continues its saved program in force and may start work
  immediately. The program in force is the last `rebased` record's program
  or the header's program. For an earlier ordinary run, the second line is
  `the program is unchanged; to continue that run instead of starting
  over:` when the new run's program digest equals the program in force.
  Otherwise it is `the program was edited since; resume prints a plan of
  the steps it keeps and cancels:` (the `resume_program_changed` refusal
  and its plan, below). The third line is the `resume` command, as on the
  `resume` line. The runs are read with the readers of `report` and the
  dashboard (the header, then the view of a run of the same workflow); a run
  that cannot be read is skipped. The notice is a view: it is not a prompt
  or a refusal, the new run proceeds, and it changes no exit code, digest or
  journal row. It is not printed under `--quiet` or `--log-level error`
  (the runs root is not read then), by `--dry-run`, by `resume`, or by the
  Python SDK; a live run in the workspace already refuses the new one with
  `workspace_run_already_active`. `start` and `commit` follow the journal; effects
  reused from the memo print nothing. A `failed` row prints its block, with the stderr
  lines when the attempt's `stderr.txt` exists; when the exception line of
  the last Python traceback within the last 64 KiB of that file falls before
  its last ten lines (a long exception message), it takes the place of the
  first of them, so it is shown first and the block still ends with the
  file's last line. A `failed` row whose next attempt will start by itself
  (Retry, above; the row's `retry_at`) is followed by the `retry` line, under
  `--quiet` too, with the wait left until then (`45s`, `8m 32s`, `0 ms`); no
  `resume` or `ended` line follows it, since the run goes on, and when the
  wait ends the `start` line of the next attempt and its `[effect_rerun]`
  line follow. The `resume` line is
  printed after a run or resume that exits `1`, unless its error has a row
  in the recovery table (see [Diagnostics](#diagnostics)), whose lines say
  what to run instead; after exit `2` it is printed only when no refusal was
  reported (a pending run-ref cleanup); and once after Ctrl-C, SIGTERM or
  SIGHUP, before the interrupt ends the run. A run that suspends on a host request prints one
  `waiting` line per pending request and no result. A run that returns
  prints its terminal value (not the `{"__result__": ...}` wrapper) as one
  line of compact, sorted-key JSON on stdout, after any `print` lines and
  streamed provider output, starting a new line when that output did not end
  one, so the last stdout line is the result; a character that stdout's
  encoding cannot write is printed as a JSON `\u` escape; a resume of a completed run
  prints the recorded value the same way. `--quiet` drops the `run`, `start`
  and `commit` lines and warnings; the failure block, the `[code]` line,
  recovery lines, the `resume` and `waiting` lines and the result are always
  printed, so a failed or interrupted quiet run still names its `resume`
  command. The `ended` line is the last stderr line of a `run` or `resume`
  that evaluated the program (not of a refusal before evaluation, such as a
  compile, binding or preflight error, nor of `--dry-run`). A refusal (exit
  `2` with its `[code]` line) reached while the invocation had appended no
  memo row prints none either, also when it is found in replay, such as
  `effect_input_diverged` after an edit of a script; a refusal after the
  invocation appended a row prints `ended failed`. `<outcome>` is
  `completed` (it printed its result), `waiting` (it suspended on a host
  request), `failed` (any other non-zero exit) or `interrupted` (Ctrl-C,
  SIGTERM or SIGHUP, after the `resume` line), `<elapsed>` is this
  invocation's time as `H:MM:SS`, counted for `run` from the publication of
  its run root and for `resume` from the start of its preflight, and `<run root>` is the
  one the `run` line names. It recaps the run and reports no error (the
  failure block and the `[code]` line do), so it is non-error output in the
  sense of `--quiet` ("Suppress non-error output"), which drops it; the
  result stays alone on stdout. A write error on stderr (for example a closed pipe) stops the
  stderr lines only (only a dead descriptor, `EPIPE`, `EBADF` or `EIO`, is
  pointed at `/dev/null`), and a process started without stderr prints none
  of them; the stdout result is still printed, and neither changes the run or
  its exit code.
- `resume RUN_ID` recognizes the run by its header before any flat-route
  state check and performs the read-only preflight below under the workspace
  and run writer locks. `--force-restart` is refused with
  `evaluated_execution_unavailable`; `--repair` and the flat-route retry and
  observability flags are not read. An explicit `--run-ref-root` must be a
  canonical absolute path (a `..` or symlinked spelling refuses with
  `[resume_preflight_failed] --run-ref-root must be a canonical absolute path`,
  exit `2`) and must equal the recorded root. A completed run resumes to its
  recorded terminal with exit `0` and no write, however often it is repeated.
  `--accept-changes` accepts, for this invocation, the changed declared files
  of every unfinished command attempt that no clean failure covers (step 10
  below); it is refused when there is none. `--accept-changes=TOKEN` accepts the plan that token names: an edited program, the commits it cancels, the questions asked again and the unfinished command attempts it lists (steps 7 and 10). It is refused when the recomputed plan is another one. The bare flag accepts no edited program and no cancellation. The flag is written after `RUN_ID`: `resume --accept-changes RUN_ID` is a usage error (exit `2`) that prints `expected a plan token; write the run id before --accept-changes`.
  - Target 2.38 confined-child amendment: a completed run that records a pending run-ref
    workspace-cleanup obligation retries that cleanup on resume, records the
    outcome and dispatches nothing; a completed run without one keeps the
    no-write rule above
    ([State](state.md#run-ref-confined-child-state-target-238)).
    For a valid completed run, resume exits `0` when no cleanup obligation
    is pending or all known obligations complete. If a cleanup retry leaves
    an obligation pending, resume exits `2` and emits
    `[run_ref_cleanup_pending]` with the existing coordinator identity,
    attempt and bounded reason, including the preserved private location
    when a replacement was moved there. The persisted terminal remains
    completed with its original value; cleanup failure neither appends a
    workflow failure nor alters parent commitment or settlement. The pending
    obligation survives for a later resume. Integrity and preflight refusals
    retain their existing codes and do not authorize mutation of invalid
    authority. These paths dispatch no child effect, start no holder and
    allocate no child. A completed run without pending cleanup retains the
    no-write rule.
    `report` projects pending obligations read-only and preserves the
    completed status, workflow outputs and run-level error of the terminal.
    Successfully reading and rendering a report exits `0` even when cleanup
    is pending; report never attempts cleanup. The pending projection is
    specified in [Observability](observability.md).
- `invalidate RUN_ID IDENTITY [--state-dir DIR]` (also
  `python -m orchestrator invalidate ...`) uses the same path resolution as
  `resume` (`.orchestrate/runs/RUN_ID`, or `DIR/RUN_ID`); unlike `resume`,
  every refusal, including a missing run directory or a symlinked
  `.orchestrate`, prints `[code] detail` and exits `2`. A run directory
  without any evaluated authority file (`run.json`, `closed_program.json`,
  `memo.jsonl`) that holds a flat-route `state.json` refuses with
  `workflow_execution_profile_retired`, exit `2`, before locking or writing. A
  run whose stored program's `target` is 2.35–2.40 refuses with
  `run_target_retired`, exit `2`, before locking or writing. A
  `state.json` that carries the evaluated view hint (schema `3.0` or the
  profile) without the authority files is `memo_inconsistent`, as for
  readers. An authority file without `run.json` and a symlinked run
  directory are also `memo_inconsistent`. `IDENTITY` is one shell argument holding the exact canonical
  identity text that `report` shows, for example
  `'workflow:invalidate_public::run / writer'`, not a label, prefix, digest or
  filename. Under the run writer lock it validates stored authority and the
  complete journal prefix, then appends one synchronized `invalidated` range
  record cancelling the chosen active commit and every later active commit in
  journal order (rule C8 of the
  [design](../docs/design/workflow_lisp_evaluated_execution.md#85-explicit-continuation-after-a-divergence)).
  It compiles no source, compares no current inputs, resumes nothing, has no
  force, cascade or scope option, and does not narrow the suffix by value
  dependencies; a torn journal tail is truncated only after every refusal
  check passed. Success prints the appended record as one JSON line
  (`{"from_commit": <byte offset>, "record": "invalidated", "time": <seconds>}`)
  and exits `0`; a refusal prints `[code] detail` on stderr and exits `2`.
  Repeating the command after the record survived, including after a lost
  acknowledgment, reports `invalidate_not_committed` and leaves the run
  resumable with the whole suffix cancelled. A suffix containing a committed
  run reference or a committed agent turn refuses whole with
  `invalidate_coordinator_committed`. A suffix holding an active commit of a
  `repeat: never` step (a `must_not_repeat` command, a `:continue-session`
  provider call) other than the chosen step itself refuses whole with
  `invalidate_must_not_repeat_committed`, naming those steps; the node is read
  in the program that wrote the commit. Invalidating a never-repeat step itself
  is the explicit consent to run it again. A suffix (by journal order of starts,
  including abandoned bootstrap attempts) containing an agent turn attempt that
  was dispatched, advanced its native session or is of uncertain outcome
  refuses `invalidate_agent_session_advanced`. A pending agent attempt in the
  suffix always refuses (resume first, so it is reconciled or bootstrapped).
  Any other pending attempt started at or after the chosen commit, which the
  range retires, refuses `resume_attempt_process_alive` when a live process
  carries its attempt locator, by the check of the resume preflight (step 10
  of "Resume preflight precedence"), naming the attempts and their process ids.
  Only attempts started at or after the chosen commit are affected; the
  receipts required are those of such attempts closed `failed` with a
  non-dispatched code, and one that is unreadable is `memo_inconsistent`;
  unused allocations and proven-undispatched attempts invalidate normally.
  All checks precede tail repair or any write. A
  journal or view failure after the checks (`memo_*`, `view_write_failed`)
  also exits `2`; after `view_write_failed` the range record is already
  durable, which is the lost-acknowledgment case above. Invalidation cancels
  the committed suffix and retires pending starts in that journal suffix,
  while preserving attempt history. A newer uncommitted attempt still
  supplies its C4/§8.1 retry baseline and `must_not_repeat` restriction when
  its identity is reached again; pending starts before the anchor remain
  pending.
- <a id="evaluated-readers"></a>Readers: `report`, `dashboard` and `monitor` recognize an evaluated run
  root and render its [derived view](state.md#derived-view-statejson)
  (`steps` keyed by identity, `current_step`, `next_effect`, `error`,
  `workflow_outputs`, and `interrupted` from writer-lock liveness).
  `current_step` is the most recent start; the set in flight is every row
  whose status is `running`, `settling` or `suspended`, in start order.
  `report` and the dashboard read the view described
  (`load_evaluated_view(..., describe=True)`): each row the replay reaches
  gains `call`, computed on the read path only and never written to
  `state.json` or the journal. Its fields, each present only when it applies:
  `source` (the checked node's source position), `provider` (the template id),
  `prompt` (a prompt asset path) or `slash_command` (the checked native token
  alone, such as `/review`), `policy` (those of `model`, `effort`, `timeout_sec`,
  `delivery`, `fork_session` and `continue_session` the call sets), `command` (the boundary
  name) of a command row, `workspace` (the launch directory of a row launched
  outside the run workspace), and `files` (the path-typed leaves of a
  committed row's value). Evaluated argv is never included. A row the replay
  does not reach (a dependent of an invalidated effect, a row of a superseded
  program) has no `call`. Both label a row by one function:
  `round 2 · carbon — agy · gemini-4-carbon · high` or
  `r[3] reviews/r4 — agy · gemini-4-carbon · high`, that is the row's place
  in the program (the identity's segments after its `workflow:` entry, less
  `then`, `else`, `body`, `#<n>` and the parallel-map items, with
  `loop:<name>[N]` read as `round N` and other segments as written, joined
  with ` · `, less its last segment when that is the first name of the part
  that follows; left out when none remains), then the map item and launch
  directory inside a parallel map, then the provider template, model and
  effort, or the command name, the parts joined with ` — `; a row without `call`, or whose `call`
  names neither a provider nor a command, is labelled by its identity. The canonical
  identity, which `invalidate` takes, is always shown with the label.
  Durations read `61 ms`, `45s`, `8m 32s` or `2h 5m`, and a row in flight
  shows its elapsed time so far. `report` markdown is specified in
  [observability](observability.md#report-markdown). `report`
  previews a row as the `repr` of its committed value from the view; the view
  reads nothing under `effects/`, and `report` additionally reads only
  `attempt-<n>/usage.json` of provider-class steps, or of the attempts a row's
  `metered_attempts` lists, whether the attempt of a row in flight has an
  `activity.txt`, and, beyond those, only an attempt's `interactive-turn.json`
  (the typed count of an interactive task turn, and whether that turn has
  ended), for a row in flight, its `interactive.json` (the terminal line),
  and, for a running row, the type, size and modification time of its
  attempt's `stdout.txt`, `stderr.txt` and `result.json`, never a recipe,
  prompt, stdout, result or `activity.txt` content. The
  held or running state of an interactive row is the dashboard's only. Each row in
  flight names its readable stream as the snapshot's `stream`: the absolute
  path of its attempt's `activity.txt` when there is one, else of its
  `stdout.txt` (a plain-text call or a command), to follow with `tail -f`.
  Each running row carries `last_output_at`: the newest modification time
  among the non-empty regular files `stdout.txt`, `stderr.txt` and
  `result.json` of its attempt, or `null` while it has none; a row that is
  not running, and every row of an interrupted run, has no `last_output_at`.
  It is a view of file times and no authority. `report` and the dashboard
  show it as `last output <duration> ago`, or `no output yet`, and neither
  shows it for an interrupted run.
  The dashboard's run list (`/runs`) is one row per run, the whole row one
  link to the run page: a status chip (running, settling, completed, failed,
  interrupted, waiting for a suspended run, retired, unreadable), the
  workflow as `<parent directory>/<file name>`, the workspace name and the
  local start time (`HH:MM`, with the date when it is not today), what
  happens now in words (`Now`: the label of the first row in flight and
  `+N more`, or the next effect; `Stopped at` for an interrupted run and
  `Waiting at` for a suspended one; `Failed at`: the last failed row's label
  and error code, or the run's error code; `Result`: the run's value, a
  record as `key: value · key: value` (a path-like string by its file name, other
  values cut at 40 characters, the line at 160), a string as itself and other values as JSON, cut at 80
  characters; `Note`:
  the refusal line of a run without a view), step counts by status
  (`2 done · 1 running`) and the elapsed time (`unknown` for an interrupted run: its
  last record does not say when its process ended). In both pages a row still in flight
  in an interrupted run is shown `interrupted`, without a time. Filter links with counts
  narrow it: `?status=running` (running and settling), `?status=attention`
  (failed, interrupted, suspended), `?status=completed`, or any one status;
  `workspace`, `workflow`, `search` and `recency` filter as before. The run
  list shows no run id and no ISO timestamp. The run page has a summary bar
  (status, workflow, workspace, run id, start time, elapsed, `N of M done`
  over the rows that are not invalidated, followed by `· K invalidated` when
  K rows are (`3 of 3 done · 2 invalidated`), as `report`'s progress counts
  invalidated rows apart, and usage: the run's tokens and cost as `report` sums them, `unknown`
  when no attempt reported, `no provider calls` without provider-class
  steps), then the steps: each row has a status icon whose accessible name
  is its status, its label (the link selecting it, with the identity as its
  title), a second line (a completed row's `files` linked through the
  workspace file route, a failed row's error code, else its attempt and, for
  a running row of a run that is not interrupted, its last output; and its
  program in a run with several) and its duration or elapsed time. The rows
  of one parallel map (outermost) fold into one `<details>` card headed
  `map <name> over <binder>: <n> items — <count> <status>, ...`, open up to 8
  items and closed above; `loop:` iterations are not grouped. The next
  effect, when the view names one that has no row, follows as a waiting row.
  A commands block holds the `report` and `resume` lines (with their `cd`)
  as selectable text; the content-security policy forbids scripts, so there
  is no copy button. Beside the steps, the selected row's panel
  (`?step=<identity>&tab=activity|prompt|result|errors|chat|source`; by default the
  first row in flight, else the last failed row, else the last row, among
  the rows that are not invalidated when the run has any) shows
  its label, identity and a link to its effect page, for an invalidated row
  a line saying that its result is not part of the run's outcome, and six tabs:
  Activity, the last 60 lines of its readable stream (its linked
  `activity.txt`, else its linked `stdout.txt`); Prompt, its `prompt.txt`;
  Result, its committed value and produced-file links; Errors, its error and
  the last 60 lines of its `stderr.txt`; Chat and Source, described next. The panel of a provider
  call, agent turn or run reference is labelled unmasked provider output (a command's, a host
  request's or an agent allocation's is not), and every panel lists the row's attempt files (each by its file name, with its label
  after it when that differs and its `run:` locator as the link's title).
  The Chat tab ([design](../docs/design/dashboard_chat.md#level-1-the-command) A1 to A5) shows one
  state line, the readable stream as Activity shows it, then the commands
  that apply as inert text; without `dashboard --write` it sends nothing. The state line gives at most
  one reason, by its code, the first that applies: `managed` (a managed attempt
  with a shell-quoted local `join` command carrying its exact selection key),
  `not_a_provider_call` (a
  command, run reference, host request or agent allocation); `agent_turn`;
  for an ended row, `call_ended` when it has a continue command, else
  `no_session_id`; for a live row, `phased`, then by its delivery, built-in template and
  call policy: `no_open_input` (a [native command](providers.md#native-provider-commands),
  an OMP template, one the registry does not know,
  a `:fork-session` or `:continue-session` call, a `:delivery :two-turn` call of
  a template that does not open its input, `pi_metered`, `pi_plain`, or a Claude template that never
  opens its input, such as the explicit
  `claude_unrestricted_workspace_metered` and `_plain` names), `prompt_in_argv`
  (the prompt travels as an argument and the template does not open its input:
  the Claude built-ins `claude`, `claude_sonnet_summary`, `claude_haiku_summary`,
  and the explicit `agy_metered` and `agy_plain`), `cli_reads_prompt_once`
  (Codex), `run_without_chat` (a call that opens its input by default:
  `claude_unrestricted_workspace` or `agy`, plain or two-turn, whose attempt has
  no `messages/`; its sentence says to stop the run and `resume` it, which opens
  the input of the calls still to run) and
  `input_closed` (its `messages/closed` exists; a two-turn call's from its
  contract launch on). Before those, a live row whose attempt has an
  `interactive.json`, no `messages/` and no `interactive-turn.json` whose
  `ended` reads `not_taken` has `interactive` (its task turn runs in its CLI's
  terminal; `orchestrator message` refuses it `no_open_input`; a call whose
  client did not take the task is judged as its template's call instead: a
  Codex one, whose fallback opens no input, has `no_open_input`),
  and its state line carries `data-state`: `running`, `held` (the last hold
  notice the runtime wrote in its `activity.txt` starts a hold) or `ended`
  (its `interactive-turn.json` exists), read from those files. A workflow template registered under a built-in's
  name is judged as the built-in, since the row names only the binding. A live
  call that accepts messages has none. After the stream, the tab lists the
  operator messages of each of the row's attempts that has message files,
  under `Attempt K`, each with its sender, its text (escaped) and its state
  (`recorded`, `offered`, or `offer_failed` with its reason, as `report`
  reads them); a row without message files lists none. The
  commands: for a live row whose readable stream exists, `tail -f <path>`
  with the path `report` prints; for a live call that accepts messages, then
  `cd <workspace root> && orchestrator message <run id> --step <identity> '<your message>'`
  (with `--state-dir` when the runs root is not the default); for a live phased row,
  `tmux -S /tmp/<namespace>/tmux.sock attach -r -t <namespace>:provider-interactive`,
  built only from a reservation in its `phased-attempt.json` that
  `InteractiveTerminalReservation.from_dict` accepts and whose namespace directory is
  this user's private directory with the recorded device and inode; for a live
  `interactive` row whose state is not `ended`, the same read-only line, then
  the line without `-r` that attaches to type, both built the same way from its
  `interactive.json`; once the call has ended, an interactive row gets the
  continue command below, with the id its contract launch printed (for Codex
  the claimed session's, `codex fork <id>`); for an ended plain
  provider call on a Claude, Codex or `agy` template,
  `cd <launch directory> && claude --resume <id> --fork-session`,
  `codex fork <id>` or `agy --conversation <id>` (with a note that `agy`
  appends to the call's own conversation), where `<id>` is the one session
  id the CLI's transport codec reads from the whole lines of the first
  64 KiB of the attempt's `stdout.txt`, shown only when it is a canonical
  lowercase UUID (Claude, Codex) or matches `[A-Za-z0-9][A-Za-z0-9_-]*`
  (`agy`). No command carries a permission-bypass flag; an agent turn has
  no continue command. Under `dashboard --terminal`, while its `ttyd` runs,
  the commands group of a row with the reason `call_ended`, and of a live
  `interactive` row that shows its attach lines, starts with a link,
  `http://127.0.0.1:<port>/<path>/?arg=<workspace id>&arg=<run directory>&arg=<step digest>`,
  a plain anchor with `target="_blank"` and `rel="noopener noreferrer"`, then
  one line that the terminal asks for a login, user `orc`, with the password
  printed once where the dashboard was started (its `data-user` attribute;
  the password is not on the page), then one line that names the row's tmux
  session (its `data-session` attribute) and says how to leave, then the
  command text and `agy`'s note unchanged; for an `interactive` row the
  link opens the call's pane to type into (the wrapper's attach), and its
  line on how to leave (its `data-holds` attribute, `call`) says that the
  call waits while the browser tab is open, until it is closed or Ctrl-b d
  is pressed, and that quitting the CLI there fails the call, followed by
  the follow, watch and type lines unchanged; an `interactive` row without
  its attach lines gets no link;
  the state line names both the link and the command. A run directory name
  outside `[A-Za-z0-9._-]{1,128}` gets no link. When `ttyd` has ended the
  row shows a line that the terminal has stopped (`data-terminal="stopped"`)
  and no link. When an ended row's launch directory fails the wrapper's check
  (missing, not a directory, reached through a symlink, or ending in `;`) the row shows a
  line that the terminal is unavailable for that reason
  (`data-terminal="unavailable"`), no link, and the command text unchanged.
  Every other row, every other page, and every page of a
  dashboard started without `--terminal`, is unchanged, headers included.
  Under `dashboard --write`, the Chat tab of a live call that accepts
  messages (no reason) shows the stream and the row's messages in an
  `<iframe>` of `chat/stream?step=<identity>` in place of the inline stream
  and message list, then a form (`method="post"`, its action
  `chat/messages`) with one text area named `text`, one button and the
  hidden fields `step`, `attempt` (the attempt the page shows) and `token`
  (made for them); the `orchestrator message` line is not shown, and the
  page carries no self-reload, so typing is not interrupted; its summary,
  step list and state line are those of the moment it was loaded, and the
  frame says when the call has ended. Every other row
  and tab is as without `--write`. A Chat tab reached by a post's `303` with
  `refused=<code>` starts with one line that names it (its `data-refused`
  attribute) for the codes the post gives; another value is ignored, and
  without `--write` the query value is not read.
  The Source tab starts with links to the previous and the next row in the
  step list's order, each keeping the tab and the fragment below, with the
  position (`3 of 8`) and the row's label between them; at an end the link is
  plain text. It shows the `.orc` file that holds the form which ran the
  selected row: coloured (comments, strings and their escapes, numbers,
  keywords, and form heads by the form registry's kind, as the Vim syntax
  file groups them), each line numbered and addressable as `#L<n>`, a wrapped
  line's continuation rows indented and ticked in the gutter. The row's
  identity is joined to its effect site in the program that ran it (the
  row's `program` in a run with several, read from
  `closed_program.<digest>.json` and checked against that digest; else
  `closed_program.json`) by the runtime's rule (`site_nodes`, a `[*]` site
  matching the identity's indices), and the site's node to its `@` span
  (`file:line:column`, the file joined to the workspace root when it is
  relative; a span holding a NUL counts as none); the form runs from there
  to its matching parenthesis, or to the end of the file when it has
  none. That form is marked as selected and carries the id `form`,
  the fragment of the tab's links, of the step list's links while the tab is
  shown and of the site links, so the page opens scrolled to it. Every other
  effect site's form in the file is marked by the status of its latest row
  (completed, failed, running) or as not run; the head of a site that has
  run links to its latest row with the Source tab kept. Hovering a step row
  marks its form, and hovering a form marks its rows, by CSS `:has()` rules.
  A row whose node in that program has no source position shows the entry
  file and a line that says so. A source file is read only when its resolved path, symbolic
  links included, lies inside the workspace root or the packaged standard
  library; any other path, whatever `closed_program.json` names, is named
  and not read. For a row of the run's first program, when the entry
  file's SHA-256 differs from the run's `workflow_checksum`, a line says the
  file changed after the run and the code is shown without marks. A later
  program records no checksum, nor does any file but the entry file: such a
  file is shown with its marks and a line that its text is the current
  file's. A NUL in the text is shown as U+FFFD. A missing or unreadable
  file, or one above the 64 KiB preview limit (with a link to it), shows a
  line instead of the code. On a viewport wider than 720 pixels the page
  with the Source tab is one screen tall: the header bar and the summary
  stay, the steps and the panel fill the rest and scroll each on its own,
  and the code takes the panel's remaining height, so following the
  fragment moves only the code. That layout leaves out the panel's file
  list, the Inputs, Outputs and Run Error sections, the programs list and
  the state link (the other tabs show them), and the tab bar has no
  unmasked-output label. A narrower viewport keeps the page's flow with the
  code in a box at most 70% of the viewport tall. The tab compiles nothing
  and runs no script. The run page reads the
  attempt files it shows, the `usage.json` files and output file times
  `report` reads and, for
  the Chat tab of the selected row, the first 64 KiB of an ended provider
  row's `stdout.txt` (for its session id only), a live phased row's
  `phased-attempt.json`, whether a live row's attempt has `messages/`
  and `messages/closed`, and the message and outcome files of the row's
  attempts' `messages/`; nothing else under `effects/`. For the Source tab it
  also reads the program that ran the selected row and the one source file shown. A run list with a run running or settling, and the
  page of a running or settling run, carry `<meta http-equiv="refresh"
  content="5">`, which reloads the same URL and so keeps the selection; a
  page whose run has ended carries none. The effect page prints the label,
  the identity, the source position and, for a completed effect of a run
  that has a `resume` command, a copyable `invalidate` command line built
  from it. Every page shares one header bar and one inline stylesheet with a
  system font stack, and makes no external request. The dashboard links
  the files of a row's attempt directory on its effect page and in the
  run page's panel when the row is selected: the `result_path` file first, then the other
  top-level regular files by name, at most 50, never following symlinks;
  `receipt.json`, the `stdout.txt` of an `agent_turn`, and the `stdout.txt` of
  any attempt that has an `activity.txt` (its stdout is a raw transport stream,
  which carries tool arguments and results) are served by path but not linked,
  and every skipped entry is a page warning. `activity.txt`, and the
  `stdout.txt` of a provider-class row that has none, is the row's readable
  stream and is labelled `unmasked provider output`: a tool notice's summary
  can carry a secret the call was given. `monitor` locates
  `stdout.txt` and `stderr.txt` only. `report` exits `1`
  with `memo_inconsistent` when the authority or journal is invalid. Readers
  never repair, resume or reconcile a run. `report` and the dashboard read no
  other runs: a run with a `state.json` entry and no evaluated authority is
  refused with `workflow_execution_profile_retired`.

Example, from the public fixture of
`tests/test_workflow_evaluated_invalidate_smoke.py` (paths relative to its
workspace):

```bash
python -m orchestrator compile main.orc --entry-workflow main::run --source-root . \
  --provider-externs-file providers.json --prompt-externs-file prompts.json \
  --command-boundaries-file commands.json
python -m orchestrator run main.orc --entry-workflow main::run --source-root . \
  --provider-externs-file providers.json --prompt-externs-file prompts.json \
  --command-boundaries-file commands.json --input 'message=typed input'
python -m orchestrator resume "$run_id"
python -m orchestrator invalidate "$run_id" 'workflow:main::run / built'
python -m orchestrator resume "$run_id"
```

#### Resume preflight precedence

Resume refuses at the first failing step, with exit `2` and no change to
authority, memo, attempts or views, in this order:

1. The run root exists (otherwise exit `1`, "No run found"). Read-only profile
   selection rejects schema-2.1 historical headers or a run without evaluated
   authority with `workflow_execution_profile_retired`, before workspace/run
   locks. An evaluated journal/program without its header, malformed header or
   unknown profile/schema is `memo_inconsistent`. A run whose stored
   program's `target` is 2.35–2.40 refuses with `run_target_retired`, with or
   without `--accept-changes`. Only an admitted profile at the current target
   then acquires the workspace (`workspace_run_already_active`) and run writer
   (`run_already_active`) locks.
2. Header shape under those locks: `run.json` is present (a journal or program
   without it is `memo_inconsistent`), the profile/schema pair, the exact key set, the run
   id and the spelling of any present `resume_request`, `run_ref_root` and
   `result_root` (`memo_inconsistent`). A retired profile refuses with
   `workflow_execution_profile_retired`; any other pair is `memo_inconsistent`.
   A header with `source_revision` refuses both forms of `--accept-changes`
   with `resume_editable_acceptance` before planning.
3. `resume_request` is present (`resume_request_missing`); a historical
   header without it stays readable and invalidatable.
4. Not `--force-restart` (`evaluated_execution_unavailable`).
5. An explicit `--run-ref-root` is a canonical absolute path (otherwise
   `resume_preflight_failed`) and equals the recorded `run_ref_root`
   (`resume_run_ref_root_changed`); only spellings that path normalization
   makes equal (a trailing separator, `.`, an interior `//`; a leading `//`
   is refused) count as the same root, and
   a historical header without the root accepts the flag without adopting it.
6. The selected run root's relationship to the resume workspace equals the
   recorded `result_root` (`resume_result_root_changed`), for every program,
   including one that reaches no result-path form; relocating the workspace
   with the run inside it, or an explicit `--state-dir` naming the same
   relationship, is accepted.
7. A fresh in-memory build from the recipe (source, ordered roots, entry and
   manifests resolved under the effective workspace; no build cache read or
   published): compile errors refuse. The run's current program is the header's, or the one named by the journal's last `rebased` record, the only records read here. `resume_program_changed` when the fresh digest differs and no plan token is given; the plan is then computed read-only and printed with the refusal, or the reason no plan can be shown. With `--accept-changes=TOKEN` the fresh program is the candidate of step 10; `resume_program_changed` when its entry, target, representation or bare interpreters do not fit the run; otherwise the plan is computed and its token compared at step 10.
   For an editable run, verify the source chain starting at the header and
   following every complete `rebased` record. Rebuild the current bundle
   from its exact bytes and recorded import choices. The source locators are
   logical, so removing or replacing the checkout files does not redirect
   the build or its prompt asset bases. The absolute workspace and build
   recipe must match the launch. Reopen the manifests and check their
   digests. Missing or corrupt source authority or a successful rebuild
   with different configuration refuses with `memo_inconsistent`. If a
   manifest is missing or invalid, retain any frontend diagnostic and
   its location. An I/O or decoding failure keeps `resume_preflight_failed`.
   Offer restoration when the recorded reads show a change or a file
   that can no longer be opened. Draw no conclusions about files the
   build did not try to read. A different
   checked program refuses with `resume_pinned_program_changed` before
   offline planning.
   For ordinary runs, formatting and provenance-only changes build the
   same digest and `workflow_checksum` is informational.
8. Fresh inputs: the recipe's `input_file` is read anew, `input_overrides`
   applied and the result bound against the fresh program; binding errors
   refuse; `resume_inputs_changed` when the digest differs.
9. Stored authority: the checked form of every program of the lineage, the first against the header digest and each later one against the `rebased` record that names it (a missing or unverified artifact is `memo_inconsistent`, and so is a
   stored command without argv transport, which step 7 normally refuses
   first with `resume_program_changed`) and interpreter pins (equal to the first program's bare interpreters, a superset of every later program's; `resume_interpreter_missing`; `interpreter_changed` is
   logged and execution continues on the recorded path).
10. Memo replay: reduce the journal (`memo_inconsistent`). Next, before any other check of this step and before a plan is computed: when a live same-user process carries the locator of a pending attempt (`ORCHESTRATOR_ATTEMPT_PROMPT_PATH` for native commands and ordinary text calls, `ORCHESTRATOR_OUTPUT_BUNDLE_PATH` for file delivery, under that attempt's `<run id>/effects/<sha>/attempt-<n>/`, read from `/proc`) of any class but an agent turn, which has its own recovery below, or a phased provider call, whose exact-attempt cleanup ends its terminal's processes before the rerun ([state](state.md#evaluated-phased-provider-attempts-target-239)), refuse `resume_attempt_process_alive`, naming every such attempt and its process ids; nothing is stopped or written. Where process environments cannot be read, every such pending attempt counts. A process that cleared its environment, or one this user cannot read, is outside the check, as for `closure` in [state](state.md). With `--accept-changes=TOKEN`, for a candidate program or a divergence at a committed effect: compute the plan (rule C10) and its refusals (a run-reference child root never accepts one: `resume_program_changed` names its parent run; a file under the candidate's artifact name that does not verify is `memo_inconsistent`, naming the file), check it by this step's replay over the journal as it will be, and compare its token; a token that names another plan refuses, with what changed and the new plan. Without a token a divergence at a committed effect refuses `effect_input_diverged` as today, and the plan is printed with it. Otherwise replay the active committed prefix in journal order re-resolving every input
    (`effect_input_diverged` at the first divergence, and for a committed
    effect the plan is printed with it; `result_root_missing`
    at a reached result-path form of a header without `result_root`;
    `resume_run_ref_root_missing` at any reached run reference, committed or
    not, of a header without `run_ref_root`), and at the first uncommitted
    effect check the retry baseline (`effect_input_diverged` for missing or
    unreadable implementation files, and for changed ones unless accepted:
    the latest attempt's `failed` row says `closure: unchanged` and the step
    is not a parallel-map item, or `--accept-changes` was given;
    `lexical_restore_pending_effect_unsafe` for a `must_not_repeat` command,
    whatever the field says; a pending provider start re-reads its C6
    sources in memory). An agent turn with a pending start is classified
    from its receipt and the native store, never by the retry baseline, and
    nothing is signalled: a live recorded process group is admitted and
    stopped under the writer lock before reconciliation; `recoverable`
    (adapter-confirmed native completion bound to the attempt, with a result
    file present for a first turn) enters result validation at the same ordinal
    without dispatch and commits only a valid result. A completed first turn
    with no result file takes the bootstrap path on its first explicit resume.
    A later completed turn enters validation even with no result file; a
    conclusively missing/invalid result closes
    `failed agent_turn_result_invalid` during continuation (exit `1`); a
    subsequent resume refuses that failure at preflight (exit `2`);
    `not_dispatched` closes the attempt `failed` and allocates the next one.
    It requires an absent attempt directory and no live binding, an intact
    receipt recording `intent` or `not_dispatched`, or a stopped group and
    adapter-proven unchanged predecessor head. An existing pending attempt
    directory without its receipt refuses `agent_turn_unresolved`. A live
    binding without its attempt directory also refuses. The usual first-turn
    bootstrap can handle native uncertainty when an intact receipt binds the
    pending attempt. Bootstrap is admitted at preflight without writing and executed
    under the writer lock before the next `started`: the old candidate's
    receipt becomes `abandoned` and `abandoned.json` is written, the attempt is
    closed `failed agent_bootstrap_restarted` if still pending (never twice
    after a crash), and `[agent_bootstrap_restarted]` is logged; a first turn
    whose latest attempt failed after dispatch (`provider_result_invalid`)
    restarts the same way. A later turn whose latest attempt closed
    `agent_turn_result_invalid` refuses with that code, before any
    native-head check. Last in step 10, after every check above: with
    `--accept-changes`, at least one uncommitted command attempt with a
    retry baseline (counting a pending start an invalidation retired) must
    be unproven (no `closure: unchanged` failure, or a parallel-map item)
    and need the flag: its declared files, rehashed now, differ from its
    `started` evidence, or replay does not reach it yet, so they cannot be
    rehashed before it runs. Otherwise `resume_preflight_failed`: a killed
    step whose files did not change resumes without the flag. When such an
    unreached attempt exists, `[accept_changes_unreached]` is logged and the
    attempts it covers are listed, as in the refusal's list.
11. Only then is an accepted plan written (the program artifact, a torn-tail repair, then the `rebased` or `invalidated` record) or a torn tail repaired, and evaluation continued. A failure there still exits `2`; after the artifact is stored the message says that the change may be in force. A condition of step 10 that is first
    reached after continuation has committed new effects fails the run with
    exit `1` instead of `2`, keeping the earlier commits: `effect_input_diverged`
    and `lexical_restore_pending_effect_unsafe` stop without a terminal;
    `resume_run_ref_root_missing` and `result_root_missing` append a failed
    terminal where the journal permits one. The next resume refuses the same
    condition in replay with exit `2` without another terminal.

#### Diagnostics

Exit `2` is a refusal before execution; exit `1` is a run that executed and
failed, or stopped without a terminal where noted; exit `0` includes a resume
that returns the recorded terminal. Once evaluation has started, a run or
resume interrupted by Ctrl-C (SIGINT) exits `130`, and one ended by SIGTERM or
SIGHUP exits `128` plus the signal number (`143`, `129`), in a serial step and
inside a parallel map alike,
without a traceback; the first signal decides the status, and a second one while
the run ends its calls or exits changes neither the status nor the single
`resume` line: every running provider call's and command's process group is
ended first (see [providers](providers.md), Timeouts, and
[Step IO](io.md#evaluated-command-and-provider-io-target-235)), the interrupted
attempts stay pending and no terminal is recorded. On `resume`, repeatable
calls may start another attempt after preflight. A [managed turn](state.md#live-interaction-journal-target-240)
first requires reconciliation of the original attempt, including any
outstanding delivery. A call whose task turn runs in its CLI's terminal
([providers](providers.md#interactive-task-turns-run---chat)) is ended the same
way. Its client is hung up and its tmux server ended. A third signal sends
SIGKILL to registered groups and interactive servers, then exits immediately
with the first signal's status, without other cleanup or a `resume` line.
A run-reference child may survive. For a [phased call under the live writer](providers.md#evaluated-phased-provider-delivery-target-239),
emergency delivery requires a pinned, verified target and kernel support.
Recovery checks for surviving resources before the next attempt.
A run killed by SIGKILL leaves an interactive call's client and
its server running: `resume` and `invalidate` then refuse
`resume_attempt_process_alive` with its commands (below). A signal during the
wait before a retry (Retry, above) ends the run in the same way, in a serial
step and inside a parallel map alike, without waiting for the delay: the
journal ends with the `failed` row, no terminal and no further attempt is
recorded, and `resume` starts the effect's next attempt with the whole retry
budget. A run killed during the wait leaves the same journal.
Only `run`, `resume` and the routes that evaluate a run (`py`, the REPL's
`:run`) handle these signals, and only while the run is evaluating; the other
commands keep their own handling (Python's default unless the command handles
an interrupt itself). `run` prints a publication-time refusal
as `Validation error: <message>` without a code; `resume` prints
`[<code>] <message>`, using `resume_preflight_failed` for a refusal that has
no code of its own; `invalidate` prints `[<code>] <detail>`.

That first line is stable. Recovery lines follow it on stderr: sentences that
name what changed, and the commands that continue, each on its own line
indented by four spaces and starting with `cd <workspace> && `, where
`<workspace>` is the directory the refused command ran in, absolute and
quoted for the shell, so the command runs from any directory (the same
`<launcher>` and `--state-dir` as the refused command; a fresh `run` command
repeats the recorded source, roots, entry, manifests, input file and
`--input` values). Whether a step is committed, failed, pending or
invalidated is read from the run's memo after the refusal is decided; that
read, and the read of the stored program for a program change, only shape
the text, and when either fails the text is the generic one and the exit
code is unchanged. A code without a row below gets one line pointing to this
table, except after a failed step's block, which already names the step and
the `resume` command.

The table describes ordinary launches except where an editable run is
named. A recorded `source_revision` pins the program. Never offer either
spelling of `--accept-changes` on that history.

- For an unproved script change, restore the external files before
  `resume` or start a fresh run from the checkout. Check unfinished
  attempts that shared the files. Restoring them cannot authorize an
  unfinished `must_not_repeat` attempt. In that case, offer a fresh
  run and warn the operator to check for prior effects.
- For a committed step, offer `invalidate` only when the suffix can be
  invalidated and the retry is permitted. Targeting a protected commit
  explicitly authorizes that step's repeat. It grants no such authority
  over a later protected commit. A committed coordinator in the suffix
  also blocks invalidation.
- A timeout written into pinned source requires a fresh run with a
  corrected value. Earlier steps may have supplied the value or simply
  run before it. Check each candidate separately and offer only the
  permitted invalidations. A blocked candidate can precede a valid one.
  With more than three candidates, show the first permitted step in
  journal order and explain that the source may be later.

| Code | Recovery lines name | Commands printed |
| --- | --- | --- |
| `resume_pinned_program_changed` | the editable run's pinned build differs from the program in force | fresh `run` from the checkout, repeating every step |
| `memo_inconsistent`, `resume_preflight_failed` or a frontend diagnostic for a changed or unreadable configuration on an editable run | affected launch configuration | `resume` after restoring the configuration, or a fresh `run` from the checkout |
| `resume_program_changed` | each effect site added, removed or changed between the recorded and the current program, by identity (provenance ignored), or that only code between effects changed; then the plan (kept, cancelled with recorded cost, marked `≥`, `≤` or `~` as `report` marks it, the commit at the cut and what differed, asked again, unfinished steps retried, what runs first) and the command that accepts it, all before the restore line, or the reason no plan can be accepted | `resume --accept-changes=TOKEN` when a plan can be accepted; `resume` after restoring the source (not offered when the installed orchestrator differs from the one the run's run references recorded); or a fresh `run`, in which every step runs again |
| any failure of `resume --accept-changes=TOKEN` after the program artifact is stored (window W4) or after its record is durable | that the accepted change may be, or is, in force and that nothing was dispatched | `report --run-id RUN_ID`, which lists the run's programs; `resume`, which continues under the program in force |
| `resume_inputs_changed` | the inputs whose bound value differs | `resume` after restoring them; or a fresh `run` with the new values |
| `effect_input_diverged`, a step the memo shows committed, when no step whose latest attempt is pending or failed uses a changed file (a step invalidated and not yet run again does not count) | the identity, the changed input parts and implementation files; then the plan C10 computes and the command that accepts it, or the reason no plan can be accepted | `resume --accept-changes=TOKEN`, which does both; or `invalidate RUN_ID 'IDENTITY'` then `resume`; this step and all later ones run again and workspace files are not rolled back |
| `effect_input_diverged`, a committed step whose changed files are also used by a step whose latest attempt is pending or failed (or the changed files are unknown and such a step exists) | the identity, the changed parts and files, and the unfinished steps; with the flag, every attempt it would accept and why, as in the next row; then the plan C10 computes and the command that accepts it, or the reason no plan can be accepted | `resume --accept-changes=TOKEN`, which does both; or `invalidate RUN_ID 'IDENTITY'` then `resume`, with `--accept-changes` when an unfinished step is not proven clean (no `closure: unchanged` failure, or a parallel-map item); the same warning |
| `effect_input_diverged`, a step without an active commit (failed or pending) whose files changed | the identity and the changed files; then, before the command that offers the flag, every unfinished command attempt the flag would accept (this one and any other, such as a sibling item), each with why it is not proven clean: interrupted, changed its own files or a process of the run was still running, no record, or a parallel-map item; at most 20, then `... and N more` | `resume --accept-changes`; `resume` after restoring the files; or a fresh `run` |
| `effect_input_diverged`, a step without an active commit whose files are missing or unreadable, or whose other inputs changed | that its inputs changed | `resume` after restoring what changed; otherwise a fresh `run` |
| `invalidate_not_committed` | whether the step has an unfinished attempt, its latest attempt failed, it was invalidated, or no step has that identity | `resume` for an unfinished, failed or invalidated step; then, after the warning that a step and every later one run again and workspace files are not rolled back, one `invalidate` command per committed identity in journal order (at most 20) |
| `invalidate_coordinator_committed` | the committed run references or agent turns in the suffix | a fresh `run` |
| `invalidate_must_not_repeat_committed` | the committed never-repeat steps in the suffix | when there is exactly one, `invalidate RUN_ID 'IDENTITY'` of that step itself; a fresh `run` |
| `resume_result_root_changed`, `resume_run_ref_root_changed` | the recorded value; for `resume_result_root_changed`, also the workspace the run was recorded in, when the current run root ends with the recorded relative path (one without `..`), or that the current run root does not name it | `resume` with the `--state-dir` or `--run-ref-root` value that matches the run; for `resume_result_root_changed`, run in the recorded workspace (`cd <that workspace> && `, or without the prefix when that workspace is not named) |
| `evaluated_execution_unavailable` | the reason in one sentence | a fresh `run` |
| `lexical_restore_pending_effect_unsafe` | the step that must not repeat, and that a new run performs it again, so whether the interrupted attempt took effect should be checked first; for a committed step that a plan would cancel: the step, and `invalidate RUN_ID 'IDENTITY'` as the explicit way to let it run again | a fresh `run` |
| `resume_request_missing` | that the run has no rebuild recipe | none |
| `resume_attempt_process_alive` | each unfinished attempt with the process ids still running under it; for an attempt whose interactive task turn's client survives ([providers](providers.md#interactive-task-turns-run---chat)), the command that attaches to type into it; or that this platform cannot show which processes are running | for such an attempt `tmux -S <socket> kill-server` first, then `kill PIDS` (every pid named), then `resume`, which starts the next attempt, or after `invalidate` the same `invalidate` command; where the platform cannot show the processes, a fresh `run`. The tmux commands are built only from an `interactive.json` whose reservation the dashboard's check accepts |
| `spend_cap_reached` | the spent and cap amounts (USD), and that no provider call started | `resume` with `--max-cost-usd` at twice the larger of the two; `resume` without a cap when both are 0 |
| `spend_cap_unmetered` | why the next call cannot be metered (its template, phased step, Codex `/review`, unpriced model or run reference), or how many earlier provider attempts were cut off or have no complete priced usage (the first by attempt directory); then `cause <code>` and its fix: `template_unmetered` (bind the built-in name and start a new run with the cap), `model_unpriced` (an alias or missing model: set the step's `:model` to a model id the price table prices and start a new run with the cap), `step_uncapped` (a run reference, phased provider step or Codex `/review` cannot run under a cap), `attempt_unmetered` (an earlier attempt was cut off or has no complete priced usage) | `resume` without a cap |
| `provider_timeout_nonpositive` | the refused step and that it launched nothing; when the value depends on earlier steps' results, a supposition, not a statement: if it comes from the result of one of them (at most three named in journal order, else the first and "or a later step"; when the journal cannot be read, that their order is not known), correct what that step reads, then invalidate it and resume, since a value's dependencies also hold steps sequenced before it, such as a serial map's earlier items; then, and alone when it has no such dependency, that a value reaching the step through an input, its `:default` included, continues in a new run with it corrected, and one written at or before the step in the source and not an input's default after editing it, through the plan `resume` then prints (no plain `resume` alone is offered: it would reach the same value) | for a supposed result: `invalidate RUN_ID 'IDENTITY'` for each step named, then `resume`; a fresh `run` repeating the recorded inputs, to correct before running; none for the edit, whose `resume` prints `resume --accept-changes=TOKEN` |

| Code | Raised by | Exit | Effect on evidence |
| --- | --- | --- | --- |
| `closed_program_gap`, `compiled_workflow_source_required`, `compiled_workflow_snapshot_conflict`, `command_boundary_closure_missing`, `command_boundary_manifest_invalid`, `command_result_inputs_invalid` | `compile`; `run`; the fresh build of `resume`; `command_boundary_manifest_invalid` also at `run` publication, when a frozen row has a stable-command token that exists as a path inside the workspace and that no declared closure entry covers, or declares a Python module as a single file outside any declared directory ([IO](io.md#evaluated-command-and-provider-io-target-235), "Frozen closures") | 2 | None; `run` creates no run root |
| `form_retired` | `compile`; `run`; the fresh build of `resume`: a list head naming a removed form (`trial`) that no user definition or binding shadows, at every target and also where the entry does not reach it; the message names git tag `archive/dead-executors-2026-11-11` | 2 | None; `run` creates no run root |
| `workflow_lisp_cli_input_unsupported` | `compile` with a flat-route export flag | 2 | None |
| `provider_slash_unsupported` | Binding or the check before a new attempt finds that the available template has no route for the [native command](providers.md#native-provider-commands), or Claude omits the command from its advertised list after launch | 2 at binding, 1 during execution | No run root at binding. A refusal before a new attempt creates no `started` row, directory or dispatch. A launched attempt keeps its evidence and can spend a turn. |
| `provider_text_output_slot_unsupported`, `provider_text_delivery_unsupported`, `provider_bundle_path_source_invalid`, `observer_result_mode` | Source checking of a text slot, incompatible delivery, unproven projection or implicit reviewer | 2 | No execution |
| `provider_final_text_unsupported` | Launch or dry-run preflight, candidate edit preflight or new dispatch with no verified text route. The detail names the adapter, invocation mode and missing capability | 2 at launch or plan preflight, 1 if reached during execution | No dispatch of the refused call. Launch refusal leaves no run root and candidate refusal publishes no edit |
| `prompt_asset_missing`, `provider_template_unknown` | `run` and `run --dry-run`, after binding and before any call: an `asset_file` prompt a provider site uses that does not exist, a template a provider site uses that is not a built-in one (see "Extern targets" above) | 2 | None; `run` creates no run root |
| Workflow input binding failure (a missing, unknown, mistyped or non-finite input): no named code; `run` and `--dry-run` print `Validation error: Workflow input binding failed: <detail>`, `resume` prints `[resume_preflight_failed] Workflow input binding failed: <detail>`; the detail names the input and says why in every case: a missing input is required and has no default, an unknown name is not declared by the workflow (every unknown name is listed), and a value that fails its contract (a mistyped value, a record with a missing or extra field, a missing path, a non-finite `Float`, a failed conversion) gives the violation. When the failing name or value came from the input file (given by `--input-file` or the default `inputs.json`) and no `--input` replaced it, the detail ends with `(from the input file <path>)`; an input file that is not valid JSON or not a JSON object is named in its own `Validation error: Input file <path> ...` | `run`; the fresh inputs of `resume` | 2 | None; `run` creates no run root |
| `resume_preflight_failed` | `resume` refusals without a code of their own: a non-canonical `--run-ref-root`, an input binding failure, an unreadable recipe input file, `--accept-changes` with no unfinished command attempt to accept (last in step 10), or with a token when nothing needs accepting | 2 | None |
| `command_transport_required`, `command_interpreter_missing` | `run` publication (a checked command without argv transport; a bare interpreter that does not resolve on `PATH` or is not launchable), printed as `Validation error: …` | 2 | None; no run root |
| `reserved_run_root_changed` | any writer whose locked run root no longer matches its path: publication, execution, `resume` preflight, `invalidate` | publication and execution 1; `resume` preflight and `invalidate` 2 | Nothing written into the substitute root |
| `memo_inconsistent` | `resume` preflight (including stored authority without command transport); `invalidate`; readers; during execution when evidence is unsettled at a start or at `halt` | 2 (`report`: 1; during execution 1 without a terminal) | None; readers report no outputs |
| `resume_request_missing` | `resume` | 2 | None |
| `resume_editable_acceptance` | either form of `resume --accept-changes` on editable history | 2 | None |
| `resume_pinned_program_changed` | `resume` when the verified source bundle rebuilds to a different checked digest | 2 | None |
| `workflow_execution_target_retired` | `compile`, `run`, `run --dry-run` on an entry through 2.40 (for 2.35–2.40 the message names the guide's migration section and the matching recovery tag); old path child before child publication; flat/staged child execution (`flat_execution_retired` / `staged_execution_retired`) | 2 at public admission; reached run-reference failure follows the evaluated parent's failure contract | No build/run/child publication at admission; a reached evaluated parent retains its own attempt evidence |
| `run_target_retired` | `resume` (with or without `--accept-changes`), `invalidate`, `input answer`/`cancel` and REPL attach on a run whose stored program's `target` is 2.35–2.40; the message names the matching recovery tag and says that `report` still reads the run | 2 (REPL: the session continues; startup exits 2) | None; before any lock, compile or write |
| `workflow_execution_profile_retired` | `resume` including restart/repair, `invalidate` of a retired profile; historical-profile `input answer`/`cancel`; `report` of a run with no evaluated authority (the dashboard shows the same line as a `retired` row and 404s the routes below its page) | 2 | None; before locks or writes |
| `prompt_execution_retired` | Every `prompt run` and `prompt import` mode | 2 | None; before inputs, inference, scaffold/run/session writes or effects |
| `workflow_explain_retired` | `explain`, independent of entry target or export flags | 2 | None; before source/build/export reads or writes |
| `evaluated_execution_unavailable` | `resume --force-restart` on an admitted evaluated run | 2 | None |
| `resume_run_ref_root_changed`, `resume_result_root_changed` | `resume` header/option preflight | 2 | None |
| `resume_program_changed`, `resume_inputs_changed` | `resume` fresh build and inputs; `resume_program_changed` also from `resume --accept-changes=TOKEN` whose plan changed or cannot be accepted; `resume_program_changed` also from `input answer` and `input cancel` while the source is edited and not accepted | 2 | None |
| `resume_interpreter_missing` | `resume` stored authority | 2 | None |
| `interpreter_changed` | `resume` | diagnostic | Logged; execution continues on the pinned path |
| `effect_input_diverged` | `resume` replay of a committed effect or retry baseline; a later reached effect after continuation | 2; later 1 | Preflight: none. Later: stops without a terminal; prior commits kept |
| `lexical_restore_pending_effect_unsafe` | `resume` at an uncommitted `must_not_repeat` command; `resume` whose plan would run a `must_not_repeat` step again (exit 2) | 2; later 1 | As above; the pending start is preserved |
| `resume_run_ref_root_missing` | a run reference reached in replay; reached after continuation | 2; later 1 | Preflight: none. Later: failed terminal where the journal permits; prior commits kept |
| `result_root_missing` | a result-path form reached in replay (header without `result_root`); reached after continuation | 2; later 1 | As above; read-only replay stops at the form with no error row |
| `run_already_active`, `workspace_run_already_active` | `run`, `resume` | 2 | None |
| `spend_cap_reached`, `spend_cap_unmetered` | `run`, `py run`, `resume` with `--max-cost-usd`, before a provider, phased provider, agent-turn or run-reference `started` | 1 | No row; stops without a terminal; prior commits kept |
| `memo_busy` | `invalidate` | 2 | None |
| `invalidate_not_committed`, `invalidate_coordinator_committed` | `invalidate`; `invalidate_coordinator_committed` also `resume` whose plan's cancelled range holds a committed coordinator | 2 | None |
| `invalidate_must_not_repeat_committed` | `invalidate` of a step whose suffix holds another committed never-repeat step | 2 | None |
| `agent_session_unavailable`, `agent_session_diverged`, `agent_policy_mismatch` | a reached agent turn (target 2.38) before its `started` and dispatch of a new turn | 1 during execution; 2 in `resume` preflight | No dispatch; failed terminal where the journal permits |
| `agent_turn_unresolved` | a dispatched agent turn attempt whose completion or result cannot be established | 1 during execution; 2 in `resume` preflight | The `started` stays pending: no `failed` row and no terminal; `resume` reconciles the attempt |
| `agent_turn_result_invalid` | a later agent turn that completed natively with a missing/invalid result | 1 when first classified (`run` or `resume` continuation); 2 on subsequent `resume` preflight | `failed` row with `exit_info {}` and no `violations`; public validation diagnostic contains only logical agent identity and safe code; the attempt files kept |
| `agent_bootstrap_restarted` | `resume` abandoning a first-turn candidate | diagnostic | Logged; the abandoned attempt's `failed` row carries this code with `exit_info {abandoned_attempt, locator}` |
| `invalidate_agent_session_advanced` | `invalidate` over an agent turn attempt whose native session advanced or may have advanced; `resume` whose plan's cancelled range holds such an attempt | 2 | None written |
| `undefined_variables`, `effect_input_invalid` | a reached command's template or input document before its `started` | 1; 2 in resume preflight at a command with a retry baseline | No `started`, directory or dispatch; failed terminal where the journal permits. Against an active commit the same condition is `effect_input_diverged`; with only a prior start the code is kept |
| `command_closure_unreadable` | a reached command's closure before a first attempt (missing, unreadable, cyclic or unsupported entry), or a C4 destination overlap (reason `runtime destination overlaps command closure`); also `run` when a frozen binding's declared closure cannot be read for the header's baseline | 1; 2 at `run` publication (no run header is written) | No `started`, directory or dispatch; failed terminal where the journal permits. Against a prior start or commit a resolution failure is `effect_input_diverged`; a destination overlap keeps this code |
| `frozen_closure_changed` | a reached frozen command (`"frozen": true`, [IO](io.md#evaluated-command-and-provider-io-target-235)) about to be started, or its commit about to be reused (the replay of `resume`), after its evidence is resolved: a declared closure entry differs from the run header's `frozen_closures` baseline, or its binding has no baseline (reason `no baseline for this binding`); the message names the entry, the digest at the start of the run and now, and the step, and for a changed directory the `__pycache__` and `.pytest_cache` directories it now holds; for a binding of an imported configuration, it says that any change to that configuration needs a new run. Also the reason no plan can be accepted for an edited program whose frozen bindings or their declared entries differ from the baseline (the refusal stays `resume_program_changed`, exit 2) | 1 during execution; 2 in `resume` preflight (a commit's replay or a retry baseline) | No `started`, directory or dispatch; failed terminal where the journal permits. `resume` offers no plan, and no form of `--accept-changes` admits a changed frozen closure. Recovery (printed): restore the named entry to its digest at the start of the run, then `resume`, which continues with nothing cancelled; or, only if the edit is yours, start a new `run` to adopt an edited check |
| `input_file_read_failed`, `asset_file_read_failed` | a reached provider or agent turn whose declared prompt file is missing or unreadable, before its `started`; a plain `run` refuses a missing `asset_file` at launch instead (`prompt_asset_missing`, "Extern targets" above), so `asset_file_read_failed` is for one that becomes unreadable after launch or is reached by `resume` | 1; 2 in `resume` preflight at a pending start | No `started`, directory or launch; failed terminal where the journal permits. Against an active commit the condition is `effect_input_diverged`; with only a prior start (failed or pending) the code is kept |
| `provider_timeout_nonpositive` | a reached provider or agent turn whose `:timeout-sec` from a name or a field resolves below 1, before its `started` (a literal is checked at compile time) | 1; `resume` reaches the same value and exits 1 again | No `started`, directory or launch; failed terminal where the journal permits |
| `provider_two_turn_unsupported` | a reached `:delivery :two-turn` provider whose template, looked up as it will be launched, has no session support with a fresh and a resume command and a Claude, Codex, Pi or agy stream ([providers](providers.md#two-turn-contract-delivery)), before its `started`; the message names the template | 1 | No row, directory or launch; stops without a terminal; never a one-turn fallback |
| `duplicate_artifact_name`, `prompt_output_position_destination_collision`, `prompt_output_position_contract_mismatch` | a reached provider, phased provider or agent turn about to be started, before its `started` (not a pending agent turn whose completed work is recovered), whose output slot is named like an artifact that every result has (`duplicate_artifact_name`: a record's fields; a union's discriminant, its shared fields and the fields every variant has, while a field that only some variants have is checked after launch against the variant returned), whose two output slots, or one slot and the result bundle, resolve to one destination (`prompt_output_position_destination_collision`), or whose slot path resolves outside the workspace, for example through a link an earlier step made (`prompt_output_position_contract_mismatch`) | 1; on `resume` at an open phased step, 1 after its old attempt is cleaned up, abandoned and, when pending, closed `failed` with this code; 2 in `resume` preflight at a plain provider's pending start, or at an agent turn's pending start with nothing to recover | No `started`, directory or launch; failed terminal where the journal permits. Not checked against an active commit: a row committed before the check replays. Inside `provider_result_invalid`, `duplicate_artifact_name` remains a violation type of the after-launch check |
| `effect_attempt_path_exists`, `effect_attempt_allocation_failed` | attempt allocation after `started` | 1 | `failed` row with `exit_info {errno}`; the existing directory is preserved; failed terminal where permitted |
| `provider_slash_result_invalid` | A [native command](providers.md#native-provider-commands) whose verified reply is unavailable for publication or whose result cannot be created exclusively | 1 | `failed` row with `exit_info {}`. The attempt files are kept. |
| `command_exit_nonzero`, `command_result_missing`, `command_result_unreadable`, `command_result_contract`, `command_result_projection`, `command_module_origin_mismatch`, `command_closure_written`, `provider_preparation_failed`, `provider_exit_nonzero`, `provider_timeout`, `provider_result_missing`, `provider_result_unreadable`, `provider_result_invalid`, `provider_result_contract`, `provider_result_projection` | a dispatched attempt (no timeout is applied to an evaluated command, so `command_timeout` is not raised on this route) | 1 | `failed` row (`exit_info` where [State](state.md#memo-records) gives one; an agy fork step that fails before the call's first launch is `provider_preparation_failed` with `exit_info.error` `{"type": "agy_fork_failed", "reason": R}`, `R` as [providers](providers.md#agy-fork) lists; `violations` for ordinary-provider `provider_result_invalid`; a first Agent turn's `provider_result_invalid` instead has `exit_info {}`, no `violations` and only logical agent identity/safe code in its public validation diagnostic) and the attempt files kept; failed terminal where permitted; `resume` retries at the next ordinal under the class-specific rules above |
| `evaluated_execution_failed` | a command `result.json` that fails its declared contract (`failed` row with `exit_info {}` and `violations`); any other failure during evaluation that carries no code of its own; the `failed` code of a run reference that fails before its child | 1 | As above |
| `pure_expr_*` (a pure operator or refinement failure, for example `pure_expr_division_by_zero`, or `pure_expr_operand_type_mismatch` at a result-path form whose run root is not under `.orchestrate/runs`), `provider_result_path_missing` (a result-path form whose producer is not in scope) | `run`; continuation of `resume` (reached in resume replay it is a refusal, exit 2) | 1 | Failed terminal carrying that code; no `failed` row, since no effect is involved; read-only replay reports the run as it stands |
| `view_write_failed` | derived-view replacement after an append | `run`/`resume` 1; `invalidate` 2 | The appended record stays authority; no `failed` row or terminal; readers reconstruct the view |
| `memo_torn_tail`, `memo_write_failed`, `memo_sync_failed`, `memo_changed` | journal append or tail repair | 1 during execution; 2 in `resume` tail repair and in `invalidate` | No partial record is authority; a complete row that survived a failed sync still consumes its ordinal |
| (no code) | an I/O failure during initial authority publication | 1 | Nothing dispatched; printed as `Unexpected error` with the errno (a named code is a recorded follow-up) |
| `accept_changes_unreached` | `resume --accept-changes` at the end of preflight, when an unproven command attempt that replay has not reached yet (as after an `invalidate`) will be accepted without a rehash | diagnostic | Logged before execution, followed by one `  <identity>: <reason>` line per attempt (at most 20, then `  ... and N more`) |
| `changes_accepted` | `resume --accept-changes=TOKEN`, once its record is durable | diagnostic | Logged with the token, followed by the plan |
| `effect_rerun` | `resume` retrying an uncommitted attempt | diagnostic | Logged with the earlier attempt ordinals once the retry's `started` row is durable, so after its `run` and `start` lines; a retry whose declared files changed (accepted under step 10) ends with ` changed_files=<names>`, comma-separated |
| `parallel_workspace_shared` | a parallel map whose items resolve to one working directory, before any item starts | 1 | No `started` row or dispatch; failed terminal |
| `parallel_workspace_missing` | a parallel map item whose working directory does not exist or is not a directory, before any item starts; the message names the item's index and the directory | 1 | No `started` row or dispatch; failed terminal; `resume` runs the map once the directory exists |

The message of a result that violates its contract (a provider's or command's
`result.json` or output bundle, for example `provider_result_invalid`) has one
part per violation, joined by `; `: `<type>: <message>`, followed by
` (value <v>, path <p>)` with whichever of the two the violation records, so
`missing_target: relpath target does not exist (value "reviews/x.md")`. Each
of `<v>` and `<p>` is one line of JSON (a string is quoted; U+0085, U+2028
and U+2029 are escaped as `\u` sequences, other non-ASCII text is kept), cut to 120
characters ending in `...`. The `failed` row's `violations` are unchanged; the
console's `[code]` line, `report` and the dashboard show this message.

<a id="workflow-lisp-repl-targets-235-and-236"></a>

### Run fork and tune (prototype)

`run --snapshots DIR` copies the workspace before each provider step;
`orchestrator fork` continues a copy of a finished run from one provider step
with one setting changed, in the workspace as it was before that step and at
the parent's path; `orchestrator tune` forks at each provider step with the
parent's setting and with candidate settings, lets the pipeline's own check
decide, and runs the combined choice whole. The governing design is
[Run fork and tune](../docs/design/run_fork_and_tune.md) (contracts S1 to S5,
F1 to F9, T1 to T9); this section states what is built. Availability:
prototype, implemented and tested on stand-in agents only; no real provider
CLI has run a fork. The parser accepts `fork` and `tune` and
`orchestrator --help` prints a line for each; its usage line does not name
them while they are a prototype ([design §13](../docs/design/run_fork_and_tune.md#13-decisions-for-the-coordinator)).
A fork is a continuation of a copy in the sense of
[program-search boundary invariant 1](../docs/design/workflow_lisp_program_search_boundaries.md#1-immutable-generation-boundaries);
the design's [conformance table](../docs/design/run_fork_and_tune.md#15-conformance-with-the-program-search-boundaries)
checks these commands against it.
Linux with `bwrap` (bubblewrap) only. Owners:
`orchestrator/workflow/evaluated/snapshots.py`,
`orchestrator/cli/commands/{fork,tune}.py`, `orchestrator/cli/main.py`.
Evidence: `tests/test_workflow_evaluated_snapshots.py`,
`tests/test_cli_fork.py`, `tests/test_cli_fork_refusals.py`,
`tests/test_cli_tune.py`, on the stand-in pipeline of `tests/fork_tune_kit.py`.

```text
orchestrator run WORKFLOW ... --snapshots DIR
orchestrator resume RUN_ID ... --snapshots DIR
orchestrator fork RUN_ID --at SITE (--provider ROLE | --model M | --effort E)... --snapshots DIR --into FORK_DIR [--no-run]
orchestrator fork RUN_ID --at SITE --rerun --snapshots DIR --into FORK_DIR [--no-run]
orchestrator fork --continue FORK_DIR
orchestrator tune RUN_ID --snapshots DIR --candidates FILE --out OUT [--check SITE[:FIELD]] [--verify CMD]
  [--repeats K] [--confirm N] [--max-calls N] [--max-cost-usd USD]
```

- Snapshots. `--snapshots DIR` is accepted by `run` and `resume` (not by
  `py run`). The parser resolves DIR against the working directory and
  refuses one at or inside the workspace with `snapshot_root_inside_workspace`
  (exit `2`, a usage error, before any run state). With the flag, before the
  `started` row of an effect, when the journal has no pending start, the
  runtime copies the workspace: once when the journal has no `started` row at
  all (the run's first effect, `identity` null), and once before the first
  attempt of each `provider` effect (one whose identity has no `started` row
  yet). A retry, an effect reached while another attempt is pending (a
  parallel map's siblings) and every other effect class get no copy. When the
  run's first effect is a provider step, the two copies taken before it are
  identical. A copy is `cp -a --reflink=auto` of the workspace's entries
  without the directory that holds the run root (`.orchestrate/runs` by
  default), written to `DIR/<run id>/<seq>/`, where `seq` is one more than
  the highest numbered directory there; then one row is appended to
  `DIR/<run id>/index.jsonl`: `seq`, `identity`, `journal_bytes` (the
  journal's length then) and `journal_sha256` (of those bytes). A copy
  without a row is not a snapshot. When the workspace's git repository lies
  outside it (as `git rev-parse` reports it there) the invocation warns on
  stderr that a fork of the run will be refused (`fork_git_outside_workspace`). A copy that fails stops the invocation
  with `snapshot_failed` (exit `1`) before the attempt is reserved: no row,
  no terminal, and `resume --snapshots DIR` continues. The flag is not
  stored; the runtime never reads a snapshot or the index; a run without the
  flag writes the same journal, program, header, view and attempt files as
  before (pinned against the base tree by a stand-in run under a fixed run
  id). An invocation without the flag adds no snapshot, and a later fork at a
  step it reached is refused (`fork_snapshot_missing`).
- `fork`. The parent is `.orchestrate/runs/RUN_ID` of the working directory
  (`fork` has no `--state-dir`), and SITE is a site key of its program, with
  `[*]` for a loop or map index. At least one of `--provider`, `--model` and
  `--effort` is named, or `--rerun`. The refusals of the table below are
  checked first, without writing. Then `FORK_DIR/workspace` is made from the
  snapshot taken before the parent's first effect of SITE, plus a copy of the
  parent's run root at its place that holds only what existed when that
  snapshot was taken: the journal cut to the row's `journal_bytes`, the
  attempt directories of the effects whose `started` row lies before that
  offset, and no `state.json` (the continuation publishes it again); so no
  step of the fork can read what the parent's later steps recorded. The edit
  replaces, in a copy of the source:
  the role symbol after `(provider-result` at the call form's recorded
  position, read from the source text (the checked program records the
  provider template, not the role), and the `:model` and `:effort` string
  literals at their recorded positions. A source inside the workspace is
  edited in the fork's copy, taken from the snapshot; a source outside it is
  written to `FORK_DIR/sources/<n>/<name>` and bound read-only at its own
  path. In a separate process inside the namespace (below), the edited
  program must differ from the parent's at SITE only, and the plan of
  [edit and continue](#evaluated-execution-target-235) must have the
  snapshot's effect as the only one that runs first and keep exactly the
  commits before `journal_bytes`. With `--rerun` nothing is edited: the run's
  own program must have nothing to accept over the cut journal (no kept
  step's input changed), and plain `resume` continues it from SITE. `FORK_DIR/fork.json` records: `parent`
  (`workspace`, `run_id`, `program_digest`, `journal_bytes`,
  `journal_sha256`: the whole journal when the fork was made), `snapshot`
  (`root`, the snapshot directory; `seq`, `identity`, `journal_bytes` and
  `journal_sha256`: the cut and the digest of the parent's journal bytes
  before it, which forks of one prefix share), `site`,
  `hidden` (the snapshot directory and each `--hide DIR`), `changes`
  (`setting`, `before`, `after`; empty for `--rerun`), the fork's
  `program_digest`, the plan `token` (null for `--rerun`) and `binds` (each
  edited outside source's copy and original path; with `--rerun`, SITE's
  source outside the workspace at its own path). It is the fork's lineage
  record and `FORK_DIR` is what identifies the fork, which carries its parent's
  run id. The runtime never reads it. The
  fork then runs `resume RUN_ID --accept-changes=TOKEN --no-chat` (`--rerun`:
  `resume RUN_ID --no-chat`) in the namespace; continuations always launch
  calls with their input closed, whatever the parent used, which changes no
  digest. Exit status: the continued run's (`0` when it completed, whatever
  its value; `1` when it failed), or `2` for a refusal, after which
  `FORK_DIR` does not exist, except for `fork_destination_exists`, which
  leaves the existing directory as it was. `--no-run` stops once the fork is
  made and prints `fork made in FORK_DIR; continue it with: <launcher> fork
  --continue FORK_DIR`. `fork --continue FORK_DIR` resumes the fork in its
  namespace: with `--accept-changes=TOKEN` while the fork's journal has no
  `rebased` record (a fork made with `--no-run`), plain `resume` after (a
  continuation that was interrupted). The continuation's stderr is passed on
  with paths at the parent's workspace shown at `FORK_DIR/workspace` and
  without `resume`'s lines that name `resume RUN_ID` (on the host that is the
  parent's run); a fork that did not complete ends with one line naming
  `FORK_DIR/workspace` and `fork --continue FORK_DIR`. `resume` and
  `invalidate` run on the host in a fork's workspace copy (a directory named
  `workspace` with a `fork.json` beside it, without `--state-dir`) are refused
  with `fork_workspace_outside_namespace`, naming `fork --continue`; the limit:
  a copy moved away from its `fork.json`, or reached through `--state-dir`, is
  not recognised, and its steps would run outside the namespace. A fork never
  writes its parent's workspace, run root, source or snapshots.
- The namespace. Every process of a continuation runs under
  `bwrap --dev-bind / / --tmpfs DIR [--tmpfs HIDDEN ...] --bind
  FORK_DIR/workspace PARENT_WORKSPACE [--ro-bind COPY ORIGINAL ...]
  [--ro-bind FORK_DIR/fork.json FORK_DIR/fork.json] --unshare-pid --proc /proc
  --chdir PARENT_WORKSPACE --die-with-parent`, so it sees the fork's workspace
  at the parent's absolute path, sees an empty directory in place of the
  snapshot directory and of each `--hide DIR` (`tune` hides its OUT, and so
  the other forks and its log), cannot write the fork's record once it is
  written, and every process it starts ends when the command
  ends or when the `fork` (or `tune`) that started it dies, by any signal. It
  is not a sandbox ([security](security.md#fork-namespace)).
- Stopping. SIGTERM, SIGKILL or Ctrl-C of `fork` leaves no process of the
  continuation; `fork --continue FORK_DIR` then continues it. A second
  `--continue` while one runs is refused by the workspace lock
  (`workspace_run_already_active`). `tune` starts each `fork` so that it dies
  with `tune` by any signal; SIGTERM, SIGHUP and Ctrl-C stop `tune` cleanly: the fork
  in flight is stopped and its workspace removed, `[tune_interrupted]` is
  printed, the report of what was done follows, and the exit is `130`.
- A fork's own cost. A fork's run root carries the parent's run id and the
  parent's journal up to the snapshot, so `report` on it counts the parent's
  attempts before SITE too. Its own attempts are those whose `started` row
  lies at or after the snapshot's `journal_bytes` in `fork.json`;
  `orchestrator.cli.commands.fork.own_usage(FORK_DIR)` returns their count
  (`calls`) and their summed usage and priced cost, as `report` prices
  ([providers](providers.md#metered-templates-and-usage)). A fork is an
  `inherited` execution: its journal holds results its parent committed (with
  `--rerun`, under the same program). No line that reports a program as
  confirmed counts one.
- `tune`, preparation. The parent must have completed with the check passing
  (and `--verify`, run in a copy of the parent's workspace, exiting 0), else
  `tune_parent_not_passing` (exit `2`). The check is found by type, not by
  name: a `command` site whose result is a record with a `Bool` field.
  `--check SITE[:FIELD]` names one; without it the program must hold exactly
  one such site with exactly one such field. A run passes when its journal
  ends with a completed terminal and the field is true in the site's last
  committed value. For a fork only the check commits it made itself count,
  those at or after its snapshot's `journal_bytes`: a fork that does not
  reach the check fails, its row has `check_reached` false, and the table
  says `check not reached`. FILE is a JSON list of `{"provider", "model", "effort"}`
  strings, in the order to prefer on equal cost, each role bound by the
  run's provider manifest. A candidate may name another vendor's role; it is
  screened exactly like any other. The sites are the provider sites the
  parent reached, ordered by the parent's priced cost at the site (summed
  over its effects), largest first, unpriced last, ties by journal order,
  later first. A site whose role or settings are not literals at the call
  form is listed as not tunable with `fork`'s code and is not screened.
  Before any step runs, `tune` makes every fork the screen will need (the
  control and each candidate that differs from the site's setting, at every
  tunable site) with `fork --no-run`, and deletes it; any refusal refuses the
  tune with `tune_site_refused` (exit `2`), naming the site and the fork's
  code.
- `tune`, the screen. Per site in order: `--repeats K` (default 1) forks
  with `--rerun` (the control), then K forks per candidate; a candidate's
  forks stop at its first failure. When a control fork does not pass, the
  site is `unstable`, keeps the parent's setting, and no candidate is tried.
  A candidate holds when all K of its forks pass and its mean run-equivalent
  cost is below the control's (a dearer passing setting is listed as
  `passes, not cheaper`); the site's choice is the
  holding candidate with the lowest mean run-equivalent cost (the parent's
  priced cost before the site's first effect plus the fork's own cost),
  first in FILE on a tie; with none, the site keeps the parent's setting.
  Every cost `tune` compares, here and in the confirmation, is
  cache-neutral: input tokens, cache reads and cache writes all at the
  model's plain input rate, output at the output rate. A metered price
  includes cache effects (a control that repeats the parent's setting reads
  a cache the parent warmed; a candidate writes it afresh), so what a
  setting costs would depend on what ran before it. The metered cost is
  still logged and reported beside it, and `--max-cost-usd` caps metered
  cost.
  `OUT/tune.jsonl` holds one row per fork (`tag` `inherited`) and per
  confirmation run (`tag` `whole`): `site`, `setting` (`control`, the
  candidate, or `tuned`), the fork or confirmation directory, `exit`,
  `check`, `check_reached`, `verify` (null without `--verify`), `pass`, `own_calls`,
  `metered` (every provider attempt has complete priced usage),
  `own_cost_usd`, `run_equivalent_calls`, `run_equivalent_usd` (metered),
  `own_neutral_usd`, `run_equivalent_neutral_usd` (cache-neutral),
  `cache_read`, `cache_write` (the run's own cache tokens); a
  confirmation row also has `run_id` and `run_root`. A fork's workspace is
  deleted once its row is written; its run root and `fork.json` are kept.
  Each fork's output is in `OUT/forks/<n>.log`.
- `tune`, the whole run. The chosen settings are written as `OUT/tuned.patch`,
  a unified diff of the parent's source as it ran (paths `a/<relative>` and
  `b/<relative>` for a source in the workspace, the absolute path for one
  outside it). The patched program is run `--confirm N` times (default 1) as
  new runs: each from a copy of the run's first snapshot in `OUT/confirm-<i>/`,
  under the parent's recipe (source, roots, manifests, inputs), with
  `--no-chat`, in the namespace at the parent's path. Confirmation workspaces
  are kept. When no site changed, nothing is patched or confirmed. The patch
  is confirmed when `--confirm N` whole runs, at least one, were made, every
  one passed, and their mean cache-neutral cost is below the parent's: the settings
  are chosen on forks, for passing and for costing less, and both are
  confirmed on whole runs only.
- `tune`, `--verify CMD`. CMD is split as a shell splits words and run
  without a shell, in a run's final workspace inside its namespace; a run
  passes only when the check passes and CMD exits 0, and both answers are
  logged. CMD is an argument of `tune` and is written to no file of OUT or of
  any workspace.
- `tune`, caps. Before each fork or confirmation run, `tune` stops with
  `tune_cap_reached` (exit `1`) when its own provider calls so far plus the
  calls that run would make (the parent's provider commits from the site on;
  for a confirmation, the parent's provider calls) would pass `--max-calls`,
  or when its own priced cost has reached `--max-cost-usd`. A fork or
  confirmation run with an attempt whose usage is unknown, incomplete or
  unpriced stops it with `tune_unmetered` (exit `1`) after its row. A run in
  flight can pass the cost cap by its own cost. Before any fork, a parent
  attempt without complete priced usage, or a candidate model the price
  table does not price, refuses the tune with `tune_unmetered` (exit `2`).
- `tune`, the report, on stdout after the screen (also after a stop, for what
  was done), each line led by one word, columns separated by two or more
  spaces: `tune` (run id, program digest), `check` (site and field),
  `parent` (provider sites reached, calls, metered and cache-neutral cost),
  `order`, one `skip`
  line per site that is not tunable, a table led by `site` with one row per
  setting tried (pass count, own calls, own metered cost, mean run-equivalent
  metered cost, mean run-equivalent cache-neutral cost, own cache reads and
  writes as `read/write` tokens, the change against the parent's
  cache-neutral cost or `check failed` or
  `unstable`, and `chosen`; a row with an unmetered fork shows `-` for the
  costs and cache tokens and `unmetered` in place of the change, and `screen` counts the
  unmetered forks it did not price), `screen` (forks, their calls and cost, then the
  same forks as whole runs priced from the parent's recorded usage), `tuned`
  (the patch and how many sites changed, or that none did), `confirm` (whole
  runs, passes, calls, metered and cache-neutral cost), `result` (passes of the whole runs, their
  mean cache-neutral cost as a share of the parent's, and that the confirmation is on
  the same task and parent that chose the settings and is not held-out
  evidence), and `combined` when some
  whole run failed although every chosen setting passed at its own site.
  After a stop (a cap, `tune_unmetered`, `tune_interrupted`) a `stopped`
  line gives the code and how many tunable sites were not screened; when the
  stop came before the patch was written it says nothing is patched or
  confirmed, and no `tuned`, `confirm` or `result` line is printed. `chosen`
  marks only sites screened to their end. Only whole runs reach the `result` line; fork rows are screening
  evidence. Prices are the attempts' recorded usage times the packaged price
  table at ordinary rates, as `report` prices; a missing or incomplete usage
  stops the tune instead of counting as zero. Exit `0` once the report is
  printed, or `1` when a patch was written and not confirmed (a whole run of
  the patched program failed, the whole runs' mean priced cost is not below
  the parent's, `--confirm 0`, or a stop before the whole runs
  were made): the `tuned` line, the `result` line when there is one, and
  `[tune_not_confirmed]` on stderr say the patch is not confirmed; a patch that
  was not confirmed is never reported as a result.

| Code | Command | Exit | What it changes |
| --- | --- | --- | --- |
| `snapshot_root_inside_workspace` | `run`, `resume`, `fork`, `tune` (`--snapshots` at or inside the working directory) | 2 | Nothing: a usage error before any run state |
| `snapshot_failed` | `run`, `resume` with `--snapshots`, before a provider attempt is reserved | 1 | No row, no terminal; the copy's directory may remain without an index row; `resume` continues |
| `fork_destination_exists` | `fork` | 2 | Nothing; the existing directory is left as it was |
| `fork_destination_inside_parent` | `fork`: `FORK_DIR` lies at or inside the parent's workspace or the snapshot directory | 2 | Nothing |
| `fork_workspace_outside_namespace` | `resume`, `invalidate` without `--state-dir`, in a directory named `workspace` with a `fork.json` beside it (a fork's workspace copy, on the host) | 2 | Nothing |
| `fork_run_not_found` | `fork`: the working directory's `.orchestrate/runs` holds no run RUN_ID (a mistyped id, or a run under `--state-dir`) | 2 | Nothing |
| `fork_git_outside_workspace` | `fork`: `git rev-parse --absolute-git-dir --git-common-dir`, run in the workspace with the environment the steps get, names a directory outside the workspace (a worktree, a workspace inside a clone, `GIT_DIR`, a `.git` linked elsewhere); no git or no repository is no refusal; `run` and `resume` with `--snapshots` warn of it on stderr | 2 | Nothing |
| `fork_parent_running` | `fork`: a writer holds the parent's `run.lock`, or its journal has a pending start; or, while the run root is copied under that lock, the journal changed after the fork was prepared | 2 | Nothing |
| `fork_parent_edited` | `fork`: the parent's journal holds a `rebased` or `invalidated` record (a fork of a fork included), or the working directory is a fork's workspace copy (a directory named `workspace` with a `fork.json` beside it; a `--rerun` fork's journal holds neither record) | 2 | Nothing |
| `fork_site_unknown`, `fork_site_not_provider`, `fork_site_not_reached` | `fork`: SITE is not a site key, not a provider site, or the parent started no effect of it | 2 | Nothing |
| `fork_setting_value_invalid` | `fork`: a `--model` or `--effort` value is not printable ASCII | 2 | Nothing |
| `fork_setting_not_literal`, `fork_provider_unbound` | `fork`: a named setting is not a string literal at the call form, or the call form is not `provider-result`; `--provider` names a role the manifest does not bind | 2 | Nothing |
| `fork_no_change`, `fork_edit_not_local` | `fork`: no setting named, every named setting already has that value, or the edited program differs at no site; it differs at a site other than SITE (a literal shared through a procedure) | 2 | No fork directory |
| `fork_snapshot_missing`, `fork_snapshot_stale` | `fork`: the index has no row for the site's first effect; the parent's journal no longer starts with the bytes the row digests | 2 | Nothing |
| `fork_class_unsupported` | `fork`: the parent's program holds a run reference, a host request, an agent, an agent turn or a parallel map | 2 | Nothing |
| `fork_cut_moved` | `fork`, in the namespace: the plan runs another effect first or cancels a commit before the snapshot (a later step rewrote a file an earlier step read); `--rerun`: the restored workspace changes a kept step's input | 2 | No fork directory |
| `fork_same_path_unavailable` | `fork`, `fork --continue`, `tune`: `bwrap` is not on `PATH`, or `bwrap --dev-bind / / --bind WS WS true` fails | 2 | Nothing |
| `tune_run_not_found` | `tune`: the working directory's `.orchestrate/runs` holds no run RUN_ID | 2 | Nothing |
| `fork_usage` | `fork` without RUN_ID, `--at`, `--snapshots` or `--into` (and without `--continue`) | 2 | Nothing |
| `tune_check_missing`, `tune_check_ambiguous` | `tune`: no check by contract, or `--check` names none; several sites or fields qualify | 2 | Nothing |
| `tune_parent_not_passing` | `tune`: the parent did not complete with the check (and `--verify`) passing | 2 | Nothing |
| `tune_candidates_invalid` | `tune`: FILE is not a list of `{provider, model, effort}` strings of printable ASCII, or names an unbound role | 2 | Nothing |
| `tune_out_exists` | `tune` | 2 | Nothing |
| `tune_first_snapshot_missing` | `tune`: the index has no snapshot taken before the run's first effect (the invocation that started the run had no `--snapshots`), where the whole runs of the tuned program start | 2 | Nothing |
| `tune_out_inside_parent` | `tune`: OUT lies at or inside the parent's workspace or the snapshot directory | 2 | Nothing |
| `tune_site_refused` | `tune`: a fork of the preflight was refused (exit 2, before any step runs), or a fork of the screen was refused (exit 1) | 2 or 1 | Preflight: OUT holds an empty log. Screen: rows so far kept |
| `tune_cap_reached`, `tune_unmetered` | `tune`, before a fork or confirmation run; after a run whose usage cannot be priced | 1 | Rows so far kept; the report of what was done is printed, with its `stopped` line |
| `tune_unmetered` | `tune`, before any fork: a parent attempt without complete priced usage, or a candidate model the price table does not price | 2 | Nothing |
| `tune_not_confirmed` | `tune`: a patch was written and not confirmed: a whole run of the patched program failed, the whole runs' mean priced cost is not below the parent's, `--confirm 0`, or a stop before `--confirm` whole runs were made | 1 | Nothing more: the report is printed and `tuned.patch` kept, not confirmed |
| `tune_interrupted` | `tune`, on SIGTERM, SIGHUP or Ctrl-C | 130 | The fork in flight is stopped and its workspace removed; rows so far kept; the report of what was done is printed, with its `stopped` line |

<a id="workflow-lisp-repl-targets-235240"></a>

### Workflow Lisp REPL (target 2.41)

`repl` loads an evaluated Workflow Lisp module, inspects its declarations and
expression types, attaches to a checked run and accepts pure expressions in
the captured lexical environment. It uses the
ordinary frontend and closed evaluator; it adds no source definitions,
operator semantics or persistence format. Owners are
`orchestrator/cli/commands/repl.py`, `orchestrator/workflow_lisp/repl_expr.py`,
`orchestrator/workflow_lisp/repl_inspect.py`
and `orchestrator/workflow/evaluated/capture.py`; behavioral integration coverage
is `tests/test_workflow_evaluated_repl.py` and
`tests/test_workflow_evaluated_repl_introspection.py`. See the
[REPL design](../docs/design/workflow_lisp_repl.md),
[introspection design](../docs/design/workflow_lisp_repl_introspection.md) and
[author recipe](../docs/lisp_workflow_drafting_guide.md#inspect-a-run-with-the-workflow-lisp-repl).

```text
orchestrator repl [WORKFLOW] [--entry-workflow NAME] [--source-root DIR ...]
  [--provider-externs-file JSON] [--prompt-externs-file JSON]
  [--imported-workflow-bundles-file JSON] [--command-boundaries-file JSON]
  [--run-id RUN_ID] [--state-dir DIR]
:load PATH [the same frontend flags]
:run [--input NAME=VALUE ...] [--input-file JSON] [--state-dir DIR] [--run-ref-root DIR]
:attach RUN_ID
:bindings
:result
:where [NAME]
:browse
:info NAME
:source NAME
:type EXPR
:help
:quit
```

The frontend flags have the same meanings as `compile` and `run`. Startup
loads `WORKFLOW` before attaching `--run-id`. `:load` publishes the ordinary
closed-program build bundle; failed compilation reports ordinary rendered
diagnostics and retains the previous module. `:run` requires a loaded module,
uses public run option/input parsing and `run_workflow`, and forwards the
session state directory unless the command overrides it. It attaches the
returned run root after public execution releases its writer locks. This
explicit command has ordinary run effects, lock ownership and evidence writes.

`:attach` resolves `RUN_ID` under `.orchestrate/runs`, or the session's
`--state-dir`, and reads checked `run.json`, `closed_program.json` and one
`memo.jsonl` prefix through `WorkspaceFiles`, then each
`closed_program.<digest>.json` that prefix's `rebased` records name. It uses stored bound inputs and
ordinary memo reduction, replay commit checks and completed-terminal validation.
It takes no writer lock, launches no effects and neither repairs/appends the
memo nor publishes a derived view. `state.json` is not authority. Attachment
captures a prefix, not a live subscription to a running writer. A run whose
stored program's `target` is 2.35–2.40 refuses with `run_target_retired`
before the capture; `report` reads such a run.

A loaded module's program digest must match the run's current program (the
last `rebased` record's, else the header's). A mismatch reports
`resume_program_changed` and clears attachment. Without a loaded module,
attachment rebuilds the durable `resume_request` in memory using the ordinary
resume build request and `prepare_closed_program_bundle`; no build artifact
or cache is published. Missing recipe reports `resume_request_missing`, and
changed fresh program reports `resume_program_changed`. Fresh input files are
not rebound for inspection. A matching explicitly loaded module allows reading
a historical run without a recipe. Ordinary checked-authority, memo and compile
errors retain their codes.

The four module inspection commands require a loaded or recipe-reconstructed
module, and work without running it or attaching a run:

| Command | Output and scope |
| --- | --- |
| `:browse` | Module name, target, selected entry, loaded/reconstructed source label and per-file snapshot revisions, imports/aliases, then visible names grouped by kind. |
| `:info NAME` | Every matching declaration's kind, accepted spellings, declaring module and source location, followed by its known contract. |
| `:source NAME` | Every matching exact authored declaration form, labelled with kind, module, path/location and loaded/reconstructed snapshot revision. |
| `:type EXPR` | Two stdout lines: `type: <rendered type>`, then `effects: <rendered inferred effect set>` when complete. An unresolved generic call instead prints `effects: incomplete (<unresolved names>); known <rendered known effect set>`. Ordinary frontend analysis only; no authored-restriction display, lowering or evaluation. |

Coverage is named types, functions, procedures, workflows, prompts and externs.
`:info` shows record fields; union type parameters and variants/fields; enum
members; path kind, `under` constraint and existence requirement; builtin type identity; callable
parameter/return types and available inferred effects; and prompt slots in
declaration order with kind, refinement, output role and return type.
Procedure `:info` separates `restriction: omitted` or the authored checked
restriction from `inferred effects`, and reports `effect status: complete` or
`effect status: incomplete (<unresolved names>)`. This is declaration inspection;
`:type` reports expression inference without the authored restriction. Externs
show declared provider/prompt kind and unavailable contract facts; no manifest
payload, provider arguments, credentials or external prompt-file contents are
displayed. `:source` on a `defprompt` includes its authored template, rather
than a rendered invocation.

Kinds/names sort deterministically; contract fields, variants, parameters and
slots keep declaration order. Aliases of one canonical identity share a row
or section. A spelling present in distinct compiler namespaces returns every
match labelled by kind; same-namespace ambiguity retains the compiler refusal.
Imports and aliases follow the entry module's actual compiler resolution,
including qualified spellings available beyond an unqualified `:only`
selection. This is neither project-wide discovery nor implicit module loading.
Help and browse state the exclusions: macros, schemas, resources, transitions,
operator documentation, applied generic type syntax as `NAME`, generated local
definitions and specializations. Builtin named types are inspectable; missing
facts are explicitly unavailable.

`:info` and `:source` query module declarations independently of captured
values. A run-local value belongs in `:bindings` or `:type EXPR`. Type queries
use supported captured lexical type refs when attached, with ordinary shadowing;
without attachment, run-local names retain `name_unknown`. Effectful type
queries report inferred effects without provider dispatch or run creation.
Ordinary target-dependent frontend diagnostics still apply, including constant
division-by-zero diagnostics; a runtime-only failure is never evaluated by
`:type`. Synthesized runtime variant-case values supply no additional proof.

`:browse` takes no arguments. `:info`/`:source` require exactly one
S-expression reader symbol, rejecting strings, lists and additional datums
with `repl_command_invalid`. `:type` sends the untouched command remainder to
the ordinary reader, preserving Lisp strings, escapes and spaces; zero or
multiple expressions report `repl_expression_arity`, and malformed syntax keeps
the ordinary reader diagnostic. `:load`/`:run` retain shell-style parsing.

Source comes from the accepted compiler read snapshot, with CRLF/CR normalized
to LF as the reader does. It includes the full declaration and its internal
comments; surrounding comments outside the form are excluded. Inspection
performs no fresh source or extern-payload reads. Editing/deleting files after
load leaves the retained source unchanged; successful load replaces source and
context together, and failed load preserves the previous module/snapshot and
compatible attachment. Builtins, externs or definitions without provable exact
authored spans refuse `repl_source_unavailable`; there is no filesystem fallback.
All source matches are validated before output: any unavailable match refuses
with all unavailable matches named and no partial source.

Explicit load labels source `loaded snapshot`; recipe-only attachment labels it
`reconstructed module source`. A matching program digest proves semantic
compatibility, and does not prove that reconstructed comments/formatting are
the historical text of the run. There is no persistent source archive.

Expressions are one datum per input line and require attachment. Lexical
shadowing chooses the innermost binding; compiler names beginning with `%`
are hidden. Ordinary field/list operations and pure module `defun`/`defproc`
calls are admitted. Equality `=` / `!=` retains the
[ordinary frontend §10.2](../docs/design/workflow_lisp_frontend_specification.md#102-closed-pure-expression-surface)
contract for supported scalars and same-type enums; lists do not gain deep
equality semantics. Use the ordinary `list/empty?` operator to test list
emptiness. The frontend rejects transitive effects; a recursive
lowered-body guard and the evaluator with no effect callback also refuse
`perform`. Synthesized runtime variant-case bindings may be displayed but do
not supply frontend proof for expression evaluation. The session accepts no
multiline expressions, definitions, interactive effects, resume command,
module editing, completion/history or flat-profile attachment through 2.34.

`:bindings` shows visible names/types in outer-frame order, capture position
and run identity. `:result` prints the completed entry result with the entry's
return type, including completion through a loop's `done`, or `repl_no_result`
when stopped or failed. Its value is the ordinary evaluator's final return,
not an incidental operand or loop-seed completion. `:where NAME` prints one
stdout line: the absolute path of the result file the named binding was read
from, under the attached run root; `:where` alone does the same for the entry
result. Computed values and performed text results stored inline have no
result file and report `repl_no_result_file`. An unknown name reports `name_unknown`.
Expression and result values use two stdout lines: canonical UTF-8 compact
sorted-key JSON, then exactly `: <rendered type>`. On a terminal, the JSON
display also escapes terminal controls, bidirectional formatting and Unicode
line separators. Piped output retains the canonical bytes.
REPL and runtime errors print `[code] detail`
on stderr. Frontend errors retain ordinary localized `render_diagnostic`
output, including diagnostic code and `kind`/`form` context. A prompt and
readline are enabled only for a TTY; piped input receives no prompt.

EOF and `:quit` exit `0`. A startup load/attach refusal exits `2`; an unexpected
failure exits `1`. Expected command/expression errors keep the session usable
and eventual normal EOF/quit still exits `0`. Failed ordinary commands retain
compatible session state; digest mismatch leaves it detached. Read-only startup,
attachment, module inspection/type queries, bindings, result and pure/refused expressions leave run authority,
memo, views and attempt evidence byte-identical; `:load` can publish only build
artifacts. `:run` remains the explicit exception using public execution.

| Diagnostic | Condition | Session/startup behavior | Run evidence |
| --- | --- | --- | --- |
| `repl_effect_refused` | Entered expression or called procedure has effects, or a lowered/evaluated `perform` is reached | Session continues | None |
| `repl_run_not_found` | Requested run root does not exist | Session continues; startup exits 2 | None |
| `repl_profile_unsupported` | Requested run uses the flat profile | Session continues; startup exits 2 | None |
| `repl_not_attached` | Expression, `:bindings`, `:result` or `:where` without an attached run | Session continues | None |
| `repl_module_required` | `:run`, `:browse`, `:info`, `:source` or `:type` without a loaded module | Session continues | None |
| `repl_command_invalid` | Invalid command arguments; module-name queries require exactly one reader symbol | Session continues | None |
| `repl_expression_arity` | Expression line or `:type` remainder does not contain exactly one datum | Session continues | None |
| `repl_name_unknown` | No matching supported module declaration; directs values to `:type`/`:bindings` | Session continues | None |
| `repl_source_unavailable` | Any source match lacks a validated exact authored snapshot/span | Session continues; no partial source | None |
| `repl_no_result` | Attached replay has no halted entry result | Session continues | None |
| `repl_no_result_file` | The binding or entry result has no result file, including computed values and inline text results | Session continues | None |
| `repl_module_context_missing` | Module call or inspection needs unavailable transient compiler facts | Session continues | None |

Reused `name_unknown`, `resume_program_changed`, `resume_request_missing`,
`memo_inconsistent` and ordinary frontend/value diagnostics retain their
codes and the appropriate rendering above; session errors continue, startup
errors exit `2`, with no inspection evidence writes. A public `:run` failure retains ordinary run
behavior and any evidence that public execution legitimately wrote.

### Review panel (`orchestrator review`)

An application on the runtime: one command seats agents from different
vendors' CLIs as referees of one document or one change, runs a packaged
program in a folder it prepares, and writes one HTML report. The
[guide](../docs/review_panel.md) shows its use; the
[design](../docs/design/cross_vendor_review_panel.md) owns the contracts.

```text
orchestrator review SUBJECT [--standard NAME|FILE] [--seat NAME=VENDOR:MODEL[:EFFORT]]...
                            [--rounds R] [--author VENDOR:MODEL[:EFFORT]] [--cross-examine]
                            [--single-vendor] [--out DIR] [--no-prompts] [--max-cost-usd USD]
orchestrator review --diff [RANGE] [the same options]
orchestrator review - [the same options]
orchestrator review --resume DIR [--no-prompts] [--max-cost-usd USD]
orchestrator review --check
```

- Subject. `SUBJECT` is a UTF-8 text file (Markdown, plain text, LaTeX
  source, source code), copied unchanged to `DIR/subject/`. `-` reads it
  from standard input as `subject/stdin.txt`. `--diff [RANGE]` takes the
  output of `git diff --no-color --no-ext-diff --no-textconv RANGE` (default
  `HEAD`: the working tree against `HEAD`) as `subject/change.diff`; an empty
  diff, and a RANGE that starts with `-` (git would read it as an option), are
  refused. A `.pdf` is converted once with `pdftotext -layout` (poppler) to
  `subject/<stem>.txt`, and the report says the subject was reviewed as
  extracted text; without `pdftotext` on `PATH` the command refuses and names
  it. Any other input that is not UTF-8 (a Word file, slides) is refused with
  the line "export it to text or PDF". A subject with no text (an empty
  file, a PDF without a text layer) is refused, naming it. Subject plus standard above 200,000
  bytes is refused with both sizes and the limit. An author's revision is
  not checked before its round runs; a round whose subject plus standard is
  above the limit is named in the report's header ("cut short") and in the
  terminal, and the review counts as incomplete (exit `1`), since the runtime
  gave its referees a cut copy.
- Standard. `--standard FILE` is any UTF-8 file, copied to `DIR/standard/`
  and given whole to every review call. `--standard NAME` selects a packaged
  standard: `paper`, `change` or `memo`; a file of that name in the current
  directory is taken first. The default is `paper`, and `change` with
  `--diff`.
- Seats. A seat is `(name, vendor, model, effort)`, vendor `claude`, `codex`
  or `gemini`, whose CLI is `claude`, `codex` or `agy`. The default panel is
  one seat per vendor whose CLI is on `PATH`, from the packaged table
  (`orchestrator/review_assets/seats.json`); a vendor whose CLI is absent is
  left out and named in the terminal and the report. `--seat` (repeatable, at
  most five, effort `high` when omitted) replaces the table, and a named seat
  whose CLI is absent is refused. The default seats are each vendor's
  strongest model at effort `high` (`claude-opus-5-5`, `gpt-6.2-astra`,
  `gemini-4-neon`), the costliest choice per call; `--seat` seats cheaper
  ones. Fewer than two distinct vendors is refused
  unless `--single-vendor` is given; the panel then runs and the terminal and
  the report say "single-vendor panel: every referee is from one vendor".
  Presence is not login: a CLI that is installed and not logged in fails its
  seat.
- Rounds. `--rounds R`, 1 to 4 (default 1). From 2 on, after a round in which
  not every seat accepts, the author (`--author`, default the first seat's
  vendor, model and effort) writes a revision as a new file under
  `subject/` and returns replies; the next round reviews the revision with the
  replies. The loop ends when every seat accepts or after round R, always on
  a review; review launches never exceed `R × seats + (R − 1)`. The file the
  user gave is never written; the terminal prints the last revision's path.
- Cross-examination. `--cross-examine` gives each seat, after the last round,
  every verdict of that round and records its position (`uphold`, `dispute`,
  `no_view`, with a reason) on the other seats' findings: one more launch per
  seat. A seat's position on its own finding is not shown.
- Folder. `DIR` (default `./<subject stem>.review`; `change.review` for
  `--diff`, `stdin.review` for `-`) holds `subject/`, `standard/`,
  `seats/<name>/` (each seat's launch directory), `review_panel.orc`,
  `providers.json`, `inputs.json`, `review.json` (the input the user gave,
  whether it was extracted from a PDF, the vendors left out, whether prompts
  are kept in the report), `run.log` (the output of each `run` and `resume`
  the command started, after a `$ orchestrator ...` line), the run under
  `.orchestrate/runs/<run id>/` and `report.html`. It is an ordinary
  workspace: `run`, `resume`, `report` and `dashboard --workspace DIR` read
  it. A `DIR` that exists is refused with the `--resume` line; nothing in it
  is overwritten.
- Run and recovery. The command runs `orchestrator run review_panel.orc` in
  `DIR` as a child process in its own process group, and passes
  `--max-cost-usd` to it unchanged. A seat fails when its CLI exits non-zero,
  times out (1,800 s a call) or delivers a verdict outside the type; the other
  seats finish and commit. The command then runs `orchestrator resume` once,
  which launches only the failed calls. If a seat still fails, the report is
  written from what is committed and marked incomplete with the seat, its
  error code and the last lines of its CLI's error output. The report's
  "failed" row and the terminal name every failed call (`round N SEAT`,
  `author after round N`, `cross SEAT`) with its error code; when no call
  failed and the run did not finish, they say `interrupted (SIGNAL)` after a
  signal, else the error the run recorded, never a line of the run's output. `--resume DIR`
  resumes the folder's run once (no committed call is launched again) and
  rewrites the report; on a finished review it launches nothing. With
  `--resume`, `--no-prompts` leaves the prompts out from then on (it is
  recorded in the folder and a later resume without it does not put them
  back) and `--max-cost-usd` caps the resumed run; any other option or a
  SUBJECT is refused with exit `2`, naming it, since the folder fixes them. Ctrl-C
  (SIGINT), a closed terminal or dropped session (SIGHUP) and SIGTERM reach
  only the command, which passes the same signal to the run; the run ends its
  calls, the command writes the report of what was delivered, prints the
  `--resume` line and exits `128 + signal` (`130`, `129`, `143`); it does not
  retry after a signal. Only the first signal is passed on; later ones change
  nothing. A signal before the folder is prepared (while the subject is read
  or checked) ends the command with `128 + signal` and no folder; from then on
  the command finishes preparing the folder and writing the report whatever
  signal comes. A folder whose run never started, or stopped before its
  `run.json`, is run by `--resume DIR`. When the command ends any other way (an error such
  as a closed standard output, or, on Linux, SIGKILL through the parent-death
  signal it sets on the run), the run is sent SIGTERM and ends its calls; no
  report is written then, and `--resume DIR` continues the review.
- Spend cap. `--max-cost-usd USD` is refused before any launch when the
  packaged price table does not price a seat's model (or the author's, with
  more than one round), naming each such model. The table prices neither
  default Codex model nor default Gemini model, so the cap is refused for the
  default panel and can be used only with seats of priced models; otherwise it is the run's
  [spend cap](#evaluated-execution-target-235), passed to `run` and to each
  `resume` the command starts.
- Terminal. While the run goes, one line per call as it starts, delivers or
  fails: `round <n>  <seat>  started|delivered|failed  [<time>|<code>]
  attempt <k>` (`author` for a revision; `cross` in place of the round for a cross-examination).
  At the end: the panel, the vendors absent, the subject and standard with
  size and digest, the folder, per round one line per seat (verdict, counts
  by severity, time, and marks for a verdict that accepts with a blocker or major finding or
  a seat of the author's vendor) and one disagreement line, the revision
  path, the positions count, the usage total, the report path, and for an
  incomplete review the `--resume` line.
- Report. `DIR/report.html` is one file rendered from the read model
  (`report_snapshot`) and the folder's files; nothing routes on it. Sections:
  the header (subject, standard, date, panel, author, vendors absent, the
  single-vendor, incomplete and left-out lines, the outcome); the verdicts by
  round; where they disagree (acceptance line over the delivered verdicts,
  which says how many seats delivered when one gave no verdict; findings
  grouped by overlapping line ranges, a finding's lines found by exact search
  of its quote in that round's subject, else after collapsing whitespace and
  removing soft hyphens on both sides, at the first occurrence, the finding
  saying when it was placed after normalising or occurs more than once; a
  quote that normalises to nothing is not found; findings about the whole
  document; quotes not found; per seat, the passages it alone raised, or "no
  verdict");
  the positions, under each finding of the last round; what changed between
  rounds (the author's replies and a unified diff); usage and cost (per call:
  model served, attempts, tokens, priced USD or `unknown`; the total; the
  price table's date); the record (per launch: seat, round, attempt, model
  asked and served, the digests of the files it was given, its result digest
  or error code, and in a collapsed block the prompt as sent and the result
  as delivered; the folder's name, the run id and the program's digest); the limits.
  It has no `<script`, `<link`, `<iframe` or `src=` and no `href=`, and its
  `<head>` starts with a content security policy that allows inline style
  only. Every text from a referee, the author, the subject or the standard is
  escaped; Markdown in a referee's text is rendered with raw HTML off, no math,
  and links and images shown as their source text. `--no-prompts` leaves out the
  prompts as sent, the results as delivered, the diffs between rounds and the
  error output of failed calls, and the report says so; what stays can still
  hold text of the subject: the referees' quotes (of any length), summaries,
  claims and reasons, the author's replies, the positions and file names. The
  report names the folder by its name, never by an absolute path.
- `--check` prints, per vendor, whether its CLI is on `PATH` and the first
  line of its `--version` (or why that could not be read), and makes no
  review call.
- Exit status: `0` when every seat delivered a verdict in every round that
  ran, whatever the verdicts say; `1` when the review is incomplete; `2` when
  the command refuses before any launch (the subject, the standard, the seats,
  the author, `--rounds`, an unpriced model under `--max-cost-usd`, an
  existing folder, a bad option), and when the engine refuses before reaching
  the run (it printed no `run` or `start` line; for example
  `workspace_run_already_active` when another command drives the folder's
  run): the command prints the engine's error line and leaves the report as
  it was; `128 + signal` after SIGINT, SIGHUP or
  SIGTERM (`130`, `129`, `143`).

### Plan and apply (`orchestrator plan`, `orchestrator apply`; proposed)

Status: proposed and partly built; unlisted in the top-level help; tested with stand-in agents only.
The [design](../docs/design/agent_plan_and_apply.md) owns the contracts (PA-1 to PA-25) and lists
which are built. Not copy-safe guidance.

```text
orchestrator plan JOB [--bindings FILE] [--out DIR] [--max-cost-usd USD]
orchestrator apply DIR --approve DIGEST [--allow-prompt-commands] [--max-cost-usd USD] [--quiet] [--chat|--no-chat]
```

- `plan` reads `plan-bindings.json` (or `--bindings FILE`), runs the packaged planner as an ordinary
  run, checks its last draft itself, and prints the card, the digest and one
  `orchestrator apply DIR --approve DIGEST` line. For a provider returning
  `String`, the card shows `[text]` for the final reply or `[checked]` for a
  checked string. Switching delivery changes the approval digest.
  Exit 0 with a plan; 1 without an accepted draft;
  2 for a refusal before planning (`plan_bindings_missing`, `plan_bindings_invalid`,
  `plan_dir_not_a_plan`, `plan_job_empty`) or `plan_bindings_changed`; 3 when the planner declines the job (its
  reason and what is missing are printed, and no plan is written).
- `apply` copies the plan directory's four files once, checks the copy and runs it only when its
  digest (job, program and bindings file) equals `--approve`; otherwise exit 2 with
  `plan_not_approved`, `plan_json_invalid` or `plan_dir_not_a_plan`, and no run. A plan whose card flags a prompt naming an
  ungranted program, or holds a character that does not print, is refused with
  `plan_prompt_command_ungranted` unless
  `--allow-prompt-commands` is given. `apply` takes no `--input`, `--max-retries` or
  `--retry-delay`.
- On an applied plan's run, `resume` with `--max-retries`, `--accept-changes` or `--force-restart`,
  `invalidate`, `fork` and `tune` are refused (`plan_applied_run_refused`).
- Plan-rule refusal codes: `plan_entry_signature`, `plan_effect_unsupported`,
  `plan_bound_not_literal`, `plan_bound_below_one`, `plan_role_unknown`, `plan_command_unknown`,
  `plan_command_arguments`, `plan_name_invalid`, `plan_import_unsupported`, `plan_too_many_steps`,
  `plan_nested_too_deep`.
- "Plan" here is a checked workflow a person approves; the plan that `resume --accept-changes`
  prints after an edit is another thing.

### Extended CLI Options

```bash
# Debug and observability
--debug                 # Enable debug logging
--stream-output         # Accepted, hidden from help; no effect (provider output streams by default; --quiet stops it)
--progress              # Show real-time progress (post-MVP)
--trace                 # Include trace IDs in logs (post-MVP)
--dry-run               # Validate without execution
--step-summaries
--summary-mode async|sync
--summary-provider <name>
--summary-timeout-sec <n>        # Default: 300
--summary-max-input-chars <n>
--summary-profile basic|phase-performance

# State management
--force-restart         # Refused for evaluated runs; retired profiles also refuse
--repair                # No effect on evaluated recovery; retired profiles refuse
--backup-state          # No effect on evaluated runs
--state-dir <path>      # Override default .orchestrate/runs

# Workflow signatures (v2.1+)
--input name=value      # Bind one workflow input
--input-file <path>     # Bind workflow inputs from one JSON object file

# Error handling
--on-error stop|continue|interactive
--max-retries <n>       # Further attempts of a provider call whose launch failed, 0 to 100 (default 0: none)
--retry-delay <ms>      # Wait before the first retry, 0 to 86400000, doubling up to ten minutes (default 30000)

# Output control
--quiet
--verbose
--json                  # Optional/post-MVP
--log-level debug|info|warn|error
```

### Planned Environment Defaults

The following legacy proposal is not implemented. Setting these variables
does not change run location, logging, or retention. Use the supported flags
listed above; these names do not imply an automatic cleanup policy.

```bash
ORCHESTRATE_DEBUG=1
ORCHESTRATE_STATE_DIR=/tmp/runs
ORCHESTRATE_LOG_LEVEL=debug
ORCHESTRATE_KEEP_RUNS=30
```

Cross-platform note: Examples use POSIX shell utilities (`bash`, `find`, `mv`, `test`). On Windows, use WSL or adapt to PowerShell equivalents.

## Evaluated Host Input (Target 2.40)

```sh
orchestrator input get RUN_ID [--state-dir RUNS_ROOT]
orchestrator input answer RUN_ID REQUEST_ID --value '"APPROVED"' --by alice
orchestrator input cancel RUN_ID REQUEST_ID --by alice
orchestrator resume RUN_ID
```

Run commands from the owning workspace; `--state-dir` selects the existing
runs root. Answer/cancel additionally accept `--attestation STRING` and
`--accept-changed-evidence`. `--value` is strict JSON: duplicate object keys,
non-finite numbers and non-finite constants refuse; enum tokens need their JSON
string quotes. There is no untyped text coercion or caller-supplied reply wrapper.
Both mutations require `--by`; `--text` refuses for evaluated requests and does
not bypass historical retirement. Success prints the API's typed reply JSON
and exits `0`; refusal exits `2`. No continuation runs until ordinary resume.
`answer` and `cancel` refuse a run recorded at target 2.35–2.40 before the
lock, printing `input: [run_target_retired] <message>`.

`input get` delegates evaluated authority to read-only `pending`. That API
returns a checked mapping or `None`; the CLI treats `None` as no active request
and exits `2`. Historical reads retain their original reader. Malformed evaluated
authority fails closed rather than falling back to historical state. Inspection
never expires a request, repairs a torn tail or publishes a view. When the
journal it reads no longer ends at the program it loaded (a `rebased` record
appended in between), it loads the lineage again, once; if the journal then
fails again under a newer program it reports `memo_inconsistent` saying that
the run is being rebased. A failure under an unchanged program is reported as
it is.

The public Python settlement interface is separate from Python authoring:

```python
from orchestrator.host_input import pending, answer, cancel

request = pending(run_root)
reply = answer(run_root, request_id, "APPROVED", by="alice",
               attestation=None, accept_changed_evidence=False, workspace=None)
reply = cancel(run_root, request_id, by="alice",
               attestation=None, accept_changed_evidence=False, workspace=None)
```

`run_root` names the run directory. `workspace` defaults to the current directory;
new settlements check the same immutable run-relative result-root binding and
ordinary no-write resume preflight as resume. They never infer workspace by
stripping a conventional state-directory suffix. A nonblocking run writer lock
serializes settlement, expiration, resume and invalidation; no workspace
execution lock or new host-input lock is taken. The [state contract](state.md#evaluated-durable-host-input-target-240)
owns exact lifecycle, provenance and duplicate semantics; [IO](io.md#evaluated-host-input-io-target-240)
owns the narrow presentation-evidence override.

| Diagnostic | Meaning and mutation boundary |
| --- | --- |
| `host_input_answer_invalid` | Invalid JSON/type/shape or forged wrapper; no mutation |
| `host_input_invalid_principal`, `host_input_invalid_attestation`, `host_input_invalid_evidence_override` | Invalid attribution or nonboolean API override; no mutation |
| `host_input_invalid_timeout` | Reached timeout is not an exact positive integer or its deadline is not finite; no request is created |
| `host_input_stale` | Unknown, cross-run or invalidated request ID; no mutation |
| `host_input_not_suspended` | A durable start needs resume to finish recovery; no mutation |
| `request_already_settled` | A different settlement conflicts with an active commit; no mutation |
| `shown_evidence_changed` | Unaccepted changed/missing/unreadable evidence or evidence changing during validation; no mutation |
| `host_input_unsafe_evidence` | Unsafe presentation path/object; never waived |
| `host_input_deadline_elapsed` | Host acceptance is at/after deadline; no mutation, resume owns expiration |
| `memo_busy` | Existing run writer holds the lock; no mutation |

Ordinary source/program/input/prefix and malformed-authority diagnostics retain
their precedence. Identical committed retries return recorded replies without
requiring a new rebuild/evidence snapshot. Suspension itself is normal exit
`0`, leaves no terminal, and publishes `suspended` before releasing the locks.
Expiration is an ordinary runtime `EXPIRED` value committed by resume, not a
CLI error or a host-authored settlement.

<a id="one-call-observation"></a>

## Sequential observation

`run` and `run --dry-run` admit the checked version-1
[observation group](dsl.md#one-call-observation-target-240). Before launch they
print source and reviewer provider/sites, shared data classes, file access,
interval and visit cap. Both commands reject unsupported source or reviewer
profiles. Text sources need the same verified Codex JSONL stream. Reviewers
require checked prompts. Explicit `--chat` refuses observation with `observer_source_unsupported`
even for a headless source. Runtime preflight checks the first source/reviewer provider timeouts and overlap
capacity before dispatching the source; later data-dependent policies are checked
when reached. Dry-run compiles and checks profile admission;
runtime-dependent policy and capacity checks occur when the group is reached.

`report` includes the [observation projection](observability.md#observation-projection),
including provisional reviews, incomplete/failed review and the saved source
result. `resume` uses the ordinary evaluated/native recovery path; a completed
run dispatches no calls. The [live example](../experiments/consistency_decisions/README.md#observe-a-live-writer)
uses explicit `--input brief=...` because the sibling `inputs.json` belongs to
the sequential replay.

## Managed live controls (target 2.40)

For a checked managed scope or named group with provider work, `run` and
`resume` use the [restricted profiles](providers.md#managed-restricted-turns-target-240).
A lead uses the [scoped Pi profile](providers.md#scoped-pi-leads).
Direct managed workers use [Codex](providers.md#managed-codex-workers) and
managed Agent workers use Codex or restricted Pi. Supply explicit model
and effort. The checked result must fit the terminal JSON channel. Ordinary text refuses
on managed sites or shared managed allocations with `provider_final_text_unsupported`.
`run --dry-run` checks profile admission without launching a provider or
publishing a run. Unsupported profiles refuse with `live_profile_unsupported`
or `live_result_channel_unavailable`. Explicit `--chat` refuses managed
provider work with `live_transport_unsupported`. The default keeps the
managed transport headless and enables owner commands. `--no-chat` closes
owner input for the current invocation, including direct socket submissions.
Checked responder turns still run. A checked [periodic timer](dsl.md#checked-timing-forms-target-240)
can also run with `--no-chat`. Monitor and checker prompts use dedicated
tool-free Pi Agents. A final `/skill:name` action uses a
[dedicated Codex checker](providers.md#codex-skill-checkers)
and can take a fixed argument without a monitor. Plain steering requires
the managed Codex target's exact-turn capability. Skill steering is
unavailable. A periodic review reserves one worker permit across its
sequential turns and skips the slot when capacity is unavailable.

`run` and `resume` accept `--provider-slots N` for managed provider calls.
Choose an integer from 1 through 4. The default is 3. Each invocation
shares its limit across nested work and services, subject to any lower
adapter ceiling. With an active lead and at least two slots, one slot
is reserved for services. A running responder counts toward the total
and already occupies the reservation. Map worker limits apply separately.
The flag belongs to the invocation and leaves program and effect identities
unchanged.

Read `orchestrator report --run-id RUN --format json` in the run's workspace.
Use the exact `key` from [run.live](observability.md#managed-live-controls-target-240).
When using a custom state directory, pass `--runs-root DIR` to `report`
and `--state-dir DIR` to the control command.

```sh
printf '%s\n' '{"variant":"Answer","answers":[{"id":"pick","value":"yes"}]}' |
  orchestrator live answer RUN REQUEST --stdin
printf '%s' 'Check the assumptions.' | orchestrator live steer RUN TURN --stdin
printf '%s' 'Explain the trade-off.' | orchestrator live converse RUN SCOPE --stdin
```

`answer` takes one strict UTF-8 JSON object with one answer per question ID.
Each value must be an allowed option or permitted free text. `steer` and
`converse` take plain UTF-8 text. A conversation needs a preceding committed
program turn and an idle lead. A running sequential command inside that scope
leaves the lead available for conversation. The selected scope key binds the
expected predecessor. Each command accepts `--nonce ID` with 1 to 128 ASCII letters,
digits, dots, underscores or hyphens. The default generates a fresh ID.
A repeated identical command within a writer generation gets its initial
decision, even after the selected key leaves the report. The writer compares
the original key, action and payload before resolving a fresh selection.
Conflicting reuse is rejected. A handoff, closing turn, advanced predecessor
or replacement writer can make a key stale for a new submission. Refresh the
report before selecting again.

The command prints JSON with `nonce` and `disposition`. Exit 0 means `won`
for an answer, `proposed` for a steer or `queued` for a conversation. Check
the report for delivery or the conversation's committed effect. A refusal
exits 2. Invalid input or connection failure can give only a diagnostic.
If the connection fails after submission, inspect the report before acting.
A managed attempt cannot receive legacy messages, a dashboard attachment
or a native continuation. Durable `input answer` stays separate.

After writer loss, inspect the report and use `resume RUN` to reconcile
evidence. Refresh the report for the new invocation. Unproved delivery
blocks continuation and the affected join. A fresh run repeats effects.
Completed managed runs replay without new provider calls.

### Launching and joining a run

`orchestrator run WORKFLOW --join` requires terminal input and output.
Combining it with `--dry-run`, `--chat` or `--no-chat` refuses before
launch with exit 2. The executor receives the ordinary run arguments and
default input policy. It imports the launcher's copy of the orchestrator
package, including from an uninstalled checkout. It runs in its own OS
session with stdin connected
to `/dev/null`, and owns both the workspace and run writer locks.
Its stdout and stderr go to separate owner-only files in the system
temporary directory. Treat both as sensitive.

At publication of the checked run authority the executor announces the
run directory over a private pipe. The launcher prints the run ID in a
shell-quoted rejoin command and gives both log paths before attaching.
An error before publication returns the executor's exit status and shows
the tail of its diagnostic output. An attachment failure after publication
returns 2 and repeats the recovery command. The executor can continue.
Ctrl-C during startup waits for the announcement. On publication the
launcher prints the rejoin command and both log paths and detaches
with exit 0. A prepublication error still returns the executor's status.

The navigator starts at the index. If the checked entry contains exactly
one outer lead scope, it follows that lead when its first program turn
starts. A nested lead, a repeated activation or a declaration in a called
definition cannot qualify on its own. Absent, ambiguous and unused leads
leave the index open. Selecting an occurrence or returning to the list
ends automatic following. Attachment creates no opening message.

While attached, the launcher returns the executor's exit status when it
finishes, including while the operator is typing. Detaching first returns
0 independently of the run outcome. The navigator discards pending
terminal input and restores the previous settings when possible. Losing
the terminal after publication leaves the executor and its logs active.

### Joining an existing run

Run `orchestrator join RUN [--state-dir DIR] [--select KEY]` from the
workspace with terminal input and output. `DIR` defaults to
`.orchestrate/runs`. The command checks the run and opens the
[occurrence history](observability.md#evaluated-occurrence-history)
or the exact selected node. It starts no work and takes no hold on
completion. An invalid run, unavailable terminal or absent or ambiguous
initial key refuses with exit 2. `quit`, Ctrl-C, Ctrl-D, SIGTERM and terminal
loss detach with exit 0. The executor determines the run outcome independently.

Use `list` to see activation paths, attempts, leads and checked source sites.
`select N` or `select KEY` opens a node. Local numbers stay with their
original keys. The navigator refreshes while idle. `refresh` rereads the
selection. Sibling progress leaves focus intact. When a program switch or
lead closure removes the focused key, the navigator returns to the index
and keeps polling an attached proposal. Select again before sending
input. A failed or superseded attempt stays inspectable. `activity` reads
the last 8,192 bytes of the selected live attempt's readable activity when
available. `exchange` opens
the selected attempt's recorded exchange, with its evidence status and
omissions. Treat activity and exchanges as sensitive. Native terminal
viewing and direct input are unavailable.

After completion, a selected turn may offer a separate
[Pi conversation](providers.md#exploratory-pi-forks). Only the exact
verified head is eligible. Enter `fork`, read the model, effort and
disclosure, then enter `confirm` to authorize sharing the **whole**
conversation with the provider and spending outside the workflow cap.
Anything else at confirmation declines. At `fork>` enter one printable
plain text question of at most 8,192 UTF-8 bytes. A leading slash,
exclamation mark or at sign after optional spaces refuses. The private
session ends after this turn. Its usage appears separately. If the reply
cannot be verified, usage might already have accrued. The navigator
does not retry. The run and original session stay unchanged.

For a managed turn, the navigator shows the route, requests, deadlines,
delivery and available actions at the captured frontier. Use `steer TEXT`
on a turn that admits steering. Use `answer N CHOICE...` for one numbered
request on the selected turn. Supply one numbered option per question in
order, or `=text` where free text is allowed. Use shell quoting for spaces.
The client submits the exact displayed ID and option, preserving literal
characters. An omitted ID or option cannot be selected. A handoff changes
the request's number. On a lead, `converse TEXT` requires an idle scope
with a committed program turn. The writer checks the predecessor again
before dispatch. The normal cost and tool restrictions apply.
While the lead stays selected, the navigator follows the last conversation
it queued. It shows the exact operator turn with its verified exchange or
failure. Treat the exchange as sensitive. A queued conversation can expire
before a turn starts. This status is available from the current writer.
The predecessor for a closed lead reflects the scope at its close.

Input binds to the displayed authority when typing starts. A stale action
leaves focus intact. Refresh before acting on a new turn, handoff or
writer generation. Writer loss or `--no-chat` disables live workflow input.
After an indeterminate submission, inspect delivery evidence before acting.
The navigator never retries a submission. Durable host input and approvals
keep their own authority.

### Holding an editable run for preview

On an active `--editable` run with owner input enabled, enter `expressions`,
select an authored expression, and enter `edit` to prepare a private draft
with the configured editor. A private draft allows dispatch to continue.
For a source-only change, `export` displays the separate diff.

Enter `propose` to request a dispatch hold. One attached owner client can
hold a proposal. Already-admitted work, including group siblings, retries,
questions and monitors, continues until the next enclosing admission.
Use `list` and the usual `answer` command to settle a required question during
the drain. The writer pauses new lead conversations while the proposal is
pending. `cancel`, detaching, loss of the owner connection, or expiry
releases the hold.

At the held boundary the writer rebuilds the checked replacement and proves
reuse of the retained prefix. The final preview shows the replacement,
bindings and uses, retained attempts and costs, checked permissions, and
any next effect identities reachable through deterministic scope transitions.
If a branch's next effect is undetermined, the preview shows a pending
transition alongside any known dispatches. If the run can finish without
another effect, the preview shows no further dispatch. Enter `confirm TOKEN`
with the token shown in that preview within 60 seconds. The writer
acknowledges the request and recomputes the proof.
Use `refresh` to read its disposition or `cancel` while it is checking.
A conflicting or stale proposal releases the hold with a diagnostic.

Successful confirmation publishes an immutable source bundle and checked
program, then appends one synchronized `rebased` record and publishes the
derived view. `Edit applied` shows the source and program digests and the
number of retained commits. The checkout stays as written. The writer
replays the checked prefix from the root before dispatching future work.
An idle lead retains its native session and predecessor. Refresh and select
again to converse after a switch. Earlier turns remain inspectable.

If the connection drops after publication, use `report` to see the program
in force. An uncertain journal sync or a failure after the switch stops the
writer with the existing change-in-force diagnostic before the next
dispatch. `resume` uses the last complete switch and verifies its artifacts.

These controls use the run writer's bounded owner socket. The trusted host
operator and unrestricted host commands have the same OS-user access
boundary. Restricted managed roles cannot connect. Owner rights are scoped
to the active writer and the invocation's input policy.
