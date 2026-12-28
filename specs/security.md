# Security and Path Safety (Normative)

- Path safety
  - Reject absolute paths and any path containing `..` during validation.
  - Follow symlinks; if the resolved path escapes WORKSPACE, reject the path.
  - Apply checks at load time and before filesystem operations.
  - Dashboard file routes may serve only files under the selected resolved workspace root or the selected scanned run root after validation.
  - Dashboard route references must be workspace-relative or run-relative; dashboard HTML must not expose raw absolute filesystem links.
  - Dashboard paths recorded in state, logs, artifacts, provider metadata, and lineage are untrusted data. State-provided `run_root` must not define the server's file-serving authority.
  - Reusable-call additions:
    - `imports` and nested import targets resolve relative to the authored workflow file and must remain within WORKSPACE.
    - `asset_file` and `asset_depends_on` resolve from the directory containing the authored workflow file and must remain within that workflow source tree.
    - `input_file`, `depends_on`, `output_file`, `expected_outputs.path`, `output_bundle.path`, `consume_bundle.path`, and deterministic `relpath` outputs remain WORKSPACE-relative under `call`.

Note: These safety checks apply to paths the orchestrator resolves (e.g., `input_file`, `output_file`, `depends_on`, `wait_for`). Child processes invoked by `command`/`provider` can read/write any locations permitted by the OS; use OS/user sandboxing if stricter isolation is required. This applies to ordinary host commands/providers and path-mode children while provider-phase isolation integration is pending: packaging the versioned policy schema by itself does not change process authority. The separately admitted command-only `run_ref_confinement.v1` workflow-child profile below has its own OS boundary. A frozen command closure ([Step IO](io.md#evaluated-command-and-provider-io-target-235), "Frozen closures") is detection, not confinement: it refuses a command whose declared files changed since the run started, and does not stop an agent, which runs as the same user, from writing them, the run root or the interpreter. A process an agent leaves running can replace a frozen file after the comparison and restore it before the command exits, and the record then shows the baseline digest. Files the check reads without declaring them, a script the stable command reaches as a dotted `-m` module, by an absolute path outside the workspace or through a wrapper script, a module of the same name beside the script, `usercustomize` under the home directory, the interpreter and what is on `PATH` are not covered. `run.json` holds the baseline, and the agent can write it. A new `run` after a tamper takes the weakened bytes as its baseline.

## Provider access threat model

**Current behavior.** Ordinary evaluated `run` and `resume` trust providers
with host access and warn on stderr before dispatch. A provider can read or change the operator's files,
including run evidence. Some templates bypass their CLI's permission checks.
The standalone isolation backend and result broker do not protect these runs.
See the [proposed change of default](cli.md#provider-access-migration).

[Ordinary text](providers.md#ordinary-text-delivery) uses the same host
permissions and closed input. An exact assistant reply can become workflow
data and reach subsequent calls through authorized inputs. Treat it as
untrusted. Preserve the value in authority and escape control sequences in
display views. Logs, activity and recorded exchanges are separate evidence.
Text grants no new chat or file access, isolation or masking.

[Native provider commands](providers.md#native-provider-commands) run with
the selected template's permissions. The CLI can load installed skills and
commands according to its settings. Review them before running in a trusted
workspace. The literal argument is stored in the attempt's `prompt.txt` and
can be visible in the child process's argv on providers that use it.

**Designed boundary for an isolated call.** Trust the operator, controller,
host kernel, verified Bubblewrap launch chain and sealed bootstrap, including
its interpreter and startup files. The operator must prevent other host
processes from changing the admitted product or snapshot during a call.
Digests identify reviewed bytes. Treat the provider, its descendants and
every returned file as untrusted.

- Each fresh call can edit the candidate product, see its rendered prompt
  and declared inputs, and write to its own private result channel. Mask
  `.orchestrate` except for the active scratch projection. Keep workflow
  source, inactive prompts, manifests, controller state, prior raw results,
  peers, evaluators, the parent checkout, host home, ambient secrets and
  unrelated descriptors outside the grant. A checkout containing those
  assets cannot serve as the product as-is.
- Any call can leave information in the product for the next call. Edits
  and external actions can survive a crash and repeat on retry. Typed result
  validation cannot prevent either behavior.
- **V1 shares the host network.** Before every launch compare the live
  listener inventory with the operator's review and probe the denied
  metadata and known control endpoints. Refuse on drift, incomplete checks
  or a reachable denied endpoint. The operator must review remaining
  reachability, including local agents and dashboards. A service exposing
  denied data disqualifies the host. Checks cannot guarantee prevention of
  disclosure, network isolation or denial of remote history retrieval.

### Isolated product and inputs

**Designed for ordinary evaluated run and resume.** The trusted workspace
holds workflow sources, locks and run state. Keep controller startup, imports
and config lookup outside the writable product on both paths. Moving
`--state-dir` alone is insufficient.

- Require an external `deployment.json` beside the selected
  [policy](cli.md#provider-access-migration). It names the independent
  product directory and the actual denied roots for workflow, source,
  externs, controller state, environment source and snapshot, scratch,
  control, evaluator, peer and parent. Verify these against controller
  locations. Require trusted canonical absolute paths without symlink or
  hardlink aliases. Keep the policy, deployment and reviewed inventory
  outside the workspace and product. Bind their private locators and
  SHA-256 digests of canonical isolation JSON to the run and recheck them
  before replay and dispatch.
- Before creating the run, reject a product that overlaps the workspace
  or any denied root, or already contains `.orchestrate`. Lease the product
  and create its masked `.orchestrate` with mode `0700`. Record and revalidate
  path, device, inode and mount ID for the product, its ancestry and the
  runtime directory. The product is the provider's working directory.
- Accept inline prompts and only `String`, `Bool`, `Int` and finite `Float`
  inputs and results. Treat strings as data. Before binding or reading
  operands, including during replay, reject file-based inputs and prompts,
  `:doc`, dependencies, path types, file outputs, explicit `:workspace` and any
  other file-bearing shape. Never let a value direct a controller read,
  including through an alias of masked state. Only the
  [active result channel](providers.md#provider-access-decision) crosses
  from provider files to typed validation.

## Runtime security controls

- Provider-phase isolation boundary (versioned contract; runtime integration pending)
  - In the current launcher, omission of `provider_phase_isolation.v1`
    preserves unrestricted behavior. The staged
    [operator decision](providers.md#provider-access-decision) governs
    whether evaluated execution may select that launcher.
  - A selected `mode: required` policy is fail-closed. Once integrated into
    public run/resume, an unavailable or mismatched backend, sealed
    environment, network review, grant, or capability must stop before
    provider launch; unrestricted subprocess fallback is forbidden.
  - Isolated profiles require a content-addressed, read-only, run-owned
    provider rootfs snapshot. Provider executables, interpreters, loaders,
    libraries, and non-secret configuration must resolve from that snapshot.
    The host `/`, host home, mutable environment source, or controller checkout
    must not be mounted for convenience.
  - Rootfs identity is a closed canonical manifest of the root and every
    descendant. Snapshot assembly is descriptor-relative, rejects unaccounted
    hardlinks, xattrs, special files, mount crossings, unsafe symlinks, and
    mutable source metadata, and publishes through a fresh digest authority.
    Every regular file and directory must enforce the fixed-zero-atime contract
    at the inode level; an unsupported flag, a no-op flag write, a cleared
    published flag, or timestamp drift makes the backend unavailable or the
    environment invalid rather than triggering repair.
  - Launch uses the verified snapshot directory descriptor as the root bind
    authority. Reopening its recorded pathname is not equivalent. Strict
    launch admission is symlink-free and validates the fixed packaged Python
    shim bootstrap plus the selected provider's complete non-executingly
    discovered runtime closure before Bubblewrap can start.
  - The positive filesystem grant is the writable candidate product plus
    invocation-private runtime surfaces. Candidate `.orchestrate` is masked.
    Workflow source, prompt assets, controller/control state, evaluators, peer
    arms, parent checkouts, prior raw result bundles, and their ancestor
    authorities must not be granted by mount or inherited descriptor.
  - The Linux launch is rootless at invocation time. An unprivileged user
    namespace can retain the controller's supplementary kernel groups even
    when inner APIs render them as the overflow GID, so an empty or
    overflow-only displayed vector is not a standalone authority proof.
    Before bootstrap release, a host-relative observer must bind the pinned
    child's one-row UID/GID maps, `setgroups: deny`, process identity, and
    underlying group multiset to the controller's prelaunch values. Before
    credential ingestion, the inner shim must independently validate
    all four real/effective/saved/filesystem UID/GID columns as zero, one-row
    normalized maps, `setgroups: deny`, a live nonzero kernel overflow GID
    distinct from provider primary GID `0`, and the expected primary/overflow
    counts. An ambiguous zero overflow GID makes the backend unavailable.
    Isolation derives from the complete positive
    mount allowlist, controller ownership of persistent writable projections,
    fresh kernel/runtime objects, and final descriptor allowlist `{0,1,2}`.
    Any foreign host object, extra mount/map/descriptor, observation drift,
    malformed proc value, or enabled group mutation fails closed.
    `sudo`, `pkexec`, privileged `setpriv`, set-id group clearing, and
    capability-bearing launch brokers are not valid v1 launch mechanisms.
  - A Bubblewrap child-PID/status record is not a final-boundary readiness
    proof. The inner shim must signal readiness exactly once on a setup-only
    descriptor after its validation and before credential fd 3 is read. The
    controller must withhold every credential byte until that signal and a
    pidfd/start-identity-bound host observation both pass, then recheck child
    identity immediately before release. Missing, early, duplicate, malformed,
    stale, or changed evidence fails closed, and the readiness descriptor must
    not survive credential ingestion or provider exec.
  - Direct credentials are names, not values, in policy. Effective values are
    the intersection of the policy allowlist and each provider step's declared
    `secrets`; unrelated ambient environment and reserved runtime, loader,
    interpreter, shell-bootstrap, locale, and time variables are absent.
    Authored provider `env` is unsupported in v1.
  - Provider approval settings, candidate copies, changed working directories,
    prompt omission and reviewer-package filters cannot enforce OS isolation.
  - No control, controller, evaluator, peer, or parent authority may be added
    to make an isolated provider work. If the provider cannot run from the
    sealed environment and narrow grants, implementation must stop for a
    reviewed versioned extension.
  - This staged contract is not an implementation-status claim. Provider
    execution remains unrestricted until the production launcher, state,
    CLI/resume, and attestation integration is complete and verified.

- Run-ref confinement profile `run_ref_confinement.v1` (target 2.38)
  - The public profile admits command-only workflow children with
    `:network :none`. Provider transport requires separate qualification and
    public admission; private transport implementation does not grant either.
    This profile applies only to workflow-mode children, without changing the
    authority of ordinary host commands/providers or path-mode children.
    Authority:
    [run-ref confined child environments](../docs/design/workflow_lisp_run_ref_expression_environments.md#isolation-credentials-and-resource-contract)
    (D1, F3 deltas table); security acceptance also requires an independent
    isolation review and the design's F3, F3b-channel and F3b-checkpoint
    gates.
  - The profile is a sibling of `provider_phase_isolation.v1` on the same
    rootless Bubblewrap substrate (descriptor-bound root, cgroup v2
    containment slots, `DurableLaunchReleaseGate`, result broker). It is not
    registered as a provider-isolation backend and never selects, renames,
    weakens or satisfies `provider_phase_isolation.v1`; a request for it
    through that policy refuses as an unsupported backend. No container
    engine, setuid helper or host execution fallback exists.
  - Rootfs: the runtime imports the digest-pinned `:image` at installation
    into a sealed content-addressed snapshot under the snapshot assembly
    rules above, with empty mount points `/workspace`, `/result`, `/tmp`,
    `/run`, `/dev` and `/proc` in its manifest. Image entrypoints never run.
    Each holder launch rehashes the rootfs through a retained descriptor and
    binds that descriptor. Provider executables, `/bin/sh`, `/usr/bin/env`,
    `setsid` and the relay interpreter are image executable pins; no host
    binary is bound, and host `PATH` pins or package-origin checks never
    authorize them.
  - Containment: each holder launch runs in its own transient delegated user
    scope (`Delegate=yes`, `MemoryMax`, `MemorySwapMax=0`, `TasksMax`,
    `CPUQuota`, `OOMPolicy=continue`) around a launcher released only by an
    exact token after the scope's limits and policy read back equal to the
    request and the scope root is verified empty. The scope holds a `holder`
    slot, a `host` slot for host helpers and one slot per leaf. An
    unavailable user manager, refused delegation, a missing controller or a
    read-back mismatch refuses before release with
    `run_ref_environment_unavailable`. The provider-isolation containment
    root and this scope never share a path.
  - Holder: one `bwrap` per child attempt and controller session with user,
    IPC, PID, network, UTS and cgroup namespaces unshared,
    `--disable-userns`, all capabilities dropped, `--clearenv`,
    `--new-session` and `--die-with-parent`; size-bounded tmpfs at
    `/workspace` (`:workspace-mib`), `/tmp` and HOME (256 MiB), `/dev/shm`
    (64 MiB) and `/result` (128 MiB); `/dev` and `/run` read-only; no
    `/sys`; the sanitized `.git` read-only at `/workspace/.git`. The
    in-namespace holder processes hold only `/dev/null`, the two inherited
    unix socketpairs and guest-owned objects. Leaves run serially under the
    image's `setsid` in their own slots; the host trusts only cgroup
    membership, whole-slot quiescence, its deadlines and its own bounded
    reads. A foreign holder-slot member refuses with
    `run_ref_environment_escape_rejected` and kills the scope; a holder
    death fails the pending attempt with `run_ref_environment_lost`.
    Admission records `kernel.yama.ptrace_scope >= 1`.
  - Authority outside the clone: the child's control root (run header,
    checked child artifact, memo, attempt evidence, checkpoint header, holder
    release gate) lives beneath the parent run root, next to
    `run-ref-attempts.jsonl`, outside the clone and every mount and
    descriptor granted to the guest. The guest sees only the workspace
    execution copy, bounded scratch, the result ingress and, for
    `:model-only`, the relay socket. Host `/`, home, parent and peer
    workspaces, the source mirror, credentials, SSH agents, engine sockets
    and orchestration state are absent.
  - Host Git materialization runs with no credential helpers, SSH agent,
    global or system configuration or proxy environment, and leaves no
    alternates, shared mutable objects, worktree links, executable hooks,
    host-bearing remotes or parent links reachable from the clone;
    submodules and LFS stay rejected. Delta collection never runs
    repository-controlled hooks, filters, external diff or configuration.
  - Host reads of candidate-controlled data: the holder tmpfs is read only
    by the checkpoint copier and result import, through one root descriptor
    per mount opened from `/proc/<holder>/root`, validated by holder-slot
    membership and never reopened by path; traversal is component-wise with
    `O_NOFOLLOW` and an `st_dev` pin, regular files and directories only,
    symlink targets as strings, bounded bytes; `st_nlink > 1` is admitted on
    the tmpfs only. Every other host read uses the existing descriptor-rooted
    owner on the host clone after quiescence. Clone files named by
    stable-command tokens, document fills and prompt dependencies are bound
    by content at `started` through that no-follow reader: a symlinked token
    binds its target string and never a host target. Executables, closures
    and interpreters must be image pinned; one that resolves into the clone
    refuses at dispatch before `started` with
    `run_ref_environment_effect_unsupported`.
  - Network: `:none` grants none. `:model-only` keeps the network namespace
    unshared and binds one unix socket to a host-owned inference gateway.
    It admits only qualified provider/model operations toward a fixed upstream,
    with request/response byte limits, an attempt-bound expiring capability,
    a request ceiling and the remaining durable child wall budget. Cancellation,
    expiry, revocation, wall exhaustion or per-request byte excess cancel pending
    local auth and transport operations and streams. Token/cost ceilings require
    endpoint-specific enforcement evidence; if installation policy requires an unsupported
    ceiling, admission refuses. Bytes or disconnection do not establish remote
    generation/cost limits, and incomplete usage/cost is UNKNOWN. No arbitrary
    URL, CONNECT, redirects, host tools, filesystem API or credential reads are
    exposed. The image-pinned relay runs in the provider leaf and dies with it;
    issued capabilities are excluded from runtime-authored durable transport/
    control records and their projections, and irreversibly revoked at attempt
    stop and before result import or workspace checkpoint. Guest-authored copies may remain as
    inert data under the [retention and teardown rule](#confined-capability-retention-and-transport-teardown).
    Qualified Codex managed ChatGPT login may be reused only by a private
    per-leaf pinned native auth owner, with serialized acquisition, initial
    account/origin/routing binding and strict refusal on mismatch or error as
    specified by D7. Native refresh stays native. Authfiles, permanent upstream
    credentials and owner RPC channels never enter the guest; the host owner
    cannot execute candidate coding or tools. Unsupported transports refuse.
  - <a id="confined-capability-retention-and-transport-teardown"></a>Confined capability retention and transport teardown:
    this explicitly narrows the former universal durable-artifact exclusion for
    the capability deliberately issued to a guest. Never persist that token or
    its hash in runtime-authored transport/control, policy/configuration,
    ledger/binding, admission or diagnostic fields, env/argv/request dumps, or
    their projections. Construct retained configuration and prompt inputs before
    injecting the capability into the ephemeral launch overlay/script; never
    serialize that prepared request or transcribe its private channels.
    Guest-authored stdout/stderr, typed results, workspace files, permitted names
    and symlink targets may reproduce, split or encode the capability. After
    irreversible revocation they follow ordinary IO, checkpoint, evidence,
    snapshot, memo, export and retention rules, including existing bounds and
    truncation. Their copies and derived inputs remain untrusted guest data,
    never permission, binding or a grant. No production token scanner, special
    coincidence rejection or content sanitizer is selected; there is no promise
    of absence of this information in guest content. Arbitrary guest strings,
    including names/targets equal to or encoding the token, must not reach
    persisted error/control metadata: use closed diagnostic categories before
    persistence, not token matching or replacement. This exception does not
    admit authfiles, upstream bearers, permanent credentials or native auth RPC
    into the guest or runtime-authored evidence/diagnostics.
    Before import, checkpoint or publication of guest content, irreversibly
    revoke the grant, close channels, terminate/reap owned work, prove quiescence
    and verify removal of the private leaf script. A close, quiescence or script
    retirement failure blocks those boundaries and successful leaf return.
    During a blocked ACK or after controller loss, a revoked script may remain
    as inert private transport residue pending validated retirement; it is never
    retained evidence, exported content or reusable authority. Scope emptiness
    and script absence are distinct oracles. The cancellation observer performs
    no filesystem cleanup. The lifecycle retires its validated script tree after
    quiescence; recovery first validates inventories and empties exact scopes,
    then validates and retires only the recognized private tree before further
    effects. Validate roots/parents, ownership, modes, mount boundaries and the
    closed directory/leaf-script shape without following links or interpreting
    script bytes. Preserve detected replacements or unexpected objects and
    block dependent continuation; readonly recovery never mutates. Namespace
    authority assumes the runtime is the sole authorized script mutator, not
    protection against an arbitrary same-uid host replacement after identity
    loss. A recovered token never restores authority; another leaf/incarnation
    requires a fresh reservation and capability.
  - During a provider leaf, its private gateway and native auth owner execute
    in the existing host containment slot, under the scope's resource limits.
    No checkpoint/helper runs concurrently with them. Revoke and close their
    channels, terminate and reap owned work, and prove both host and leaf slots
    empty before the normal quiescence/import/checkpoint boundary. Controller
    loss must terminate both gateway and native owner; a worker-only death
    signal is insufficient. Recovery retains the existing whole-scope kill and
    validation order. No trusted-process exception to inter-leaf quiescence is
    introduced.
  - Before the first reservation and native startup, establish one absolute
    BOOTTIME deadline from the minimum of the provider timeout and the durable
    remaining child allowance. Guest release and later acknowledgements do not
    reset it. A bounded leaf-local cancellation observer remains active across
    every persistence, emit and acknowledgement wait, independently of the
    lifecycle writer. It can only revoke, close channels and stop/empty owned
    containment; it cannot grant authority, bind an account, write the ledger or
    publish budget closures or terminal records. Expiry or cancellation is
    irreversible for that incarnation: a late acknowledgement cannot activate
    an owner, capability, release, acquisition or POST. Any reservation that
    became durable remains consumed. The lifecycle alone validates durable
    authority and quiescence and publishes subsequent terminal facts. This is
    not a service or an autonomous budget watchdog after controller loss.
    The observer is a bounded controller thread independent of the lifecycle's
    writer lock, persistence queue, callback Future and locks held during durable
    waits; cancellation reaches it directly. Its containment authority is bound
    to the already validated scope and needs no ledger query. The process-creation
    thread preserves its parent-death lifetime; the controller-to-worker-to-owner
    chain and owned descendants must terminate on controller loss. A blocked
    administrative response does not close or truncate wall accounting. The
    [parent ledger](state.md#confined-provider-capacity-and-binding) owns
    reservations/binding; neither this observer nor a gateway thread writes it.
  - Enforced resources: CPU, memory, process count, workspace and scratch
    bytes, export bytes, file count and depth, and bounded stdout/stderr; a post-run `du`
    is insufficient. Protected evidence is charged to a separate
    installation-policy evidence allowance, never to `:output-mib`.
    Effective limits and kernel settings are retained in admission evidence.
    Cumulative child wall time includes host-side work and is checked by the
    live controller. The [durable wall-budget rule](state.md#confined-wall-budget-recovery)
    charges open intervals through recovery quiescence, including controller
    downtime and host suspension using fixed `CLOCK_BOOTTIME`; a different
    boot with an open interval refuses resume. This accounting does not
    enforce an autonomous wall deadline while the controller is absent; no
    watchdog is selected. Kernel containment remains in force, and recovery
    must kill and empty every exact boot-bound remnant, including `host`,
    before checkpoint reads or replacement. Ambiguous identity or failed
    quiescence blocks recovery, never authorizes a replacement or FAILED.

- Adjudicated provider child workspaces (v2.11)
  - The adjudicated-provider executor and its candidate workspaces were removed on 2026-11-12
    (packages kept at git tag `archive/dead-executors-2026-11-11`; the whole runtime: commit
    `08cdd59b`). See the [salvage record](../docs/design/trial_and_adjudication_salvage.md).

- Reusable-call operational-risk boundary (versioned v2.5 contract; ordinary host calls)
  - The first `call` tranche is intentionally non-isolating.
  - The loader/runtime must not claim proof of arbitrary child-process filesystem effects from imported `command` / `provider` steps.
  - Every DSL-managed reusable-workflow write root that must remain distinct across invocations is expected to be surfaced as a typed workflow `input` with `type: relpath`.
  - Call sites are expected to bind distinct per-invocation values for those write-root inputs whenever repeated or concurrent calls could otherwise alias the same managed paths.
  - In the retained v2.5 reusable-library contract, DSL-managed write roots
    that need per-invocation separation must be typed `relpath` inputs; fixed
    roots outside that subset are rejected by the owning validation. Current
    checked command/provider IO preserves its own path/closure/root validation;
    old source/type support does not admit a flat call executor.
  - This contract covers orchestrator-managed paths only. Undeclared child-process reads/writes remain an accepted operational risk until a later execution-boundary change exists.

- Secrets handling
  - `secrets: string[]` declares environment variable names that MUST be present in the orchestrator environment.
  - Missing secrets cause step failure (exit 2) and populate `error.context.missing_secrets`.
  - Empty-string values count as present.
  - Precedence: if a key exists in both `env` and `secrets`, the child receives the `env` value and it is masked in logs as a secret.
  - Masking: best-effort replacement of known secret values with `***` in logs, state, and prompt audit.

- Environment inheritance
  - Child processes inherit the orchestrator environment, then secrets are overlaid, then step `env` is applied (step `env` wins on conflicts).

- Cross-platform note
  - Examples use POSIX tools (`bash`, `find`, `mv`, `test`). On Windows, use WSL or adapt to PowerShell equivalents.

- Dashboard content isolation
  - Dashboard previews render approved file bodies as escaped text or escaped JSON only; prompt, log, provider transport, state, backup, artifact, HTML, and SVG payloads must not execute in the dashboard origin.
  - Preview and raw responses set `X-Content-Type-Options: nosniff`.
  - Dashboard HTML routes set a restrictive Content Security Policy with `default-src 'none'`, `base-uri 'none'`, `object-src 'none'`, `frame-ancestors 'none'`, and `script-src 'none'`, plus only the minimal style/image allowances needed by the server-rendered UI.
  - Raw file responses default to `Content-Disposition: attachment` and `text/plain; charset=utf-8` for textual files or `application/octet-stream` for non-text files.
  - The dashboard's request log on standard error escapes control characters, with and without `--write`, so a request cannot write terminal sequences to the screen that shows the dashboard's address and secret; each request's socket waits at most 30 seconds, so a request that never finishes holds no thread.
  - Dashboard routes must be read-only: they must not mutate workflow YAML, run state, logs, artifacts, backups, provider session files, or workspace source files, and must not execute operator commands. Without `dashboard --write` this holds for every route and method; with it, the one exception is below.
  - `dashboard --write` ([design](../docs/design/dashboard_chat.md#security) S1 to S9) adds one write: creating one operator message file in a live attempt's `messages/`, through the function behind `orchestrator message`. A message steers an agent that runs with permission checks bypassed, so the right to send one is the right to run code as the owner, and the write path is built as if the network were hostile. The dashboard refuses to serve under `--write` unless the address it bound is a loopback address. A secret of 256 random bits, drawn at startup, kept in memory only and printed once on standard output, guards every route, for GET and POST (another method reaches no route and gets the server's 501), as HTTP Basic credentials of the user `orc`, compared in constant time; it is in no page, log line, argument or file. A write must be a same-origin form post: exactly one `Origin` naming a loopback host (or the bound host) with the dashboard's port, a missing or `null` one refused; a `Sec-Fetch-Site` that, when present, is `same-origin` or `none`; the `Host` check; a form-encoded body of at most 32 KiB with exactly its four fields (form encoding can triple each byte of a message's 8,000); and a token that is an HMAC, under the secret, of the route, the run, the step and the attempt, so a token works for one attempt of one step in one launch only. A request that fails any check gets 403 and writes nothing. The step is looked up among the run's rows; a message goes only to the attempt the form was shown for, and to none once that attempt has ended; the text is data, written as one JSON-encoded input line; nothing from a request becomes an argument, a path or an environment variable. The dashboard writes no other file and starts no process for it. Every response carries `Referrer-Policy: same-origin` (not `no-referrer`, under which a browser's form post carries `Origin: null`), `Cache-Control: no-store` and `Cross-Origin-Resource-Policy: same-origin`. The content policy changes by one frame: the run page adds `frame-src 'self'` and `form-action 'self'`, the stream frame's route sends `frame-ancestors 'self'` in place of `'none'`, so no other origin can frame either, and `script-src 'none'` stays on every page; the server's own error pages carry the same policy and `nosniff`, and a request without an HTTP version is refused rather than answered as HTTP/0.9 without headers. The terminal's credential and the dashboard's are separate; neither opens the other. Anyone who can read the dashboard's standard output, or act as the owner on this machine, can send messages; `by` and `via` are attribution, not proof.
  - The run page's Source tab reads a workflow source file only when its resolved path, symbolic links included, lies inside the workspace root or the packaged standard library; any other path is named and not read, whatever the run's program names. The text is escaped and nothing is compiled ([readers](cli.md#evaluated-readers)).
  - These rules and the content policy (with the frame of `--write` above) hold with and without `dashboard --terminal`. The browser terminal ([design](../docs/design/dashboard_chat.md#level-3-a-terminal-in-the-browser) X1 to X10) is another program, `ttyd`, on another port, and has its own rules. It listens on loopback only, and the dashboard refuses `--terminal` on a bound address that is not loopback. A password for the user `orc` (256 random bits) and a base path (128 random bits), both new at every launch, guard it: without the password every address answers 401, with it every address outside the path answers 404, and its websocket requires an `Origin` that matches the request's host and port (`-O`). The password is printed once on the dashboard's standard output and written nowhere else; the path appears only in the Chat tab's links. Both are arguments of `ttyd` and so readable by every account on the machine in the process list: `--terminal` is for a machine only its owner uses, or one whose `/proc` hides other accounts' processes, and the dashboard prints that warning. A request carries three values, each checked against `[A-Za-z0-9._-]{1,128}` by a wrapper that parses no options; no request chooses a command, a flag, a directory, an environment variable or a session id: the wrapper takes the command the Chat tab displays from the run's records, with the session id only in its CLI's shape and no permission-bypass flag, and enters exactly the launch directory the Chat tab displays, the one the run's journal records for the call (it may lie outside the workspace root, where the program's `:workspace` put it), only when that path is absolute, is a directory, does not end in `;` and resolves to itself with no symlink component; the tab offers no link for a directory that fails this check, and the session's pane enters the directory itself and starts nothing unless it is still that directory, which closes a swap after the wrapper's checks. Before it starts a session it discards input typed ahead and asks; only `y` and Enter start it. For a live interactive task turn the link reaches the call's own pane instead: the wrapper attaches a read-write tmux client to the call's tmux server, built only from a reservation the readers below trust and only while the turn has no record and its socket exists, after discarding input typed ahead and without a question. That client can cause what the type line in the owner's own terminal can cause, and nothing more: what is typed reaches the agent, which runs with permission checks bypassed and can change the result the call commits; and while the client is attached the call's turn is held, up to the call's `:timeout-sec` (then `provider_timeout`) or without limit when it has none. Closing the browser tab, or the dashboard's end, hangs the client up and releases the hold. The record counts lines typed in the task turn and does not say from which terminal. An account that reads the terminal's password and path can do this to every live interactive call. No terminal process carries `ORCHESTRATOR_OUTPUT_BUNDLE_PATH`, so none counts as a run's live attempt. No session carries the variables of a Claude Code session the dashboard was started from (`CLAUDECODE`, `CLAUDE_PID`, `CLAUDE_EFFORT`, `CLAUDE_CODE_*`: a session id, a messaging socket and its token): `ttyd` is started without them, and the session's command unsets the known names again, which also covers a tmux server started earlier with them. Limit: the `orc-chat` server keeps the environment of the client that started it, so a variable not on that list which the server already holds reaches every later session until `tmux -L orc-chat kill-server`. The wrapper runs with `PYTHONPATH` set to the parent directory of the dashboard's `orchestrator` package, which precedes the standard library, and loads the package's files fresh at each connection: a module planted in that directory, or a change to the checkout, runs in the next terminal connection; a writer of that checkout already controls the dashboard's next start. A person at the terminal can run code as the owner; the rules bound what a request can start, not what that person can do.

- Interactive task turns (`run --chat`; [providers](providers.md#interactive-task-turns-run---chat))
  - Each such attempt starts its own tmux server, ended with the attempt, on the socket
    `/tmp/orc-peer-<token>/tmux.sock`. Its protection is the directory, created with mode `0700` and owned by
    the run's user; the socket itself reads `0600` with no client attached and `0700` while one is (tmux changes it),
    so its mode is no boundary. The directory is removed once the attempt's cleanup has proved the server gone. The attach commands (on the console, in `activity.txt`, on the Chat tab
    and in `report`) are not secret; whoever can open that socket, the same user or root, gets a terminal into an
    agent that runs with permission checks bypassed, which can run any command as the owner. The runtime never
    types into the client.
  - The client gets the environment its headless launch would get, the result locator included, without the
    template's `env_unset` names and without the exact names a surrounding Claude Code session sets
    (`SESSION_UNSET` but the locator); tmux adds `TMUX`, `TMUX_PANE` and `TERM`. No server outlives its attempt,
    except after a SIGKILL of the run, when `resume` and `invalidate` refuse until it is stopped.
  - The task (`T1`) is an argument of the client, Claude's, Codex's and `agy`'s alike, so it is in the process list,
    readable by every account on the machine whose `/proc` is not hidden. Claude's and Codex's headless task
    launches send it on standard input instead, and so does `agy`'s open-input task launch; `agy`'s other headless
    launches carry their prompt as an argument too.
  - `session.jsonl` is a copy of the session's transcript (Claude), of the claimed rollout (Codex) or of the claimed
    conversation's transcript (`agy`), unmasked provider content (tool arguments and results included), mode `0600`,
    labelled so where the dashboard links it.
  - For a Codex call the runtime reads `/proc/<pid>/fd` and `/proc/<pid>/stat` of the processes of the client's
    session, to find the rollout they hold, and, once a client that took nothing has ended, of every process it
    can read, to leave out rollouts a process with a controlling terminal holds; it reads which files are open,
    never their contents, and skips a process it cannot read. Codex runs the agent's shell commands in sessions of
    their own, outside the client's: the hang-up and the run's signals do not reach a command left running, as for
    a headless Codex call.
  - For an `agy` call the runtime reads, in the CLI's home under the client's `HOME`
    (`.gemini/antigravity-cli`): the names in `conversations/`; the conversation index
    (`conversation_summaries.db`) over read-only SQLite connections (`mode=ro`, one statement at a time, no
    transaction left open), one for its columns before the start and one held from the claim to the client's end,
    which leave the index's `-wal` and `-shm` files beside it until the CLI next closes the index; the claimed
    conversation's transcripts, and in the check before a headless run those of conversations new since the start.
    It never opens a conversation's own database, and it writes nothing there: not `settings.json`, no hook file,
    no row. To claim the conversation it reads `/proc/<pid>/stat` of every process it can read, to find the pane
    wrapper's one child, and that child's `/proc/<pid>/fd`, to see which `presence/*.lock` files it holds open; it
    reads which files are open, never their contents. It runs `agy --version` before the start.
  - The `agy` pane's output is piped (`tmux pipe-pane -O`) into the runtime's own filter, which keeps only the
    values of the CLI's OSC 7501 status sequences and appends them to `interactive-status.jsonl` in the attempt
    directory; nothing else of the screen is stored. Until a conversation is claimed, each poll reads the pane's
    screen (`capture-pane`) for the trust dialog's sentence only.
  - The runtime trusts, for the TUI's session only, whatever directory the workflow launches an `agy` call in: the
    interactive task turn and the `agy` fork step pass `--settings '{"trustedWorkspaces": ["<directory>"]}'` for
    the launch directory, so the CLI shows no trust dialog there; this is the owner's choice. Nothing is written
    to the owner's `settings.json`: the CLI does not save a session setting. Trust lets the CLI load that
    directory's own `.agents/hooks.json`, whose hooks are shell commands the CLI runs on events without the model
    choosing them (since 1.5.21 a `PostToolUse` hook can replace the tool output the model sees), and recognise
    its project agents (`.agents/agents/`). A workflow that runs an `agy` call in a repository from elsewhere (its
    `:workspace`, or the workspace root) runs that repository's hooks in the TUI with no question asked: an author
    should know where each call runs. The runtime never answers a dialog shown all the same: one it recognises
    ends the call as not taken (the fork step refuses `trust_dialog`). One it does not recognise is held, like any
    dialog, while a person is attached read-write, and a person who answers it writes the directory into the
    owner's `trustedWorkspaces`.
  - Stated limit: the status is written to the pane's terminal, which any process of the owner's account can write
    to, the agent's own commands included. A done written so is read as the CLI's and ends the turn early once the
    transcript and the index also agree; the TUI removed such a sequence from a tool's output before it reached the
    pane in the live check. The status file lies in the attempt directory, which the agent can write; that gives it
    nothing writing the sequence does not.
  - `agy` runs the agent's background commands and daemons as the CLI's own children in sessions of their own,
    outside the client's process group, with the attempt's result locator in their environment; the hang-up and
    the run's signals do not signal them. In the live check a daemon was gone half a second after the hang-up. One
    that lives on after a SIGKILL of the run makes `resume` and `invalidate` refuse, as the client does; one that
    lives on after an attempt that failed (a timeout) does not, since the refusal covers a pending attempt only.
  - Each interactive `agy` attempt leaves its conversation in the owner's store, as a headless call does; after a
    SIGKILL of the run no record names it (`agy conversations list` shows it).
  - Another process of the owner that knows a Codex session's id can queue a message for it (`codex queue`), which
    the agent, running with permission checks bypassed, may act on. No registry announces the session, and how
    such a message appears in the rollout is not established.
  - Any Claude Code session of the owner on the machine can send the call's agent a message: the TUI registers
    in Claude's process registry as a peer (*Live*), and so does a headless `claude -p` launch while it runs, so
    this holds for headless Claude calls too. Such a message can make the agent do anything a typed line can.
    `interactive-turn.json` counts the ones that reach the task turn (`peer`). No flag of the CLI turns it off.
  - Readers (the dashboard, `report`, `resume`'s message) build the tmux commands only from an `interactive.json`
    whose reservation `InteractiveTerminalReservation.from_dict` accepts and whose namespace directory is this
    user's private directory with the recorded device and inode, and run no tmux themselves. The browser
    terminal's wrapper (`dashboard --terminal`) builds its attach from the same check and runs the type line; it is
    a terminal of the owner, not a reader.

## Fork Namespace

`orchestrator fork` and `orchestrator tune`
([CLI](cli.md#run-fork-and-tune-prototype)) run a fork's continuation, a
confirmation run and a `--verify` command under
`bwrap --dev-bind / / --tmpfs DIR [--tmpfs HIDDEN ...] --bind FORK_WORKSPACE PARENT_WORKSPACE
[--ro-bind COPY ORIGINAL ...] [--ro-bind FORK_DIR/fork.json FORK_DIR/fork.json] --unshare-pid
--proc /proc --chdir PARENT_WORKSPACE --die-with-parent`. The namespace hides the
snapshot directory `DIR` and each `fork --hide` directory (a `tune` hides its
OUT, with its other forks and its log) under an empty tmpfs: a step sees an
empty directory there, and what it writes there is lost with the namespace.
It binds the fork's workspace over the parent workspace's path, read-write;
each edited source that lies outside the workspace over its original path,
read-only (with `--rerun`, SITE's own source outside the workspace, read-only
at its path); and, once the fork is made, `FORK_DIR/fork.json`, read-only.
Everything else, `$HOME` included, is the host's file system, bound read-write
as it is.

The namespace has a PID namespace of its own, with its own `/proc`, so that no
process of a continuation outlives it: when its command ends, or when the
process that started `bwrap` dies by any signal (SIGKILL included;
`--die-with-parent`), every process in it ends. `tune` starts each `fork` with
`PR_SET_PDEATHSIG`, so a `tune` killed by any signal ends its forks. Inside,
`/proc` shows only the continuation's processes, and `resume`'s check for live
attempt processes looks there: no attempt of a fork outlives its namespace, and
a second continuation beside a live one is refused by the workspace lock.

It is not a sandbox. It exists to give the fork the parent's path and to end
its processes with it, and it isolates nothing else: a step runs with the same
user, network, environment and credentials as the host. A step can still write, outside the
fork's workspace, anything the user can: the home directory and the agent CLI's
own files there (sessions, per-directory memory), `/tmp`, `OUT` of a `tune`
(its log included), other forks' directories, and
the parent's files by a route that is not a path into its workspace (another
mount of the directory, or a hard link kept elsewhere to one of its files; a
symbolic link to the workspace's path resolves into the fork). A step can also rename an ancestor directory of the
snapshot directory or of the parent's workspace: a hidden or bound path shadows
only its own mount point, so the rename moves the whole tree on the host, the
parent's run, its snapshots and other forks with it. Only the parent
workspace's own path is shadowed. The parent's journal and files are protected
from a fork's runtime because the runtime writes only under the bound path, not
because a step is prevented from reaching them. `tune` keeps `--verify CMD` out of
every file a step can read by keeping it in its own arguments, which a step's
`/proc` does not show.

## Durable Host Input And Python Authoring (Target 2.40)

Local run-writer access authorizes `orchestrator.host_input.answer`/`cancel`.
`by` is required nonempty, non-whitespace, NUL-free text; `attestation` is an
optional opaque string. Both are attribution, not independently verified
identity or authentication. No remote approval service or dashboard write
endpoint is introduced, and that stays true under `dashboard --write`, whose one
write creates an operator message file and never answers or cancels a host-input
request. Exact request IDs bind immutable run/header/program,
dynamic effect and attempt authority; they do not establish separate tenancy
for a copied complete run.

Mutators acquire the existing run writer lock, reread checked authority and
validate request lineage, full answer/reply contracts, finite JSON, deadline,
ordinary resume preflight and safe evidence before writing. They use retained
descriptor-relative `WorkspaceFiles`, not inferred workspace paths or a new
host lock. Workspace defaults to the current directory and must match the
header's run-relative result-root relationship; custom state directories do
not grant implicit workspace authority.

Evidence uses the ordinary no-follow safe workspace reader. An explicit
changed-evidence override permits presentation changes, absence or read errors;
it never permits traversal, forbidden symlinks, unsafe objects, changed semantic
documents/producers or a failed typed path contract. Request/reply views are
not authority. Notification email contains request identity, deadline and
command shapes, with no evidence bodies, attestations or suspension log previews.

Python source imported by `py check/build/run` is trusted build-time code.
Importing and tracing can perform normal Python filesystem, network or process
side effects; symbolic-value refusals are not a sandbox. Decorators retain
bodies until explicit build; runtime effects must use the admitted builders.
The emitted `.orc` is checked through the same compiler, manifests and runtime.
Captured local Python, prompt, imported `.orc` and manifest inputs are retained
in immutable snapshots beneath `.orchestrate/python/`; frozen builds compare
them with the entry-specific successful pin. Runtime closures and workspace
inputs keep their existing freshness rules. Snapshots are published through
no-follow retained directories, a complete temporary snapshot and atomic
no-replace installation. Existing bundles must match exact expected
files/bytes; divergent or symlinked destinations refuse. Keep generated source
and its diagnostic map while runs reference them. Resume uses recorded generated
source/manifests and never imports original Python or rereads authoring templates.

## Review Panel (`orchestrator review`)

- A seat is a directory and a prompt, not a confinement. Each referee's CLI
  is launched in `seats/<name>/` of the review folder through the built-in
  templates `claude_unrestricted_workspace`, `codex` and `agy`, which pass
  their CLI's permission bypass. A referee can read and write anything the
  user can, the folder included: the subject, the standard, run records and
  another seat's committed result. The report shows what each seat was sent;
  it cannot show that a seat read nothing else.
- The subject is trusted input. Text written by someone else can carry
  instructions to referees that can run commands. The command is for the
  user's own documents and changes; it has no mode for untrusted input.
- `--diff RANGE` runs the user's `git diff` in the current repository, with
  RANGE as one argument (one that starts with `-` is refused) and with
  `--no-ext-diff` and `--no-textconv`. Git itself may still run programs the
  repository configures, such as `core.fsmonitor` and a `filter.<name>.clean`
  driver, so a diff of a repository the user does not trust runs that
  repository's code.
- The subject and the standard go, whole, to every vendor seated, and to the
  author's vendor when there is more than one round. The command adds no
  other recipient: it calls no service of its own and reads no key; each CLI
  uses its own login.
- `report.html` embeds, by default, every prompt as sent (which holds the
  subject and the standard), every result as delivered and the diffs between
  rounds: sending the report sends the document. `--no-prompts` leaves those
  out, and the error output of failed calls (a CLI's error output can quote
  what it read). What stays can still hold text of the subject: the
  referees' quotes (of any length), summaries, claims and reasons, the
  author's replies, the positions and file names. The report names the folder
  by its name, never by an absolute path.
- The report runs nothing and loads nothing: it has no script, stylesheet
  link, frame or image, and no link that leaves the page. Every text from a
  referee, the author, the subject or the standard is HTML-escaped; Markdown
  in a referee's text is rendered with raw HTML off, no math, and links and
  images shown as their source text. The page's first `<head>` element is a
  content security policy (`default-src 'none'; style-src 'unsafe-inline'; form-action 'none';
  base-uri 'none'`).
- The dashboard's Markdown preview draws `$...$` math as MathML only when the
  converter's output is MathML and nothing else (allow-listed elements and
  attributes with plain values, no comment, CDATA or processing instruction);
  any other formula is shown as its escaped source, so a formula cannot put
  markup or a link into the page.
- `run.log` in the folder holds the output of each `run` and `resume` the
  command started, including the last lines of a failed call's error stream.

## Trusted-host consistency observation

[Sequential observation](dsl.md#one-call-observation-target-240) trusts the host,
installed Codex CLI and writer. Reviewer turns use Codex native
`--sandbox read-only` tool access, for fresh and resumed native sessions. The
trusted CLI writes the final response to the private attempt result path via
`--output-last-message`; typed validation still gates the ordinary commit.
Other reviewer profiles refuse before the source starts. Nonobserver provider
launch authority is unchanged.

This is no confidentiality or hostile-process boundary. No added isolation
backend, credential protection or session segregation is provided. The writer
can access host files, including reviewer state, and shared assistant prose may
contain sensitive material. Files can change while inspected. Recheck cited
text before applying a finding.


### Restricted managed provider processes

A managed provider adapter must establish its access profile before binding. Restriction is an adapter and runtime
property. Selecting a working directory or declaring a role in source does not establish it. Both restricted Pi
profiles disable MCP, ambient extensions and context loading. The scoped lead profile explicitly allowlists one
packaged proposal tool. The tool-free profile disables all tools. Both consume an explicitly prepared prompt and
checked native history. ORC uses a standalone trusted launcher with Python isolated mode and standard library only.
The launcher requires Linux Landlock ABI 6 and creates an abstract Unix socket scope before executing the provider.
The child and its descendants cannot connect directly to the writer's listener outside that scope. The launch
passes no socket descriptors. Unsupported hosts refuse the profile before launch. This boundary covers direct
access to the abstract writer socket under the trusted-host threat model.

For `when-ready`, the writer checks the relative path against its declared
root and rejects hidden path components. A sibling name grants no read
access. The writer reads regular files through the pinned workspace
descriptor with no symlink traversal. All paths share a 16 KiB budget.
Only an underlying `ENOENT` produces a missing marker. A symlink,
unreadable file, nonregular entry or excessive size fails the wait.
The [timing journal](state.md#elapsed-deadline-records) holds private
evidence bytes. A positive judgment releases the guarded body without
changing its permissions or granting approval.

A periodic reviewer receives the bounded observation for its checked
sibling, with no ambient document reads, live input, lead tools or other
session history. Its saved observation and the original terminal JSON
of checked prompts are private journal evidence. A dedicated skill turn
uses its own keyed receipt and exact text response. Steering
authority comes from the checked timer and the same open native target,
independent of operator chat and lead exposure. Generated text cannot
select a different destination or change the target's permissions.

A Codex skill checker uses only the explicitly selected
`.agents/skills/<name>/SKILL.md` under the trusted invocation workspace.
The writer opens each component without following links and accepts a
single-link regular UTF-8 file up to 64 KiB with matching name and
description-only metadata. The provider must confirm a unique enabled
local entry without plugins or tool dependencies. The managed channel
uses a read-only sandbox, disabled approvals, hooks, plugins and MCP,
no execution environments, no dynamic tools and the same Landlock
socket scope. The skill body is private native history. Only its digest
enters the checker input evidence. The host and checkout remain trusted.

Skill arguments are printable, trimmed UTF-8 strings of at most 8192
bytes. Slash, dollar, control characters and line breaks are refused.
Arguments cannot choose a command, registration root or target. A
separately qualified native steer must preserve both fields and the
exact turn. The Codex adapter permits only plain text steering.

Provider adapter callbacks use the writer's bound turn channel. External question text carries no authority to
choose a sender, bind another turn or access the owner's command ingress. Scoped selection keys identify one
attempt granted to the nearest lead scope. The scoped Pi tool returns a proposal without a socket, file access or
command execution. The writer accepts it through the authenticated adapter channel only after checking native tool
execution, the current responder and the same active grant frozen in its input. Owner submissions use the
invocation's input policy and independent authority. Reply delivery and steering require exact native evidence for
their target and action nonce. Unknown
delivery leaves the attempt pending. See the [live journal](state.md#live-interaction-journal-target-240).

### Managed owner controls

For retired evaluated targets, [inspection only](cli.md#executable-support-boundary)
includes the browser, terminal and monitor. A stored control or old session
cannot authorize a new submission or editor connection.

The managed writer binds one Linux abstract Unix stream socket for its
invocation. Discovery uses the pinned run directory's absolute path,
device and inode. No socket file or token is published. Each side verifies
the other's effective UID with `SO_PEERCRED`. The client additionally
checks the server PID against the exclusive flock on that run's
`run.lock` in `/proc/locks` and verifies a fresh echoed challenge.
If a concurrent lock-table read omits the held row, it scans a bounded set of
the peer's `/proc/PID/fdinfo` records for that exact exclusive flock, then
revalidates the lock-file and run-directory bindings. It fails closed when
neither source proves the exact owner.
The writer rechecks its own lock and directory binding at dequeue.
Loss of those checks disables the action. A process under the same UID
can impersonate an operator. The trusted host, including its local
processes and configuration, remains the security boundary.

One bounded UTF-8 JSON frame per request has a four-byte unsigned
big-endian length. The listener rejects zero or more than 65,536 bytes
before reading the body. It bounds read time, checks the envelope,
rejects duplicate fields and accepts only an inspection probe or a
typed owner command. The socket worker queues work for the run writer.
The writer resolves the checked occurrence again and validates the
invocation, writer generation, nonce, current target, request generation
or predecessor, action rights and input policy. Keys and challenges
carry no independent authority. A disconnected client cannot cause a
second offer. A lost acknowledgement needs native evidence before
continuation.

The [restricted managed provider processes](#restricted-managed-provider-processes)
and their descendants run outside the listener's abstract socket scope.
No provider callback, approval, mailbox entry or dashboard message grants
owner access. The [managed controls](cli.md#managed-live-controls-target-240)
are separate from durable host input and legacy chat.

The [terminal navigator](cli.md#joining-an-existing-run) checks the workspace
and uses the same owner socket at the captured memo frontier. Local selection
and request numbers convey no authority. The client pins a draft to the
displayed generation and target. It never redirects a draft to a replacement
attempt or reissues a command on reconnection. Activity reads use the
pinned directory and a bounded tail of the attempt's regular file without
following symlinks. Terminal display escapes control characters. The
dashboard escapes the shell-quoted `join` text as HTML. The command includes
the workspace, run directory and opaque occurrence key, with a state
directory when needed. It carries no credential or native locator.

For a managed attempt, the checked view excludes legacy message delivery,
native continuation and writable attachment. A forged mailbox, a valid
dashboard form token or a direct wrapper invocation cannot enable them.
`dashboard --write` and `dashboard --terminal` apply only to eligible ordinary
calls. The dashboard can display the local command but never submits it.

A terminal [exploratory Pi fork](providers.md#exploratory-pi-forks)
requires a completed run, a verified closed head and fresh confirmation.
The provider receives the full context, including material omitted
from the displayed exchange. The trusted host CLI reads its subscription
state. The clone has private files, no model tools and no writer access.
Socket isolation does not sandbox the host executable. The operator
authorizes a separate turn and its cost. The workflow cannot observe
its reply or use it to replace any value.

### Private expression preview

An editable run's pinned sources and expression companion are sensitive
operator data. The navigator's `expressions` command requires the current
writer's authenticated inspection response for the checked workspace and
journal frontier, with operator input enabled. An editable top-level run
opens the Linux owner socket even when all its steps are serial and no
provider is managed. The writer and operator must trust other processes
running as the same user. `edit` requires the displayed source selection and
writer generation. The navigator rechecks both before opening the editor,
after the editor closes and after rebuilding. A missing companion or lost
authority returns the user to ordinary inspection. Local numbers and
companion checksums alone grant no access.

Trust the configured editor and its environment as operator code. The
navigator chooses `VISUAL`, then `EDITOR`, then `vi`. It splits the command
into an argument vector and passes the temporary file path as one argument.
The private directory lies outside the run, workspace and reached worker
directories. The file initially contains only the selected source bytes.
The navigator restores the terminal and removes that directory on exit.
It reopens the saved file relative to the retained directory descriptor,
rejects links and nonregular entries, and bounds the UTF-8 JSON payload
including the owner envelope. An atomic regular-file replacement is valid.

The preview checks the pinned build and authored index again, then
compiles the spliced graph locally within the recorded input, binding
and execution policy. It sends no writer command, publishes no artifact
and dispatches no provider. A source-only change offers `export` for
a separate terminal-safe diff. A private preview grants no right to
replace the running program. As with other owner controls, processes
running as the same user remain inside the trusted-host boundary.

To publish, the owner must keep the proposal's writer connection open
through confirmation. The writer binds the token to that connection's
proposal, current writer, run, selected bytes, checked plan and journal
frontier. It checks the replacement again under the writer lock. A token
from another connection, a former writer or a superseded selection grants
no authority. Publication revokes previous live controls, including
controls for a continuing lead. Repeating a program digest cannot
restore them. Inspect the run again after a switch.
