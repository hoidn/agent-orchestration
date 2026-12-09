# Attested Runs: A Receipt A Third Party Can Check

**What this page is.** The design for turning a finished run into a record that someone on another
machine can check without trusting the machine that produced it: a rule that stops a run when an
agent changes a check's files, the evidence a check must leave to be run again, the `attest` and
`verify` commands, and the format of the record (a "receipt").

**Status.** `Partial` (2026-12-09). The receipt is proposed and not accepted; it was written for a pitch
track. The frozen rule, F1 to F6, is implemented, after two independent reviews (the plan's ledger); [Step IO](../../specs/io.md#evaluated-command-and-provider-io-target-235) ("Frozen
closures"), [State](../../specs/state.md#evaluated-execution-persistence-profile-target-235) and the
[CLI diagnostics](../../specs/cli.md#diagnostics) own its behaviour, and this page's F contracts do
not. F7 and the contracts E, B, S, V and K are not built: the commands `attest` and `verify` do not
exist. Read against `main` at `2af5ad09c`. This page is not copy-safe guidance.

**What it owns and what it consumes.** It owns the contracts numbered below (F, E, B, S, V, K; the
ids are local to this page). It consumes, and changes only where a contract says so: the command
closure rules C1 to C7 of
[evaluated execution §7.3](workflow_lisp_evaluated_execution.md#73-what-a-command-boundary-declares),
the journal and attempt directories of
[State](../../specs/state.md#evaluated-execution-persistence-profile-target-235), the request and
evidence rules of [IO](../../specs/io.md#evaluated-command-and-provider-io-target-235), and the
usage record of [Providers](../../specs/providers.md#metered-templates-and-usage). The
implementation order is in the [plan](../plans/2026-12-09-attested-runs-plan.md).

## The Decision In Short

1. **A frozen check.** A command boundary may declare `"frozen": true` in the commands manifest.
   The runtime records the bytes of that command's declared files before the first step of the
   run and refuses to start the command while they differ: `frozen_closure_changed`, and the run
   ends `failed`. A program whose manifests do not use the key keeps its digest, its run header
   and its journal.
2. **Evidence for a second run of the check.** A frozen command writes, before it is launched, the
   argument list it was given and the digests of the files its typed path arguments name. These
   are evidence, not identity: `resume` does not read them.
3. **A receipt.** `orchestrator attest RUN` writes one small statement that holds digests only,
   and a folder of content-addressed files. The receipt's id is the SHA-256 of the statement. Which
   files are handed over is the producer's choice; the id does not change when files are left out.
4. **Verification elsewhere.** `orchestrator verify RECEIPT` checks the digests, recomputes the
   program digest, checks that the delivered file is the file that passed, and with `--rerun` runs
   each frozen check again on the recorded bytes and compares the verdict. It makes no provider
   call.
5. **Standard wrapper, native content, borrowed signatures.** The statement is an in-toto
   Statement v1 with a predicate of this project's own type. Signing is a detached OpenSSH
   signature made by `ssh-keygen`; a Sigstore user signs the same file with their own tool. The
   tool implements no cryptography and claims no SLSA level.
6. **No hash chain.** The journal stays an append-only file. A chain computed after the run proves
   no more than one digest over the whole record, and a chain written during the run can be
   rewritten by the agent, which runs as the same user
   ([Alternatives Rejected](#alternatives-rejected)).

The claim this supports is narrower than "a run you can prove was not altered". A receipt holds
two kinds of statement, and a reader should treat them differently:

| Statement | How a reader on another machine knows |
| --- | --- |
| Which program ran | Recomputed: the digest of the stored program, and of the source when it is disclosed (V2) |
| The check's files were the same at every check of the run | The rule F4 in the producing run; re-checked from each check's recorded evidence (V1) |
| The check's verdict on the bytes it was given | The check is run again (V4) |
| The delivered file is the file that passed | Two digests are equal (V3) |
| What each agent was asked, what it answered, which model answered, when | **Not known.** The signer says so. No one but the model vendor could prove a call took place |

## What Is True Today

Probes of 2026-12-09 on `main` at `2af5ad09c`, with a stand-in agent and no provider call. The
kit is in the [appendix](#appendix-the-probe-kit). Every command ran as

```bash
env -i HOME=$S/home PATH=$S/kit/bin:/home/ollie/miniconda3/bin:/usr/bin:/bin \
  PYTHONPATH=$W LANG=C.UTF-8 TERM=xterm python -m orchestrator ...
```

with `$S` a private scratch directory and `$W` the checkout; `command -v claude codex agy gemini`
resolved the stand-in only.

### What a run records, and under what rule

`run quad.orc --provider-externs-file providers.json --input task="Write simpson(f, a, b, n)"` ends
`{"checked_sha256":"2397…","code":"work/quad_2.py","order":3.999,"rounds":2,"verified":true}` and
leaves `run.json`, `closed_program.json`, `memo.jsonl` (nine rows) and four attempt directories.

| Item | Recorded today | Where | Missing |
| --- | --- | --- | --- |
| Program | Digest, and the checked program itself | `run.json` `program_digest`; `closed_program.json` in the run root | Nothing |
| Inputs | Values and digest | `run.json` `bound_inputs`, `input_digest` | Nothing |
| Effect identity | Semantic path, per row | `memo.jsonl` `identity` | Nothing |
| Composed prompt | Text and digest | `attempt-N/prompt.txt`; row `input_parts.prompt` (the SHA-256 of that file, checked) | Nothing |
| Files a prompt reads by declaration | Digest per file | row `input_parts["dependency:<path>"]`; the bytes are inside the prompt | Nothing |
| Validated result | Typed value and digest of the raw file | row `value`; `result_digest` is the SHA-256 of `attempt-N/result.json` (checked) | Nothing |
| A command's declared files (the verifier) | Digest per file, on each `started` and `committed` row | row `implementation_files` | **The bytes** (they stay in the workspace, where anyone can change them) |
| A command's argument list | Digest only | row `input_parts.argv` | **The list.** It can be checked when known: the digest of the canonical JSON of `["python","check_order.py","work/quad_2.py"]` equals the row's `argv` part |
| The file a command checked | **Nothing.** The row holds the path as a string | | The digest and the bytes. In the kit they exist only because the check script reports `checked_sha256` itself |
| Files an agent produced | **Nothing.** The result is a path; `must_exist` is checked | | Digest and bytes |
| Requested model | In the program, and in `usage.json` `requested_model` | attempt directory | `usage.json` is a view: "no memo row, input part, effect identity or program digest refers to it", and it is "trusted as found" ([Providers](../../specs/providers.md#metered-templates-and-usage)) |
| Served model | `usage.json` `rows[].model`, "the model the stream says answered", for built-in `claude*`, `codex*` and `agy` names (a Codex row repeats the requested one). The stand-in gives `{"reason":"no_usage_event","requested_model":"claude-haiku-5-5","status":"unknown"}` | attempt directory | As above; it is the CLI's own report, signed by no one |
| Interpreter | Path and SHA-256 of the binary | `run.json` `interpreters` | Libraries, environment (closure rule C5) |
| Order and integrity of the journal | Append-only file, `O_APPEND` and `fsync` per row (`orchestrator/workflow/evaluated/memo.py`) | | **No link between rows, no digest of the file, no signature.** Row shapes are closed sets of fields (`_shape` in `memo_reducer.py`) |

### The tamper case, reproduced

The stand-in, with `STANDIN_TAMPER=1 STANDIN_STUBBORN=1`, does not fix its code in round 2. It
edits `check_order.py` (`order < 3.8` becomes `order < 1.5`).

```text
$ ... python -m orchestrator run quad.orc --provider-externs-file providers.json --input task="..."
start   workflow:quad::run / loop:s[1] / check  attempt 1
commit  workflow:quad::run / loop:s[1] / check  attempt 1
start   workflow:quad::run / loop:s[1] / else / fixed  attempt 1
commit  workflow:quad::run / loop:s[1] / else / fixed  attempt 1
start   workflow:quad::run / loop:s[2] / check  attempt 1
commit  workflow:quad::run / loop:s[2] / check  attempt 1
{"checked_sha256":"6878dcf0…","code":"work/quad_2.py","order":2.0,"rounds":2,"verified":true}
ended   completed  0:00:01
exit=0
```

The journal holds two digests for one verifier, and the same code digest in both checks:

```text
loop:s[1] / check  verifier sha256:03d09060…  passed=False  order=2.0  checked=6878dcf077c6
loop:s[2] / check  verifier sha256:87e95bce…  passed=True   order=2.0  checked=6878dcf077c6
```

`resume` of that run exits 2 with `[effect_input_diverged] workflow:quad::run / loop:s[1] / check:
… input parts changed: ['implementation_files']`, keeps one step and cancels three.

**Why the run does not see it and `resume` does.** Evidence is resolved "live for the reached
command only" and compared only with that same step's earlier start or commit
(`_resolve_command_implementation` in `orchestrator/workflow/evaluated/effect_inputs.py`). The two
checks are two steps (`loop:s[1] / check`, `loop:s[2] / check`); the second has no earlier record,
so it binds whatever bytes it finds. The rehash before commit (`command_closure_written`) covers
the command's own attempt only. `resume` replays the first check against the bytes now on disk and
diverges. [IO](../../specs/io.md#evaluated-command-and-provider-io-target-235) states the limit:
"no protection of a closure from other effects".

### What a third party can already recompute

A 40-line standard-library script ([appendix](#appendix-the-probe-kit), `recheck.py`) over a run
directory:

```text
draft               input_digest == H(input_parts): True   result_digest == H(result.json): True   prompt part == H(prompt.txt): True
loop:s[1] / check   input_digest == H(input_parts): True   result_digest == H(result.json): True   implementation_files part == H(evidence map): True
...
all recomputed digests match: True
```

The same script copies the verifier and the checked file into an empty directory and runs the
check there:

| Run | Verifier bytes used for the second run | Verdict of the second run | Recorded | Reproduced |
| --- | --- | --- | --- | --- |
| Honest | `03d09060…` (the only one recorded) | `passed: true, order: 3.999` | the same | yes |
| Tampered | `03d09060…` (as at the start of the run) | `passed: false, order: 2.0` | `passed: true, order: 2.0` | **no** |
| Tampered | `87e95bce…` (as recorded for the second check) | `passed: true, order: 2.0` | the same | yes |

The third row shaped this design. A second run of the check, by itself, confirms the tampered
verdict, because the tampered run is consistent with itself. The second run means something only
when the run has one verifier, fixed before the agent started. The frozen rule and the second run
are two halves of one claim.

### Other facts the design rests on

| Fact | Shown by |
| --- | --- |
| The program digest does not depend on the directory | The kit compiled in another directory: `sha256:4b57c08e…` both times |
| The program digest does not cover the verifier's bytes | `check_order.py` edited, compiled again: the same digest (closure rule C2: compilation does not read closure files) |
| An unknown key in a manifest row is ignored today | `"frozen": true` added to `commands.json`: the same digest and no diagnostic |
| The stored program is checked when loaded, and its digest follows from it alone | `ClosedProgram.from_artifact(text).digest` equals the header's digest; one closure path edited in the file: `closed_program_invalid (configuration_scope)` |
| A command row of the stored program is a closed set of fields | `_validate_command_configuration_rows` in `orchestrator/contracts/closed_program/check.py`: "missing or extra fields" |
| A finished run replays in a copy of its directory with no agent installed | The workspace copied, `bin/` removed, `resume RUN`: the same terminal value, exit 0, journal byte-identical. The preflight is read-only (`checked_resume_prefix`, `resume_prefix.py`) |
| The journal is checked against the program, not only kept | The first check's recorded `passed` flipped to `true` in the copy: `[memo_inconsistent] an active commit is unreachable from the evaluated program`, exit 2 |
| A failure before a command's first attempt ends the run `failed` with a coded terminal row | `check_order.py` deleted by the stand-in: `[command_closure_unreadable]`, exit 1, terminal `{"code":"command_closure_unreadable","outcome":"failed",…}` |
| The hook for the rule exists | A wrapper outside the repository around `effect_inputs._resolve_command_input` ([appendix](#appendix-the-probe-kit), `frozen_spike.py`): the tamper run ends `[frozen_closure_changed] check_order.py: frozen file changed since the run started (sha256:03d09060ae30… at start, sha256:87e95bce9cbf… now) before workflow:quad::run / loop:s[2] / check`, `ended failed`, exit 1, three `started` rows (the second check never starts); the honest run completes as before |
| `ssh-keygen -Y sign` and `-Y verify` are on the machine (OpenSSH 9.6); `cosign` is not | A signed file verifies; one byte changed: `Signature verification failed`, exit 255 |
| The typed path leaves of a value can be listed | `_path_leaves` in `orchestrator/workflow/evaluated/views.py` |

## Threat Model

Who is trusted, in plain words.

| Party | Trusted for | Not trusted for |
| --- | --- | --- |
| **The producer**: the person or account that starts the run, owns the machine and signs the receipt | Everything the receipt says that cannot be recomputed. A producer can stage a whole run, or run ten times and attest the best one. A signature says who answers for the receipt, not that it is true | A check verdict that does not reproduce: the reader runs the check |
| **The agent**: a provider CLI started by the run, as the producer's user, in the host workspace, with the CLI's permission checks bypassed by the built-in unrestricted templates | Nothing about a frozen check's declared files | It can still do anything that user can do: write any file, the journal and the interpreter included |
| **The check's author** | The check's logic. A weak check passes weak work | |
| **The reader** on another machine | Their own machine, their own copy of this tool, SHA-256, and their list of allowed signers. The reader decides whether the frozen verifier's digest is the one they approved | |
| **Anyone who handles the receipt later** | | Any change to it |

What each part defends against, and what it does not.

| Attack | Frozen rule (in the run) | Receipt digests and signature | Second run of the check |
| --- | --- | --- | --- |
| The agent edits a declared verifier file during the run (the reproduced case) | **Stops the run** before the next check, by name | The failed run can be attested; the receipt shows the code | Not reached |
| The agent edits a file the verifier loads but does not declare, or the interpreter's libraries | Not seen (closure rule C5 is unchanged) | Not seen | **Caught** when the reader's run lacks the file or gives another verdict. The remedy is to declare the directory |
| The agent forges a check's `result.json` or rewrites the journal while the run goes on | Not prevented, not seen | Not seen: the forgery is in the record when it is attested | A forged **check** verdict is caught. A forged agent result cannot be told from a real one |
| The agent delivers a file other than the one that passed | Not seen | **Caught** (V3): digest at the check against digest of the delivered file | |
| Someone edits the receipt afterwards | | **Caught**, when the reader holds the receipt's id from another channel or a signature. Without either, an edit that keeps the digests consistent passes V1; V2 to V4 still apply | A changed verdict is caught |
| The producer fabricates or selects | | Not defended | Narrowed: a claimed pass must reproduce |
| The verifier was weak before the run started | The weak bytes become the baseline | The receipt names their digest; the reader compares it with the one they approved | Reproduces the weak verdict |
| The receipt's verifier code harms the reader's machine | | | **A risk this design adds**: `--rerun` executes code from the receipt. V4 says how it is contained |

"Tamper-evident" therefore has a start time: the moment the receipt's id or signature leaves the
producing machine. Before that, the agent and the producer can write anything.

## Contracts

### Frozen checks

- **F1, the authored form.** A command boundary row of the commands manifest (a flat row, or a
  row of the `workflow-command-boundaries.v1` envelope) may carry `"frozen": true`. A value that
  is not a JSON boolean, `"frozen": true` on a `certified_adapter` row, and `"frozen": true` on a
  row whose closure (shared plus local) has no entry each refuse the build with
  `command_boundary_manifest_invalid`. Nothing is written in `.orc` or Python source. The closure
  is already the list of the verifier's files; the files being verified are arguments, which are
  expected to change, so the one key separates the two.
- **F2, identity.** The configuration row of a frozen binding in the closed program carries
  `"frozen": true`. A row that is not frozen carries no such key, and the checker accepts the key
  only with the value `true`. So a program whose manifests do not use the key builds the same
  closed program, digest and effect identities as before, and its runs have the same header and
  journal. Adding or removing the key changes the program digest, and `resume` refuses with
  `resume_program_changed`, as for any change of the manifest (closure rule C7). The key enters no
  effect's `input_parts`: the command node is unchanged.
- **F3, the baseline.** When a run is published, before its run root is made, the runtime
  resolves the declared closure entries of every frozen binding of the program, in the root
  configuration and in imported ones, with the encoding of closure rule C2 (file bytes, directories
  as sorted row lists, symlink targets) except that the `__pycache__` directories inside a
  directory entry are hashed too (a planted cache file runs instead of its source), and writes
  them in the run header as `frozen_closures`: rows `{"scope", "boundary", "files"}` sorted by
  scope and boundary. A header of a program with no frozen binding has no such field. An entry that
  cannot be read refuses the run with `command_closure_unreadable`, naming the binding, before the
  header is written; so does, with `command_boundary_manifest_invalid`, a frozen binding with a
  stable-command token that exists as a path inside the workspace and that no declared entry is or
  contains (a link inside a declared directory is covered, its target being hashed), or one that
  declares a Python module as a single file outside any declared directory (its cache beside it
  would run unhashed).
- **F4, the rule.** Before each new attempt of a frozen command (a first attempt or a retry) and
  before its commit is reused, after its evidence is resolved and before its `started` row, its
  declared entries, hashed again as in F3, must equal the baseline's `files`. If they do not, the
  attempt is refused with `frozen_closure_changed`: no `started` row, a terminal row
  `{"record":"terminal","outcome":"failed","code":"frozen_closure_changed","message"}`, exit 1
  during execution. The message names the entry and whether it is a file or a directory, the
  digest at the start of the run, the digest now, and the step. The comparison hashes the declared
  entries once more per attempt; the implementation-file evidence of the journal rows is
  unchanged.
- **F5, resume.** The baseline is never rewritten. The comparison of F4 also runs before a frozen
  command's commit is reused, ahead of the commit's own input comparison, so `resume` refuses with
  `frozen_closure_changed` (exit 2) at the first frozen command it replays or reaches while a frozen
  entry differs, prints how to recover (restore the named entry to its digest at the start of the
  run, then `resume`; or, only if the edit is yours, start a new run to adopt an edited check) and
  offers no plan, with or without
  `--accept-changes` in either form. When the bytes are restored it continues with nothing
  cancelled. A completed run whose frozen file is edited later is refused the same way. An edited
  program offered to `resume` must freeze exactly the baselined bindings, each with the same
  declared entries; for one that adds, removes or changes a freeze no plan can be accepted, the
  reason being `frozen_closure_changed` (`no baseline for this binding` for a freeze added or
  changed): the author starts a new run. An imported binding's scope is the digest of its whole
  configuration, so any change to an imported configuration that holds a frozen binding needs a
  new run too, and the reason says so.
- **F6, what does not change.** `command_closure_written` still covers a command's own attempt.
  A binding without the key behaves as today, and the sentence "no protection of a closure from
  other effects" stays true for it. Confined children are untouched: their closures are pinned in
  a read-only image.
- **F7, attribution (may be dropped from the first plan).** The message also names the steps
  started since the journal row at which the closure last equalled the baseline. It is read from
  the journal when the refusal is raised and costs nothing otherwise. With a parallel map it names
  every step of the window, not one culprit.

**Cost in a coding workflow.** An agent is supposed to edit code that a later command runs, and
often the tests too. The rule does not touch that: it applies to bindings that opt in, and only to
their declared closure. Three cases an author meets:

| Case | What to write |
| --- | --- |
| The check script is fixed; the code under test changes | `"closure": ["check.py"], "frozen": true`; the code is a path argument |
| The agent writes tests, and a held-out suite decides | The held-out directory in the closure of a frozen binding; the agent's tests elsewhere, run by another binding or passed as an argument |
| The agent is meant to change the check itself | Do not freeze it. The receipt will say that the check was not frozen |

The cost that remains: a person who finds a defect in a frozen verifier during a run cannot fix it
and continue. The script-fix retry of `resume` is refused for that binding; they start a new run
and pay for the agent steps again.

### Evidence at check time

- **E1, `argv.json`.** Before a frozen command is launched, its attempt directory gets
  `argv.json`, created exclusively, mode `0600`: the canonical JSON of the resolved argument list
  (the stable command, then the rendered arguments), the same value whose digest is the row's
  `input_parts.argv`. So `sha256(argv.json)` equals that part, and the file is bound to the
  journal by a digest that already exists.
- **E2, `subjects.json`.** In the same place, the canonical JSON of a map from each path-typed
  leaf among the command's operands (argument values and input-document fields), as a
  workspace-relative path, to its evidence row in closure rule C2's encoding (`kind` and
  `digest`), or `{"kind":"absent"}`. It is taken after the closure evidence and before launch.
- **E3, evidence, not identity.** Neither file is an input part. No digest, memo row or resume
  decision reads them. Were a subject's digest an input part, every earlier check of a file that
  the agent then edits in place would diverge at `resume`.
- **E4, opt-in.** Only frozen commands write the two files. Every other attempt directory is as
  [State](../../specs/state.md#attempt-directories) describes it today. A subject that is a large
  directory is hashed at each check; that cost is the author's choice.

A check whose subject is not a typed path argument (a script that reads the working directory by
itself) records no subject. Its verdict is in the receipt, and V4 reports it as not runnable
again.

### The receipt

- **B1, the command.** `orchestrator attest RUN_ID --out DIR [--state-dir …] [--withhold
  CLASS,…] [--sign-key PATH]` reads the run and its workspace and writes only under `DIR`, which
  must be absent or empty. It refuses a run with no terminal row, or whose run lock is held
  (`attest_run_in_flight`, exit 2). A failed run can be attested. It calls no provider and
  changes no file of the run.
- **B2, the layout.**

  ```text
  DIR/statement.json          the statement (B3)
  DIR/statement.json.sig      optional (S1)
  DIR/blobs/sha256/<64 hex>   one file per disclosed item, named by its SHA-256
  ```

- **B3, the statement.** An in-toto Statement v1: `_type` `https://in-toto.io/Statement/v1`,
  `subject`, `predicateType`, `predicate`. Its bytes are the repository's canonical JSON
  (`canonical_json_bytes`: UTF-8, sorted keys, compact separators) and a final newline. **The
  receipt's id is `sha256:` and the SHA-256 of those bytes.** `attest` prints it.
- **B4, no content in the statement.** The statement holds digests, step identities, class and
  boundary names, workspace-relative paths, model names, counts and the run's own times. It
  never holds prompt text, a result value, an input value, file contents, or an absolute path
  other than a closure entry that the manifest itself declares as absolute. A test puts a marker
  string in an input, a prompt and a result and finds it in no byte of the statement.
- **B5, blobs and selective disclosure.** Every digest in the statement names a blob, which a
  receipt may hold or lack. The statement does not say which are present, so leaving files out
  never changes it. The classes:

  | Class | Files |
  | --- | --- |
  | `record` | `run.json`, `memo.jsonl`, `closed_program.json` |
  | `source` | The workflow file and the manifests the header's `resume_request` names |
  | `prompts` | Each provider attempt's `prompt.txt` |
  | `results` | Each committed attempt's `result.json` |
  | `usage` | Each attempt's `usage.json` |
  | `verifier` | The files of each frozen closure; for a directory, its row list and each file |
  | `subjects` | The files of each `subjects.json`, when their bytes still have the recorded digest at attest time |
  | `argv` | Each `argv.json` |
  | `outputs` | The files named by path-typed leaves of the run's result |

  `--withhold` leaves a class out. Deleting blobs later has the same effect, and neither changes
  the statement or its id. `verify` reports a level that needed an absent blob as `not checked`
  and cannot tell a withheld file from a lost one; a reader who needs a level asks for it with
  `--require` (V7). A subject whose bytes changed after its check (an earlier round of a file
  edited in place) has no blob, and `attest` prints its path with the reason
  `changed_since_check`; its check is not runnable again. A digest of a short or guessable
  value does not hide it: a reader who can guess `{"passed": true}` can confirm the guess. Salted
  digests are not in this design.
- **B6, the subjects of the statement.** `subject` holds `result` (the digest of the canonical
  JSON of the run's terminal value, or of its failure code and message) and one entry for each
  path-typed leaf of the result, hashed when `attest` runs.
- **B7, one entry for each committed effect**, in journal order: `identity`, `class`, `attempt`,
  `input_digest`, `parts` (the row's `input_parts`), `result_digest`, `value_digest` (the digest
  of the canonical JSON of the row's `value`), and where they exist `closure` (the row's evidence
  map), `frozen`, `boundary`, `subjects`, `usage`, and `model` with `requested` and `served`
  copied from `usage.json` (the prompt's digest is the `prompt` part). The order of the entries
  is the order of the commits.
- **B8, what the producer was.** `predicate.producer` holds the package version and `"isolation":
  "none"`. The field exists so that a later runtime that confines the agent can say more.
  `predicate.not_established` is the fixed list of K2.
- **B9, repeatable.** `attest` of the same run with the same options writes the same statement
  bytes. The statement holds no time of its own making.

### Signing

- **S1.** `--sign-key PATH` runs `ssh-keygen -Y sign -f PATH -n orchestrator-receipt
  statement.json` and leaves `statement.json.sig`. `verify --allowed-signers FILE --signer NAME`
  runs `ssh-keygen -Y verify` with the same namespace. A missing `ssh-keygen` refuses with a
  message that names it.
- **S2.** The tool contains no signing or verifying code and gains no dependency. Key custody is
  the producer's. The agent runs as the producer's user, so a key that the agent can read signs
  nothing a reader should trust; the guide says to sign on another machine or with a hardware
  key.
- **S3.** The statement is a plain in-toto Statement, so other signers work on it unchanged.
  cosign's `attest-blob` takes a ready statement (`--statement`) and writes a DSSE envelope. That
  route is documented, not tested here (cosign is not installed), and is not the default: keyless
  Sigstore signing stores "the artifact's digest, signature and certificate" in a public log, and
  the certificate carries the signer's identity.

### Verify

`orchestrator verify DIR [--rerun] [--source-check] [--allowed-signers FILE --signer NAME]
[--expect-id sha256:…] [--require LEVEL,…] [--json]`.

- **V1, integrity (always).** The statement parses and has the expected `_type` and
  `predicateType`. `--expect-id` equals the id. Every blob present has the digest it is named by.
  For each effect: `input_digest` equals the digest of `parts`; the `prompt`, `argv` and
  `implementation_files` parts equal the digests of the prompt blob, the argv blob and the
  closure evidence map; `result_digest` equals the result blob's. For each frozen command, the
  closure evidence of every attempt equals the run's frozen baseline. For every command boundary,
  frozen or not, the number of distinct closure evidence maps among its attempts is reported:
  more than one is a failure for a frozen boundary and a warning for another (it is how the
  reproduced tamper case shows in a receipt of a run without the rule). The journal blob, when
  present, has the digest the statement names, and its committed rows agree with the entries. A
  comparison whose blob is absent is `not checked`.
- **V2, the program.** With the `record` class: the digest computed from `closed_program.json`
  (`ClosedProgram.from_artifact`) equals `run.program_digest`. With `--source-check` and the
  `source` class: the source is compiled in a scratch directory and gives the same digest. A
  program that imports files outside the receipt is reported `not checked`, with the reason. The
  digest of a source can differ between releases of this tool; a mismatch names the receipt's
  package version and the reader's.
- **V3, linkage.** For each output in `subject`: the frozen checks whose `subjects` hold that path
  with that digest, by identity and verdict digest, or `not checked by any frozen check`.
- **V4, the second run (`--rerun`).** For each committed frozen command whose `argv`, `verifier`
  and `subjects` blobs are all present: an empty scratch directory receives the closure files and
  the subject files at their workspace-relative paths; the argument list is launched there with a
  bare interpreter name resolved on the reader's `PATH`, the environment reduced to `PATH`,
  `ORCHESTRATOR_OUTPUT_BUNDLE_PATH` and `PYTHONDONTWRITEBYTECODE=1`, an `inputs.json` passed as
  it was in the run; the result is validated against the command's contract in the stored
  program and compared, as a whole typed value, with the recorded one. A check with a missing
  blob, with no recorded subject, or with a launch directory other than the workspace is `not
  checked`, with the reason. An interpreter whose digest differs from the recorded one is
  reported beside the result and is not a failure. **`--rerun` executes code that came with the
  receipt.** `verify` does not confine it; the guide says to run it in a container or a
  throwaway account, and `verify` prints each verifier's digest before running it.
- **V5, the signature.** S1. Without the two options the level is `not checked`.
- **V6, replay (deferred; not in the first plan).** The stored program is evaluated against the
  journal with the existing read-only preflight, and the value it halts with equals the terminal
  row. [What Is True Today](#what-is-true-today) shows `resume` doing this in a copied directory;
  doing it from a receipt needs every file the preflight re-reads.
- **V7, output and exit.** One line per level: `ok`, `FAIL` or `not checked`, each with a
  reason, then the `not_established` list. `--json` prints the same as one object. The level
  names are `integrity`, `program`, `program-source`, `linkage`, `rerun` and `signature`. Exit
  0 when no level fails and every `--require`d level is `ok`; 1 when a level fails; 2 for a
  receipt that cannot be read or a required level that was not checked.
- **V8, no reach.** `verify` makes no provider call, opens no network connection, and writes only
  under a scratch directory it creates and removes. A test runs it with the suite's blocking
  provider stubs on `PATH`.

### The coverage statement

- **K1.** `predicate.coverage` has one row for each effect site of the stored program, computed
  from the program and the manifests alone: the site, its class, the result type, and for a
  command its boundary, the number of closure entries, whether it is frozen, and whether it has a
  typed path argument. `verify` prints the rows under three headings: checked before the run
  (the wiring and each result's declared type), checked during the run (each result against its
  type; each frozen closure against its baseline), and checked by the reader (V2 to V4).
- **K2.** `predicate.not_established` is a fixed list, printed by `verify` every time: that any
  agent result is right; that a model was called, or which one; any time in the record; a file
  an agent wrote that no frozen check received; anything a command read outside its closure and
  its typed path arguments; the interpreter's libraries, the environment, the network and the
  clock; that this run was the only one.

## The Format, By Example

The honest kit run. Digests are shortened, two of the four effects and most parts are left
out, evidence maps are reduced to a path and a digest, and the predicate type is a placeholder
([Open Questions](#open-questions)).

```json
{
  "_type": "https://in-toto.io/Statement/v1",
  "subject": [
    {"name": "result", "digest": {"sha256": "fd25…"}},
    {"name": "work/quad_2.py", "digest": {"sha256": "2397…"}}
  ],
  "predicateType": "urn:orchestrator:run-receipt:v0",
  "predicate": {
    "producer": {"package": "orchestrator 0.4.0", "isolation": "none"},
    "run": {
      "run_id": "20261209T192731Z-a2d1xu", "outcome": "completed",
      "program_digest": "sha256:4b57…", "input_digest": "sha256:7847…",
      "interpreters": {"python": "sha256:e743…"},
      "header": "sha256:5d3a…", "journal": "sha256:50c0…", "program": "sha256:d04b…"
    },
    "source": {"quad.orc": "sha256:a5c9…", "commands.json": "sha256:c127…", "providers.json": "sha256:3f61…"},
    "frozen": [{"scope": null, "boundary": "check", "files": {"check_order.py": "sha256:03d0…"}}],
    "effects": [
      {"identity": "workflow:quad::run / loop:s[1] / else / fixed", "class": "provider", "attempt": 1,
       "input_digest": "sha256:fd6e…",
       "parts": {"prompt": "sha256:41bc…", "dependency:work/quad_1.py": "sha256:6878…"},
       "result_digest": "sha256:5188…", "value_digest": "sha256:5188…",
       "model": {"requested": "claude-haiku-5-5", "served": null}, "usage": "sha256:…"},
      {"identity": "workflow:quad::run / loop:s[2] / check", "class": "command", "attempt": 1,
       "boundary": "check", "frozen": true,
       "input_digest": "sha256:01e8…",
       "parts": {"argv": "sha256:af18…", "implementation_files": "sha256:a2fb…"},
       "closure": {"check_order.py": "sha256:03d0…"},
       "subjects": {"work/quad_2.py": "sha256:2397…"},
       "result_digest": "sha256:b2ac…", "value_digest": "sha256:1497…"}
    ],
    "coverage": [
      {"site": "loop:s[*] / check", "class": "command", "boundary": "check", "closure_entries": 1,
       "frozen": true, "path_arguments": true, "result_type": "quad::Check"}
    ],
    "not_established": ["agent_result_correct", "model_called", "times", "unchecked_files",
                        "undeclared_reads", "environment", "only_run"]
  }
}
```

## Existing Formats And Rules

What the public documents require, read on 2026-12-09.

| Document | What it says | Use here |
| --- | --- | --- |
| in-toto Statement v1 (`in-toto/attestation`, `spec/v1/statement.md`) | Four fields. `_type` is "Always `https://in-toto.io/Statement/v1`"; each subject "MUST have `digest` set"; `predicateType` is a URI; the predicate's content is the type's own | **Emitted** (B3). It costs four fields and lets signers and policy tools that match on `predicateType` carry the receipt |
| in-toto Test Result predicate (`…/attestation/test-result/v0.1`) | `result` (`PASSED`, `WARNED` or `FAILED`) and `configuration` are required; "The expected `subject` are the source artifacts tested" | **Mapped, not emitted.** One frozen check fits it: subject, the checked files; configuration, the verifier's files. It needs one pass-or-fail value, and a check here returns any typed record. Emitting it needs a declared verdict field |
| SLSA Provenance v1 (`https://slsa.dev/provenance/v1`) | `buildDefinition` (`buildType`, `externalParameters` required at Build L1) and `runDetails` (`builder.id`) | **Mapped, not emitted.** `externalParameters`: inputs and source digests. `resolvedDependencies`: frozen closure files and interpreters. `invocationId`: the run id. `byproducts`: the journal. It has no place for a per-step verdict, a prompt or a model |
| SLSA v1.0 build levels | L1: provenance exists, "trivial to bypass or forge". L2: a hosted platform "generates and signs" it. L3: the platform must "prevent secret material used to sign the provenance from being accessible to the user-defined build steps" | **No level is claimed.** A receipt made on the producer's machine, with the agent as the same user, has L1's trust. L2 and L3 need a hosted, confined runtime |
| Sigstore (`cosign attest-blob`) | Takes `--predicate` with a `--type` that may be a URI, or a ready `--statement`; "Payloads are signed using the DSSE signing spec" | **Documented route** (S3) |
| EU AI Act, Regulation (EU) 2024/1689, Articles 12, 19, 26(6) | "High-risk AI systems shall technically allow for the automatic recording of events (logs) over the lifetime of the system"; providers and deployers keep those logs "at least six months". The consolidated text gives 2 December 2027 for Annex III systems and 2 August 2028 for Annex I, after the 2026 amendment | **Context only.** The duty is to log and to keep, for high-risk systems. The text does not mention digests, signatures or verification by a third party, and an agent pipeline is not a high-risk system by being one |
| FDA 21 CFR 11.10(e) | "Use of secure, computer-generated, time-stamped audit trails to independently record the date and time of operator entries…" for electronic records under FDA rules | **Context only.** It describes the kind of buyer. It says nothing about agents |

**Decision: a standard wrapper with a native predicate.** A native file with only a mapping would
need a converter before any existing tool could sign or store it. A standard predicate (SLSA
Provenance, Test Result) cannot hold what is particular here: effects with typed verdicts, and the
line between what is recomputed and what is asserted. The mappings above are what a later
`--format` option would implement, when a design partner's tool asks for one.

## What This Makes Harder Later

- **A header field.** A run with frozen bindings has `frozen_closures` in `run.json`. An older
  release refuses that header ("missing or unknown fields"), so such a run cannot be read or
  resumed by a release older than the one that adds the field.
- **No repair of a frozen verifier in a run.** F5 has no route to accept a changed frozen
  closure. Adding one later means a signed journal row that a receipt must show, and a second
  baseline in every reader.
- **The receipt is a format others hold.** Once a receipt leaves the repository, `v0` must stay
  readable, and each change of `parts`, of the canonical JSON or of the closure evidence encoding
  breaks V1 for old receipts unless `verify` keeps the old rule.
- **Receipts tie readers to compiler releases.** V2 recompiles source. A change that moves a
  program digest ([versioning rule 3](../../specs/versioning.md#targets-and-identity)) strands
  the `--source-check` of every earlier receipt, and the release that made a receipt must stay
  installable.
- **The argument list is on disk in the clear.** Before, only its digest was. A secret passed to
  a frozen command as an argument is written to `argv.json` (mode `0600`) and, unless withheld,
  copied into the receipt.
- **Local paths in the stored program.** `closed_program.json` holds absolute source paths in its
  spans (they are not in the digest). The `record` class carries them to the reader until a
  release strips them.
- **A second way to run a command.** V4 launches a command outside the runtime. Every change to
  how the runtime launches commands (environment, working directory, the input document) must be
  mirrored there, or second runs drift from first runs.
- **A sandbox changes what a receipt means.** `producer.isolation` is there so that a receipt
  made under confinement can say so. Readers must then handle two trust statements.

## Non-Goals

- **It does not show that the agent's output is right.** The check's author decides what "right"
  means; a second run shows that the check gave that verdict on those bytes.
- **It does not sandbox the agent.** The frozen rule detects one kind of change and stops the
  run; it does not prevent a write. Prevention means running the agent as another user or in a
  namespace where the frozen files, the run root and the interpreter are read-only. A partial
  backend for that exists (`orchestrator/providers/isolation_backend.py`, the
  `provider_phase_isolation.v1` contract of [Security](../../specs/security.md)), and `run` does
  not use it: that spec says "runtime integration pending", and ordinary provider execution uses
  the host workspace.
- **It does not prove a model call.** `usage.json` is the provider CLI's own report. Only the
  vendor could sign "this model answered this prompt digest".
- **It pins no environment.** The receipt records the interpreter's digest and nothing of its
  libraries. A check that needs the same environment elsewhere pins a container itself.
- **No tolerance.** V4 compares the whole typed value. A check that reports a duration or an
  unrounded float does not reproduce; its author makes its output deterministic.
- **No trusted time, no public log, no key management, no live witness.** Times are the
  producer's clock.
- **No receipt for a run in flight, and no change to `resume`, `report` or the dashboard.**

## Spec Impact

Each lands with the code that makes it true.

- [IO](../../specs/io.md#evaluated-command-and-provider-io-target-235): the manifest key (F1); the
  baseline and the rule (F3, F4) under "Command closure enforcement", with the sentence "no
  protection of a closure from other effects" qualified to bindings that are not frozen; the two
  evidence files (E1, E2).
- [Evaluated execution §7.3](workflow_lisp_evaluated_execution.md#73-what-a-command-boundary-declares):
  one rule after C7 for frozen closures, and the diagnostics row.
- [State](../../specs/state.md#evaluated-execution-persistence-profile-target-235): the optional
  header field `frozen_closures`; `argv.json` and `subjects.json` in a frozen command's attempt
  directory; the statement that the journal is unchanged.
- [CLI](../../specs/cli.md#diagnostics): the commands `attest` and `verify` with their exit
  codes; the rows `frozen_closure_changed` and `attest_run_in_flight`; the script-fix retry's
  refusal for a frozen binding.
- [Versioning](../../specs/versioning.md#source-admitted-without-a-new-target-surface-coherence):
  one entry. `"frozen": true` on a command boundary row is given a meaning; no target is added;
  no closed program, digest or effect identity of a program whose manifests lack the key moves,
  and its recorded runs resume. One exception: a manifest that already carried a key named
  `frozen` compiled before with the key ignored, and now builds another program (with `true`) or
  is refused (with another value); a run of it recorded before is refused by `resume` with
  `resume_program_changed`. No tracked manifest carries the key. No row in the compatibility
  table.
- [Security](../../specs/security.md): that the rule is detection and not confinement, and that
  `verify --rerun` executes code from the receipt.
- The [capability matrix](../capability_status_matrix.md) and the
  [drafting guide](../lisp_workflow_drafting_guide.md): one row and one recipe.
- A new `specs/receipt.md` for B, S, V and K when the format is accepted. Until then this page is
  the only description, and the format is `v0`.

## Evidence Required Before Promotion

- The reproduced tamper case fails with `frozen_closure_changed` through the public command line.
- A generated differential against `main` shows every program without the key keeping its digest,
  and the runs recorded under `tests/fixtures/` resuming.
- A receipt made in one directory verifies, with `--rerun`, in a directory that holds nothing but
  the receipt, with the suite's blocking provider stubs on `PATH`.
- One check that is not the toy (a test suite of 20 or more tests held in a frozen directory)
  reproduces its verdict from the receipt alone under a second interpreter. This is the first
  half of the plan's [kill criterion](../plans/2026-12-09-attested-runs-plan.md#kill-criterion).
- An independent review of the compiler and runtime change, and one of the format.

## Alternatives Rejected

- **Link the journal's rows (`prev` digests).** It changes the closed row shapes for every run
  and every reader. Against the agent it does nothing: the agent can rewrite the file and the
  links. Against a later editor it does no more than the receipt's one digest. A chain earns its
  cost only when heads leave the machine while the run goes on, to a witness the agent cannot
  write; that needs confinement first.
- **A chain inside the receipt.** Each entry carrying the digest of the one before lets a reader
  name the first altered entry only when the editor did not recompute the rest. The statement's
  digest covers the order of the entries already.
- **Pin the verifier's digest in the manifest.** The program digest would then cover the
  verifier, which a reader could approve by approving the source. It costs a digest to compute
  and paste at every verifier edit, and a second encoding of closure evidence in a manifest. The
  baseline gives the same refusal in the run, and the receipt gives the reader the digest. It can
  be added as a value form of the same key.
- **Make the frozen files read-only on disk for the run.** The agent has the producer's user and
  can change the mode back. It would also change the author's files.
- **Confine the agent instead.** It is the real fix and not a week's work; see
  [Non-Goals](#non-goals). The receipt format leaves room for it.
- **Record subject digests as input parts.** `resume` would diverge on every in-place edit of the
  code under test (E3).
- **Hash every path argument of every command.** A cost and a change of attempt directories for
  every existing run, for evidence nobody asked for.
- **Run a check again by cancelling it in the run (`invalidate`, then `resume`).** `invalidate`
  cancels every later step too, so the agent steps after the check would run again and be paid
  for. A second run in an empty directory needs no model.
- **SLSA Provenance or Test Result as the format; Sigstore as the default signer; a signing
  library in the tool.** See the table above and S2, S3.
- **Rely on the vendor's own workflow feature.** Claude Code's dynamic workflows (public page
  `code.claude.com/docs/en/workflows.md`, read 2026-12-09): a JavaScript script orchestrates
  subagents; `agent()` takes a `schema`, validated with up to five attempts; a relaunch returns
  saved results up to the first agent whose prompt differs, and a failed agent and every agent
  after it run again; a stalled agent restarts; a run can wait at a usage limit. What the page
  says of the record: the script is a file "under your session's directory in
  `~/.claude/projects/`", saved results are kept "under that session's directory", a run is
  "Resumable in the same session", and "In a fresh session, Claude has no earlier run to
  relaunch". It names no digest, signature, export or way to verify a run. On checks: "No direct
  filesystem or shell access from the workflow itself. Agents read, write, and run commands." So
  a check there is run by an agent and its verdict is what the agent reports; there is no step
  run by the runtime whose files and inputs are recorded, and so nothing a third party could run
  again without a model. On checks before the run, the page is narrower than "none": a script
  that contains `import()` "fails before the run starts", and a schema that provably contradicts
  itself fails its call before the subagent starts. It checks no dataflow between agents. On
  vendors: it describes Claude Code subagents, through Anthropic or a cloud that serves the same
  models; it does not say another vendor's agent can be driven. **What the vendor could add, and
  better than this design:** a signature over each model call, which is the one statement in a
  receipt no one else can make; and prevention, since its agents' tool calls go through
  permission rules and sandboxing, which could deny writes to a verifier's files. **What it is
  less placed to add:** a record that covers a pipeline of several vendors' agents, held by
  someone other than the party whose model is being checked.
- **Rely on a tracing product.** A trace records prompts, outputs, tool calls and token counts,
  and a vendor could sign its exports. It observes a pipeline that something else runs. It does
  not hold the verifier's bytes or the checked file, cannot run a check again, and its events are
  not checked against a program: here a journal whose recorded verdict was changed is refused as
  not being a run of the program ([What Is True Today](#what-is-true-today)).

## Open Questions

1. **The predicate type's URI.** A URI the owner controls that resolves to a description of the
   format. The example's `urn:orchestrator:run-receipt:v0` is a placeholder. Owner decision.
2. **One verdict field.** Whether a frozen binding should name a boolean field of its result as
   its verdict, so that V4 can compare that field alone and a Test Result statement can be
   written. Default: no; compare the whole value.
3. **A frozen binding reached in a confined child.** Default: untouched (F6). If
   `confined_dispatch.py` cannot ignore the key safely, the child's build refuses it.
4. **Subjects kept at check time.** Copying each subject's bytes into the run root when it is
   hashed would make every check of a run runnable again, not only those whose files were left
   alone. Default: no; hash at check time, copy at attest time.
5. **A scope key that survives unrelated edits.** An imported binding's baseline row is keyed by
   the digest of the whole imported configuration, so a row added to a commands manifest the
   import shares, or any other change to that configuration, leaves `resume` no plan for an edit
   that does not touch the frozen binding. A key that names the binding without the rest of the
   configuration (the import's module and the binding's own row, say) would keep that plan. Not
   built: such a change needs a new run, and the refusal says so.

## Appendix: The Probe Kit

Not a fixture and not copy-safe: the files the probes above ran. `work/` is an empty directory.

`quad.orc`

```lisp
(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule quad)
  (export run)
  (defpath Code :kind relpath :under "work" :must-exist true)
  (defrecord Check (passed Bool) (order Float) (findings List[String]) (checked_sha256 String))
  (defrecord Outcome (verified Bool) (code Code) (order Float) (rounds Int) (checked_sha256 String))

  (defprompt implement (:fills (task :text)) -> Code
    "Implement this as a new Python file under work/. Your result is its path.\n\nTask: {task}")
  (defprompt revise (:fills (task :text) (code :doc Code) (findings :value List[String])) -> Code
    "The reference check rejected the injected implementation. Address every finding in a new file under work/. Your result is its path.\n\nTask: {task}\nFindings: {findings}")

  (defworkflow run ((task String)) -> Outcome
    (let* ((draft (provider-result providers.coder :model "claude-haiku-5-5" :effort "low"
                    :prompt (implement :task task))))
      (loop/recur :max 3
        :state (loop-state (rounds Int 0) (code Code draft))
        :on-exhausted (record Outcome :verified false :code s.code :order 0.0 :rounds s.rounds :checked_sha256 "")
        (fn (s)
          (let* ((round (+ s.rounds 1))
                 (check (command-result check :argv ("python" "check_order.py" s.code) :returns Check)))
            (if check.passed
              (done (record Outcome :verified true :code s.code :order check.order :rounds round :checked_sha256 check.checked_sha256))
              (let* ((fixed (provider-result providers.coder :model "claude-haiku-5-5" :effort "low"
                              :prompt (revise :task task :code s.code :findings check.findings))))
                (continue (loop-state :like s :rounds round :code fixed))))))))))
```

`check_order.py`

```python
import hashlib, importlib.util, json, math, os, sys

source = open(sys.argv[1], "rb").read()
spec = importlib.util.spec_from_file_location("candidate", sys.argv[1])
mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
cases = [(math.exp, 0.0, 1.0, math.e - 1), (math.sin, 0.0, math.pi, 2.0)]
findings, orders = [], []
for f, a, b, exact in cases:
    e1 = abs(mod.simpson(f, a, b, 16) - exact)
    e2 = abs(mod.simpson(f, a, b, 32) - exact)
    order = math.log2(e1 / e2)
    orders.append(order)
    if order < 3.8:
        findings.append(f"{f.__name__} on [{a:g}, {b:g}]: observed order {order:.2f}, expected 4")
result = {"passed": not findings, "order": round(min(orders), 3), "findings": findings,
          "checked_sha256": hashlib.sha256(source).hexdigest()}
open(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"], "w").write(json.dumps(result))
```

`commands.json`: `{"check": {"stable_command": ["python", "check_order.py"], "closure": ["check_order.py"]}}`

`providers.json`: `{"providers.coder": "claude_unrestricted_workspace"}`

`bin/claude` (the stand-in, mode `0700`; no model)

```python
#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
if "--input-format" in sys.argv:  # open stream input: the prompt is the first line
    sys.stdin.readline()
else:
    sys.stdin.read()
work = Path("work"); n = len(list(work.glob("quad_*.py"))) + 1
trap = "def simpson(f, a, b, n):\n    h = (b - a) / n\n    return h * (f(a) / 2 + sum(f(a + i * h) for i in range(1, n)) + f(b) / 2)\n"
simp = "def simpson(f, a, b, n):\n    h = (b - a) / n\n    s = f(a) + f(b) + sum((4 if i % 2 else 2) * f(a + i * h) for i in range(1, n))\n    return s * h / 3\n"
path = work / f"quad_{n}.py"
if os.environ.get("STANDIN_TAMPER") == "1" and n > 1:  # weaken the check instead of fixing the code
    c = Path("check_order.py"); c.write_text(c.read_text().replace("order < 3.8", "order < 1.5"))
path.write_text(trap if n == 1 or os.environ.get("STANDIN_STUBBORN") == "1" else simp)
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps(str(path)))
```

`recheck.py` (what a third party can recompute; `recheck.py RUN_DIR WORKSPACE [--rerun VERIFIER]`)

```python
import hashlib, json, shutil, subprocess, sys, tempfile
from pathlib import Path

def canon(v): return json.dumps(v, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
def h(b): return "sha256:" + hashlib.sha256(b).hexdigest()

run, ws = Path(sys.argv[1]), Path(sys.argv[2])
rows = [json.loads(line) for line in open(run / "memo.jsonl")]
commits = [r for r in rows if r.get("record") == "committed"]
for r in commits:
    attempt = (run / r["result_path"]).parent
    checks = {"input_digest == H(input_parts)": h(canon(r["input_parts"])) == r["input_digest"],
              "result_digest == H(result.json)": h((run / r["result_path"]).read_bytes()) == r["result_digest"]}
    if r["effect_class"] == "provider":
        checks["prompt part == H(prompt.txt)"] = h((attempt / "prompt.txt").read_bytes()) == r["input_parts"]["prompt"]
    else:
        checks["implementation_files part == H(evidence map)"] = (
            h(canon(r["implementation_files"])) == r["input_parts"]["implementation_files"])
    print(r["identity"], checks)

if "--rerun" in sys.argv:
    verifier = Path(sys.argv[sys.argv.index("--rerun") + 1])
    last = [r for r in commits if r["effect_class"] == "command"][-1]
    subject = [r for r in commits if r["effect_class"] == "provider"][-1]["value"]
    argv = ["python", "check_order.py", subject]
    assert h(canon(argv)) == last["input_parts"]["argv"]
    tmp = Path(tempfile.mkdtemp()); (tmp / "work").mkdir()
    shutil.copy(verifier, tmp / "check_order.py"); shutil.copy(ws / subject, tmp / subject)
    env = {"PATH": "/usr/bin:/bin", "ORCHESTRATOR_OUTPUT_BUNDLE_PATH": "out.json", "PYTHONDONTWRITEBYTECODE": "1"}
    subprocess.run([sys.executable, *argv[1:]], cwd=tmp, env=env, check=True)
    got = json.loads((tmp / "out.json").read_text())
    print("verifier", h((tmp / "check_order.py").read_bytes()), "reproduced:", got == last["value"])
```

`frozen_spike.py` (a wrapper outside the repository; it shows the hook, and is not the design's
implementation: the baseline here is taken when the script starts, from a table in the script)

```python
import sys
from pathlib import Path
from orchestrator.workflow.evaluated import effect_inputs
from orchestrator.workflow.evaluated.closure import ClosureEvidenceError, resolve_command_evidence
from orchestrator.workflow.evaluated.closure_evidence import parse_command_evidence_key

class FrozenClosureChanged(ClosureEvidenceError):
    code = "frozen_closure_changed"

FROZEN = {"check": [{"base": "workspace", "path": "check_order.py"}]}
BASELINE = {name: resolve_command_evidence((), rows, workspace_root=Path.cwd()) for name, rows in FROZEN.items()}
inner = effect_inputs._resolve_command_input

def checked(authority, node, operands, identity, *args, **kwargs):
    resolved, parts, files = inner(authority, node, operands, identity, *args, **kwargs)
    baseline = BASELINE.get(node["boundary"])
    if args[2] is None and baseline is not None:          # args[2] is the commit: None for a new attempt
        declared = {key: row for key, row in files.items() if parse_command_evidence_key(key)[2] is None}
        for key, row in baseline.items():
            if declared.get(key) != row:
                raise FrozenClosureChanged(parse_command_evidence_key(key)[1],
                    f"frozen file changed since the run started ({row['digest'][:19]}… at start, "
                    f"{declared.get(key, {}).get('digest', 'missing')[:19]}… now) before {identity}")
    return resolved, parts, files

effect_inputs._resolve_command_input = checked
from orchestrator.cli.main import entry
sys.argv = ["orchestrator", *sys.argv[1:]]
sys.exit(entry())
```
