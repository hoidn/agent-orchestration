# Cross-Vendor Review Panel: Implementation Plan

**Status: Plan, proposed 2026-12-09. Not accepted; nothing is built; no spend is approved.**
It plans the contracts C1 to C13 of the
[design](../design/cross_vendor_review_panel.md), which is `Proposed, not accepted` and
waits for an independent review. It is a plan, not a contract and not copy-safe guidance.
Behavior is owned by `specs/` and by
[evaluated execution](../design/workflow_lisp_evaluated_execution.md), neither of which
this plan changes. Probed on `main` at `2af5ad09c`. No task except the two
[gated live checks](#gates-the-live-checks) makes a provider call; every other run uses
stand-ins on a closed `PATH`.

**Goal:** a person who has two or three agent CLIs logged in installs one package, runs
`orchestrator review <file>`, and gets one HTML report of what each vendor's referee said,
where they disagree and what it cost, without reading Workflow Lisp; and the owner learns
within 30 days whether anyone but him uses it twice.

**Approach:** one new command that prepares a review folder (an ordinary workspace), runs
one fixed packaged `.orc` program in it through the existing `run` and `resume`, and
renders one HTML file from the existing read model. No compiler change, no runtime change,
no new dependency. What this makes harder is listed in the
[design](../design/cross_vendor_review_panel.md#what-this-makes-harder-later).

**Not in this plan:** any quality comparison of a panel with one model (the
[experiment](../design/cross_vendor_review_panel.md#the-experiment-this-design-does-not-run)
needs its own plan and approval); a GitHub Action; untrusted subjects or confinement; Word,
slides or multi-file subjects; a server, accounts or telemetry; retries inside a run;
two-turn delivery; a merged or averaged verdict; index, README and roadmap rows (the
coordinator adds them if the track goes ahead).

**Roadmap position.** Not a phase of the
[roadmap](2026-11-11-orc-usable-pipelines-then-evolution-roadmap.md). It is one of the
tracks drafted for the owner on 2026-12-09 and needs his selection before Task 1 starts.

## Probes That Shaped The Plan

Run by the designer on 2026-12-09 with stand-in reviewers; no provider call. The kit is
kept, untracked, in the design branch's worktree under
`.tmp/review-panel-probes-2026-12-09/` (`probe.sh`, `review_panel.orc`, `standin.py`,
`plan.json`, `render.py`). It is scratch: Task 1 turns the stand-in into the test module's
fixture, after which the directory may be deleted. The full table, with the command, is in
the design's [What is true today](../design/cross_vendor_review_panel.md#what-is-true-today).

| What it showed | Consequence for the plan |
| --- | --- |
| The designed program compiles and runs on the unchanged engine: three vendors, two rounds, the author's replies, cross-examination, 10 launches, about a second (P1, P2) | No engine task. The program is written once in Task 1 and grows by inputs |
| A 74-line renderer over `report_snapshot` gives one 39 KB HTML file with no script and no link (P3) | The report is one module; Task 1 includes it |
| Two seats run on the same program (P4); `--dry-run` does not notice an absent CLI (P6) | Presence is checked by the command (Task 3), not by the engine |
| A dead or killed reviewer fails the run; `resume` launches only it (P5); an invalid verdict is not retried in the run (P9) | The command resumes once and reports an incomplete review (Task 4) |
| A subject over 262,144 bytes is cut and the run exits 0 (P7); a PDF fails as not UTF-8 (P8) | The command refuses or converts before any launch (Task 2) |
| A wheel built from the tree runs the panel outside the checkout (P10) | The exit test of Task 9 installs a wheel |

Each task's first test re-establishes the claim it rests on.

## Rules For Every Task

- Write the failing test first, see it fail for the stated reason, then the code.
- Tests live in one module, `tests/test_review_panel.py`, and drive the public command
  line (`python -m orchestrator review ...`) in a temporary world. They assert the report's
  facts, the folder's files and the number and order of launches. No test asserts prompt
  text or phrasing.
- No test reaches a real provider CLI. One stand-in script is installed as `claude`,
  `codex` and `agy`, and every subprocess gets `closed_path(...)` from
  `tests/agent_session_shims.py`, never the inherited `PATH`. The stand-in answers by the
  directory it runs in and a scripted plan, and records each launch.
- After a task's narrow selector passes: `pytest --collect-only tests/test_review_panel.py`
  when tests were added or renamed, then `pytest -q -n 16 --dist=worksteal --sample 10`.
- No change under `orchestrator/workflow/`, `orchestrator/workflow_lisp/` or
  `orchestrator/providers/`. A task that seems to need one stops
  ([terminal blockers](#terminal-blocker-conditions)).
- No new dependency. Function complexity stays at 12 or below.
- The spec and guide text of a behavior lands in the same change as the behavior.
- Work in a worktree on a branch; commit with pathspecs (`git commit -m "..." -- <paths>`);
  no `git stash`; create any pytest basetemp with `mkdir -m 700`; no assistant attribution
  in commit messages.
- Prompts in the packaged program follow the
  [design lessons](../orc_workflow_design_lessons.md#writing-a-review-loop) and stay two to
  four plain sentences each.

## Tasks

About 40 hours for one implementer. Selectors are
`pytest tests/test_review_panel.py -q -k "<expression>"`.

| Task | Hours | Contracts | Failing test first | `-k` expression |
| --- | --- | --- | --- | --- |
| 1. The thinnest slice: one command, one Markdown document, three scripted reviewers, one HTML report | 8 | C1, C4, C9, C10 (first form) | `test_three_scripted_reviewers_give_one_self_contained_report`: three stand-ins that disagree (one accepts, two do not; two findings on one passage at different severities; one quote that is not in the document). Asserts exit 0, three launches, `report.html` naming each seat and holding each scripted claim, the split stated, the shared passage as one row, the missing quote listed apart, and no `<script`, `<link`, `<iframe`, `src=` or external `href=` | `self_contained` |
| 2. Subject and standard | 5 | C2, C3, C4 | `test_oversize_subject_is_refused_before_any_launch`; `test_pdf_is_converted_once_and_every_seat_reads_the_same_bytes` (a stand-in `pdftotext`; the memo's `input_parts` digests equal across seats and equal to the file's); `test_missing_pdftotext_is_named`; `test_unsupported_format_is_refused_with_the_export_line`; `test_standard_file_reaches_every_seat` (by digest); `test_seat_whose_accept_contradicts_its_findings_is_marked` | `subject or standard or pdf or format or contradicts` |
| 3. Seats, vendors present, degradation | 3 | C5, C6 | `test_absent_vendor_is_left_out_and_named` (in the terminal and in the report); `test_one_vendor_is_refused_without_the_flag` and `test_single_vendor_panel_says_so`; `test_no_seat_prompt_holds_another_seats_output` (each scripted verdict carries a unique token; no other seat's recorded prompt of that round holds it); `test_named_seat_without_its_cli_is_refused`; `test_sixth_seat_is_refused`; `test_check_launches_nothing` | `vendor or seat or check` |
| 4. A seat that fails, the incomplete report, resume | 4 | C8, C11 | `test_dead_reviewer_is_retried_once_then_the_report_is_marked_incomplete` (exit 1, the seat and its error code in the report, the two other verdicts shown); `test_resume_launches_only_the_missing_seat`; `test_invalid_verdict_is_a_failed_seat`; `test_resume_of_a_finished_review_launches_nothing`; `test_interrupt_exits_130_and_resume_requests_no_committed_verdict_again`; `test_record_lists_every_launch_with_its_digests` | `dead or resume or invalid or interrupt or record` |
| 5. Rounds with an author | 6 | C7, C9 | `test_panel_that_accepts_in_round_two_stops_there`; `test_launches_never_exceed_the_bound_when_no_seat_accepts`; `test_the_users_file_is_never_written` (digest before and after); `test_second_round_is_given_the_authors_replies` (the typed result's second round holds them); `test_report_shows_the_diff_and_marks_the_authors_vendor_seat` | `round or author or users_file or diff_and` |
| 6. A change as the subject | 3 | C1, C2 | `test_a_git_range_becomes_the_subject` (a temporary repository; the subject's bytes equal `git diff RANGE`); `test_an_empty_diff_is_refused`; `test_subject_from_standard_input` | `git or empty_diff or standard_input` |
| 7. Usage and cost | 3 | C12 | `test_report_prices_metered_seats_and_says_unknown_for_an_unpriced_model` (stand-ins that emit usage as in `tests/test_workflow_evaluated_report_usage.py`); `test_spend_cap_is_passed_through` | `prices or spend_cap` |
| 8. Cross-examination (cut first) | 4 | C13 | `test_cross_examination_adds_one_launch_per_seat_and_shows_positions`; `test_a_seats_position_on_its_own_finding_is_not_shown` | `cross or position` |
| 9. Documents, the exit test, review | 4 | spec impact | `test_review_runs_from_an_installed_wheel` (build a wheel, install it in a fresh venv, run the Task 1 scenario with only that venv and the stand-ins on `PATH`); then the documents and an independent review | `wheel` |

### Notes per task

**Task 1.** The slice has no options but `--out`. It hard-codes the three default seats,
one round and the packaged `paper` standard. It delivers the whole path: folder, program,
run, read model, report, terminal summary. Demonstration at the end of the day, with the
test's stand-ins on `PATH`:

```bash
orchestrator review note.md && xdg-open note.review/report.html
```

The program is the [design's](../design/cross_vendor_review_panel.md#the-program) from the
start, with `rounds` 1 and `cross` false as inputs, so later tasks add options and tests,
not program shapes. The run is a subprocess (`python -m orchestrator run review_panel.orc`
with the folder as its working directory): `run` takes its workspace from the working
directory. The report reads `report_snapshot(load_evaluated_view(run_dir, describe=True), ...)`
and renders the typed `Review`; it does not parse identities for seat or round.

**Task 2.** Refusals happen before the folder's run starts and exit 2. The limit is
200,000 bytes for subject plus standard. The three packaged standards are written here as
short numbered Markdown files. The prompts are written here.

**Task 4.** The single automatic retry is one call of `resume` by the command. A report is
written in every outcome, from the read model's committed steps when the typed `Review`
does not exist yet; the round of a committed step comes from the existing `effect_place`,
not from a second parser.

**Task 5.** The loop bound is the program's `:max 4`; `--rounds` above 4 is refused.

**Task 8.** Dropped without redesign if Tasks 1 to 7 run past 32 hours. The `cross` input
then stays false and the option is not registered.

**Task 9.** Documents: the `review` section of [`specs/cli.md`](../../specs/cli.md); the
guide `docs/review_panel.md` (run a review, write a standard, read the report, continue
after a failure; its commands are executed by a test, as the tutorial's are); one row in
the [capability matrix](../capability_status_matrix.md); a row in the route-readiness
registry and the closed-program corpus test if they require one for a packaged program.
Check each changed document with `python scripts/check_doc_links.py <files>`.

## Footprint

Proposed; the implementer keeps it this small or says why not.

| File | Holds |
| --- | --- |
| `orchestrator/cli/commands/review.py` (new) | The command: options, the folder, presence of CLIs, the run and the one resume, the terminal summary |
| `orchestrator/observability/review_report.py` (new) | `render_review`: one HTML string from the read model and the folder's files |
| `orchestrator/review_assets/review_panel.orc`, `standards/paper.md`, `change.md`, `memo.md`, `seats.json` (new) | The program, the three standards, the default seat table |
| `orchestrator/cli/main.py` | `review` in `PUBLIC_COMMANDS`, its parser and dispatch |
| `pyproject.toml` | One package-data line |
| `tests/test_review_panel.py` (new) | Every test of this plan |
| `specs/cli.md`, `docs/review_panel.md` (new), `docs/capability_status_matrix.md` | Task 9 |

## Order And Dependencies

```text
T1 → T2 → T3 → T4          L1 may run after T4
          T4 → T5 → T7     L2 may run after T5 (and T8 if built)
     T2 → T6               any time after T2
          T5 → T8          only if T1..T7 fit in 32 hours
T9 last
```

Tasks 3, 6 and 7 touch disjoint parts of the command and may be given to parallel
implementers after Task 2; all of them add tests to the one test module, so their merges
are serial.

## Verification

Per task: its `-k` selector, then the whole module, then the sampled run. Per task that
changes the program or the command's use of `run` and `resume`: the Task 1 scenario once
through the public command line, with the folder then opened by `orchestrator report` and
`orchestrator resume` to show it is an ordinary workspace. Before the merge to `main`: the
narrow module, a sampled run and an independent review; the whole suite once when the line
is finished. No compiler change is planned, so no differential against `main` is needed; a
task that changes the compiler has already stopped.

## Execution

Subagent-driven. Implementation and code revision: Opus 5.5 high. Review of each task:
Opus 5.5 high, by an agent that did not write it. A task that turns out to need a new
architectural decision returns to design. The coordinator inspects each diff and its
verification output before merging.

## Kill Criterion

Three stops, in the order they can occur. Each ends the line; none is extended, repeated
with a second cohort or topped up.

1. **The slice.** Task 1 is not demonstrable against stand-ins after two working days
   (twice its estimate). Then the engine is not a base for applications at this cost, and
   that finding is the result.
2. **The owner's own use.** After Tasks 1 to 5, the owner runs his next two real reviews
   with the command. If he goes back to a hand-written workflow for the third, the command
   does not beat the engine for its one existing user. It stays as an example and a demo.
3. **Outside use.** The owner gives the install line to ten people who already have two
   agent CLIs logged in, researchers first. Within 30 days of the tenth invitation: at
   least five complete a review of a document of their own, and at least three run a second
   review of a different document within 14 days of their first without being asked.
   Fewer on either count: stop the product line. The count is taken by asking them; the
   tool sends nothing home.

Passing all three does not make it a company. It makes the wedge real and earns the
experiment its plan.

## Gates: The Live Checks

Neither is approved. Each needs its row in the ledger, with the commit and the caps,
before its first launch. Both report measure-free figures only and make no quality claim:
whether each vendor's CLI accepted the prompt and delivered a verdict of the type; counts
of findings per seat and of quotes located; usage recorded per call; wall time; the size
of the report; for L2, which launches the resume made. Whether the findings are right is
not assessed.

**Common terms.**

- **Logins:** the owner's subscriptions only. Claude through the Claude subscription; Codex
  through the ChatGPT login of the Codex CLI (`codex login status` must report a ChatGPT
  login); Gemini through `agy`'s own login. No API key is created or used.
- **Models and efforts:** `claude-haiku-5-5` at `low`; `gpt-6-luna` at `low`;
  `gemini-4-hydrogen` at `low` (the model of this repository's earlier `agy` checks). No
  other model, no Fable model.
- **Gemini quota:** `agy usage` is read and written to the ledger before and after. If the
  weekly Gemini quota reads 0%, calls would draw credits: the Gemini seat is then not run
  without the owner's word, and the check runs as a two-vendor panel and says so.
- **Pricing:** the Claude and Codex calls are priced with the packaged price table. The
  table has no Gemini row, so the Gemini seat is capped in launches and tokens, as the
  earlier `agy` checks were.
- **At a usage limit:** a launch the vendor refuses for a usage limit is not counted; the
  check waits for the reset and continues with `--resume`. A launch cut off mid-call
  counts.
- **Subject:** `docs/tutorial_first_pipeline.md` of this repository (15 KB, public), under
  the packaged `memo` standard. No document of the owner's other repositories.
- **Approval:** this line is not on the roadmap. The coordinating session decides whether
  its budget delegation covers it or asks the owner.

| | L1: the first real panel | L2: the demo, rehearsed |
| --- | --- | --- |
| When | After Task 4 | After Task 5, and Task 8 if built |
| What | `orchestrator review` on the subject: three seats, one round, no author | The same seats, `--rounds 2` with a `claude-haiku-5-5` author, `--cross-examine` if built; one seat's process killed by hand in round 1, which the command's single retry must launch again alone |
| Planned launches | 3 | 10 (3 reviews, 1 revision, 3 reviews, 3 cross-examinations) and 1 for the killed seat |
| Cap on launches | 6 (one relaunch per seat for an infrastructure failure) | 13 |
| Priced ceiling, Claude and Codex calls together | USD 0.50 | USD 1.50 |
| Cap on the Gemini seat | 2 launches, 150,000 tokens | 5 launches, 400,000 tokens |

In all: at most 19 launches, USD 2.00 of priced tokens and 550,000 Gemini tokens. L2 does
not run if L1 shows a seat that cannot deliver a valid verdict in two launches.

## User-Input Conditions

- The owner selects the track, the audience order and the first ten people.
- The default seat table (design, open question 2).
- The install line for the cohort, while the index name `orchestrator` belongs to another
  project.
- Whether a lawyer reads the vendors' terms on headless subscription use before the tool
  is handed to others (it is asked before the cohort, not before the build).
- Approval of L1 and of L2, separately.

## Terminal Blocker Conditions

- A task needs a change to the compiler, the runtime or a provider template: it stops and
  the finding returns to design. The track's premise is that the engine already suffices.
- L1 shows that one vendor's CLI cannot deliver a verdict of the designed type in two
  launches: the verdict type or the delivery (two-turn) returns to design before L2.
- A vendor refuses headless calls on a subscription login, or meters them apart, so that a
  three-seat review costs the user money the tool did not announce: the cohort does not
  start, and the route through vendor APIs returns to design as a different product.
- A named contract cannot be kept (the user's file never written; nothing truncated; no
  committed call launched again): the task stops. No test is disabled to pass it.
- Any kill criterion above is met.

## Ledger

| Date | Entry |
| --- | --- |
| 2026-12-09 | Task 1 built (`6b0858981`): `orchestrator review SUBJECT [--out DIR]` prepares the folder, runs the packaged `review_panel.orc` (the design's program, `rounds` 1, `cross` false) through `run` as a subprocess, and writes `report.html` (header, verdicts, the disagreement view, limits) and the terminal summary. The dashboard's Markdown renderer gained `links=False`: a referee's Markdown link or image would otherwise have put an external `href` or a `src` in the report. Selector `self_contained`: 1 passed. Stand-ins only; no provider call |
| 2026-12-09 | Task 2 built (`77cd1e136`): `--standard NAME|FILE` (packaged `paper`, `change`, `memo`); a PDF converted once with `pdftotext -layout` to `subject/<stem>.txt`, a missing `pdftotext` named; anything not UTF-8 refused with the export line; subject plus standard above 200,000 bytes refused with both sizes; every refusal exits 2 before the folder exists. The report marks a seat whose `accept` contradicts its findings, in both directions. The prompts are written. The folder gains `review.json` (the file given and whether it was extracted), which the report needs on a re-render. Selector `subject or standard or pdf or format or contradicts`: 6 passed |
| 2026-12-09 | Task 3 built (`c8df817d3`): the default panel is one seat per vendor whose CLI is on `PATH`, an absent one left out and named in the terminal and the report; `--seat NAME=VENDOR:MODEL[:EFFORT]` (at most five, effort `high` when omitted), a named seat without its CLI refused; one vendor refused without `--single-vendor`, which then prints and reports its line; `--check` prints each CLI's path and the first line of its `--version` and makes no review call (reading the version line is a start of the CLI with `--version` only; the design's "launches nothing" is read as no review launch). Selector `vendor or seat or check`: 10 passed |
| 2026-12-09 | Task 4 built (`b69aa62e7`, `f35a7125c`): a failed seat (non-zero exit, SIGKILL, a verdict outside the type) leaves the others committed; the command runs `resume` once, which launches only the failed call; a report is written in every outcome, from the committed steps (round from `effect_place`, seat from the launch directory) when the typed `Review` does not exist, marked incomplete with the seat, its error code and the CLI's last stderr lines, and the command exits 1 with the `--resume` line. `--resume DIR` resumes once and rewrites the report; on a finished review it launches nothing. The run is a child in its own process group: Ctrl-C reaches the command, which passes it on, and exits 130. The record lists every launch (seat, round, attempt, model asked and served, subject and standard digests from the memo, result digest or error code, prompt and result as delivered). The run's output goes to `run.log` in the folder. Selector `dead or resume or invalid or interrupt or record`: 6 passed; module: 20 passed; sampled run (seed 663725): 2810 passed, 95 skipped, 1 xfailed. The demo with stand-ins is kept outside the repository with its script |
| 2026-12-09 | Coordinator's fixes before outside use (`4b2e8669f`, `80e2f2ff1`, `1ae1c8c2c`): a progress line per call as the run starts, delivers or fails it (the run's own `start`/`commit`/`failed` lines read from its stderr and labelled from the read model; `cross` for a cross-examination); a quote not found exactly is searched again with whitespace collapsed and soft hyphens removed on both sides, and the finding says so; durations under a minute in tenths of a second; a `--check` test over an absent CLI, a non-executable file, a script without an interpreter line, a non-zero exit and an empty answer (it fails on `b69aa62e7` for the missing interpreter line); `--no-prompts` leaves the prompts, the results as delivered and the diffs out of the report. Tests: 9 passed |
| 2026-12-09 | Task 5 built (`8b6a03c3a`): `--rounds R` (1 to 4) and `--author`; the author's revision is a new file under `subject/`, the next round is given it and the replies; the report shows the replies and a unified diff and marks a seat of the author's vendor from round 2; the terminal prints the last revision's path. Selector `round or author or users_file or diff_and`: 5 passed |
| 2026-12-09 | Task 6 built (`307f799ab`): `--diff [RANGE]` (the output of `git diff --no-color --no-ext-diff RANGE`, default `HEAD`, as `subject/change.diff`, the `change` standard by default; an empty diff refused) and `-` (standard input as `subject/stdin.txt`). Selector `git or empty_diff or standard_input`: 3 passed |
| 2026-12-09 | Task 7 built (`2db18124e`): the report's usage section (per call: model served, attempts, tokens, priced USD or `unknown`; the total; the price table's date) and the terminal's usage line, from `report_snapshot`; `--max-cost-usd` passed to `run` and each `resume`, refused before any launch when the price table does not price a seat's or the author's model, naming each. Selector `prices or spend_cap`: 2 passed |
| 2026-12-09 | Task 8 built (`1f83f0372`), Tasks 1 to 7 having fitted well inside 32 hours: `--cross-examine` sets the program's `cross` input; each seat's positions on the other seats' last-round findings are shown under the finding, its own are dropped; the examine prompt names the finding by seat and number. Selector `cross or position`: 2 passed |
| 2026-12-09 | Task 9 built (`b82178d20`, `eea4c7e9c`): the exit test builds a wheel, installs it in a fresh venv and runs the Task 1 scenario with only that venv and the stand-ins on `PATH` (it fails with the `review_assets` package-data line removed). The earlier ad hoc wheel failure was the implementer's command (`pip wheel src` with a bare relative name took the legacy setup.py path; `./src` builds), not the package. Documents: the review section of `specs/cli.md`, a review-panel section of `specs/security.md`, the guide `docs/review_panel.md` (its marked commands run by `test_guide_commands_run_as_written`), the capability row, the design's status as built. Module: 43 passed; the review module, touched, readiness and packaging modules: 830 passed, 3 skipped, 1 xfailed; sampled run (seed 485693): 2812 passed, 104 skipped. No provider call; L1 and L2 not run |
| 2026-12-09 | Revision round 1 (`086f48409` to `e3f057d8f`, one commit per finding of the independent review, each test seen failing first; the reviewer's ten tests moved into `tests/test_review_panel.py`): a formula cannot put markup or a link in a page (the dashboard draws MathML only when the converter's output passes a MathML allow-list, else shows the source as code; the report renders Markdown inert, without math or links, under a content security policy); a round whose revision plus the standard is above the limit is named "cut short" and the review is incomplete; a `--diff` range cannot start with `-` and runs with `--no-textconv`; every failed call is named (`author after round N`, `cross SEAT`) with its code, else the engine's error line; a subject named with a backslash, a directory, an empty file or a PDF without text is refused before the folder exists; SIGTERM and SIGHUP end the seats as Ctrl-C does (exit `128 + signal`, no retry); `--no-prompts` drops error output and the report names the folder by name, its left-out line listing what stays; a quote that normalises to nothing is not found; an engine refusal before the run (an active run) exits 2 and leaves the report; only accepting with a blocker or major finding is a contradiction (coordinator's ruling); the acceptance line counts delivered verdicts, a failed seat shows "no verdict", the terminal counts whole-document findings, a repeated quote says it was placed at its first occurrence; documents match the code (the cap is refused for the default panel, the guide's summary captured from a stand-in run, the default seats' cost in the `--seat` help and the spec, the matrix row "stand-in referees only"); the six surviving mutations each now fail a test. Files outside the plan's footprint, recorded here: `orchestrator/dashboard/file_pages.py` (the shared Markdown renderer: MathML allow-list and an inert form), `tests/test_dashboard_server.py`, `tests/test_cli_defaults_and_help.py`, `specs/security.md`, and the folder's own `review.json` and `run.log`. Review module: 65 passed; dashboard server, pages, preview, files and source-tab, packaging, help and guide-program modules: 175 passed; demo rerun, its six reports free of `script`, `src`, `href` and event attributes by a structural parse; sampled run (seed 522827): 2809 passed, 104 skipped, 5 failed outside the review's modules (provider group-signal fallback, two run-ref kill recoveries, a confined child's wall budget, a dashboard terminal hold), all 7 cases passing when rerun alone, under a load average of 50 to 85. No provider call; L1 and L2 not run |
| 2026-12-09 | Final revision round (`264302606` to `53618bf05`, one commit per finding of the second review, each new test seen failing first; `main` merged in `a4f5ab15b`): tests pin each seat's stance and a "none accepts" line (the three surviving mutations now fail); `--resume` honours `--no-prompts` (only tightening) and refuses every other option; the run is sent SIGTERM when the command dies by an exception or, on Linux, by SIGKILL (parent-death signal); one signal handler gives the report, the resume line and `128 + signal` at any moment after the folder is prepared, ends the command cleanly before it, and `--resume` runs a folder whose run never started; the failed line names the signal or the run's recorded error, never a line of the run's output; control characters in the terminal summary are printed as `\xNN`; the resume line is shell-quoted; the inert renderer turns off links and images; the policy adds `form-action` and `base-uri`; the dashboard's MathML allow-list takes `linebreak` and `voffset`; documents (index rows, the guide's not-yet-real status, the `--no-prompts` help, what git may run). Recorded as known limits in the design, not fixed: "cut short" between 200,000 and 262,144 bytes, positions on findings that do not exist, `acceptance` at radon 13, the review's two cosmetic notes, Firefox and Safari unchecked. Review, dashboard, help and packaging modules: 221 passed; demo rerun, its six reports free of active markup; sampled run (seed 522827 repeated): 2849 passed, 104 skipped, 1 failed (`test_watcher_running_discovery_loads_authority_without_snapshot[valid-non-ISO-time]`, a timed watchdog test, which passes alone on this branch and on `main`'s code, under a load average near 59). No provider call; L1 and L2 not run |
| 2026-12-09 | L1 caps, written before the first launch (approved by the coordinating session under the owner's spend directive of 2026-12-09, limited to L1). Runtime: `main` at `3659be367`, run from the clean worktree on `PYTHONPATH`. Seats as the plan states: `claude-haiku-5-5` `low` (Claude Code 2.1.339), `gpt-6-luna` `low` (codex-cli 0.174.0, `codex login status`: "Logged in using ChatGPT"), `gemini-4-hydrogen` `low` (`agy` 1.5.27); no Fable model, no API key. One round, no author, no cross-examination: `--rounds 2 --cross-examine` needs 10 launches, above L1's cap. Subject: a self-written 1,665-byte engineering memo with five planted, listed errors (in place of the plan's tutorial, on the coordinator's instruction that the subject hold nothing of the owner's), under the packaged `memo` standard. Caps: at most 6 launches in all (3 planned, one relaunch per seat for an infrastructure failure, the command's own retry included); one run and at most one `--resume`, no other retry; the Gemini seat at most 2 launches and 150,000 tokens; priced ceiling USD 0.50 for the Claude and Codex calls together (the plan's), USD 15 the coordinator's outer cap. `--max-cost-usd` cannot be passed (the table does not price `gemini-4-hydrogen`, so the command refuses it); the caps hold by the launch count and are checked against the usage records after. Environment of every launch: `env -i` with `HOME USER LOGNAME LANG TERM PATH PYTHONPATH` only (`GEMINI_API_KEY` of the calling shell reaches no process). Workspace: a fresh scratch directory outside every repository; the live run in tmux. `agy usage` before: Gemini weekly 34% remaining, five-hour 97%; Claude and GPT models 100% and 100%. At a usage limit the run pauses and is reported; a refused launch is not counted, a launch cut off mid-call is. Measure-free figures only; no quality claim |
| 2026-12-09 | L1 ran once (2026-12-10 02:18:06Z to 02:19:04Z, 58 s; records untracked under `.tmp/pitch-2026-12-09/review-panel-l1/`): 4 launches of the 6 allowed (Claude 1, Codex 1, Gemini 2: its first and the command's one retry); no `--resume` (the cause would repeat). Claude and Codex delivered verdicts of the type; the Gemini seat failed both launches with `provider_result_missing`, exit 1, report marked incomplete. Cause: `agy` wrote a verdict of the type to the workspace-relative result path resolved against its launch directory `seats/gemini/` (its `write_file` path is in the attempt's `stdout.txt`), not against `ORCHESTRATOR_WORKSPACE_ROOT`; Claude read the variables in a shell and Codex inferred the parent directory after a failed `cat`. Tokens: Claude 120,979 (priced USD 0.0102), Codex 81,666 (USD 0.0031), Gemini 58,174 in two attempts (unpriced; cap 150,000); priced total USD 0.0133 against the USD 0.50 ceiling. `agy usage` after: Gemini weekly 31%, five-hour 83%; Claude and GPT 100% and 100%. No login or trust dialog; nothing written outside the review folder by any seat. Measure-free figures only; no quality claim. L2 does not run: the Gemini seat did not deliver a valid verdict in two launches |
| 2026-12-10 | L1 rerun caps, written before the first launch (approved by the coordinating session, limited to one rerun of L1 after the result-path fix). Runtime: `main` at `d62323d65` (the fix: a `:workspace` call is sent its result path absolute, digested with R3), run from the clean worktree on `PYTHONPATH`. Same seats, document, standard and planted list as L1: `claude-haiku-5-5` `low` (Claude Code 2.1.339), `gpt-6-luna` `low` (codex-cli 0.174.0, `codex login status`: "Logged in using ChatGPT"), `gemini-4-hydrogen` `low` (`agy` 1.5.27); the 1,665-byte memo (sha256 `9639fdf35386`) under `memo`; one round, no author, no cross-examination. Caps as L1: at most 6 launches in all, the command's own retry included; one run and at most one `--resume`; the Gemini seat at most 2 launches and 150,000 tokens; priced ceiling USD 0.50 for the Claude and Codex calls together, USD 15 the outer cap; `--max-cost-usd` not passable (Gemini unpriced). Environment of every launch: `env -i` with `HOME USER LOGNAME LANG TERM PATH PYTHONPATH` only; a fresh scratch workspace outside every repository; tmux. `agy usage` before: Gemini weekly 26% remaining, five-hour 65%; Claude and GPT models 100% and 100%. At a usage limit the run pauses and is reported. Measure-free figures only; no quality claim |
| 2026-12-10 | L1 rerun ran once (2026-12-10 06:15:20Z to 06:16:00Z, 40 s; records untracked under `.tmp/pitch-2026-12-09/review-panel-l1b/`): 3 launches of the 6 allowed, no retry, no `--resume`; exit 0, report complete. All three seats delivered verdicts of the type at the attempt's result path under the run (each prompt carried the absolute `- path:`); nothing under `seats/`. Gemini 14.0 s, Codex 21.4 s, Claude 36.3 s. Tokens: Claude 82,472 (priced USD 0.0106), Codex 58,861 (USD 0.0018), Gemini 28,659 (unpriced; cap 150,000); priced total USD 0.0124 against the USD 0.50 ceiling. `agy usage` after: Gemini weekly 23%, five-hour 54%; Claude and GPT 100% and 100%. Codex staged its verdict in `/tmp/memo-referee-result.json`, outside the workspace, before copying it to `ORCHESTRATOR_OUTPUT_BUNDLE_PATH`; the file was moved into the records. No login or trust dialog. Measure-free figures only; no quality claim |
