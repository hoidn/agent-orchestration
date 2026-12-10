# Run Fork And Tune: Continue A Copy Of A Run With One Setting Changed

**What this page is.** The design for one track of the pitch preparation of
2026-12-09: a finished run is continued in a copy from a named provider step,
with that step's provider, model or effort changed and the workspace as it
was before the step; and a loop over such forks that tries cheaper settings
at each provider step of a pipeline and lets the pipeline's own check decide.

**Status.** `Partial`, in the terms of the
[documentation conventions](../documentation_conventions.md#status-labels):
built as a prototype by the [plan](../plans/2026-12-09-run-fork-and-tune-plan.md)
and tested on stand-in agents only; the design itself is not accepted, and
one small live check ran it against the real Claude Code CLI (two Haiku steps, a fork to Sonnet, a rerun fork and a tune; the plan's ledger, 2026-12-09). What is built is stated in
[CLI, "Run fork and tune"](../../specs/cli.md#run-fork-and-tune-prototype);
where it departs from the contracts below, §14 lists the departures and the
CLI section governs. Both commands ship in the package: the parser accepts
them and `orchestrator --help` prints a line for each, while its usage line
does not name them (decision 5, §13).

**What owns the behavior today.**
[Evaluated execution](workflow_lisp_evaluated_execution.md) (the journal and
the reuse of committed results),
[edit and continue](workflow_lisp_edit_and_continue.md#3-the-reuse-rule)
(rule C10, the plan and its token, `resume --accept-changes`), the
[CLI contract](../../specs/cli.md) and [State](../../specs/state.md) own
`run`, `resume` and `invalidate`. The
[program-search boundaries](workflow_lisp_program_search_boundaries.md) own
what a search may do with a run; their invariant 1 admits the continuation
of a copy, which is what a fork is, and
[§15](#15-conformance-with-the-program-search-boundaries) checks this feature
against it clause by clause. The
[search checkpoint design](orc_search_checkpoint_controller.md) is a draft
that this page builds on and departs from
([§7](#7-relation-to-the-checkpoint-design-and-to---accept-changes)). Where
this page and the first four differ, they win until this design is accepted.

**Copy safety.** Nothing here is a recipe. Flags, codes, file names and the
printed report are proposals. The probe commands ran on one machine with
stand-in agents and are evidence, not examples.

**Terms.** *Journal:* the run's `memo.jsonl`. *Site key:* an effect identity
as the checked site table spells it, with `[*]` for a loop or map index.
*Parent:* the run a fork is made from. *Snapshot:* a copy of a workspace
directory taken before a provider attempt. *Fork:* a new directory that
holds a snapshot and a copy of the parent's run root, continued under a
program that differs from the parent's at one site. *Setting:* a provider
role, a model and an effort at one call form. *Check:* a command site whose
typed result has a boolean field ([§5](#5-contracts-tune)). *Own attempts:*
the attempts a fork started itself. *Whole run:* a run from its first step,
not a fork. *Stand-in:* a local script that plays a provider CLI; no model
is called.

## 1. The decision in short

1. **The one-week prototype is `tune`, built on `fork`.** `fork` continues a
   copy of a finished run from one provider site with one setting changed.
   `tune` forks at each provider site in turn, with each candidate setting,
   reads the pipeline's check in each fork, and reports per site the
   cheapest setting that still passes. It then runs the combined choice as
   a whole run, which is the only line it calls a result. `fork` comes
   first because without the workspace as it was, the check answers wrongly
   ([§2](#2-what-is-true-today), P3).
2. **A fork is sound for the workspace directory and for nothing outside
   it.** The runtime copies the workspace before each provider attempt when
   asked (`--snapshots DIR`). A fork restores the copy taken before the
   changed step, and runs in a mount namespace in which that copy is at the
   parent's absolute path. Everything else is refused with a code
   ([§4](#4-contracts-fork)).
3. **A candidate setting may name another vendor.** A setting is a provider
   role, a model and an effort; a role bound to another vendor's CLI in the
   run's provider manifest puts that vendor's model at the site, on that
   CLI's own login. This is part of `tune` from its first version.
4. **Named and left: the export of typed examples per site**, search over
   structure or prompts, parallel forks, containers, a snapshot store, and
   early stopping ([§10](#10-non-goals)).
5. **What reuse saves is modest and is stated as such.** A screen of every
   site on forks costs about (n+1)/2n of the same screen on whole runs for
   n sites of equal cost: two thirds at three sites, never less than half.
   A fork at the last site of a long pipeline costs one call. A fork at the
   first site saves nothing. The case for forks is that the comparison is
   made on one prefix and that reuse is sound, not that the search becomes
   cheap.
6. **The first real result does not wait for this build.** The proposed
   real tranche ([plan](../plans/2026-12-09-run-fork-and-tune-plan.md#gated-live-checks))
   opens with whole runs through existing commands. Its first gate can end
   the track before the fork screen is used on a real agent.

**The claim this design supports, and how it differs from the one it was
given.** Given: "every run makes the next one cheaper: we find which steps
need the expensive model, with your own test as the judge." Supported after
the build and one real tranche, at most: "for one pipeline and a few tasks,
which provider steps kept the pipeline's own verifier passing on a cheaper
model of either vendor, by how much the priced cost fell, and whether the
combined choice held up as a whole run against the best single agent." The
first half of the given sentence is dropped: a run does not make the next
one cheaper; it makes a what-if on its later steps cheaper.

## 2. What is true today

Probes P1 to P10 ran on 2026-12-09 on this branch at `2af5ad09c`, in a
private scratch directory with
`env -i HOME=<scratch>/home PATH=<scratch>/bin:/home/ollie/miniconda3/bin:/usr/bin:/bin PYTHONPATH=<worktree> LANG=C.UTF-8 TERM=xterm`.
`command -v claude codex agy gemini` resolved only the scratch stand-in. No
provider was called. The pipeline has three provider sites (`plan`,
`change`, `docs`, each `claude-sonnet-5-5` at effort `high`), then a command
site `report` whose result is `(defrecord Check (passed Bool) (excerpt
String))`, and an `if report.passed`. The stand-in answers by a role marker
in the prompt and by `--model`, writes files, and prints token usage in the
vendor's format. "Read" marks a fact taken from code and not run.

| # | Question | Command | Outcome |
| --- | --- | --- | --- |
| P1 | Does changing one site's `:model` change the program digest? | `orchestrator compile pipe.orc …` before and after the edit | Yes: `sha256:3e8dfaf1…` to `sha256:73f53060…`, 4 sites both times |
| P2 | What does `resume` say after that edit? | `orchestrator resume RUN --no-chat` | Exit 2, `[resume_program_changed]`; `changed workflow:pipe::run / change`; kept 1, cancelled 3 with `(provider cost USD 0.042)` and `(USD 0.012)`; `the cut is at … / change: its input changed (parts: declaration, policy, values; files: none)`; `files that cancelled steps wrote in the workspace are not rolled back` |
| P3 | Is the check's answer right after accepting that edit in place? The cheap stand-in writes nothing at `change` | Three workspaces: (a) `resume --accept-changes=TOKEN` in a whole copy of the finished workspace; (b) the same in a copy of the workspace as it was before `change`; (c) a fresh `run` of the edited program | (a) `{"summary":"documented","variant":"DONE"}`: the check passed on the file the parent's step left. (b) `{"excerpt":"src/app.txt is wrong","variant":"FAILED"}`. (c) the same as (b). Accepting in place gave the wrong verdict |
| P4 | Can a copy run at the parent's absolute path while the parent stays untouched? | `bwrap --dev-bind / / --bind FORK/workspace PARENT --chdir PARENT python -m orchestrator resume RUN --accept-changes=TOKEN` | The stand-in logged the parent's path as its working directory; the result is that of P3 (b); a digest of every file of the parent's workspace and run root is equal before and after |
| P5 | Does that also hold for a program source outside the workspace? | As P4 with `--ro-bind FORK/pipe.orc /abs/kit/pipe.orc` | The fork ran under the edited source; the file on disk is unchanged |
| P6 | Can one site move to another vendor's CLI? | The call form's role changed from `providers.claude` to `providers.codex` (bound in the manifest to `codex_unrestricted_workspace`, unused by the parent) and its model to `gpt-6-luna` | Compiles; the plan cuts at that site; the `codex` stand-in ran that step and the `claude` stand-in the later one; `usage.json` holds `source: turn.completed.usage`, priced from the table |
| P7 | A screen by hand: every site, two candidates and a control | A 90-line script over `rebase.plan_resume`, `resume --accept-changes`, `invalidate` and `providers.usage.summed_usage` | The table of [§6](#6-the-report). 9 forks made 18 provider calls and USD 0.264 priced; the same 9 as whole runs are 27 calls and USD 0.426 |
| P8 | Can the parent's own setting be run again from a site? | In a fork: `orchestrator invalidate RUN 'workflow:pipe::run / change'`, then `resume RUN` | `{"from_commit": 2987, "record": "invalidated", …}`; `change`, `docs` and `report` ran at attempt 2; `DONE` |
| P9 | Does the combined choice run as a whole run at the parent's path? | A copy of the first snapshot, the three edits, `orchestrator run …` under the bind of P4 | A new run id; `DONE`; `report` lists `claude-haiku-5-5`, `gpt-6-luna`, `claude-haiku-5-5`; USD 0.003 priced against the parent's 0.060 (stand-in token counts) |
| P10 | What does a whole copy of a task-sized workspace cost? | `cp -a` of a shallow clone of this repository, 216 MB, 6,512 work-tree files, ext4 | 0.69 s and 216 MB a copy. `rsync -a --link-dest=<previous copy>` after one file changed: 0.34 s and 9.5 MB |

What the code holds, read and used by the probes:

| # | Fact | Where |
| --- | --- | --- |
| R1 | A provider site's node in the checked program holds its class, its call form's source position, its typed result, its provider, and each policy setting as a literal with the position of that literal | `closed_program.json`: `{"class": "provider", "@": {"span": "…/pipe.orc:13:20"}, "policy": {"model": {"k": "lit", "v": "claude-sonnet-5-5", "@": {"span": "…:12:59"}}, …}}` |
| R2 | The sites that differ between two programs are computable | `cli/recovery.py::_changed_sites` over `machine.site_nodes` |
| R3 | The plan is a library call that takes no lock | `rebase.plan_resume(run_root, workspace)`: `cut`, `kept`, `cancelled`, `runs_first`, `costs`, `token` |
| R4 | Usage is recorded per attempt, with the model, and priced from a frozen table | `effects/<sha>/attempt-<n>/usage.json`; `providers/usage.py::summed_usage`; `providers/price_table.json` (dated 2026-11-11: `claude-sonnet-5-5` input 2 and output 10 per million tokens, `claude-haiku-5-5` 0.1 and 0.5, `gpt-6-luna` 0.1 and 0.5) |
| R5 | `report --format json` gives each step's `call.policy`, `call.provider`, `call.source` and `usage.cost_usd` | P7's parent |
| R6 | Nothing records the workspace per step | [Checkpoint design](orc_search_checkpoint_controller.md#2-what-exists-today), E12; confirmed by listing the run root |
| R7 | A run root cannot take another run id, and the rendered prompt holds the run id through the result path | The same, E7 and §4.5; P2's `prompt.txt` holds `.orchestrate/runs/<run id>/effects/…/result.json` |
| R8 | The spend cap is checked in `runtime.prepare_effect` before a new attempt is reserved, and travels as an unstored field of the run authority | `evaluated/spend_cap.py`, `runtime.py` |

**Do typed values of real runs name the workspace?** The checkpoint design
expected a copy at another path to be refused for most real agent runs,
because values would hold the workspace's path, and had no observation. A
read-only scan of the journals of earlier real runs on this machine
(`~/seedset-work` and `~/seedset2-work`, 128 committed provider values,
mostly one-call runs) found an absolute path in 6 and the workspace's path
in none (`/dev/fd/…`, `/tmp/….log`). The scan read values, not file content.
It does not cover a virtual environment or an editable install inside the
workspace, which embed the path in files; that case is why a fork runs at
the parent's path ([§4](#4-contracts-fork), F4).

**The experiment record this design answers.** The first seed-set study
stopped at its gates on 2026-11-26 (206 calls, USD 14.31 priced): neither
model judge passed, the task set could not qualify, and `claude-sonnet-5-5`
beat `claude-haiku-5-5` by 9.7 points on hidden tests and by neither judge
([its plan](../plans/2026-11-11-seed-set-calibration-plan.md),
[the kit](../../experiments/seed_set/README.md)). The second study has not
reached a judge: its probe ran one pair on 2026-12-07 (2 calls, USD 1.50
priced), the Sonnet run settled above its per-call worst case, and the kit
refused the reopening for want of a numeric meter reading
([its ledger](../plans/2026-11-30-seed-set-study-2-plan.md#6-ledger)). So
"a model as judge failed twice" is one failure and one line that has not
measured anything. This design uses no judge.

## 3. Contracts: the snapshot

| Id | Contract |
| --- | --- |
| S1 | `orchestrator run … --snapshots DIR` and `orchestrator resume RUN_ID … --snapshots DIR`. With the flag, the runtime copies the workspace once before the run's first effect, and again before it reserves the first attempt of each `provider` effect, when no other attempt of the run is pending. An effect reached while another attempt is pending (a parallel map) gets no snapshot |
| S2 | A snapshot is a whole copy of the workspace directory (`cp -a --reflink=auto` semantics: content, modes, modification times, links, empty directories, named pipes, nested repositories), without the state directory that holds the run root. It is written to `DIR/<run id>/<seq>/`, and then one row is appended to `DIR/<run id>/index.jsonl`: `seq`, `identity` (null for the first), `journal_bytes` (the journal's length at that moment) and `journal_sha256` (of those bytes). A copy without a row is not a snapshot |
| S3 | `DIR` lies outside the workspace; otherwise the invocation is refused with `snapshot_root_inside_workspace`, exit 2, before any run state is written |
| S4 | A copy that fails stops the invocation before the attempt is reserved: `snapshot_failed`, exit 1, no `started` row. `resume --snapshots DIR` continues |
| S5 | The flag is not stored. The runtime never reads a snapshot or the index. A run without the flag writes the same bytes as before. An invocation without the flag adds no snapshot, and a later fork at a site it reached is refused (F5) |

**What a snapshot captures and what it cannot.**

| Captured | Not captured |
| --- | --- |
| Every file, link and directory under the workspace directory, the task repository's `.git` included, as they are when the copy is made | Files outside the workspace: the home directory, an environment a step installed into, the agent CLI's own files (session transcripts, per-directory memory), `/tmp` |
| Permission bits and modification times, so a build tool that compares times behaves the same in the fork | A process a step left running, and what it writes while the copy is made. The copy is not atomic; the runtime ends no process |
| | Remote state: a database, a service, a pushed commit, the network |
| | Inode numbers and change times |

**Cost** (P10): 0.7 s and one workspace size per provider step. A run of
three provider steps on a 216 MB workspace keeps four copies, 0.9 GB. A
fork is one more copy. Disk is bound by the number of copies kept, so `tune`
deletes a fork's workspace once its row is logged, keeping its run root
(T8).

The whole copy is chosen over a git tree per step. A tree keeps content and
the executable bit only; the checkpoint design's reviews found that it loses
modification times (a `make` target read as up to date in the restore), the
other permission bits, hard links and every entry named `.git`, and needs a
manifest and a completeness check to be sound
([its §6.2](orc_search_checkpoint_controller.md#62-what-a-snapshot-must-keep)).
The whole copy needs neither. The tree store, or `rsync --link-dest`
(P10: 9.5 MB instead of 216 MB), is the change to make when a study's
copies pass its disk budget.

## 4. Contracts: fork

| Id | Contract |
| --- | --- |
| F1 | `orchestrator fork RUN_ID --at SITE [--provider ROLE] [--model M] [--effort E] --snapshots DIR --into FORK_DIR`, with at least one of the three settings, or `--rerun` in their place (F9). It creates `FORK_DIR`, which must not exist, and continues the run there to its end. Exit status: that of the continued run (0 completed, 1 failed), or 2 for a refusal, after which `FORK_DIR` does not exist. `--no-run` stops after the fork is made and prints the command that continues it |
| F2 | **One site changed.** The edit replaces, at SITE's call form in the source file the parent's checked program names, the role symbol and the string literals named by the flags (R1), in a copy of that file. The fork's program is built by the ordinary compiler, and the sites at which it differs from the parent's program are exactly SITE (R2). A compile refusal is reported with the compiler's own code |
| F3 | **The workspace at the cut.** `FORK_DIR/workspace` is the snapshot whose row names the first effect of SITE that the parent started, plus a copy of the parent's run root at its recorded relative place, cut back to what existed when the snapshot was taken: the journal truncated to the row's `journal_bytes`, the attempt directories of the effects whose `started` record lies before that offset, and no derived view (`state.json`, which the continuation publishes again). No step of the fork can read what the parent's later steps recorded: not in the run root, and not in the parent's later snapshots, since the snapshot directory is hidden in the namespace (an empty tmpfs in its place), as is a `tune`'s OUT with the other forks and the log (`fork --hide DIR`). The row's `journal_sha256` equals the digest of the first `journal_bytes` bytes of the parent's journal. The plan computed there (R3) has that effect as the only one in `runs_first`, and keeps exactly the commits before `journal_bytes`. The fork accepts that plan's token with `resume --accept-changes`. The reuse rule C10 is unchanged |
| F4 | **The parent's path.** Every process of the continuation runs in a mount and PID namespace (its own `/proc`; every process ends when the command ends or its caller dies, by any signal) in which `FORK_DIR/workspace` is at the parent workspace's absolute path, and the edited source file is at its original path when that lies outside the workspace (`bwrap --dev-bind / / --bind … --ro-bind …`). The parent's workspace, run root and source files are not written |
| F5 | **Refusals**, each before any step runs: the table below |
| F6 | **The record.** `FORK_DIR/fork.json`, outside the bound workspace and bound read-only in the namespace while the fork continues, so a step can read it but not change it (the snapshot directory and every `--hide` directory are hidden): the parent's workspace path, run id, program digest, journal length and digest when the fork was made; the snapshot directory, the snapshot's `seq`, identity, `journal_bytes` and `journal_sha256` (the digest of the parent's journal bytes before the cut, which forks of one prefix share); the site; each changed setting before and after; the fork's program digest; the accepted token. It is the copy's lineage record under [boundary invariant 1](workflow_lisp_program_search_boundaries.md#1-immutable-generation-boundaries), and `FORK_DIR` is what identifies the copy. It is evidence. The runtime does not read it |
| F7 | **Cost and tag.** A fork's own attempts are those whose `started` record lies at or after the snapshot's `journal_bytes` in F6, where the fork's journal starts to differ from the parent's. A fork is an `inherited` execution in the sense of [boundary invariant 1](workflow_lisp_program_search_boundaries.md#1-immutable-generation-boundaries): its journal holds results its parent committed, under another program or, with `--rerun`, under the same one. No whole-program claim rests on a fork |
| F8 | `orchestrator fork --continue FORK_DIR` runs plain `resume` in the same namespace, for a fork whose continuation was interrupted |
| F9 | `--rerun` changes no setting: the fork's journal, cut at the snapshot (F3), is continued by plain `resume` under the parent's own program from SITE. F3's snapshot rule, F4 and F5 apply; the record's change list is empty |

| Condition | Code |
| --- | --- |
| The workspace's git repository lies outside it: `git rev-parse --absolute-git-dir --git-common-dir`, run in the workspace with the environment the steps get, names a directory outside (a worktree, a workspace inside a clone, `GIT_DIR`, a `.git` linked elsewhere), so a forked step that commits would move the parent's branch. No git or no repository is no refusal. `--snapshots` warns of it when the run is made | `fork_git_outside_workspace` |
| A writer holds the parent's `run.lock`, or its journal has a pending start | `fork_parent_running` |
| The parent's journal holds a `rebased` or `invalidated` record: its workspace is not that of one program run once. A fork is such a run, so a fork of a fork is refused; so is a fork asked for in a fork's workspace on the host, which is how a `--rerun` fork, whose journal holds neither record, is told apart | `fork_parent_edited` |
| SITE is not a site key of the parent's program | `fork_site_unknown` |
| SITE's class is not `provider` | `fork_site_not_provider` |
| The parent started no effect of SITE | `fork_site_not_reached` |
| A setting to change is not a string literal at the call form (a name, an input, or absent), or `--provider` names a role the manifest does not bind | `fork_setting_not_literal`, `fork_provider_unbound` |
| The edited program differs from the parent's at no site, or at a site other than SITE (a literal shared through a procedure or a binding) | `fork_no_change`, `fork_edit_not_local` |
| The index has no row for that effect: the run, or the invocation that reached it, had no `--snapshots`, or another attempt was pending | `fork_snapshot_missing` |
| The parent's journal no longer starts with the bytes the row digests | `fork_snapshot_stale` |
| The parent's program or the fork's holds a run reference, a host request, an agent, an agent turn or a parallel map | `fork_class_unsupported` |
| The plan's first effect to run is not the snapshot's effect, or the plan cancels a commit before it (a later step rewrote a file that an earlier command bound) | `fork_cut_moved`, naming the cut and its reason |
| `bwrap` is missing, or a probe of the bind fails | `fork_same_path_unavailable` |
| `FORK_DIR` exists | `fork_destination_exists` |
| `FORK_DIR` lies at or inside the parent's workspace or the snapshot directory (`tune`: OUT, `tune_out_inside_parent`) | `fork_destination_inside_parent` |

**When a fork is sound.** For a program of command and provider steps run
one at a time, a fork continues exactly as a fresh run of the edited program
would from the changed step on, as far as the workspace directory decides
it: every kept result was committed before the snapshot was taken, the
snapshot is the directory the changed step first saw, and every process sees
that directory at the path the parent's steps saw. It is not sound with
respect to anything the right-hand column of [§3](#3-contracts-the-snapshot)
lists, and a kept step may have read something undeclared (clock, network,
the model behind a provider id), as under `resume` today.

**What the fork's namespace shares with the parent, by intent of the
vendor's CLI.** An agent CLI keeps files keyed by the working directory
under the home directory. A fork has the parent's working directory, so it
shares them. Session transcripts have fresh ids and do not collide. A
per-directory memory that the parent's later steps wrote would be visible
to the fork's steps. This is state outside the workspace and is not
restored. Nothing here observed a real CLI; the plan's first gated check
lists that directory before and after a real call.

## 5. Contracts: tune

`tune` is a loop over public commands. It imports nothing from the runtime's
internals and adds nothing to the runtime.

| Id | Contract |
| --- | --- |
| T1 | `orchestrator tune RUN_ID --snapshots DIR --candidates FILE --out OUT [--check SITE[:FIELD]] [--verify CMD] [--repeats K] [--confirm N] [--max-calls N] [--max-cost-usd X]`. The parent is completed and passes (T2); otherwise `tune_parent_not_passing`, exit 2 |
| T2 | **The check, by contract and not by name.** A check is a site of class `command` whose result type is a record with a `Bool` field. `--check` names the site and, when the record has several such fields, the field. Without the flag the program must hold exactly one such site with exactly one such field; otherwise `tune_check_missing` or `tune_check_ambiguous`, listing them. A run passes when it completed and that field is true in the site's last committed result. For a fork only the commits it made itself count, those at or after its snapshot's `journal_bytes`: a fork that does not reach the check fails, and its row says the check was not reached. With `--verify CMD`, a run passes when it also holds that CMD exits 0, run in the run's final workspace inside the namespace of F4; both answers are logged. CMD is an argument of `tune`, not a file of the workspace, so a step cannot weaken it |
| T3 | **Sites and order.** The provider sites that the parent reached and whose settings are literals. A site whose setting is not a literal is listed as `not tunable` with F5's code. Order: by the parent's priced cost at the site (R4, summed over the site's effects), largest first; unpriced sites last; ties by journal order, later first |
| T4 | **Candidates.** FILE is a JSON list of settings `{"provider", "model", "effort"}`, in the order to prefer on equal cost. A candidate equal to the site's own setting is skipped. A candidate whose role is bound to another vendor's CLI is a cross-vendor placement and needs nothing else |
| T5 | **What is tried.** Per site: K forks with `--rerun` (the control), then K forks per candidate (default K is 1). When a control fork does not pass, the site is `unstable`, keeps the parent's setting, and its candidates are not tried |
| T6 | **The decision.** A candidate holds at a site when all K of its forks pass and its mean run-equivalent cost is below the control's (the coordinator's ruling: a dearer passing setting is listed as "passes, not cheaper"). The site's choice is the holding candidate with the lowest mean run-equivalent cost: the parent's priced cost before the site plus the fork's own priced cost (F7). With none, the site keeps the parent's setting |
| T7 | **The combined choice is run whole.** `OUT/tuned.patch` is a unified diff of the parent's source with every choice applied. With `--confirm N` (default 1), the patched program is run N times from the first snapshot (S1) as new runs under the parent's recipe, at the parent's path. Only these runs are `whole`; the report's result line counts only them. The patch is confirmed when every one of them passes and their mean priced cost is below the parent's: the settings were chosen on forks for both, and both are confirmed on whole runs |
| T8 | **The log.** `OUT/tune.jsonl` holds one row per fork and per confirmation run: site, setting, the fork directory, exit status, both check answers, whether the check was reached, own calls, own priced cost, the tag (`inherited` or `whole`). The printed report is computed from these rows and from the parent's `report`. A fork's workspace is deleted after its row is written; its run root and `fork.json` are kept |
| T9 | **Caps.** Before a fork or a confirmation run, `tune` stops with `tune_cap_reached`, exit 1, when its own provider attempts so far plus the provider steps the fork's plan cancels would pass `--max-calls`, or its own priced cost has reached `--max-cost-usd`. An own attempt without complete priced usage stops it with `tune_unmetered`; a parent attempt without it, or a candidate model the price table does not price, refuses the tune with that code before any fork. A fork in flight can pass the cost cap by its own cost |

**Why the choice is confirmed as a whole run.** Per-site answers need not
compose: a cheap planner and a cheap coder can fail together where each
passed alone. And the
[boundaries](workflow_lisp_program_search_boundaries.md#4-whole-program-evidence-is-deployment-authority)
require evidence about complete executed candidates before any selection is
called a result. A fork is a contextual observation; the confirmation run is
the evidence. Invariant 1 of the same document says it for a fork by name:
no selecting read-out counts an `inherited` execution.

**What one pass means.** One fork that passes is one sample of a step that
does not answer the same way twice. The report prints counts, never a rate,
and says how many tasks and parents they come from. The control row is
there because a candidate's failure means nothing if the parent's own
setting also fails when run again from that site.

## 6. The report

What `tune` prints for the pipeline of [§2](#2-what-is-true-today), with the
candidates `providers.claude claude-haiku-5-5 high` and `providers.codex
gpt-6-luna high`. The format is the proposal. Every figure is from probes
P7, P8 and P9, in which the stand-in for `claude-haiku-5-5` writes a wrong
file at `change` and the stand-in for `gpt-6-luna` breaks that file at
`docs`. The stand-ins report fixed token counts, so the percentages say
nothing about real models.

```text
tune     run 20261209T193713Z-zepdfe   program sha256:51f43b9b…
check    workflow:pipe::run / report .passed   (command site, Bool field; true in the parent)
parent   3 provider sites reached, 3 calls, USD 0.0600 priced, USD 0.0600 cache-neutral
order    by the parent's priced cost at the site, largest first; 1 fork per setting
         control = the parent's own setting run again from the site
         settings are compared cache-neutral: cache reads and writes at the plain input rate

site                         setting                                 pass  calls  own USD  run-equivalent  cache-neutral  cache read/write  against parent
workflow:pipe::run / change  control                                  1/1      2   0.0540          0.0600         0.0600               0/0            0.0%
                             providers.claude claude-haiku-5-5 high   0/1      2   0.0141          0.0201         0.0201               0/0    check failed
                             providers.codex gpt-6-luna high          1/1      2   0.0141          0.0201         0.0201               0/0          -66.5%  chosen
workflow:pipe::run / docs    control                                  1/1      1   0.0120          0.0600         0.0600               0/0            0.0%
                             providers.claude claude-haiku-5-5 high   1/1      1   0.0006          0.0486         0.0486               0/0          -19.0%  chosen
                             providers.codex gpt-6-luna high          0/1      1   0.0006          0.0486         0.0486               0/0    check failed
workflow:pipe::run / plan    control                                  1/1      3   0.0600          0.0600         0.0600               0/0            0.0%
                             providers.claude claude-haiku-5-5 high   1/1      3   0.0543          0.0543         0.0543               0/0           -9.5%  chosen (first of two equal)
                             providers.codex gpt-6-luna high          1/1      3   0.0543          0.0543         0.0543               0/0           -9.5%

screen   9 forks, 18 provider calls, USD 0.2640 priced
         the same 9 as whole runs, from the parent's recorded usage: 27 calls, USD 0.4260
tuned    OUT/tuned.patch: 3 sites changed
confirm  1 whole run of the patched program: check passed 1/1, 3 calls, USD 0.0030 priced, USD 0.0030 cache-neutral
result   1 of 1 whole runs of the tuned program passed the check at 5.0% of the parent's cache-neutral priced cost (USD 0.0600).
         Fork rows are screening evidence (inherited). One task, one parent: no rate is claimed.
```

## 7. Relation to the checkpoint design and to `--accept-changes`

**The [checkpoint design](orc_search_checkpoint_controller.md).**

| Its part | Here |
| --- | --- |
| Part 2, a snapshot per step and a fork at an earlier step ([§6](orc_search_checkpoint_controller.md#6-a-snapshot-store-and-a-fork-at-an-earlier-step)) | **Built, in a reduced form.** Whole copies in place of the git store; taken by the runtime before a provider attempt, in place of an `advance` driver that stops the run after every site; the run root copied and its journal cut at the snapshot's byte, as the checkpoint design has it |
| The cost rule and the evidence tag ([§4.7](orc_search_checkpoint_controller.md#47-the-cost-rule-and-the-evidence-tag)); the class refusals ([§4.3](orc_search_checkpoint_controller.md#43-preconditions)); the amendment to boundary invariant 1 ([§10](orc_search_checkpoint_controller.md#10-contracts-to-amend-when-part-1-is-built)) | **Adopted.** F5, F7, T7 and T8 are those rules for a fork. The amendment is applied in the boundaries document in a form fitted to a fork (a snapshot taken inside the run, a journal cut to the snapshot's length, a record beside the copy); [§15](#15-conformance-with-the-program-search-boundaries) checks the feature against it |
| The same-path precondition and its refusal `copy_names_parent_path`; "a mount namespace" among the things [left out](orc_search_checkpoint_controller.md#13-deliberately-left-out) | **Replaced.** A fork runs at the parent's path through a bind mount (P4), so the refusal is not needed and the case its scan could not see (file content that embeds the path) is covered |
| A lineage log kept by a search harness outside every workspace | **Replaced for a single fork** by `fork.json` beside the bound workspace; `tune.jsonl` is that log for a screen |
| Part 1, `--stop-after SITE` and the copy at a stop; stopping weak candidates early | **Left.** A fork of a finished run does not need a stop. Early stopping still needs the flag |
| Ending every process the steps left before a copy ([§4.4](orc_search_checkpoint_controller.md#44-ending-what-the-steps-left)) | **Left, and a known gap here.** A snapshot taken inside the run cannot end the processes of earlier steps. A program whose steps leave writers behind gets snapshots that may be torn |
| The container route, the pause at a usage limit, the git store | **Left** |

The checkpoint design's "when to build" waits for the long-horizon tasks,
whose work is inside a container. This design serves a host workspace only
and does not lift that wait for container tasks.

**`resume --accept-changes`.** A fork is `--accept-changes` applied in a
copy whose workspace is the one at the cut. It uses the same plan, the same
token and the same `rebased` record, and adds no rule about what is reused.
What it adds is the precondition that the plan's cut is where the snapshot
was taken (F3). Acceptance in place is unchanged and still prints "files
that cancelled steps wrote in the workspace are not rolled back"; restoring
a workspace in place under a live run root stays out
([§10](#10-non-goals)).

## 8. What this makes harder later

- **A second way to continue a run.** `resume` continues in place and `fork`
  in a copy. Readers that key on a run id will meet two roots with one id
  (the checkpoint design's §4.5 lists what that confuses). `report` in a
  fork counts the parent's attempts; only F7's rule gives a fork's own cost.
- **Linux and `bwrap` only.** A fork is refused elsewhere. A later
  cross-platform route needs another way to give two directories one path.
- **An agent CLI that sandboxes itself** may not start inside the namespace.
  Not verified; the plan's first gated check is that.
- **Disk.** Every snapshot and every fork is a whole workspace. The limit
  arrives at tens of copies of a large repository.
- **Settings must be literals at the call form.** A pipeline that takes its
  models as inputs, as the seed-set programs do, is `not tunable` until it
  is rewritten with literals. A setting shared through a procedure is
  refused as `fork_edit_not_local`.
- **The source edit is textual.** `tuned.patch` applies to the source as it
  was at the parent's run; an author who has edited the file since gets a
  conflict.
- **Snapshots are opt-in per invocation.** A run resumed once without the
  flag has a hole that only shows as a refusal at fork time.
- **Fork evidence is conditional on one prefix.** Siblings share their
  parent's plan and luck. An analysis that treats forks of one parent as
  independent overstates what it knows; rates need several parents.
- **Prompt caches.** A fork's first call cannot read the cache the parent's
  run had warm, so its metered cost at the changed site can exceed what a
  whole run would pay. The first live check showed the skew between settings:
  a control that repeats the parent's setting read a warm cache, a candidate
  at another effort wrote it afresh, and metered prices made every candidate
  dearer. `tune` therefore compares cache-neutral costs ([§14](#14-as-built-departures-from-the-contracts-above), Prices),
  which removes the skew between settings and also any saving a warm cache
  really gives a whole run.
- **`tune` as a command of the package** puts a selection rule next to the
  runtime. [Decision 1](#13-decisions-for-the-coordinator).

## 9. Spec impact

| Contract | Change when built |
| --- | --- |
| [`specs/cli.md`](../../specs/cli.md) | `--snapshots DIR` on `run` and `resume` with S1 to S5; the `fork` command with F1 to F9 and its codes in the diagnostics tables; the `tune` command with T1 to T9, its codes and the report's lines |
| [`specs/state.md`](../../specs/state.md) | One paragraph: snapshots and their index lie outside the run root and are not run state; a fork's run root is a copy of the parent's and carries the parent's run id; `fork.json` is evidence beside it. No file and no view field is added to the run root |
| [`specs/observability.md`](../../specs/observability.md) | One sentence: `report` on a fork's run root counts inherited attempts |
| [`specs/providers.md`](../../specs/providers.md) | One sentence: a fork shares the agent CLI's per-directory files with its parent |
| [Program-search boundaries](workflow_lisp_program_search_boundaries.md#1-immutable-generation-boundaries) | Done: invariant 1 amended (a continuation of a copy as a third way to start a candidate execution; what it carries forward; its lineage record; the `whole` and `inherited` tags; selecting read-outs), with a dated change note |
| [Lifecycle guide](../runtime_execution_lifecycle.md#edit-the-workflow-and-continue) | One section: fork a finished run |
| [Capability matrix](../capability_status_matrix.md) | One row |

`specs/dsl.md` and `specs/versioning.md` do not change: no language form, no
journal record and no target is added.

## 10. Non-goals

- **Export of typed examples.** Each site's attempt directories already hold
  the composed prompt and the validated result, per run. A command that
  writes them as an evaluation or distillation set per site is a script over
  run roots. It is left because it yields no verifier-scored result, and
  because for a step that edits files the typed result is not the step's
  output.
- Search over structure, prompts, rounds or roles. The
  [mutant generator](../../experiments/mutants/operators.py) holds those
  operators; `tune` uses none of them.
- A fork at a command site, a fork of a fork, parallel forks, a fork of a
  running parent.
- Run references, host requests, Agent Sessions and parallel maps, in the
  parent or the fork.
- Restoring a workspace in place under a live run root.
- A snapshot store that shares blocks; containers; early stopping; a pause
  at a usage limit.
- Any state outside the workspace directory.
- A quality measure other than the pipeline's check and `--verify`.

## 11. Alternatives rejected

| Alternative | Why not |
| --- | --- |
| **A model as judge of each fork** | No affordable judge has qualified here ([§2](#2-what-is-true-today)): the first study's two judges failed their gates while hidden tests showed a difference the judges did not. A judge also costs a call per fork, and the claim would rest on a measure the owner's rules require to be calibrated first. The check is exact, costs no provider call, and is the author's own criterion |
| **Search over structure before model placement** | Structure edits are mostly refused or change many sites (the pitch preparation's sample of 2026-12-09 over the four long-horizon seeds, with `python -m experiments.mutants.check`: `drop_step` compiles 4 of 46 and `graft` 16 of 400, while `effort`, `model` and `rounds` compile 81 of 81), so each survivor needs a whole run and a comparison across different programs. Placement edits always compile, change one site, and have a price attached. The October rerun put both tested structures under half a point above single calls. Placement is the search whose every candidate has a known cost and a one-site difference |
| **A whole-run grid with no fork** | It needs no new code and is how the proposed tranche opens. It is rejected as the design, not as a step: it pays the prefix for every candidate, compares candidates across different prefixes, and leaves the objection that reuse is unsound unanswered. On a short pipeline the spend difference is small ([§1](#1-the-decision-in-short), item 5); the plan says where the grid suffices |
| **The vendor's own workflow feature** | See below |
| **Accept in place, then compare** | P3: the check passed on a file the parent's step left |
| **A fork at another path, with a scan that refuses when values name the parent's path** | The scan reads journal values, not files. A virtual environment or an editable install in the workspace embeds the path, and the fork's check would then test the parent's code. The bind mount costs one command prefix |
| **Swap directories by rename, so the fork takes the parent's path** | It moves the user's workspace aside and leaves it moved after a crash |
| **A git tree per step** | [§3](#3-contracts-the-snapshot): unsound without a manifest and a completeness check |
| **`--stop-after` and an outside driver that copies between invocations** | The same copies for one process start, one compile and one replay per step, and the flag is as much a runtime change as the hook. It can end leftover processes, which the hook cannot; that is the reason to revisit |
| **A per-site override in the run, with no source edit** | It would add a field to the run header and to effect identity. A source edit keeps the compiled program the only authority, and gives the author a patch to keep |

**What the vendor feature covers and what it cannot.** Claude Code's
[dynamic workflows](https://code.claude.com/docs/en/workflows.md) (public
page, read 2026-12-09) are scripts that orchestrate subagents.

| Statement about it | The page |
| --- | --- |
| Each `agent()` call can take a schema, validated with retries | Holds: "If the subagent's output still fails validation after five attempts, the call fails" |
| A stopped or edited script is relaunched from saved results | Holds: a completed agent "returns its saved result. The first agent whose prompt differs from the previous run, because you edited the script or an earlier agent returned something different, runs again, and so does every agent after it" |
| One failed agent reruns every later agent | Holds: "If a script starts A, B, C, and D in that order and B is Failed, relaunching returns A from cache and runs B, C, and D again." An agent that failed at a usage limit is treated more gently |
| Resume is tied to the session | Holds: "resumable within the same session"; "In a fresh session, Claude has no earlier run to relaunch and starts the workflow over." `claude --resume` of that session can relaunch |
| The script cannot run a verifier itself | Holds: "No direct filesystem or shell access from the workflow itself"; "Agents read, write, and run commands." A check is run by an agent and reaches the script as that agent's answer |
| Nothing is checked before the run | Too strong. A schema that provably contradicts itself fails before its subagent starts, and a script with `import()` fails before the run. The page describes no check that a later prompt uses only what an earlier schema guarantees |
| It drives one vendor only | The page describes Claude subagents only, on a subscription, the API and three clouds. It does say a script can name a model per stage, and suggests a smaller model "for stages that don't need the strongest one" |

So the vendor has replay from saved results after an edit and a model per
stage, among its own models, and shows per-agent token usage. Whether an
edit of a stage's model alone reruns that agent is not stated: the page
keys reruns on a changed prompt. The page describes no restore of files on
relaunch (of a restarted agent it says "Files the stalled attempt already
changed stay changed"). A vendor could add a per-stage model trial within
its own models in little time, and for a single-vendor team that would
cover most of `tune`. What it would not do is place a competitor's model at
a stage, or let a command's exit status, not an agent's report of it, decide.

## 12. Not verified

| Item | State | Needed for |
| --- | --- | --- |
| The real `claude` and `codex` CLIs start and work inside the bind-mount namespace | They start: gate G0 ran `claude --version` and `codex --version` inside the namespace, each exit 0 ([plan ledger](../plans/2026-12-09-run-fork-and-tune-plan.md#ledger)). Working inside it is not run | Any real fork |
| What a real CLI keeps per working directory under the home directory, and whether a fork's steps read it | Not observed. From top-level names only (G0): `~/.claude` has a `projects` directory, `~/.codex` no name keyed by directory | The soundness statement of [§4](#4-contracts-fork) for real agents |
| The place of the snapshot hook in `runtime.prepare_effect` | Built: one call after `check_spend_cap`, no branch; a run without the flag writes the same files as the base tree | |
| The plan token is the same inside and outside the namespace | `fork` computes the plan inside, in its own process. In the stand-in demo the token computed in the fork's namespace equalled the one `resume` printed in place for the same edit; another path was not compared | Whether `fork` may plan before it enters the namespace |
| A workspace with a virtual environment, a build cache or a nested repository, forked and checked | Not run; `cp -a` of those kinds was probed by the checkpoint design (its C1) | F4's claim for file content that embeds the path |
| A loop site reached several times in the parent | Tested on stand-ins: the first effect of the site is the cut, every later round runs again, and the fork's verdict equals a fresh run's | |
| Whether forks of one parent give tighter comparisons than whole runs | A belief | [§1](#1-the-decision-in-short), item 5 |
| Prompt-cache cost of a fork's first call | Seen on one live check: the control read the cache the parent warmed and the candidates wrote it; `tune` now compares cache-neutral costs | How much a warm cache saves a whole run of the tuned program |
| Whether any real pipeline has a step that tolerates a cheaper model while another does not | Not known. No real fork has run | The whole claim |

## 13. Decisions for the coordinator

| # | Question | Recommendation, or the decision |
| --- | --- | --- |
| 1 | `tune` selects, and boundary invariant 3 keeps selection out of the shared substrate; the mutant plan read that as "never under `orchestrator/`". Does `tune` ship as `orchestrator tune`? | Yes, as a command whose module calls only public commands and readers; decided in row 7. The fallback is `python -m experiments.tune` with the same contracts |
| 2 | Snapshots before provider attempts only, or before command attempts too? | Provider only. A cut that lands on a command is refused (`fork_cut_moved`), and each extra copy is a workspace on disk |
| 3 | Should `fork` exist as a user command, or only as `tune`'s mechanism? | A command. It is the demonstrable part and what a person would use by hand |
| 4 | Does the real tranche run on the seed-set packages, which need that kit's sandbox to withhold the fix, or on another task family? | The plan proposes the packages, because their oracle check has passed at zero spend, and names the adapter work this costs |
| 5 | Do `fork` and `tune` ship inside the package and appear in `orchestrator --help`? | **Decided as built** (coordinator's decision, 2026-12-09, for the owner to reverse). Both ship in the package as a prototype. The parser accepts them and `--help` prints a line for each; its usage line (`PUBLIC_COMMANDS` in `orchestrator/cli/main.py`) does not name them. Adding them there is a one-word change each, to make when a real provider CLI has run a fork ([§12](#12-not-verified)). The boundary questions that held this row open are rows 6 and 7 |
| 6 | A fork does not start as a new registered run: it continues a copy of the parent's journal under the parent's run id. Do the boundaries admit it? | **Answered by the amendment.** [Invariant 1](workflow_lisp_program_search_boundaries.md#1-immutable-generation-boundaries), as amended on 2026-12-09, admits the continuation of a copy as a third way to start a candidate execution and says what binds one. [§15](#15-conformance-with-the-program-search-boundaries) checks `fork` and `tune` against each clause; every clause is met, three of them after a fix made with the amendment. `tune`'s confirmation runs are new registered runs, the first way |
| 7 | Boundary invariant 3: the substrate never knows about selection. `tune`'s control, `chosen` and `kept` are selection, and they live in `orchestrator/cli/commands/tune.py`. Must `tune` move out of the package, and may it read the parent through package internals? | **Decided as built** (coordinator's decision, 2026-12-09, for the owner to reverse; the reversal is a move to `python -m experiments.tune` with the same contracts). Invariant 3 limits what the shared substrate knows and where optimizer concepts live. The substrate knows nothing of `tune`: no module of the runtime, the compiler, the readers or `fork` imports it, only the command dispatcher does, and removing `tune.py` with its two parser blocks changes no other behavior. `fork` takes one explicit setting change, which is a rewrite proposal in invariant 3's terms, and holds no choice among settings. `tune` starts, continues and stops executions only through the public `fork` and `run` commands. **Short of the letter in one point:** it reads the parent's program, journal, recipe and usage through read-only helpers of the package (§14, "Decision 1"), one of them a private name (`memo_reducer._DYNAMIC_INDEX`), where invariant 3 says "only through its public contracts". Nothing is written and no check is bypassed that way, and the search driver and the mutant generator under `experiments/` read the package the same way, so no protection is defeated and this does not hold the merge. The smallest change that meets the letter: `fork.py` offers those four reads (the site key of an identity, the parent's site table, its recipe, a run's commits at a site) and `tune` imports no other internal; about thirty lines, not built |
| 8 | `tune` confirms on the task and parent it screened on. Is that enough? | **Decided as built** (coordinator's decision, 2026-12-09, for the owner to reverse). For a tool, yes, because it says so: the `result` line states that the confirmation is on the same task and parent that chose the settings and is not held-out evidence, and that one parent supports no rate. `tune` promotes nothing: it writes a patch for its author to review. A study that reports a tuned placement as better owes the separation of [invariant 5](workflow_lisp_program_search_boundaries.md#5-evidence-separation) itself, as [FT-1](../plans/2026-12-09-run-fork-and-tune-plan.md#ft-1-a-first-verifier-scored-placement-measurement-spend-a-new-experiment-line) does with held-out tasks that only whole runs touch |

Rows 5 to 8 came from the reviews. None of them waits for the owner: none
commits money, publishes anything or is irreversible.

## 14. As built: departures from the contracts above

The prototype differs from §3 to §5 in these points; the
[CLI contract](../../specs/cli.md#run-fork-and-tune-prototype) states each.

- **S1.** When the run's first effect is a provider step, the copy before the
  run's first effect and the copy before that step are both taken, and are
  identical. A retry of a provider effect gets no copy.
- **S3.** The refusal inside the workspace is a usage error of the parser
  (`--snapshots` is resolved against the working directory), and `py run`
  has no `--snapshots`.
- **F2.** The checked program records the provider template, not the role;
  the role symbol is read from the source text after `(provider-result` at the
  call form's recorded position. A call form that is not `provider-result` is
  refused with `fork_setting_not_literal`, and a value that is not printable
  ASCII with `fork_setting_value_invalid` (the edit writes it as a string
  literal of the source). A run id with no run under the working directory's
  `.orchestrate/runs` (mistyped, or a run under `--state-dir`) is refused with
  `fork_run_not_found` (`tune`: `tune_run_not_found`), and `fork --continue`
  and `tune` probe `bwrap` first (`fork_same_path_unavailable`).
- **F3.** The plan is computed inside the namespace, in a separate process,
  and the fork continues with a second process there.
- **F5.** The refusals are checked in the order of the table except that the
  snapshot is found before the settings are read (the role is read from the
  snapshot's copy of the source), and `fork_class_unsupported` is decided on
  the parent's program only (the edit changes a literal or the role and cannot
  add a class). A call without RUN_ID, `--at`, `--snapshots` or `--into` is
  refused with `fork_usage`; naming no setting is `fork_no_change`. A fork
  asked for in a fork's workspace on the host (a directory named `workspace`
  with a `fork.json` beside it) is refused with `fork_parent_edited` before
  anything else is read.
- **F3.** The parent's run root is copied while the fork holds the parent's
  writer lock (an `flock` of `run.lock`, opened read-only); a writer holding
  it, or a journal changed since the fork was prepared, is
  `fork_parent_running`.
- **F6.** `fork.json` also holds `binds`, each outside source's copy and
  original path (with `--rerun`, SITE's own source outside the workspace,
  bound read-only at its path), which `--continue` needs, and `hidden`: the
  snapshot directory and each `--hide DIR`, each covered by an empty tmpfs in
  the namespace (`tune` hides its OUT). `fork.json` itself is bound
  read-only.
- **F8.** `--continue` accepts the plan's token on the first continuation (a
  fork made with `--no-run`) and runs plain `resume` after. A fork that did not
  complete names `fork --continue FORK_DIR` and the files under
  `FORK_DIR/workspace`, never `resume`'s own line for the parent's run.
  `resume` and `invalidate` on the host in `FORK_DIR/workspace` are refused
  (`fork_workspace_outside_namespace`). Keeping the fork's run root outside its
  workspace copy, bound into place only in the namespace, was the stronger
  option; it was not built because it changes how `fork.json`, `--continue`,
  `own_usage`, `report` on a fork and `tune`'s readers find the run root.
- **F9.** `--rerun` requires that the run's own program has nothing to accept
  over the cut journal, which is how a cut that moved shows under an
  unchanged program. It writes no `invalidated` record.
- **F4.** The namespace has its own PID namespace and `/proc`
  (`--unshare-pid --proc /proc`): `--die-with-parent` alone ends `bwrap` and
  not its command (bubblewrap 0.9.0), so a stopped fork kept running. With it,
  SIGTERM and SIGKILL of the caller leave no process. `resume`'s check for live
  attempt processes then sees only the namespace's processes; no attempt
  outlives its namespace, and a second continuation is refused by the
  workspace lock. `tune` starts each `fork` with `PR_SET_PDEATHSIG` and turns
  SIGTERM into the Ctrl-C path: the fork in flight is stopped, its workspace
  removed, the report printed, exit 130 (`tune_interrupted`).
- **Continuations** always launch calls with their input closed
  (`--no-chat`), whatever the parent used; the launch mode changes no digest.
- **A pipeline whose steps write files that earlier steps read** is refused
  with `fork_cut_moved`, not forked; the stand-in fixture first met it when a
  step wrote a file named like its own prompt asset.
- **T2 and T3.** Before any step runs, `tune` makes every fork it will need
  with `fork --no-run` and deletes it; any refusal refuses the whole tune with
  `tune_site_refused`, naming the site and the fork's code. A site whose
  setting is not a literal is still listed as not tunable and is not screened.
  New codes: `tune_site_refused`, `tune_out_exists`, `tune_candidates_invalid`.
- **T5.** A candidate's K forks stop at its first failure.
- **T7.** The run's first snapshot is found before any fork runs; a run
  without one is refused with `tune_first_snapshot_missing`. When no site
  changed, nothing is patched or confirmed. Confirmation
  workspaces are kept; only forks' workspaces are deleted.
- **T7.** When a patch is written and not confirmed (a whole run of the
  patched program fails, the whole runs do not cost less than the parent on
  average, `--confirm 0`, or a stop before the whole runs),
  `tune` exits 1 and says the patch is not confirmed on its `tuned` line and
  with `tune_not_confirmed` (the coordinator's ruling: an unconfirmed patch is
  never a result).
- **T8.** The report adds a `combined` line when a whole run fails although
  every chosen setting passed at its own site, and `skip` lines for sites
  that are not tunable. With `--repeats` above 1 a table row shows the summed
  calls and cost of its forks and their mean run-equivalent cost. Each row
  shows the metered and the cache-neutral run-equivalent cost and the
  forks' own cache reads and writes; the change against the parent and the
  `result` share are cache-neutral. Log rows also hold `own_neutral_usd`,
  `run_equivalent_neutral_usd`, `cache_read` and `cache_write`.
- **T9.** The calls a fork would make are counted as the parent's provider
  commits from the site on, read from the parent's journal, not from the
  fork's plan; for serial programs the two are equal. After a cap or
  `tune_unmetered` the report of what was done is printed, with a `stopped`
  line that counts the tunable sites not screened and, when the stop came
  before the patch, says nothing is patched or confirmed; the exit is 1.
- **`--verify`.** CMD is split as a shell splits words and run without a
  shell. The parent's `--verify` runs in a copy of the parent's workspace.
- **Decision 1.** `tune` runs `fork` and `run` as public commands in
  subprocesses, and reads the parent through read-only helpers of the package
  (the checked program's site table, the run authority loader, the journal's
  index pattern, the recorded recipe), not only through public commands.
- **Prices** are the attempts' recorded usage times the packaged price table
  at ordinary rates, as `report` prices, not the spend cap's conservative
  rates. A metered price includes cache effects, so T6's decision and T7's
  comparison with the parent use the cache-neutral price instead: input
  tokens, cache reads and cache writes all at the model's plain input rate,
  output at the output rate (the coordinator's ruling after the first live
  check, where the control read a warm cache and the candidates wrote it).
  What a setting costs then does not depend on whether it ran after a warm
  twin. The metered price is still logged and reported beside it, and
  `--max-cost-usd` caps metered cost.

## 15. Conformance with the program-search boundaries

[Invariant 1](workflow_lisp_program_search_boundaries.md#1-immutable-generation-boundaries)
as amended on 2026-12-09, clause by clause, against what is built. "Where"
names the code that makes the clause hold and the test that pins it; the
tests run on stand-in agents. A clause the built code did not meet when it
was checked says so, with what was changed.

| Clause of invariant 1 | As built | Where | Met |
| --- | --- | --- | --- |
| A running bundle is never modified; mutation produces a proposed next bundle | The parent must be idle, and a fork edits a copy of the source: in the fork's workspace, or under `FORK_DIR/sources/` for a source outside it. The parent's journal, program and source are not touched | `fork.require_idle`, `fork.write_sources`; `test_the_parent_is_unchanged_and_the_fork_ran_at_its_path`, `test_a_source_outside_the_workspace_is_edited_in_a_copy_at_its_path` | Yes |
| Every candidate passes the ordinary full compiler | A fork's program is built by `resume`'s own preflight build, once to plan and once to accept; a refusal carries the compiler's code. `tune`'s combined choice is built by public `run`. There is no reduced build | `fork._candidate`, `fork.continue_fork`, `tune.whole_row`; `test_the_patch_applies_to_the_parents_source_and_compiles` | Yes |
| Start, first way: a new registered run through public `run`, recorded with its run id and state root | Each confirmation run is `orchestrator run` of the patched program under the parent's recipe, from a copy of the first snapshot; its row in `tune.jsonl` holds `run_id` and `run_root` | `tune.whole_row`; `test_confirm_runs_the_patched_program_whole_under_new_run_ids` | Yes |
| Start, third way: a copy as the run stood at one point between effects with no attempt pending, the point recorded by the run with the journal's length and digest; the copy's journal ends there; made only while no writer holds the source and its journal still starts with the digested bytes; continued by public `resume` | The runtime takes the snapshot before it reserves a provider attempt and only when nothing is pending, then writes the index row. `fork` refuses a held lock or a pending start (`fork_parent_running`) and a journal that no longer starts with the row's bytes (`fork_snapshot_stale`), copies the run root under the parent's writer lock, cuts it to the row's `journal_bytes`, and continues with `python -m orchestrator resume` | `snapshots.snapshot_before`, `fork.snapshot_row`, `fork.parent_locked`, `fork.truncate_run_root`, `fork.continue_fork`; `test_no_snapshot_is_taken_while_another_attempt_is_pending`, `test_a_forks_run_root_holds_only_what_existed_before_the_step`, `test_a_snapshot_whose_journal_prefix_changed_is_refused`, `test_the_run_root_is_copied_under_the_parents_writer_lock` | Yes. The snapshot is not atomic and the runtime ends no process an earlier step left ([§3](#3-contracts-the-snapshot)): a limit of soundness, stated there, not a clause |
| It executes the program of `resume`'s fresh build; results are carried as data and reused only where C10 admits; the stored program is only the record they are checked against; every call setting comes from the continuing program | The changed setting is an edit of source text. Before a fork exists, its plan must run the snapshot's effect first and keep exactly the commits before the cut (`fork_cut_moved` otherwise), and the edited program must differ at SITE only. The fork then accepts that plan by its token through public `resume`. `--rerun` is plain `resume` with nothing to accept. No journal row, header or stored program is edited | `fork.plan_inside`, `fork.check_cut`, `fork.rerun_inside`; `test_a_fork_gives_the_fresh_runs_verdict_where_accepting_in_place_does_not`, `test_a_cut_before_the_site_is_refused`, `test_a_literal_shared_by_two_sites_is_refused` | Yes |
| Its writes land in the copy, the runtime's and its steps' through every path the source run gave or recorded; beyond that, invariant 6 | Every process of a continuation sees the fork's workspace at the parent's absolute path, so the runtime's writes, and a step's through the workspace path or a path a value or a file holds, land in the fork. The parent's run root lies in its workspace (a run under `--state-dir` is refused), so it is covered too. The snapshot directory and each `--hide` directory are an empty tmpfs; `fork.json` is read-only. Plain `resume` and `invalidate` in a fork's workspace on the host are refused. The limit, as [security](../../specs/security.md#fork-namespace) states it: the namespace is not a sandbox, and a step can still reach the parent's files by a route that is not a path into its workspace (a second mount of the directory, a hard link kept elsewhere to one of its files, a rename of an ancestor directory) | `fork.namespace`, `fork.refuse_fork_workspace`; the parent's tree digest in `test_the_parent_is_unchanged_and_the_fork_ran_at_its_path`; `test_a_workspace_file_that_names_its_path_points_into_the_fork`, `test_a_forked_step_cannot_write_the_parents_snapshots_or_the_forks_record`, `test_resume_in_a_forks_directory_does_not_run_a_step_outside_the_namespace` | Yes, after a fix. A fork asked for in the workspace of a `--rerun` fork was accepted, to run at that fork's path, where a path the parent had recorded leads back to the parent. `fork` now refuses it (`fork_parent_edited`): `test_a_fork_made_in_a_forks_workspace_is_refused` |
| The lineage record: kept outside the copy's workspace | `FORK_DIR/fork.json` lies beside `FORK_DIR/workspace`; `tune` keeps `OUT/tune.jsonl`, hidden from every fork. A fork's own cost is counted from the cut in `fork.json`, not from a file a step can write | `fork.make`, `fork.own_usage`; `test_a_step_in_a_tune_fork_cannot_list_another_fork_or_write_the_log` | Yes |
| The lineage record: what identifies the copy | The directory `FORK_DIR`, which holds the copy and the record and is refused if it exists. A `tune.jsonl` row names it in `fork`. There is no separate id, so a copy is as findable as its directory; `tune` keeps `fork.json` and the run root when it deletes a fork's workspace | `fork.fork_command` (`fork_destination_exists`), `tune.fork_row`, `tune.strip_workspace` | Yes |
| The lineage record: the source run, and the copy it was made from | `parent`: `workspace`, `run_id`, `program_digest`, and the length and digest of the whole journal when the fork was made. The run root is at its default place under the workspace. A fork of a fork is refused, so the source is never a copy | `fork.make`; `test_no_run_records_the_fork_and_continue_runs_it`, `test_an_edited_parent_is_refused` | Yes |
| The lineage record: the journal byte length of the cut and the digest of the bytes before it | `snapshot.journal_bytes` and `snapshot.journal_sha256`, with the snapshot's directory, `seq` and identity | `fork.make`; `test_the_forks_record_digests_the_journal_prefix_it_inherited` | Yes, after a fix. The record held the cut and not the digest of the prefix, which could only be recomputed from the snapshot index. `fork.json` now holds it |
| The lineage record: the continuing program's digest and what distinguishes it | `program_digest`, `site`, and `changes` (each setting before and after, empty for `--rerun`). A `tune.jsonl` row holds `site` and `setting`; a confirmation row holds `setting: "tuned"` beside `OUT/tuned.patch` | `fork.make`, `tune.fork_row`, `tune.whole_row`; `test_a_cross_vendor_fork_runs_the_site_on_the_other_cli_and_meters_it` | Yes |
| No `eval`, hot swap, dynamic linking or checkpoint import turns data into executing code | Nothing of a snapshot, a journal or a stored program is loaded as code. The runtime writes snapshots and their index and reads neither, and it reads the content of no `fork.json` or `tune.jsonl` (`resume` and `invalidate` test only whether a `fork.json` lies beside the working directory) | `snapshots.py`, `fork.is_fork_workspace`; [state](../../specs/state.md) | Yes |
| `whole` and `inherited`, tagged from how the execution was started | `tune` writes `tag: "inherited"` on every fork row, the control's included, and `tag: "whole"` on every confirmation row, where the row is built. A fork made by hand has no row; its `fork.json` is what marks it `inherited` | `tune.fork_row`, `tune.whole_row` | Yes |
| No selecting read-out counts an `inherited` execution; it refuses an untagged row, says what it left out, and a candidate program with no `whole` execution has no result | The per-site `chosen` mark is read from fork rows: it decides which program is run whole and is not a result. The `tuned` line names the patch the screen proposed. Whether that patch is confirmed, the `confirm` and `result` lines and the exit status are computed from `whole` rows and from the parent, itself a whole run (`fork_parent_edited` refuses any other); the report says that fork rows are not counted. With no whole run (`--confirm 0`, a stop) there is no `result` line and the exit is 1 (`tune_not_confirmed`). Every row is tagged by `tune` in the same process, and a row without a tag raises; nothing else reads `tune.jsonl` | `tune.decide`, `tune._is_confirmed`, `tune._confirm_lines`; `test_only_whole_runs_reach_the_result_line`, `test_choices_that_fail_together_fail_the_confirmation`, `test_a_patch_that_was_not_confirmed_does_not_exit_0` | Yes, after a fix. A patch was confirmed when its whole runs passed, whatever they cost: that the choice is cheaper rested on fork rows alone. It is now confirmed only when the whole runs also cost less than the parent on average: `test_a_tuned_program_that_costs_more_whole_than_the_parent_is_not_confirmed` |
| Executions that share a prefix digest are one observation of that prefix | The forks at one site share one prefix, and all forks share one parent. The report prints counts and says that one parent supports no rate; each `fork.json` holds the prefix digest, so a reader can group forks by it | `tune.report`; `fork.make` | Yes |
| The runtime has no path that is specific to a candidate | Three things reach the runtime. The snapshot hook is one call in `prepare_effect` under a flag of the invocation that is not stored and that any run may pass; a run without it writes the same bytes. `resume` and `invalidate` refuse a fork's workspace on the host, which tells them that a directory is a copy and nothing more. `fork` takes a setting to change and knows of no other. None reads a candidate, a score or a choice | `snapshots.snapshot_before`, `fork.refuse_fork_workspace`; `test_a_run_without_the_flag_writes_the_same_journal` | Yes |
| Promotion proposes a reviewable patch; evaluation never edits canonical source | `tune` writes `OUT/tuned.patch` and applies it to copies only | `tune.confirm`; the parent's source compared in `test_the_patch_applies_to_the_parents_source_and_compiles` | Yes |

The other invariants, unchanged by the amendment:

| Invariant | This feature |
| --- | --- |
| 2 Provider output is untrusted data | The candidates file and the setting flags are data. A setting reaches a call only as a string literal or a bound role in source that the ordinary compiler accepts; a fork also requires that the program then differs at that one site and nowhere else |
| 3 Neutral substrate versus feature | [§13](#13-decisions-for-the-coordinator), row 7: met in what the substrate knows; short of the letter in how `tune` reads the parent |
| 4 Whole-program evidence is deployment authority | Fork rows guide which program is run whole; only whole runs confirm it |
| 5 Evidence separation | `tune` is a tool and not a benchmark: it confirms on the task it screened on and says so. A study built on it owes the separation ([§13](#13-decisions-for-the-coordinator), row 8) |
| 6 Honest security boundary | The namespace gives a path and ends processes; it is not a sandbox, and [security](../../specs/security.md#fork-namespace) says what a step can still reach |
| 7 Typed-operation parity without kind erasure | A fork changes a role or a literal at one provider call form; the form, its kind and its result type are the parent's |
| 8 Prompt identity is role-separated | Unchanged: no identity rule is added, and reuse is decided by C10 part by part |
