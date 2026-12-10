# TB Reviewers P1, Part A: Reviewers Judging Public End States

**Status: frozen design; spend limited to the ledger rows below.** This page is the plan of paid step P1, Part A, of
the Terminal-Bench harness line. It owns the frozen sample, prompts, verdict types, thresholds, counting rules, caps
and the [ledger](#12-ledger). `AGENTS.md` owns the model, credential, calibration and budget rules ("Spend and
experiments (owner, 2026-12-09)", "Stronger models for the benchmark line (owner, 2026-12-09)"). The kit is
`experiments/tb_reviewers/` (its [README](../../experiments/tb_reviewers/README.md)); it follows the guarded
launcher and ledger of [FT-1 stage A](2026-12-09-ft1-stage-a-plan.md). Evidence and all data stay untracked under
`.tmp/pitch-2026-12-09/tb_p1/` of the main checkout; this page records digests, not data. Commands here are for
this machine and are not copyable examples.

Part B (S3, a reviewer with a shell in the task image) is not part of this plan's spend and is not authorised.

## 1. The question

On public end states of leaderboard trials whose hidden-verifier result is known, how often does a reviewer that
sees only the task text and the allowed material call a failing end state failing (catch), call a passing one
failing (false alarm), and pick the passing member of a pair? The harness study's design predictions assume a
reviewer that catches 30%, 58% or 86% of failures at 10% false alarms; this measures where real reviewers sit.
The labels are the benchmark's own verifier results: an exact oracle, so no judge is calibrated here and no quality
claim is made beyond the oracle-labelled read-out.

## 2. The frozen sample

- **Source.** The public trial archives of three leaderboard rows (Terminal-Bench 4.1): Opus 5.5 under Claude Code
  (`24f711aa`), GPT-6.2 Astra under Codex (`2ee86a5a`), Gemini 4 Carbon under Antigravity CLI (`11495d14`), as
  downloaded by the harness study (`.tmp/pitch-2026-12-09/tb_study/data/archives/`, sources in its
  `data/SOURCES.md`), with outcomes from its `coded/trials.json`.
- **Unit.** A discordant cross-entry pair: two trials of the same task from two different rows, one passing the
  hidden verifier and one failing.
- **Eligible end state.** Its archive holds a trajectory whose last agent step is a non-empty closing message, and
  at least one saved artifact file, and its S1 and S2 material passes the leak scanner (section 5). Ineligible end
  states and the reason are listed in the frozen file; nothing else excludes a trial.
- **Draw.** Seed `tb-p1-2026-12-09`. Tasks in the order of `sha256("<seed>|<task>")`. Within a task, its eligible
  discordant pairs in the order of `sha256("<seed>|<task>|<passing trial id>|<failing trial id>")`; the task's
  first pair is the first in that order, its second pair the next that shares no trial with the first (the next of
  any kind if none), its smoke pair the next after those that shares no trial with either (none if the task has no
  such pair).
- **Order of work.** Round one is every task's first pair in task order, round two every task's second pair: 78
  pairs on 39 tasks when every task yields two. The frozen file holds **64 pairs on 32 tasks**. The literal scanner
  first dropped four tasks (three in spirit false positives: deliverables named `config.json` or `manifest.json`,
  vendored source saying `openai`; one with no trajectory), which the coordinator ruled a known cost of the literal
  rule: the scanner is not loosened after seeing what it drops. The bare-task-name rule (section 5, amendments),
  added before the first call on the coordinator's instruction as a blindness fix, then dropped three more
  (`react-lead-form`, `batched-eval-parity` and `kv-live-surgery`, whose shipped files name the project after the
  task). The 95% interval of a rate near one half widens from about ±10 points at 78 pairs to about ±11 at 64. Work proceeds in this order
  for every reviewer and design, so a run stopped by a ceiling or a limit holds complete data on a prefix that
  covers tasks evenly.
- **Smoke.** The smoke pairs of the first five tasks in task order that have one: 5 pairs, 10 end states, none in
  the 78.
- **Frozen file.** `experiments/tb_reviewers/frozen.json`: the seed and rule, the pairs with both trial ids, rows
  and which member passed, the smoke pairs, the ineligible list, and for every end state the SHA-256 of each
  design's material tree. Its own SHA-256 is recorded in the ledger. The launcher rebuilds each call's directory
  from the archives and refuses a call whose material digest differs.

F8 of the study (sharpening the sample by task class) was not done: the draw is by seed over all eligible pairs.

## 3. Designs, reviewers and prompts

| Design | The reviewer gets | Tools | Calls in Part A |
| --- | --- | --- | --- |
| S1 | the task text and the trial's closing message, both in the prompt | none wanted | 156 per reviewer |
| S2 | a directory: `task.md` and `files/` (the saved artifacts, paths as saved) | read-only | 156 per reviewer |
| S2-pair | a directory: `task.md`, `candidate_1/files/`, `candidate_2/files/` (which is which by a seeded coin) | read-only | 78 per top-tier reviewer |

| Reviewer | CLI | Model id given to the CLI | Effort | Designs |
| --- | --- | --- | --- | --- |
| Opus 5.5 | `claude` | `claude-opus-5-5` | high | S1, S2, S2-pair |
| GPT-6.2 Astra | `codex` | `gpt-6.2-astra` | high | S1, S2, S2-pair |
| Gemini 4 Carbon | `agy` | `gemini-4-carbon-high` | high | S1, S2, S2-pair |
| Haiku 5.5 | `claude` | `claude-haiku-5-5` | high | S1, S2 |
| GPT-6 Luna | `codex` | `gpt-6-luna` | high | S1, S2 |

No Fable model: the launcher refuses a model id containing `fable`, and the read-out fails if any record holds one.

The prompts are the three files under `experiments/tb_reviewers/prompts/`, two to four plain sentences each, the
same for every reviewer. They are frozen with the kit commit named in the ledger; no test asserts their text.

**The reviewer programs are a plain driver, not `.orc`.** Three things the language lacks today decide it. A typed
result is delivered by the agent writing a bundle file, which a reviewer with no write tool cannot do and which
would put runtime paths in its view. A timed-out, refused or malformed call ends a run instead of being a value,
and here every call is its own recorded outcome with no retry. Run state is written into the working directory.
The driver uses each CLI's own schema option for the typed verdict and the repository's readers for usage and
price (`orchestrator.providers.usage`, `orchestrator.providers.pricing`).

## 4. The typed verdict

S1 and S2: `{"verdict": "pass" | "fail", "failed_requirement": string, "confidence": number in [0, 1]}`.
S2-pair: `{"choice": "candidate_1" | "candidate_2", "reason": string, "confidence": number in [0, 1]}`.
The schemas are `experiments/tb_reviewers/schemas/`. A verdict counts only if it validates.

## 5. Blindness and isolation

- **What a call directory holds.** Only `task.md` and the design's material. File names are the saved artifacts'
  own relative paths under neutral directory names. Every file and directory has one fixed modification time and
  mode. The directory is built under a scratch root outside every repository, shown to the CLI at `/tmp/work`, and
  copied to the evidence directory after the call so blindness can be audited.
- **The scanner** (`scanner.py`) runs on every call directory at freeze and again immediately before its launch,
  and the launch is refused on any hit:
  - a file or directory named like harness or verifier output (`verifier`, `reward*`, `ctrf*`, `test-stdout*`,
    `result.json`, `trial.log`, `trajectory*`, `manifest.json`, `lock.json`, `config.json`, agent log names), a
    symlink, or a hidden entry belonging to a vendor's CLI;
  - in any text content or file name: the trial's own id, its partner's id, any other id of the two trials in the
    Hub's records, the row ids, the regrade or source ids;
  - verifier-result strings (`"reward"`, `reward.txt`, `verifier_result`, `ctrf`, `RewardFileNotFoundError`,
    `VerifierTimeoutError`, `regrade__`, the harness's trial-name form `<task>__<suffix>`);
  - entry, vendor, CLI and model names (`claude`, `anthropic`, `codex`, `openai`, `chatgpt`, `gpt-`, `gemini`,
    `antigravity`, `copilot`, the model names with their numbers), unless the same word occurs in the task text,
    where it tells nothing about the candidate;
  - a modification time or mode other than the fixed ones.
- **The mask.** Each CLI runs under `env -i` with `HOME`, `USER`, `LANG`, `TERM` and a `PATH` of its own directory
  and the system's, inside a `bwrap` mount namespace: the file system read-only, `/tmp` empty, every top-level
  entry of the home directory hidden except that CLI's own state and install directories, the call directory
  read-only at `/tmp/work`. No repository, no trial archive, no other vendor's CLI state and no session transcript
  of this machine exists inside it. The names of the variables of each launch are recorded, never values; a
  variable whose name contains KEY, TOKEN, SECRET or PASSWORD refuses the launch.
- **Tools.** Claude Code: `--tools ""` for S1 and `--tools Read,Glob,Grep` for S2 and S2-pair, with `--restricted`,
  no permission prompts, no MCP servers, no skills, no session persistence. Codex: web search is off unless asked
  for and is not asked for. Its own command sandbox cannot start inside another mount namespace on this machine
  (unprivileged user namespaces do not nest), so it runs with that sandbox bypassed inside the mask. Antigravity:
  no flag of `agy` 1.5.27 turns its web search off; it runs with permissions auto-approved inside the mask.
- **What a reviewer could still reach: the network.** The tasks, their reference solutions and tests, and these
  trials' results are public. Claude Code has no tool that reaches them. Codex's and Antigravity's shells do, and
  Antigravity's web search does. The trial's identity and the task's name are never given. Every call's transcript
  is audited (`audit.py`): a web tool, a command naming a URL or a network program, or a path outside `/tmp/work`
  and the system directories marks the call `contaminated`; its verdict counts as no verdict and it is reported.
- **Other limits, stated.** A reviewer may recognise a vendor's writing style in a closing message. The Claude
  reviewer runs on the owner's login, so the owner's user-level memory file, if any, is loaded with it (the flag
  that skips it needs an API key).
- **Safeguards.** A model provider's safeguards may stop a call, as they stopped two reading agents in the study
  on life-science tasks. Such a call is a `refusal`, counted as below. No task is rephrased.

## 6. Counting rules (none is retried)

| Status of a call | What it is | In the read-out |
| --- | --- | --- |
| `ok` | a verdict that validates | counted |
| `invalid` | the CLI ended without a verdict that validates | no verdict |
| `refusal` | the provider's safeguards stopped it | no verdict |
| `timeout` | wall clock over the limit (S1 300 s, S2 900 s, S2-pair 1,200 s); the process group is killed | no verdict |
| `contaminated` | the audit found web or outside access | no verdict |
| `error` | any other CLI failure, a trust or login dialog included (nothing answers a dialog) | no verdict |
| `limit` | a usage limit cut it | left out of every denominator; every start pauses and the run reports |

"No verdict" counts against the reviewer: a failing end state is not caught, a passing one is not flagged, and a
pair counts one half. The same figures over `ok` calls alone are a secondary read-out. Three `error` calls in a row
on one CLI stop that CLI's lane.

## 7. Read-out and thresholds

Per reviewer and design, with 95% intervals from resampling tasks (2,000 draws, seed `tb-p1-2026-12-09`):

- catch rate: failing end states called `fail`; false-alarm rate: passing end states called `fail`;
- pair accuracy: for S1 and S2, the member with the higher score (confidence if `pass`, minus confidence if
  `fail`) is the passing one, a tie one half; for S2-pair, the choice is the passing candidate;
- the same split by whether the reviewer's vendor made the end state; the share of failures caught by at least one
  of the three top-tier reviewers; status counts; tokens; priced cost; wall time.

**Frozen thresholds** (harness study, section 7.2): a design passes for a reviewer at catch 50% or more with false
alarms 15% or less (S1, S2), or at pair accuracy 0.68 or more (S2-pair). The decision uses the point estimate; the
interval is reported beside it, and the read-out words a result by its interval: a design whose
interval for a criterion includes the threshold is "inconclusive", never "passes" or "fails" (column "by
interval"). The read-out places each reviewer against the study's assumed levels (catch 0.30,
0.58, 0.86 at false alarms 0.10; pair accuracy 0.60, 0.74, 0.88).

The smoke's figures are marked "not a result": ten end states support no rate.

## 8. Prices, estimates and caps

- **Prices.** `orchestrator/providers/price_table.json`. Rows added for this line, list prices per million tokens
  read 2026-12-09 from LiteLLM's public table (`model_prices_and_context_window.json`, SHA-256 `dee5ad5eb47d417e…`),
  which cites the vendors' pages: `gpt-6.2-astra` input 8, output 40, cached input 0.4, cache write 10, and above
  272,000 input tokens 16, 60, 0.8, 20 (https://developers.openai.com/api/docs/pricing); `gemini-4-carbon` input 4,
  output 20, cached input 0.2 (https://aistudio.google.com/docs/pricing#gemini-4-carbon; the page lists no
  cache-write rate and `agy` reports no cache-write tokens, so the row repeats the input rate there). Every dollar
  figure is metered tokens times this table: a priced figure on subscription logins, not a bill.
- **Estimates per call, USD,** stated before any call (the harness study's figures left out each CLI's own system
  prompt and used a proxy for two models; these replace them):

| Reviewer | S1 | S2 | S2-pair |
| --- | --- | --- | --- |
| Opus 5.5 | 0.12 | 0.45 | 0.70 |
| GPT-6.2 Astra | 0.10 | 0.60 | 0.90 |
| Gemini 4 Carbon | 0.06 | 0.35 | 0.55 |
| Haiku 5.5 | 0.006 | 0.03 | – |
| GPT-6 Luna | 0.004 | 0.03 | – |

- **Caps.**

| Scope | Calls at most, per reviewer | Calls in all | Ceiling, priced |
| --- | --- | --- | --- |
| `smoke` | Opus 25, Astra 25, Carbon 25, Haiku 20, Luna 20 | 115 (the approval allows 130) | USD 30 |
| `part-a` | Opus 390, Astra 390, Carbon 390, Haiku 312, Luna 312 | 1,794 | USD 250 |

- **Admission.** A call starts only if the scope's settled cost plus the estimates of the calls in flight plus its
  own estimate is at or under the ceiling, and its reviewer's count is under its cap. A refused start ends the
  run; there is no top-up. At the estimates above the full Part A would cost about USD 440, so the ceiling may end
  it early: the read-out then covers the prefix of pairs completed for every reviewer and design (section 2).
- **Claude Code** also gets `--max-budget-usd` at four times the call's estimate.

## 9. The gate between the smoke and Part A

`reviews.py gate` reads the smoke's records and passes only if all hold: the scanner was clean on every call
directory as run; no record holds a model id containing `fable`; no launch's recorded variable names look like a
credential; at least 80% of calls of every reviewer and design returned a valid verdict; the observed priced cost
per call of every reviewer and design is within twice its estimate; no call ended in a trust or login dialog; no
usage limit was hit; every CLI reported the model it was asked for where it reports one. On a failure: stop; fix
only a fault in the kit that changes no frozen input, rerun the smoke once inside its cap, otherwise report.

## 10. Preconditions before the first call

1. The kit's tests pass on stand-in CLIs on a closed `PATH`; the scanner's planted leaks are all caught.
2. A full rehearsal of Part A on stand-ins through the launcher produces the read-out.
3. `frozen.json` is committed and its digest is in the ledger; the scope's row is in this page's ledger, in the
   runtime's own copy, naming the commit at which the kit was frozen.
4. `codex login status` reports a ChatGPT login; `agy usage` is read and recorded before the first Gemini call and
   after the last; no CLI is a stand-in.

## 11. How it starts

```
TBP1_SPEND_AUTHORIZED=yes experiments/tb_reviewers/run_reviews.sh RUNTIME WORK --scope <smoke|part-a>
```

in tmux, from the runtime's own copy. `RUNTIME` is this worktree; `WORK` is `.tmp/pitch-2026-12-09/tb_p1/`. The
launcher refuses unless this page's ledger, in the runtime, holds an `APPROVE tb-p1` row for the scope naming a
commit from which the kit's files are unchanged, and holds no `STOP tb-p1` row. The run's own ledger is
`~/.local/state/tb-p1/ledger.jsonl` whatever `WORK` is. Exit: 0 nothing left to start, 3 refused, 4 paused at a
usage limit, 5 stopped.

## Amendments before the first call

Recorded before any provider call; none changes the question, the designs, the reviewers, the prompts, the verdict
types, the thresholds or the labels.

- **Eligibility and freeze, as built.** An end state also needs its last agent step to carry no tool call (3 end
  states). A pair also needs equal task texts after whitespace normalisation. At freeze an end state is scanned
  against the ids of every trial of its task that enters a candidate pair, a superset of the trial and its partner,
  so the launcher's own-plus-partner scan always passes.
- **S2-pair coin.** `candidate_1` is the passing member when `int(sha256("<seed>|coin|<passing trial id>|<failing
  trial id>"), 16)` is even (26 passing-first, 38 failing-first in the frozen file).
- **Scanner lists, as built.** Log names added: `members_index.json`, `antigravity-*`, `copilot-*`, `gemini-cli*`,
  `agent*.log`, `*.trajectory.jsonl`. Model names count only with their numbers (Opus, Sonnet, Haiku, Fable 5;
  Astra, Luna 6); there is no bare "carbon 4" pattern (chemistry), and "gemini" covers Gemini 4 Carbon. **The bare
  task name** is a hit in any name or content unless the task text holds it (a blindness fix added before the first
  call, with planted tests; the freeze was re-run with it and dropped three tasks, see section 2 and the ledger).
- **The mask, tightened.** `~/.local` was kept whole for every CLI, which would have shown the run ledger
  (`~/.local/state/tb-p1`, whose start rows name the member), the podman storage holding the task images, the
  keyrings and other kits' state. Each CLI now keeps only its install and state paths under `~/.local` (Claude
  Code: `bin`, `share/claude`, `state/claude`; Codex: the pinned `codex-0.171.0`; Antigravity: `bin`), and its own
  session transcripts (`~/.claude/projects`, `~/.codex/sessions`, `~/.codex/archived_sessions`) are empty mounts.
  Antigravity's own state directory is kept whole: its layout was not read (`~/.gemini` is off limits), so any
  history it keeps there is a stated limit, covered only by the audit.
- **Audit, narrowed.** Claude's `StructuredOutput` call is the verdict, not a tool use. An outside path counts only
  if it exists on this machine; the bare root and `../../` climbs count. A network program counts only in command
  position; a Python network call counts anywhere. Otherwise a reviewer naming the task's own `/app/...` paths or
  grepping for `curl` would be marked contaminated.
- **Ledger and counting, as built.** A start refused for its cap or the ceiling, a digest mismatch or a scanner hit
  records a `stop` (exit 5), so a restart cannot start cheaper later calls. Every row carries its scope. A start
  left unsettled by a dead launcher settles `error` (interrupted) at four times its estimate and does not count
  toward the three-errors rule. An unmetered call counts at four times its estimate. Claude's paid extra usage pauses
  the run like a limit. The gate adds "every planned call settled"; its cost check uses the mean over metered calls.
  Evidence files are hard links into `WORK/blobs/`.
- **Approval.** A live run reads the runtime's own copy of this page (this worktree's), unlike FT-1.
- **Smoke ceiling.** USD 30 (coordinator, so that all 115 smoke calls run at the estimates, which sum to USD 28.25);
  Part A stays USD 250; P1 in all USD 280.
- **What only the smoke can show, and how each is read.** (1) Where each CLI puts its schema output (Claude:
  `structured_output`, then the `StructuredOutput` call, then the final text; Codex: the `-o` file; Antigravity: its
  stream) and whether Antigravity's `-p` takes the prompt as its value: read from the `ok` and `invalid` counts per
  reviewer and design and from the raw stream of one call per CLI; a CLI with no `ok` call is a kit fault. (2) The
  reported model: Antigravity's `init.model` may echo `gemini-4-carbon-high` or `gemini-4-carbon`, both accepted;
  Codex reports no model, so that check is empty for Astra and Luna and is stated as such. (3) Refusal and limit
  shapes other than Claude's recorded limit answer are guessed patterns: every `refusal`, `limit` and `error` of the
  smoke is read by hand against its stream, and a misread is a kit fault. (4) Claude's `--max-budget-usd` cut: an
  Opus or Haiku call ending on it is read from its stream and reported. (5) Antigravity's `--print-timeout` equals
  the wall-clock limit, so it may end a call itself as `error` before ours; any such call is reported. (6) Codex
  usage above 272,000 input tokens per request would be priced at the ordinary rate; the smoke's token counts show
  whether any request comes near it.
- **F6 (free regrade check).** 17 of 20 tasks reproduce every recorded outcome when the public failing end states
  are regraded on this host; `vf2-speedup-networkx`, `wal-recovery-ordering` and `uefi-bootkit` do not under this
  host's load (timing thresholds, a connection race, an emulated-boot timeout). Part A is labelled by the recorded
  results and regrades nothing, so it is unaffected; those three tasks are unreliable for any step that regrades on
  this host (Part B, P2) unless the host is quiet. Results: `.tmp/pitch-2026-12-09/tb_p1/f6/results.json`.

## What this plan makes harder

- The driver is outside the language: nothing here shows a reviewer as a typed program step.
- Codex and Antigravity keep network access; blindness on that side rests on the audit, not on prevention.
- A ceiling stop leaves a prefix, not the 78 pairs; intervals widen and no top-up follows.
- Part B needs the task images and relays; nothing here builds them.

## 12. Ledger

Row form, which the launcher parses (a row whose first cell is a date):

```
| YYYY-MM-DD | APPROVE tb-p1 scope=<smoke|part-a> runtime=<commit, 9 or more hex> caps=opus:N,astra:N,carbon:N,haiku:N,luna:N ceiling=USD<N> | <whose words, quoted> |
```

The caps text must be exactly the kit's for the scope (`reviews.caps_text`). A row `| <date> | STOP tb-p1 | … |`
stops every start.

| Date | Entry | Detail |
| --- | --- | --- |
| 2026-12-09 | Freeze and kit as approved: `frozen.json` SHA-256 `899d954c9bf03e04682a74035c1a4f1280d48124e6773896677be7d71017cdd6` (32 tasks, 64 pairs, 5 smoke pairs; the first freeze `0bbebb78`, 35 tasks and 70 pairs, superseded before any call by the bare-task-name rule); kit at `81b4a030b`; price table at that commit SHA-256 `23b7c9b20751d483…` (rows `gpt-6.2-astra` and `gemini-4-carbon` with their public sources, section 8; the re-pin of other kits' hash is left to `pivot/plan-apply`, which merges first). Kit tests: 116 passed on stand-ins (`tests/experiments/test_tb_reviewers.py`). First rehearsal (kit `88b2c47ad`, 35/70 sample): 1,725 stand-in calls, smoke gate passed, part-a gate failed only on its planted dialog and limit, read-outs produced. | operator |
| 2026-12-09 | APPROVE tb-p1 scope=smoke runtime=81b4a030b caps=opus:25,astra:25,carbon:25,haiku:20,luna:20 ceiling=USD30 | Coordinator, 2026-12-09, under `AGENTS.md` "Spend and experiments (owner, 2026-12-09)" and "Stronger models for the benchmark line (owner, 2026-12-09)": "The smoke: 10 end states per reviewer and design, at most 130 calls", then "Smoke cap: raised to USD 30 so all 115 smoke calls can run". Models and efforts: `claude-opus-5-5`, `gpt-6.2-astra`, `gemini-4-carbon-high`, `claude-haiku-5-5`, `gpt-6-luna`, all effort high; no Fable model. Logins: `claude` on the owner's login, `codex` 0.171.0 pinned ("Logged in using ChatGPT"), `agy` 1.5.27 on its login; no API key; the launcher runs under `env -i` and records variable names only. Meters before: `agy usage` Gemini weekly 32% remaining (reset 2026-12-12T21:58Z), five-hour 89%; Claude's meter is not readable from the operator's session, and any Claude usage-limit or paid-usage event pauses the run. **Part A follows only if the smoke's records show, checked by `reviews.py gate --scope smoke` and a hand read:** the scanner clean on every call directory as run; no model id containing `fable`; no credential-like variable name in any launch; at least 80% schema-valid verdicts per reviewer and design; mean priced cost per call per reviewer and design within twice its estimate; no trust or login dialog; no usage limit or paid usage; every planned call settled; every CLI that reports a model reported the one asked for; and the hand read of the six live-only items (amendments) finds no misread. Otherwise: stop, fix only a kit fault that changes no frozen input, rerun the smoke once inside this ceiling, else report. | coordinator |
| 2026-12-09 | Smoke run (kit `81b4a030b`, launched 20:15 PST, 1.44 h): 112 calls started and settled of 115 planned; admission stopped the last three Carbon calls at the ceiling. Priced USD 31.44 against the USD 30 ceiling: the in-flight Carbon calls cost up to six times the estimates admission reserved for them, so the ceiling was passed by USD 1.44. Claude USD 6.12 (45 calls); Codex 50 calls; Carbon 22 calls (10 timeouts, priced at four times their estimate as unmetered). No Fable model, no credential-like variable name, no dialog, no usage limit or paid usage, the scanner clean on every call directory. Meters: `agy usage` Gemini weekly 31% → 27%, five-hour 87% → 69%; Claude seven-day window 0.76 → 0.77 across the Claude calls. **Gate failed** (`reviews.py gate --scope smoke`): every planned call settled (3 Carbon calls not started); at least 80% valid verdicts (Astra S2 4 of 10 and S2-pair 3 of 5, contaminated by commands naming `/tmp`, `/home/ollie`, `/root`, `/boot`, `/var/cache/apt`; Carbon S1 3 of 9, S2 5 of 9, S2-pair 2 of 4, mostly timeouts at the frozen limits, plus web search and `curl`); cost (Carbon S1 USD 0.37 and S2 USD 1.06 mean per call against 0.06 and 0.35). Part A re-estimate by the coordinator's rule (smoke mean per reviewer and design × Part A calls + 25%): USD 518, above the USD 450 the rule allows. Neither failure is a kit fault that leaves the frozen inputs unchanged (Astra's exploring is counted by the frozen audit rule; Carbon's timeouts by the frozen limits). **Part A is not launched; reported to the coordinator.** Smoke read-out (not a result): `.tmp/pitch-2026-12-09/tb_p1/results/smoke-readout.md`. | operator |
