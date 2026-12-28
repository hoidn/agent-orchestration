# Workflow Monitoring

This guide covers watching a run while it runs (the console, `report`, a
call's readable stream and the dashboard) and `orchestrator monitor`, which
watches one or more configured workspaces and sends
headless email notifications when workflow runs suspend for host input, complete, fail, crash, or stall.
The monitor is an external observer: it does not mutate run state, resume workflows, kill
processes, or depend on workflow-authored finalization steps. To stop a run
and continue it, see the lifecycle guide's
[Interrupt a run](runtime_execution_lifecycle.md#interrupt-a-run).

## Watch A Running Run

The [readers](../specs/cli.md#evaluated-readers) inspect the run journal.
Use the [navigator](#launch-and-rejoin-a-workflow) to follow one
attempt or the [live commands](#answer-a-live-question) to answer a
managed question from a second terminal.
For ordinary calls the available controls depend on the launch mode.
They include `orchestrator message`, the dashboard under `--write` and
the browser terminal. For [text delivery](lisp_workflow_drafting_guide.md#plain-text-and-checked-results),
input stays closed. Before launching, [check provider access](../specs/providers.md#provider-access-decision)
and [review workspace trust](../specs/security.md#provider-access-threat-model).

- **The console.** `run` and `resume` stream each provider call's output to
  the terminal by default (`--quiet` turns it off; `--stream-output` is
  accepted and changes nothing). Inside a parallel map each line starts with
  the item's label, `r[1] | `. On stderr, a `start` and a `commit` line per
  step, and last `ended <outcome> <elapsed> <run root>`.
- **`report`.** `orchestrator report` (the latest run; `--run-id` picks
  another) labels each step by its place in the program and what it calls,
  and prints its canonical identity, the text `invalidate` takes, in the
  step's details, with its usage and a `model` line once it has run
  ([tokens and cost](#tokens-and-cost-of-a-run)). Its `## In Flight` section
  lists every running step with its elapsed time, its attempt, how long ago
  its attempt last wrote output (`last output 12s ago`, or `no output yet`)
  and the path of its readable stream. The dashboard's step card shows the
  same last-output text beside the attempt.
- **A call's readable stream.** Follow one call with `tail -f` on the path
  `report` prints. A call of a built-in `claude*`, `codex*` or `agy`
  template (launched through its metered command by default), an agent turn
  and a `:delivery :two-turn` call write `activity.txt`: the assistant's text
  and one line per tool call, `→ <tool> <summary>` (the summary at most 80
  characters, ending in `…` when cut, with your home directory written `~`),
  nothing more when the call succeeds, `✗ <tool> failed` when it fails, and one
  `Provider error: <message>` line when the CLI reports a failure only in its
  stream. For an ordinary checked call with unmetered CLI output, bind `<name>_plain`
  (`{"providers.review": "claude_plain"}`): its plain-text `stdout.txt` is the
  stream, with no `activity.txt` and no usage, and `claude -p` prints nothing
  until it ends. A command's stream is its `stdout.txt`. `stdout.txt` and
  `stderr.txt` exist from launch and grow; a file's existence does not mean the attempt ended. The stream is
  unmasked provider output: a tool summary can carry a secret the call was
  given.
- **The dashboard.** `orchestrator dashboard --workspace "$(pwd)"` prints the
  address it listens on (by default `http://127.0.0.1:8765/runs`; `--host` and
  `--port` change it) and serves a
  run list, one row per run (status, workflow, `Now` with the running steps'
  labels, `Failed at` or `Result`, step counts, elapsed time; filter links by
  status), and a run page: a summary bar (its steps figure counts the steps
  that are not invalidated, `3 of 3 done · 2 invalidated` after an
  `invalidate` and a `resume`), the steps (a parallel map folded
  into one card; an invalidated step keeps its identity as its label, as in
  `report`), the `report` and `resume` commands, and the selected
  step's panel (by default the step in flight, else the last failed step,
  else the last step that is not invalidated) with six tabs: Activity (the last 60 lines of its readable
  stream), Prompt, Result, Errors (its error and the last 60 lines of its
  `stderr.txt`), Chat and Source. The pages of a running run reload every 5 seconds.
  To see which form of your workflow ran a step, select the step and open
  Source. The tab shows the `.orc` file that holds the step's form, coloured,
  scrolled to that form and marked in blue (its line numbers with a bar). It
  reads the file from disk as it is now, and only a file inside the workspace
  or the packaged standard library; the dashboard serves no script, so every
  move in the code is a page load.
  On a wide window the page then fits the screen: the summary and tabs stay
  put, and the step list and the code scroll on their own. Previous and Next
  above the code walk the steps in the list's order without leaving the
  tab. A wrapped line's extra rows are indented and ticked in the gutter.
  The other forms that start a step are marked too: grey when their latest
  step completed, light red when it failed, light blue while it runs, and
  dotted underlined when no step has reached them yet. Click a form's head to
  select its latest step; click steps in the list to walk through the code;
  hover a step or a form to see the other. In a run resumed with accepted
  changes, each step is shown in the program that ran it. A line above the
  code says when the entry file changed after the run (the code is then
  shown unmarked), when a file is shown as it is now because the run
  recorded no checksum for it (an imported file, or any file for a step of
  an accepted change), or why a file is not shown (missing, too large, or
  outside the workspace and the standard library). The step's files, inputs
  and outputs are on the other tabs.
  For a managed step, the Chat tab offers a
  [join command](#launch-and-rejoin-a-workflow) when the exact turn can
  be selected. Use that command in your terminal to inspect the turn or
  see which actions are available. The dashboard cannot type into it.
  For ordinary calls, the Chat tab lists received messages, their status
  and any reason messaging is unavailable. The
  [message form](#send-from-the-dashboard) requires `--write`.
  Copy the command for the selected step into your terminal. Use `tail -f`
  for a live stream, `orchestrator message` for an open call or a
  read-only `tmux attach` for a live phased call. After a plain call ends,
  a recorded session ID can offer `claude --resume <id> --fork-session`,
  `codex fork <id>` or `agy --conversation <id>`. The last of these
  appends to the call's own conversation.
  An agent turn has no continue command.
  [CLI readers](../specs/cli.md#evaluated-readers) lists the reasons and the
  exact commands.
- **Send a message to an ordinary call.** An eligible checked one-turn call of
  `claude_unrestricted_workspace`, `agy` or `pi` keeps its input open while it works
  (the default of `run` and `resume`; `--no-chat` launches it closed); so
  does a fresh headless `:delivery :two-turn` task on these bindings, until its
  contract turn starts. Headless `pi_metered` and `pi_plain` tasks keep input
  closed. Under explicit `--chat`, type directly into the
  [terminal](#type-into-a-live-call) of an interactive task turn.
  [Native slash commands](lisp_workflow_drafting_guide.md#native-provider-commands)
  always run with closed input. Restarting with `--chat` cannot open a command
  for messages or terminal attachment. In `report --format json`, look for
  `call.slash_command` on the step to distinguish a native command from a
  quoted prompt that starts with `/`.
  To message an open input from a second terminal in the workspace:

  ```sh
  orchestrator message RUN_ID "stop after the first file"
  ```

  It sends the text to the only call that accepts messages (name one with
  `--step <identity>` when several do), waits up to 10 seconds, and prints
  `message 0001 to <identity> (attempt 1): offered` once the run has written
  it to the call's input; `offered` says nothing about whether the model read
  it. It exits 0 only for `offered`. The message shows in the call's readable
  stream as `Operator (<your login>): stop after the first file` (`--by NAME`
  sets the name), followed by the reply. A message that arrives while a
  Claude turn runs joins that turn; one sent to `agy` runs as a turn of its
  own after the running one, which can rewrite the result. The call still ends
  when its last turn ends and must still write its result. `report` adds `operator messages: 1 offered, 0
  offer_failed (attempt 1)` to the step's details. A message to a call that
  has stopped is refused (`call_not_running`, `input_closed`); a killed run's
  unanswered message reads `offer_failed (call_ended)`, and `resume` runs the
  call again without it. [CLI](../specs/cli.md) lists every refusal.
- <a id="send-from-the-dashboard"></a>**Send it from the dashboard.**
  `orchestrator dashboard --workspace "$(pwd)" --write` prints, under its
  address, `Dashboard user: orc` and `Dashboard secret: <secret>`, new at
  every launch; the browser asks for them on the first page. It serves only on
  a loopback address (`--host 0.0.0.0` exits 2); from another machine, forward
  the same port over SSH (`ssh -L 8765:127.0.0.1:8765 host`), since the
  dashboard checks that the browser names its own port. The Chat tab of a call
  that accepts messages then has a text box and a Send button in place of the
  `orchestrator message` line, and shows the call's messages with their states
  and its stream (newest line at the bottom) in a frame that updates every 3
  seconds while the call runs; the page itself does not reload, so text typed
  in the box is kept. Send writes the message as `orchestrator message` does
  (`via: dashboard`, your login as the sender) and returns to the tab; the
  message, its state, the `Operator (...)` entry and the reply appear in the
  frame. When the call ends the frame says so, with a link that reloads the
  tab. Because the page does not reload, its header (status, elapsed time,
  steps done, usage), the step list and the state line stay as they were when
  it was loaded: reload the tab to refresh them. A message for a call that has
  ended, or whose input has closed, is not written, and the tab says why in
  one line at its top. The form sends to the attempt the page showed:
  after the call is retried, reload the tab before sending. Without `--write`
  the dashboard is read-only and unchanged.
- **The browser terminal.** With `ttyd` and tmux installed,
  `orchestrator dashboard --workspace "$(pwd)" --terminal` also starts
  `ttyd` on loopback and prints, under its address, the terminal's address,
  the user `orc` and a password that is new at every launch. Use it only on
  a machine nobody else uses: other accounts can read the password in the
  process list. The Chat tab of an ended call with a continue command then
  has a link above the command; it opens a new browser tab, which asks for
  the user and password once: sign in as `orc` with the password the
  dashboard printed when it started (the tab says so and never shows the
  password). A call whose launch directory is missing, not a directory, or reached through a
  symlink, gets no link; the tab says why and keeps the command. If no session is open for the call, the
  terminal shows the command, its directory and what it does (a new fork of
  the conversation; for `agy`, the call's own conversation, appended to) and
  starts it only after `y` and Enter. The conversation runs in a tmux session
  on the server `orc-chat`, named on the tab. To leave, close the browser tab
  or press Ctrl-b d: the session keeps running and the link opens it again.
  Quitting the CLI ends the session, and the link then asks again before it
  starts a new one. A CLI that exits with an error (or cannot be started:
  status 127) keeps its last screen and the line `[exited with status N;
  press Enter to close]`; the link reopens that screen and starts nothing,
  and Enter ends the session. List the
  sessions with `tmux -L orc-chat ls`, open one in your own terminal with
  `tmux -L orc-chat attach -t =<name>`, end one with
  `tmux -L orc-chat kill-session -t =<name>` and all with
  `tmux -L orc-chat kill-server`; the dashboard prints
  these when it stops on Ctrl-C, and its sessions outlive it. A link with a changed
  value shows one refusal line, `orc-chat: refused: <code>`. The Chat tab of
  a live call whose task turn runs in its CLI's own terminal also has a link
  while it shows the attach commands: it opens that terminal at once, with no
  question, to type into, and the call waits while the browser tab is open
  ([Type into a live call](#type-into-a-live-call)).

From a stand-in run of a parallel map over two calls bound to the built-in
names, `{"providers.claude": "claude_unrestricted_workspace", "providers.agy": "agy"}`
(the kit in `tests/stand_in_kit.py`, on a closed `PATH`), `report` while both
calls run:

```text
## In Flight
- 1. reports — r[0] reviews/item0 — claude_unrestricted_workspace · stand-in · low: 2s so far, attempt 1, last output 2s ago, stream `<workspace>/.orchestrate/runs/<run id>/effects/9949…/attempt-1/activity.txt`
- 2. reports — r[1] reviews/item1 — agy · stand-in · low: 2s so far, attempt 1, last output 2s ago, stream `<workspace>/.orchestrate/runs/<run id>/effects/ef38…/attempt-1/activity.txt`
```

The second call's `activity.txt`, and the same lines on the console:

```text
→ write_file /work/ws/note.txt
→ run_command cat note.txt
```

```text
r[1] | → write_file /work/ws/note.txt
r[1] | → run_command cat note.txt
```

When it has finished, the same step's details in `report` (the stand-in's
captured stream names the model that answered; the price table has no rates
for it, so the cost is unknown and the figure a lower bound):

```text
- usage: `≥ input 16278, output 1860, cache_read 18328, cache_write 0; cost_usd unknown; attempts 1`
- model: `gemini-3.8-flash-high (requested stand-in)`
```

For a [text result](lisp_workflow_drafting_guide.md#plain-text-and-checked-results),
look for the committed string in the report. The attempt can finish without
`result.json`. Replay uses the inline value and dispatches no new call for
that commit. Display views escape untrusted control sequences. Logs,
activity and exchanges can contain sensitive data. Treat them as evidence
and keep the run private. Text delivery uses closed input.

The last-output time is the newest modification time of the attempt's
non-empty `stdout.txt`, `stderr.txt` and `result.json`. The unmetered CLI
template `claude_plain` prints nothing until it ends, so it reads
`no output yet` while it runs; a call of a built-in name streams events and
its time moves while it works. The task turn of an interactive call
(`run --chat`) runs in its CLI's own terminal and writes nothing to
`stdout.txt` or `stderr.txt`, so it reads `no output yet` and `monitor`
never reports it stalled; a hung terminal turn is bounded only by the
call's `:timeout-sec`, when it has one. `monitor` uses the same time to report a
stall ([Event meanings](#event-meanings)). Rules: [CLI readers](../specs/cli.md#evaluated-readers),
[report markdown](../specs/observability.md#report-markdown),
[attempt directories](../specs/state.md#attempt-directories) and the
[display contract](../specs/observability.md).

## Launch and rejoin a workflow

Use `--join` to open ORC's navigator and follow the lead or switch
between attempts. It shows the selected exchange and sends input through
the workflow writer. Direct access to a managed provider's terminal is
unavailable. For an eligible ordinary two-turn task, use
[`--chat`](#type-into-a-live-call) to work in its native terminal.

This example assumes a 2.41 `main.orc`, `inputs.json` and any required
manifests in the workspace. It keeps state in a directory with a space
in its name.

```bash
python -m orchestrator run main.orc --input-file inputs.json --state-dir 'saved runs' --join
```

Run from the launch workspace, with both input and output connected
to a terminal. The executor runs in its own OS session and writes to
two private log files. Save the printed rejoin command and log paths.
Treat them as sensitive. Use the default chat setting. Check a
workflow with `--dry-run` in a separate command. Neither an explicit
chat flag nor a dry run can be combined with `--join`.
If you press Ctrl-C during startup, wait for the rejoin command and log
paths or the launch error. The launcher detaches after publication.

If the entry has exactly one outer lead, the navigator follows that
lead when its first program turn starts. A lead that only answers
questions leaves the index open. See the
[workflow example](lisp_workflow_drafting_guide.md#176-open-the-leads-conversation-at-launch).
You can also join an ordinary batch run later.

| What you want to do | What to type in the navigator |
| --- | --- |
| Choose a call | Use `list` and `select N` with the displayed number. Check the branch, iteration and attempt. Manual selection ends automatic following. |
| Read one turn | Use `activity` while it runs or `exchange` to open a recorded exchange. Check the displayed status and omissions. A later turn never substitutes for this one. |
| Answer a question | On the selected turn, `answer 2 1` picks option 1 for request 2 with one question. Give one choice per question. Quote free text such as `answer 2 '=Keep both examples'` only where allowed. |
| Steer the selected worker | Wait for `steer TEXT` on that turn. For example, `steer Check the rollback example`. A retry has a new selection. |
| Ask the lead | Wait for the idle lead to show a predecessor and `converse TEXT`. For example, `converse Which checks remain?` adds a metered turn. Earlier results stay fixed. |
| Explore a completed Pi turn | If the selected attempt offers `fork`, [check the context and cost](#ask-a-separate-question-after-completion) before confirming. |
| Edit a future step | On a run launched with `--editable`, [open the expression list](#edit-a-future-expression). |
| Leave | Use `quit`, Ctrl-D or Ctrl-C. Closing the terminal also leaves the executor running. |

Help lists possible commands. Check the current selection for what
you can send. The run can advance as you type. If the writer refuses
a stale action, use `refresh` and inspect the target again. If delivery
is unknown, check the report before taking further action. The
[dashboard](#watch-a-running-run) shows a read-only view and a
command for opening the selected occurrence.

After `converse`, keep the lead selected to see the operator turn and
its recorded exchange or failure. Treat the reply as sensitive. A
conversation adds context to the lead. To direct a worker, select the
worker and use `steer`. If the scope closes or the predecessor advances
before dispatch, the writer can report that the queued conversation
expired.

At 2.41 a queued `converse` submission belongs to the writer generation
that accepted it. The reservation binds `writer_generation` with the scope,
predecessor, nonce and prompt. The navigator can reconcile that submission
after the writer exits. A later writer's matching text and ID cannot
confirm delivery. On restart, refresh and inspect the recorded turn before
taking further action. Replay retains settled exchanges without sending the
message again. A 2.40 history keeps the original three-field payload.
See [the journal rules](../specs/state.md#live-interaction-journal-target-240).

To return, paste the printed command into a terminal or substitute
your run ID and runs directory here.

```bash
python -m orchestrator join RUN --state-dir 'saved runs'
python -m orchestrator report --run-id RUN --runs-root 'saved runs' --format json
```

After detaching, check the report for the outcome. The launcher returns
the workflow's exit status when you stay attached until completion.
See the [CLI contract](../specs/cli.md#launching-and-joining-a-run).

### Ask a separate question after completion

Join the finished run and select a tool-free Pi Agent turn, for example
one in a named parallel branch. Read its `exchange`. Only a verified
final turn of that session can offer `fork`. A later turn or a changed
session file removes the offer. You can still inspect earlier exchanges.
The scoped Pi lead and Codex worker in the
[launch example](lisp_workflow_drafting_guide.md#176-open-the-leads-conversation-at-launch)
do not offer forks.

Type `fork` to see the model and effort. **Confirmation shares the full
conversation with the provider and authorizes separate usage outside
the workflow budget.** Enter `decline` to stay in the navigator. Enter
`confirm` to open a temporary copy. At `fork>` ask one question, such
as `Which assumptions would change your conclusion?` The terminal
shows the verified reply and separate usage. The copy is discarded.
The original result, session and run totals stay fixed. If the terminal
reports an incomplete fork, check the provider's usage before trying
again. See the [provider limits](../specs/providers.md#exploratory-pi-forks).

## Edit a future expression

Start with the Pi lead and Codex worker in
[Open the lead’s conversation at launch](lisp_workflow_drafting_guide.md#176-open-the-leads-conversation-at-launch).
Use that example’s `joined.orc` and `providers.json`. On a trusted host,
choose your editor and check the run first. The last command opens the
navigator and uses your provider accounts.

```bash
export VISUAL='nvim -u NONE -i NONE -n'
python -m orchestrator run joined.orc --source-root . --max-retries 0 --editable --dry-run
python -m orchestrator run joined.orc --source-root . --max-retries 0 --editable --join
```

`--editable` saves the workflow sources with the run. It works independently
of `--join`, so you can also [join later](#launch-and-rejoin-a-workflow).
Keep the run directory private. It contains the source text, including
comments. Even a serial workflow with no managed agents uses the
[Linux owner socket](../specs/security.md#private-expression-preview).
Use an account whose other processes you trust. The navigator needs an
active writer with operator input enabled. `--no-chat` disables edits.

1. While the lead is still choosing a topic, enter `expressions` and
   locate the quoted template in `draft`. Enter `select N` with its displayed
   number. Check the file, enclosing definition and every use. Selecting a
   shared definition changes it for all callers.
2. Enter `edit`. ORC opens a temporary copy of just the selected expression
   in `$VISUAL`, then `$EDITOR` if unset, with `vi` as the fallback. Use a
   temporary directory outside the workspace and the run. Replace the
   whole token with `"Write two sentences about {brief}."`, keeping the
   quotes and the fill. Save and exit.
3. Inspect the private preview. ORC recompiles the pinned sources with
   that single replacement. The workflow keeps running. If the edit
   leaves the checked program unchanged, `export` displays a source diff.
   No provider runs to prepare a preview.
4. For a change to the checked program, enter `propose` to ask the writer
   to hold the next step. The current call or group finishes first,
   including its retries and reviews. A wait can take time. Use `list`
   to answer an outstanding question. New conversations with the lead
   pause while the proposal is pending.
5. Check the final preview when it appears. Review the changed expression,
   retained calls, affected uses, future work, permissions and known costs.
   The final preview expires after 60 seconds. Use `cancel` to keep the
   current program. Disconnecting before confirmation releases the hold.
6. To apply the change, enter the complete `confirm edit-…` command
   displayed with the final preview. The writer checks the program,
   environment and execution history again before it accepts the change.
   On success, check the retained count and the new source and program
   identifiers. Select the worker or lead again before sending input.

If the connection drops after confirmation, rejoin and inspect the run.
If the writer stopped, use the run ID to
[resume the same run](runtime_execution_lifecycle.md#resume).
The last complete change in its history determines which version runs.
Your checkout stays unchanged. Keep a separate copy of any change you
also want for future runs.

The worker may start before you finish. Once it has started, use
[steering](#answer-a-live-question) when offered. A completed call keeps
its original result. For a different result start a separate run.
Use `list` to return to the execution history.

## Inspect a readiness check

For a workflow using [`when-ready`](lisp_workflow_drafting_guide.md#177-wait-for-evidence-before-starting-work),
run `python -m orchestrator report --run-id RUN --format json` from
its workspace. Use your run ID and add `--runs-root DIR` for custom state.
Read `run.waits`. Match the activation and condition before interpreting
the one-based check number and remaining budget.

| Last decision | What it means |
| --- | --- |
| `null` | No decision has settled yet. |
| `missing` | One or more files were absent. No turn was sent for this check. |
| `false` | The reviewer held the body. With checks remaining the writer captures fresh evidence after the interval. |
| `true` | The body may run. Check the workflow result separately to see whether the body succeeded. |

`deadline_ms` uses elapsed time since boot, including suspend. It is
not a calendar timestamp. The report omits snapshot bytes. A restart
reuses a captured check and its decision. A pending wait needs the
same clock epoch. Use [ordinary recovery](runtime_execution_lifecycle.md)
after interruption. See [report fields](../specs/observability.md#readiness-checks-target-240).

## Inspect periodic reviews

Run `python -m orchestrator report --run-id RUN --format json` from the
workspace. For [periodic work](lisp_workflow_drafting_guide.md#178-review-a-named-branch-at-intervals), match
`run.timers` by activation and source. The list of visits can be empty.
A closed timer with remaining budget often means the source finished
before another review could start.

A [separate skill checker](lisp_workflow_drafting_guide.md#179-let-a-reviewer-choose-a-skill-argument)
returns its text with `COMPLETED`. The timer shows the outcome name.
In the example the join returns the visits, so after success read
`run.workflow_outputs.visits` and look for `outcome.text`. To check a
delivery to the worker, look for a steering outcome.

Each visit records its scheduled slot and its ordinal among starts.
Gaps between slots are expected when the reviewer is busy or unavailable.
An outcome of `null` means settlement is pending. `COMPLETED` records
a separate review. `ACKNOWLEDGED` means the provider accepted a steer.
Neither indicates that the draft is correct. `EXPIRED` means the
selected attempt was no longer eligible. For `CANCELLED` or `FAILED`,
inspect the source and the visit separately. If delivery is uncertain,
resolve the interrupted run before sending anything else.

## Answer a live question

For a [managed workflow](lisp_workflow_drafting_guide.md#175-questions-and-steering)
use a second terminal in the launch workspace on the same trusted Linux
host, as the run owner. Launch with the default chat setting. The
`--no-chat` flag disables human input and `--chat` is incompatible with
managed turns. The writer must still be running. Run IDs come from the
launch output.

```bash
python -m orchestrator report --run-id RUN --format json
```

For a custom runs directory pass `--runs-root DIR` to `report` and
`--state-dir DIR` to `live` and `resume`. Use the same workspace for each.

Read `run.live.requests`. Match its `target` to a `run.live.turns` key
and check the branch, attempt, route and deadline. Use the current
request's `key` if `actions` includes `answer`. A question ID such as
`pick` can occur in several requests. Reply to every question exactly
once. Copy option IDs literally from JSON unless free text is allowed.
An ID or option shown as `null` was withheld. Never submit it as an
answer. For a single question named `pick` with an option named `no`,
replace `RUN` and `KEY` with the run ID and request key.

```bash
printf '%s\n' '{"variant":"Answer","answers":[{"id":"pick","value":"no"}]}' |
  python -m orchestrator live answer RUN KEY --stdin
```

The first accepted answer wins. Exit status 0 means the writer accepted
the command. A fresh report shows `acknowledged` on a request or steer
when the adapter confirms delivery. The lead can win while you type.
On a handoff, a retry or a writer restart, refresh the report and check
the destination again. Never repeat a command when delivery is unknown.

Automatic retries are off by default. Even with `--max-retries`, ORC
will not automatically repeat a managed attempt after an acknowledged
human answer or steer. A reply from an enclosing lead does not by itself
block retry. If the worker fails, check its status and the
[retry rules](../specs/providers.md#retry-inside-a-run). A retry starts
a fresh turn. Prior answers and late reviews stay with the original
attempt.

For a suggestion to the current call, copy the key from an eligible
`run.live.turns` entry. For a separate conversation after the lead's
first ordinary turn, use the key of an idle lead in `run.live.scopes`.
Each conversation turn uses the provider account. These are separate
actions and have different keys.

```bash
printf '%s' 'Keep the draft under one page.' |
  python -m orchestrator live steer RUN TURN_KEY --stdin
printf '%s' 'Which parts of the draft still need review?' |
  python -m orchestrator live converse RUN SCOPE_KEY --stdin
```

When an action is unavailable, check `write_exclusion` and
`run.live.recovery`. If the writer exits, inspect the report, then use
`python -m orchestrator resume RUN` when recovery is available.
If a delivery cannot be established, a dependent step cannot run.
Review prior effects before starting a fresh run. A message, dashboard
chat or browser terminal cannot answer a managed question. Use
[durable host input](lisp_workflow_drafting_guide.md#durable-host-input)
for workflow pauses and keep permission decisions with a human.

## Type Into A Live Call

For managed turns, use [the live controls](#answer-a-live-question).
The terminal instructions below apply to ordinary two-turn tasks.
For a one-turn call with open input, [send a message](#watch-a-running-run).

Pi's TUI task uses a pinned native session and the bundled lifecycle extension.
Detach writable clients to release the task; switching sessions or navigating its
tree fails the call. Completion requires explicit settlement and a closed native
head. Its usage is an incomplete lower bound, and a capped run uses headless
transport. These paths are checked with stand-ins and real tmux, not a live model
or a person's browser session. [Pi contract](../specs/providers.md#pi-transport-and-sessions).

In a run started with `run --chat` (or continued with `resume --chat`), the flag
given explicitly, a `:delivery :two-turn` call bound to
`claude_unrestricted_workspace`, `codex_unrestricted_workspace`,
`codex_gpt55_unrestricted_workspace`, `agy` or `pi` (including its twins) runs its task in its CLI's own
terminal (Claude Code's, Codex's, Antigravity's or Pi's), in a tmux server of its
own. The rules are the
[providers contract](../specs/providers.md#interactive-task-turns-run---chat)'s;
this section is how to use it.

You need `tmux` on `PATH`, the CLI installed and signed in, a run without
`--max-cost-usd`, and for `agy` or Pi a `:timeout-sec` on the call.

**What an `agy` call trusts.** The runtime trusts each `agy` call's launch
directory (its `:workspace`, else the workspace root) for that `agy` session,
so `agy` asks no trust question there and nothing is written to your `agy`
settings. Trust also makes `agy` run that directory's `.agents/hooks.json`,
shell commands it starts on its own events whatever the model does, and load
its project agents, with no question asked. Do not point an `agy` call under
`--chat` (or an `agy` `:fork-session` call, whose fork step trusts the same
way) at a repository from elsewhere whose `.agents/` you have not read
([security](../specs/security.md)).

A call with one provider bound in `providers.json` beside the source:

```lisp
(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule review) (export run)
  (defrecord Review (findings List[String]))
  (defprompt review-repo (:fills (task :text)) -> Review
    "Review this repository for the task. Change no files.\n\nTask: {task}")
  (defworkflow run ((task String)) -> Review
    (provider-result providers.review :model "claude-sonnet-5-5" :effort "low"
      :delivery :two-turn :timeout-sec 1800
      :prompt (review-repo :task task))))
```

```sh
echo '{"providers.review": "claude_unrestricted_workspace"}' > providers.json
orchestrator run review.orc --input task="Find dead code in src/." --dry-run
orchestrator run review.orc --chat --input task="Find dead code in src/."
```

For another CLI, change the binding to `codex_unrestricted_workspace`,
`agy` or `pi` and set `:model` to a model that CLI serves. See the
[Pi example](lisp_workflow_drafting_guide.md#two-turn-contract-delivery).
As the call starts, the
console prints one line for it, with the command that attaches to type (inside
a parallel map the line starts with the item's label, such as `r[0] | `):

```text
two-turn task turn: interactive [interactive] attach: tmux -S /tmp/orc-peer-<token>/tmux.sock attach -t orc-peer-<token>:provider-interactive
```

Paste that command into a second terminal to type into the agent's own
terminal; add `-r` after `attach` to watch only. The run goes on by itself
when nobody attaches. A run that stops is continued with `resume --chat
RUN_ID`: the `resume` line the runtime prints carries no flag, and without
`--chat` the call runs its task launch instead
([CLI](../specs/cli.md)).

Every other two-turn call prints the same kind of line with `open input` or
`headless` and a reason code (`interactive_capped_run` under
`--max-cost-usd`, `interactive_tmux_unavailable` without `tmux` on `PATH`,
`interactive_task_too_long`, `interactive_task_one_word` for a task of a
single word, `interactive_no_timeout` for an `agy` or Pi call without a
`:timeout-sec`). Use [`orchestrator message`](#watch-a-running-run) when
the fallback says `open input`.
Plain calls, agent turns and phased calls never get one. The Chat tab and
`report`'s `## In Flight` show the commands too, the read-only one first:

- **Watch** with `tmux -S <socket> attach -r -t <session>:provider-interactive`.
  Nothing you press reaches the agent.
- **Type** with the same command without `-r`. A line you submit while the
  agent works joins its running turn; one submitted after the turn has ended
  starts a further turn. While you are attached this way the call waits for
  you, even when the agent has stopped: the terminal shows a notice and
  `activity.txt` a line, and the Chat tab's state reads `held`. In a Claude,
  Codex or Pi call each line you submit also shows in `activity.txt` as
  `Operator (terminal): <text>` within about half a second of the CLI
  storing it (a line stored in the last moment before the terminal closes
  is counted but not shown); an `agy` call shows only the count afterwards.
- **Leave** with Ctrl-b d (or close the terminal). Once nobody is attached to
  type and the agent has stopped, with no background work of its own still
  running, the call closes the terminal a few seconds later and sends the
  output contract in a headless turn of the same session. Those seconds
  start again at every detach, so a line you submit just before you detach
  is still answered.
- **In the browser.** Under `dashboard --terminal`, the Chat tab of such a
  call has a link above these commands. It opens the same terminal in a new
  browser tab, at once and with no question, to type into: it is the type
  command, run for you. While that tab is open the call waits, even after
  the agent has stopped. Leave by closing the tab, or with Ctrl-b d; ending
  the dashboard leaves it too. Quitting the CLI there fails the call, as it
  does in your own terminal. Once the turn has ended the same link is
  refused (`no_terminal`), and once the call has ended it opens its continued
  conversation, as for any ended call.

What typing does to the result: the call still commits only the typed result
the contract asks for, validated as always, so a steered result commits like
any other. Text left in the input box when the terminal closes is lost, and
nobody can type into the contract turn. Quitting the CLI (`/exit`, Ctrl-C
twice) before the turn has ended fails the attempt
(`interactive_client_exited`); `/clear` or `/resume` in Claude, or `/new`
followed by a line, a resumed or a forked session in Codex, or `/fork` or
`/resume` in `agy` (also when you return to the first conversation), moves it
to another session and fails it once you detach
(`interactive_session_switched`). The
runtime itself never types into the terminal: your own settings decide what
keys do there. In the first live check, the owner's vi-mode keys took a typed
line as editor commands, so nothing was submitted; a runtime typing the
contract would meet the same.

Before you rely on it:

- Any of your Claude Code sessions on this machine can send a Claude call's
  agent a message, as it can any Claude session of yours, and the agent runs with
  permission checks bypassed: such a message can make it do anything a line
  typed here can. `interactive-turn.json` counts those that reached the task
  turn (`peer`).

- A call started in a git repository Claude has never opened shows its
  folder-trust question first, and Codex may show a trust or sign-in screen.
  If nobody answers it within 60 seconds, the call falls back to its task
  launch, and the console prints a second line,
  `open input [interactive_task_not_taken]` (Claude) or
  `headless [interactive_task_not_taken]` (Codex). To answer it yourself,
  attach with the type command of the call's first line (without `-r`)
  within those 60 seconds: while you are attached the 60 seconds do not run
  out, and once you detach they start again, so detach after answering. The
  call's `:timeout-sec` still bounds the wait; a call without one waits as
  long as you stay attached. A new directory outside git, or a new
  subdirectory of a trusted repository, shows none. This hold before the
  task is taken is covered by stand-in tests only.
- The attempt's usage is incomplete (the terminal turn has no stream):
  `report` prints its tokens with `≥` and its cost as unknown, and the run can
  no longer be resumed with `--max-cost-usd`.
- Ctrl-C of the run closes the terminal and its server. After `kill -9` of the
  run they keep running, and `resume` refuses with the command that attaches
  and `tmux -S <socket> kill-server`; run that, then `resume`.
- Afterwards the attempt keeps `session.jsonl`, a copy of the conversation
  (unmasked provider output; for Codex the main thread's rollout, without its
  sub-agents'), and `interactive-turn.json`, which says how the turn ended and
  how many lines were typed; `report` prints
  `typed in the terminal: N (attempt K)` when N is above 0.

What differs in a Codex call:

- The call waits for sub-agents the agent started and for the turns a goal
  starts, but it neither waits for nor ends a shell command the agent left
  running in the background: Codex runs the agent's commands outside its
  terminal's session. In two live checks a command started with `&` was never
  seen running after the tool call that started it, and the file it was to
  write never appeared, so it appears to end with its tool call (inferred).
  Do not rely on a background command outliving its tool call: a task that
  needs the command's result should tell the agent to wait for it. A command
  still running after a turn you interrupted started no turn while it
  was watched and was gone with the client at the hang-up.
- The Chat tab's continue command of the ended call is `codex fork <id>` in
  the launch directory. A Codex call whose client did not take the task shows
  its template's reason (`no_open_input`), not `interactive`.
- No other session messages the agent through a registry, so the record's
  `peer` is 0; a process of yours that knows the session's id can still queue
  a message for it with `codex queue`.
- Esc ends the running turn (`turn_aborted`), and the call goes on once nobody
  is attached to type, as after any end. Lines typed during and after a turn,
  the typed count and the hold were checked against the real CLI. What only
  stand-in tests cover so far: sub-agents, a goal's turns, `codex queue` and a
  `CODEX_HOME` store ([capability matrix](capability_status_matrix.md)).

What differs in an `agy` call:

- It gets a terminal only with a `:timeout-sec`, in any directory: the
  runtime trusts the call's launch directory for that `agy` session only
  (`--settings '{"trustedWorkspaces": [...]}'`; what that trusts is
  [above](#type-into-a-live-call)). If a release shows the question all the
  same, the runtime never answers it: the call falls back at once, attached
  or not, with a second line `open input [interactive_task_not_taken]` that
  names the directory and says to open `agy` there once and answer it, which
  trusts the directory in your `agy` settings for good. A screen the runtime
  does not recognise waits while you are attached, like any other; answering
  a trust question there writes the same lasting entry. A status still asking
  for a sign-in after 60 seconds (with nobody attached) makes the line say
  so: sign in with `agy` in a terminal, then resume.
- The call goes on once the CLI reports in its terminal that it is done, the
  conversation shows the turn's reply, and nobody is attached to type. It
  waits for background commands, subagents and timers the agent set: a long
  or recurring timer holds it until its timeout. It does not wait for a
  daemon (a command that never ends); in the live check the daemon ended
  with the terminal, so do not rely on one for the contract turn. The CLI
  moves a foreground command that runs longer than about 3 seconds to the
  background, and its end starts a turn the call waits for.
- A line you submit while the agent works runs as a turn of its own after
  the current one. A key you type at the prompt after the turn has ended,
  without submitting it, does not hold the call once you detach; a submitted
  line does, until its turn ends.
- Esc stops the running turn, but such a turn never reports done: the call
  stays open until a line you submit has had its turn, or until its timeout.
  After an Esc, submit a line (for example, that the agent should finish) if
  the call is to go on.
- A question the agent asks holds the call until you answer it in the
  terminal, or until its timeout.
- When the end rule stalls, the console and `activity.txt` get one line, once,
  naming the cause: `interactive_status_unseen` (no status from the CLI 30
  seconds after it took the task), `interactive_status_unpiped` (the status
  is no longer read), `interactive_status_blocked` (the CLI has waited 30
  seconds on a question, which the line says to answer in the terminal, or on
  a sign-in), `interactive_status_unknown` (a state the runtime does not know)
  and `interactive_status_held` (the CLI reports done, but the conversation or
  its index has not followed for 30 seconds). Each names the `agy` version and
  the last one checked. The call still waits for its timeout.
- The attempt also keeps `interactive-status.jsonl`, the statuses the CLI
  reported, and the conversation stays in your `agy` store, as a headless
  call's does (`agy conversations clean <id>` removes it).
- The session-only trust ran live on `agy` 1.5.23, through `run --chat` and
  through the `:fork-session` step: no question in a directory never trusted,
  and your `agy` settings unchanged.
- What only stand-in tests cover so far: a workspace with
  `.agents/hooks.json`, a trust question shown all the same,
  a hold before the task is taken, the sign-in case, the stalled-rule lines, a compacted
  conversation, signals and `resume` beside a terminal a killed run left, and
  `/fork` ([capability matrix](capability_status_matrix.md)).

## Monitoring And Recovery Tools

`orchestrator monitor` is read-only observation. The
[generic run watchdog](../workflows/library/generic_run_watchdog/watchdog.orc)
is a retired launch surface kept as historical source; it does not inspect or
repair runs. The separate
[`watch_workflow_usage_limit.sh`](../scripts/watch_workflow_usage_limit.sh)
script watches a tmux pane and may send resume or run commands. It has a known
F50 edge: after a late refusal, an admitted fresh run can leave the watcher
following the old completed run. Check the fresh run ID manually; the behavior
is captured by strict-xfail test
[`test_a_late_refusal_of_a_fresh_run_retries_with_the_fresh_run_id`](../tests/test_watch_workflow_usage_limit.py).

## Provider Observation And Peer Messaging Are Different Surfaces

Runtime provider observation panes are ephemeral, process-local execution
views. The evaluated runtime opens them only for a program with
agent sessions, best-effort, and degrades safely if observation is
unavailable; in a program without agent sessions no pane is opened. The target-2.16
`with-live-providers` and target-2.17 `with-live-provider-peers` groups are
retired with no evaluated port ([status](capability_status_matrix.md)); their
panes, endpoints, member ledgers and `provider_peer_group` state records
occur only in historical flat-route runs.

No pane is monitor, result, checkpoint, or resume authority.
The verified terminal response or validated bundle supplies the provider
result. Live tmux targets stay outside persisted workflow state.
Use `orchestrator report` and the run's derived `state.json` view for workflow
state. Avoid raw tmux `send-keys`. For an ordinary call with chat input
open, use [orchestrator message](#watch-a-running-run). For a managed
worker use [the navigator or live commands](#answer-a-live-question)
when the selected turn permits it.

Claude, Codex and `agy` session panes show assistant text plus short
tool-activity notices, the same lines as the console and the call's
`activity.txt` ([above](#watch-a-running-run)): `→ <tool> <summary>` when a
tool starts, nothing when it succeeds, `✗ <tool> failed` when it fails; full command bodies, results and
thinking/reasoning content are not displayed. Tool-only work can therefore be
visible without an assistant narration. Other event types can still be
silent, so a quiet pane alone does not establish a stalled run. These notices
do not change the provider's returned text or typed output. See the
[display contract](../specs/observability.md).

## Configuration

Create a monitor config outside the repository, for example:

```json
{
  "workspaces": [
    {
      "name": "agent-orchestration",
      "path": "/home/ollie/Documents/agent-orchestration"
    },
    {
      "name": "EasySpin",
      "path": "/home/ollie/Documents/EasySpin"
    },
    {
      "name": "PtychoPINN",
      "path": "/home/ollie/Documents/PtychoPINN"
    }
  ],
  "monitor": {
    "poll_interval_seconds": 60,
    "stale_after_seconds": 900
  },
  "email": {
    "backend": "smtp",
    "from": "workflow-monitor@example.com",
    "to": [
      "user@example.com"
    ],
    "smtp_host": "smtp.example.com",
    "smtp_port": 587,
    "use_starttls": true,
    "username_env": "WORKFLOW_MONITOR_SMTP_USER",
    "password_env": "WORKFLOW_MONITOR_SMTP_PASSWORD"
  }
}
```

`poll_interval_seconds` (default 60) is the time between scans.
`stale_after_seconds` (default 900) is the quiet time after which `monitor`
reports `STALLED`: for an evaluated run, the time since a running step's
attempt last wrote output; for a historical flat-route run, the age of its
heartbeat ([Event meanings](#event-meanings)).

Secrets belong in environment variables, not in the config file:

```bash
export WORKFLOW_MONITOR_SMTP_USER='workflow-monitor@example.com'
export WORKFLOW_MONITOR_SMTP_PASSWORD='app-password-or-token'
```

For Gmail on a headless machine, see
[`gmail_app_password_headless_monitor.md`](gmail_app_password_headless_monitor.md).

## Dry Run

Verify scan and message content without sending email:

```bash
python -m orchestrator monitor \
  --config ~/.config/orchestrator/monitor.json \
  --once \
  --dry-run
```

By default, dry runs do not mark notifications as sent. To rehearse duplicate
suppression intentionally:

```bash
python -m orchestrator monitor \
  --config ~/.config/orchestrator/monitor.json \
  --once \
  --dry-run \
  --dry-run-mark-sent
```

## Headless Operation

Run under tmux. If credentials live in an env file, source it in the tmux
command so the monitor process receives the SMTP variables without putting
secrets in the repository:

```bash
tmux -S /tmp/claude-tmux-sockets/claude.sock new -d -s orchestrator-monitor \
  'cd /home/ollie/Documents/agent-orchestration && source ~/.config/orchestrator/monitor.env && python -m orchestrator monitor --config ~/.config/orchestrator/monitor.json'
```

A systemd user service can run the same command if the service environment
provides the SMTP credential variables.

Inspect the tmux monitor process:

```bash
tmux -S /tmp/claude-tmux-sockets/claude.sock capture-pane -p -J -t orchestrator-monitor:0.0 -S -100
```

## Event Meanings

- `SUSPENDED`: an evaluated checked view has an active host request.
  The deliberate stop is never a crash just because its writer exited. Email
  includes request ID, frozen deadline and inspect/answer/cancel/resume command
  shapes, excluding question/evidence bodies, attestations and log previews.
  Deduplication includes request ID: repeated scans notify once, while sequential
  questions notify independently. Existing delivery settings and other event
  keys retain their meaning.
- `COMPLETED`: the persisted run status is `completed`.
- `FAILED`: the persisted run status is `failed`.
- `CRASHED`: for an evaluated run, the derived view reports `interrupted` (no
  writer holds `run.lock` and no terminal is recorded); for a historical
  flat-route run, the run still says `running`, but process metadata confirms
  the original workflow process is gone.
- `STALLED`: for an evaluated run that is running (not while it is
  suspended, waiting for host input, or settling), a running step's attempt
  has written output and then nothing for longer than `stale_after_seconds`
  (default 900);
  the email names the step and its attempt, and its reason reads
  `quiet for <duration>`. It means quiet, not hung: a call can be silent
  during one long tool run. An attempt that has written nothing yet is never
  stalled, so a silent call is bounded only by its `:timeout-sec`. Each
  attempt's stall notifies once. One scan reports one stall per run, the
  attempt quiet longest; a later stall of another attempt or step is reported
  once the earlier attempt ends or writes output. Right after `resume` takes the
  run lock (about a third of a second, longer with compile and preflight), the
  view can still show the interrupted attempt as running, so a scan in that
  window can report a stall of an attempt that is gone. For a historical flat-route run, the run still
  says `running`, and the active execution cursor heartbeat, or fallback
  `state.updated_at`, is older than the configured stale threshold.

For historical flat-route call-based workflows, stale detection follows the
active execution cursor into running call frames before falling back to root
`updated_at`.

## After An Email

Use the suggested commands in the message; each starts with the workspace, so it
runs from any directory:

```bash
cd <workspace> && python -m orchestrator report --run-id <run_id>
cd <workspace> && python -m orchestrator resume <run_id>
```

Inspect `.orchestrate/runs/<run_id>/state.json` and run-local logs if the email
reports `FAILED`, `CRASHED`, or `STALLED`. For a historical flat-route run,
`report` and the dashboard refuse with `workflow_execution_profile_retired`;
read its `state.json` directly, or run the old readers from a worktree of the
git tag `archive/retired-run-readers-2026-11-11`.

For a run recorded at target 2.35–2.40, the message and the dashboard's
run page offer `report` and explain `run_target_retired`. Package 0.5.0
permits inspection only. An open question or idle lead can remain visible
with the retirement reason. Messaging, steering, settlement, editing and
forking are unavailable. To continue in the original workspace use
`v0.2.1` for 2.35–2.39 or `archive/last-2.40-b014f8486` (local package
0.4.1) for 2.40. See [migration and recovery](lisp_workflow_drafting_guide.md#migrating-from-an-older-target).

## Tokens And Cost Of A Run

Built-in Claude, Codex, `agy` and `pi` calls use metered transports by default.
A cap is checked before each call, so the last call can take the run over
budget. Set it on `run` or `resume`:

```bash
# providers.json, beside the source: {"providers.review": "claude"}
orchestrator run review.orc --max-cost-usd 2
```

The [native Codex `/review` command](../specs/providers.md#native-provider-commands)
omits the nested review’s usage. When the outer turn reports counters,
`usage.json` marks them `complete: false` with reason `codex_review`. The
report is a lower bound. A capped run refuses the command before launch,
even with a priced model.

For ordinary one-turn calls, `<name>_plain` (`claude_plain`, `codex_plain`, ...) launches the unmetered
command instead: the console shows only the CLI's final message and the call
records no usage. Under a cap, a provider step is refused before it starts
(`spend_cap_unmetered`, with the cause and its fix) when its template is not
a metered one, its `:model` is an alias or missing rather than a priced model
id, or it is a phased step or a run reference. Pass the cap again on resume.
See the rules in the
[CLI](../specs/cli.md) and
[metered templates](../specs/providers.md#metered-templates-and-usage).

`orchestrator report --run-id <run_id>` shows, for each provider step, the
tokens its attempts reported and their list-price cost, and a `## Usage`
section with the run total and the price table's source and date
(`--format json`: each provider step's `usage` and `run.usage`), and a
`model` line naming the model that answered, with `(requested ...)` when the
call asked for another. Steps bound to a built-in name or its
`<name>_metered` twin report tokens
([metered templates](../specs/providers.md#metered-templates-and-usage)); a
`<name>_plain`, `gemini`, OMP or phased step shows `unknown`, never `0`. A
total marked `≥` is a lower bound: some attempt reported nothing (a
`<name>_plain` template, an attempt killed before it finished, or an attempt
recorded without metering), only part of its
usage, or used a model the price table has no rates for (its tokens are
shown, its cost is left out of the total). A figure marked `≤` is an upper
bound: a call that starts from session history (a `:fork-session` or
`:continue-session` call, an agent turn after the first) whose stream gives no
figure of its own records the session's total, earlier history included, so
the call used at most that; the spend cap counts it as spent. `~` marks a
total that is both, part lower bound and part upper bound. Both come with a
note ([launches with history](../specs/providers.md#launches-with-history)).
`--price-table PATH` prices the
same usage with another table. The cost is a list-price equivalent at the
table's ordinary rates, not billed spend: it understates requests large
enough for a long-context tier, while `--max-cost-usd` prices conservatively,
so the spend cap may stop a run before the report's figure reaches the cap.
Field rules: [observability](../specs/observability.md#report-usage).

## After A Suspension Notification

Use `input get` to inspect the exact request and full answer contract, then
answer with strict JSON or cancel with a required principal. Run from the
owning workspace and retain any custom state-directory selection. The
[Lisp recipe](lisp_workflow_drafting_guide.md#durable-host-input),
[Python guide](python_workflow_drafting_guide.md) and
[complete approval example](../workflows/examples/durable_host_input/README.md)
show setup and commands.

Settlement only commits the typed reply; explicitly resume to continue. An
elapsed deadline remains pending until resume commits `EXPIRED`. The monitor
never answers, cancels, expires or resumes a request. Changed/missing show-only
evidence requires an explicit recorded override; unsafe paths and semantic
input changes always retain their checks. Dashboard and report are views of
checked authority; they expose no settlement endpoints, also under
`dashboard --write`, whose one write is an operator message. Notification testing
uses a recording transport and does not establish live-email qualification.
