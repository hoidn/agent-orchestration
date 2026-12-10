# Cross-Vendor Review Panel

**What this page is.** The design for one application built on the runtime and sold as an
application, not as a language: `orchestrator review <file or diff>` seats agents from
different vendors (Claude, Codex, Gemini through `agy`) as referees of one document or one
change. Each referee works alone, in its own directory, against a written standard, and
returns a typed verdict. The command writes one self-contained HTML report: who said what,
where they disagree, what changed between rounds, what it cost, and the record on disk. A
person uses it without reading or writing Workflow Lisp.

**Status.** `Implemented with stand-in referees, not accepted for outside use.` The command exists:
`orchestrator review` is built on the unchanged engine with contracts C1 to C13, and its checks
(`tests/test_review_panel.py`) run it through the public command line with stand-in referees on a closed
`PATH`. No real vendor CLI has been seated: the plan's live checks L1 and L2 have not run, and the
[plan](../plans/2026-12-09-cross-vendor-review-panel-plan.md) still holds them and the kill criterion. The
copy-safe pages are the [guide](../review_panel.md) and the [CLI spec](../../specs/cli.md#review-panel-orchestrator-review).
Where the command differs from the contracts below, the spec states the built behavior:

- The folder also holds `review.json` (the input given, whether it was extracted, the vendors left out,
  whether prompts are kept) and `run.log` (the engine's output).
- A quote not found exactly is searched again with whitespace collapsed and soft hyphens removed on both
  sides; a location found that way says so (C4, C10).
- `--no-prompts` leaves the prompts, the results as delivered, the diffs and failed calls' error output out of
  the report; what the referees and the author wrote stays (C9, C11). With `--resume` it only tightens.
- `--check` reads each CLI's `--version`; it makes no review call (C6).
- SIGHUP and SIGTERM are handled as Ctrl-C is: passed to the run, which ends its calls; the command exits
  `128 + signal` (C8).
- The command prints a line per call as it starts, delivers or fails.

Known limits of the built command, recorded after its second review and not fixed:

- A round whose subject plus the standard is between 200,000 and 262,144 bytes is reported "cut short",
  although the runtime cuts only above 262,144 bytes; the review is then marked incomplete when nothing was
  cut (C2).
- A cross-examination position on a finding that does not exist (a seat and number no seat raised) is
  counted in the terminal's position count and shown nowhere (C10).
- `acceptance` in the report module measures 13 by radon's count, one above the limit of 12.
- The second review's two cosmetic notes are not addressed.
- The report's content security policy and its rendering were checked in Chromium only; Firefox and Safari
  are unchecked (C9).

**What it owns and what it consumes.** It owns the contracts C1 to C13 below. It consumes,
and does not change, the compiler, the evaluated runtime, the memo, `resume`, the read
model behind `report`, the provider templates and the usage records. The premise of the
track is that the engine already suffices: a task that needs a compiler or runtime change
stops and returns to design ([plan](../plans/2026-12-09-cross-vendor-review-panel-plan.md#terminal-blocker-conditions)).

## The Decision In Short

**It is a wedge and a demo. As a product on its own it is a feature.** The smallest version
is built to test one thing: whether people other than the owner run a panel on their own
document, and then do it again. The plan states the
[kill criterion](../plans/2026-12-09-cross-vendor-review-panel-plan.md#kill-criterion).

- **Demo: yes, with stand-ins today.** "Give me a document of yours and watch three
  vendors' agents referee it, with typed verdicts, while I kill one and resume it" runs
  today at the engine level with stand-in reviewers
  ([What is true today](#what-is-true-today), P2, P3, P5). With three real vendors it waits
  for the plan's live checks: no live run of the tracked panel example is recorded.
- **Wedge: to be tested.** The command gives the engine what its critics say it lacks: an
  install line, a use that needs no new language, and outside users. Each review leaves a
  folder holding a 50-line program that the engine's own commands open.
- **Product: not shown, and not likely by this alone.** The panel is copyable in days. For
  code it already exists in several forms ([Who else could ship it](#who-else-could-ship-it)).
  It becomes more than a feature only with evidence that a panel of different vendors finds
  what a panel of one vendor misses ([the experiment this design does not run](#the-experiment-this-design-does-not-run)),
  or with a paying institution that needs the standard and the record.

**Audience first: researchers before submission**, and more exactly computational
scientists who already have two agent CLIs logged in. Engineers before merge are second,
served by the same command with `--diff`, and are not the bet.

| | Researchers before submission | Engineers before merge |
| --- | --- | --- |
| Is it the owner's own use? | Yes: referee panels on manuscripts are his one real use of the runtime | No |
| Who already offers it | Hosted single services that take an upload: Refine at USD 49.99 a review, the Stanford Agentic Reviewer free, Manusights at USD 39 (third-party listings read 2026-12-09). No cross-vendor panel run on the author's machine against a venue's guide was found in an afternoon of search; that is not proof of absence | The vendors' own commands; funded reviewers at USD 19 to 40 a seat a month and USD 15 to 25 a review; and the cross-vendor variant itself, as an OpenAI plugin for Claude Code and several small open tools |
| Where the work happens | A file on the author's disk | The pull request page, which belongs to GitHub and the review companies |
| Does the full loop apply | Yes: the author revises and the panel reads again | Rarely: a change is fixed by its author, not by the panel |
| Who can adopt it today | Few: it needs two or three agent CLIs installed and logged in, which most researchers do not have | Many |
| Who pays | Individuals pay little; a lab or an institution might | Teams pay per seat, to incumbents |

The second-to-last row is the real limit of the choice. The first cohort is therefore the
owner's own circle: people in computational science who already use these CLIs. That is a
test bed, not a market.

## What A Panel Of Three Vendors Gives That Three Agents Of One Vendor Do Not

This is the centre of the product, so it is stated with its evidence and no further.

**What the vendor's own feature already covers.** Claude Code ships dynamic workflows
(public page <https://code.claude.com/docs/en/workflows.md>, read 2026-12-09). A script
orchestrates subagents in parallel; an agent call takes a `schema` and is validated with up
to five attempts; a stalled agent restarts; a run pauses at a usage limit in an interactive
session; saved results let a run be relaunched in its session; a saved script becomes a
command and ships in a plugin. One of the page's own examples is a review of every changed
file merged into one ranked summary. A user of that CLI can script a single-vendor review
panel in an afternoon. For that user, "parallel, typed, resumable" is not a reason to
install anything.

| | Vendor workflow (one vendor) | This design |
| --- | --- | --- |
| Parallel reviewers, each with a checked result shape | Yes, with up to five validation attempts in the run | Yes; an invalid verdict fails that seat and is retried once by `resume` (C8). Weaker than the vendor's |
| Models on the panel | That vendor's. The page describes model choice as the subagent model order and names no way to seat another vendor's model. An agent could shell out to another vendor's CLI; that vendor's answer then reaches the script through the first vendor's model | One seat per vendor present, each vendor's own CLI launched directly (C5, C6) |
| After one reviewer fails | The page: "If a script starts A, B, C, and D in that order and B is Failed, relaunching returns A from cache and runs B, C, and D again" | Only the failed seat is launched again (P5) |
| Where the record lives | Under the session's directory; resumable in that session | A folder: prompts, verdicts, usage, digests; resumed by path (C11) |
| A report to send to someone | Text in the session | One HTML file with no script and no link (C9) |
| Checked before the run | A self-contradictory schema; a syntax error when run | The whole program compiled; inputs refused before any launch (C2) |

Every row but the second is a small feature a vendor can add. The second is the structural
one: a vendor does not seat its competitors as equals on its own panel. Weigh that honestly
against two facts. Vendors do enter each other's tools as the added reviewer: OpenAI
publishes a plugin that gives Claude Code a Codex review command (per public search results
of 2026-12-09). And aggregators exist whose business is to convene every vendor
([below](#who-else-could-ship-it)).

**What the committed studies say, exactly, and how small they are.** The
[September report](../reports/2026-09-28-orc-versus-single-call.md) states its own status:
"exploratory evidence. One task, six runs per configuration, model judges." Its summary:
"Two `.orc` workflows produced better code than one agent call given the same task. Both
put a stronger model, from another family, in the judging role. Three review loops that
used the author's own model as reviewer did not." Scores are the mean of two blind model
judges, out of 8.

| Configuration (one compiler defect; the report gives six runs per configuration) | Judge inside the workflow | Change |
| --- | --- | --- |
| Generate four, select one, confirmation run | `gpt-6-sol`, another family than the Sonnet authors | +0.83 |
| Generate four, select one, first run | `gpt-6-sol` | +1.02 |
| Generate four, select one, first run | Sonnet, the authors' model | +0.44 |
| Review and revise, redesigned | `gpt-6-sol` | +0.58 |
| Review and revise, redesigned | Sonnet, the author's model | 0 |
| Review and revise, quality prompt, three rounds | Sonnet, the author's model | -0.5 |

The same report records that a `gpt-5.5` reviewer of a `gpt-5.5` author "approved four of
four at round 1, including two patches that failed at run time", and a Sonnet reviewer of a
Sonnet author "approved four of four at round 1, including patches rated 4.5 and 5.5". Its
limits: for the +0.58 row "The two judges of this batch agreed on 19 of 60 ratings", and
"The gain comes from the pattern. A script that generates four candidates and selects one
would show it too." The [rerun of 2026-10-14](../reports/2026-10-14-orc-versus-single-call-evaluated.md)
replicated review-and-revise (+0.67 over its first patch, no run worse) and found that
"Against six single calls both workflows score slightly higher on the 0–8 scale, by +0.33
and +0.42, at 5.2 and 3 calls per run instead of 1." The
[design lessons](../orc_workflow_design_lessons.md) summarize: gains came "from independent
candidates to choose from, and from a judge with different knowledge than the author".

**What those studies do not show.** They are the only evidence in this repository near the
product's claim, and they fall short of it in five ways.

1. In every positive row the other-family judge was also the stronger model. Family and
   strength are not separated.
2. Each used one reviewer or one selector. None seated a panel of three.
3. The work judged was code for one compiler defect. None judged a document.
4. The scores are model judges' scores, with agreement between 19 of 60 and 68 of 72.
5. None compared three vendors with three samples of one vendor.

So the statement "a panel of three vendors finds what three agents of one vendor miss" is
**believed, not measured**. The product must not claim it. What the product can show, for
each review and with no claim attached, is the disagreement itself: which passages one
vendor's referee raised and the others did not (C10).

### Who else could ship it

| Who | What they have today (public sources read 2026-12-09) | Would they ship the cross-vendor panel first? |
| --- | --- | --- |
| A model vendor | Single-vendor panels as a scripted workflow; a review plugin that enters a rival's CLI | Not as a neutral panel. As "add our reviewer to theirs", it already ships |
| Aggregators | Perplexity Model Council: one query to three models and a synthesizer that marks agreement and conflict, on the Max plan (third-party reports give USD 200 a month). GitHub Agent HQ: Copilot, Claude and Codex agents assignable to one task and mentioned in a pull request. An open "council" project with about 24,000 stars, unmaintained, through one API gateway | Yes, within weeks, if they cared. For questions and for pull requests they are most of the way there. A referee panel against a venue's written standard with a revise loop is not their product today |
| Code review companies | The pull request surface, per-seat contracts, several models behind one reviewer | For code, they are there. This design does not try to pass them |
| Small open tools | Cross-vendor code review through the same three CLIs, as MCP servers and plugins | Already shipped for code |

The honest reading: nothing here is a moat. For code this track would arrive last. For
documents it could arrive first in one small circle, and that is worth one week only
because it buys the engine its first outside users.

## What Is True Today

Probed on `main` at `2af5ad09c` on 2026-12-09, with stand-in reviewers on a closed `PATH`
and a clean environment. No call reached a model. The probe kit is kept, untracked, in the
design branch's worktree under `.tmp/review-panel-probes-2026-12-09/` (scratch, machine
paths); one command reruns P1 to P9 from the worktree root (P0, P10 and the SIGKILL half of
P5 were run by hand):

```bash
bash .tmp/review-panel-probes-2026-12-09/probe.sh /tmp/claude-1000/<a fresh short name>
```

| | Probe | Result |
| --- | --- | --- |
| P0 | `pytest tests/test_workflow_lisp_panel_review_example.py -q` | 6 passed: the tracked panel loop, three providers side by side, an invalid verdict, resume |
| P1 | `orchestrator compile review_panel.orc` on [the program below](#the-program) | Compiles on the unchanged engine: 9 effect sites (three vendors by three prompts). Records in lists in records, an enum severity, two injected documents, a path-typed input and seats as input data are all admitted |
| P2 | `orchestrator run review_panel.orc`: three vendors, two rounds, cross-examination | Exit 0 in about one second; 10 launches (3 reviews, 1 revision, 3 reviews, 3 cross-examinations); the typed result holds both rounds, the author's replies and the positions |
| P3 | A 74-line scratch renderer over `report_snapshot` and the dashboard's `render_markdown_preview` | One HTML file of 39 KB: no `<script`, no `<link`, no `src=`, no `href=`. Math in a verdict renders as MathML; HTML typed by a reviewer is shown as text |
| P4 | The same program with two seats | Exit 0, 2 launches: a smaller panel needs no other program |
| P5 | One reviewer exits 7; in a second run one is killed with SIGKILL | Run exits 1 with `provider_exit_nonzero` and a printed `resume` line; the other two verdicts are committed; `resume` launches only the dead seat and completes |
| P6 | `agy` absent from `PATH` | `run --dry-run` passes (exit 0); the run fails at launch with `[Errno 2] No such file or directory: 'agy'`. The engine does not check that a CLI is installed |
| P7 | A 376,893-byte subject as a `:doc` fill | The run exits 0. The prompt holds `(261833/376893 bytes)`: the document is cut at the 262,144-byte injection cap of [`specs/dependencies.md`](../../specs/dependencies.md) and no error is raised |
| P8 | A PDF as a `:doc` fill | `invalid_utf8_dependency`, exit 1 |
| P9 | A verdict whose severity is not in the enum | `provider_result_invalid`; the seat's result is not committed; the other two are; there is no retry inside the run |
| P10 | `git archive HEAD`, `pip wheel --no-deps`, install into a fresh venv, run the program with only the installed `orchestrator` on `PATH` | A 2.1 MB wheel; the panel runs outside the checkout. The `std/` modules ship as package data, so a packaged program can too |

Read in the code, not run:

- **Documents.** A `:doc` fill injects a UTF-8 file's bytes before the prompt
  (`orchestrator/deps/content_snapshot.py`); each call's memo row records the SHA-256 of
  every injected file under `input_parts`. The
  [drafting guide](../lisp_workflow_drafting_guide.md#authoring-prompt-fragments) states the
  slot kinds.
- **What the CLIs take as files.** From `--help` of the installed CLIs (Claude Code
  2.1.339, codex-cli 0.174.0, agy 1.5.24; no model call): `codex exec` attaches images
  only (`-i`); `claude` and `agy` have no flag that attaches a local document to a headless
  call. Each agent can read a file with its own tools after launch, and they differ in what
  they can read: a PDF named by path would be read three different ways.
- **Isolation.** `:parallel N :workspace E` launches each item in its own existing
  directory ([guide](../lisp_workflow_drafting_guide.md#173-parallel-map-target-237)). The
  provider templates pass their CLI's permission bypass (`orchestrator/providers/registry.py`):
  a seat is a directory and a prompt, not a confinement.
- **Usage and cost.** A call through a built-in `claude*`, `codex*` or `agy` name records
  `usage.json` ([contract](../../specs/providers.md#metered-templates-and-usage)); the read
  model gives tokens and priced cost per call. The packaged price table
  (`orchestrator/providers/price_table.json`, dated 2026-11-11) has Claude and OpenAI rows
  and no Gemini row: a Gemini seat shows tokens and cost `unknown`, and `--max-cost-usd`
  refuses a run that holds one.
- **Rendering.** `render_markdown_preview` in `orchestrator/dashboard/file_pages.py` is a
  plain function (CommonMark, tables, `$...$` to MathML, raw HTML off). It needs no server.
- **What the generic example lacks for this use.** A severity scale; a location; a standard
  as an input; the reviewers as data; the author's replies; a rule for a document that does
  not fit; any view of disagreement; a report a person can send.

## Contracts

Each is stated so that a test can check it. "Launch" means one start of a vendor CLI.

**C1. The command.**

```text
orchestrator review SUBJECT [--standard NAME|FILE] [--seat NAME=VENDOR:MODEL[:EFFORT]]...
                            [--rounds R] [--author VENDOR:MODEL[:EFFORT]] [--cross-examine]
                            [--single-vendor] [--out DIR] [--max-cost-usd USD]
orchestrator review --diff [RANGE] [the same options]
orchestrator review --resume DIR
orchestrator review --check
```

- It creates the review folder `DIR` (default `./<subject stem>.review`), runs the panel in
  it and writes `DIR/report.html`. A folder that exists is refused with the `--resume`
  line; nothing in it is overwritten.
- The folder holds `subject/`, `standard/`, `seats/<name>/`, `review_panel.orc`,
  `providers.json`, `inputs.json`, `.orchestrate/runs/<run_id>/` and `report.html`. The
  three engine files are written by the command and are what `orchestrator run`, `resume`,
  `report` and `dashboard --workspace DIR` read: the folder is an ordinary workspace.
- Exit status: 0 when every seated referee delivered a verdict in every round that ran,
  whatever the verdicts say; 1 when the review is incomplete (C8); 2 when the command
  refuses before any launch (C2, C6, an existing folder, a bad option).
- The user's file is read once and never written (C7).

**C2. The subject is one text, the same bytes for every seat, whole or refused.**

- A UTF-8 text file (Markdown, plain text, LaTeX source, source code) is copied to
  `subject/` unchanged.
- `--diff [RANGE]` writes the output of `git diff RANGE` (default: the working tree against
  `HEAD`) to `subject/change.diff`; `-` reads the subject from standard input. An empty
  diff is refused.
- A `.pdf` is converted once with `pdftotext -layout` to `subject/<stem>.txt`. When
  `pdftotext` is not installed the command refuses and names it. The report says the
  subject was reviewed as extracted text and that figures and typeset equations were not
  read. An author who has the LaTeX source should give that instead.
- Any other format (Word, slides) is refused with one line: export it to text or PDF.
- A subject that is not valid UTF-8 after these steps is refused.
- Subject plus standard above 200,000 bytes is refused before any launch, with both sizes
  and the limit. Nothing is ever truncated (P7 is the behavior this forbids).
- Every seat of a round is given the same subject bytes and the same standard bytes: the
  `input_parts` digests of those two files are equal across the round's review calls and
  equal to the files' SHA-256.

**C3. A standard is a plain file.** `--standard FILE` takes any UTF-8 Markdown file: a
referee guide of a journal, a code review checklist, a house style for memos. It is copied
to `standard/` and injected whole into every review prompt. It has no schema and no Lisp;
numbered rules are recommended so that a finding can cite one. `--standard NAME` selects a
packaged file: `paper` (a research manuscript), `change` (a code change), `memo` (a
business document). The default is `paper` for a file and `change` for `--diff`. The
report names the standard and prints its digest.

**C4. The verdict type.** Fixed by the packaged program and validated by the runtime
before anything reads it:

```lisp
(defenum Severity blocker major minor)
(defrecord Finding (severity Severity) (quote String) (claim String) (why String))
(defrecord Verdict (accept Bool) (summary String) (findings List[Finding]))
```

- `blocker`: the central claim is wrong or unsupported; `major`: must change before
  acceptance; `minor`: should change and does not block. The prompt states the rule
  "accept only if no blocker or major finding remains".
- `quote` is a short exact quotation of the passage the finding is about, or empty when
  the finding is about something missing. **The location is computed, not reported**: the
  report finds the quote in the subject by exact search and derives the line range. A quote
  that does not occur is shown as "quote not found in the subject" (C10). Referees quote
  reliably and count lines unreliably; a revision of round 2 has no line numbers to count.
- A verdict outside the type is not committed (P9).
- The report marks a seat whose `accept` contradicts its own findings.

**C5. Seats, and what isolation means.** A seat is data:
`(name, vendor, model, effort)`, with `vendor` one of `claude`, `codex`, `gemini`; at most
five seats. The default panel is one seat per vendor present, with models from one small
packaged table; `--seat` replaces it.

- Each seat launches in its own directory `seats/<name>`.
- In a review pass no seat's prompt contains any other seat's output of that round.
- A seat is not confined. It runs with its CLI's permission bypass and could read the
  folder, a sibling's committed result included. The report says so and cannot prove
  independence beyond what was sent.
- **The subject is trusted input.** Version 1 is for the user's own documents and changes.
  Text written by someone else can carry instructions to the referees, who can run
  commands. Reviewing untrusted input is a [non-goal](#non-goals).

**C6. Vendors present, and degradation.** Before any launch the command looks for each
seat's CLI on `PATH` (`claude`, `codex`, `agy`).

- A default seat whose CLI is absent is left out. The terminal and the report name the
  vendors seated and the vendors absent.
- A seat named with `--seat` whose CLI is absent is refused (exit 2).
- Fewer than two distinct vendors seated is refused (exit 2) unless `--single-vendor` is
  given. Then the panel runs, and the terminal and the report carry one line: "single-vendor
  panel: every referee is from one vendor".
- `orchestrator review --check` prints, per vendor, whether its CLI was found and its
  version line, and launches nothing.
- Presence is not login. A CLI that is installed and not logged in is a failed seat (C8)
  with the CLI's own message.

**C7. Rounds and their bound.** `--rounds R`, with R from 1 to 4; the default is 1.

- R = 1 is review only: there is no author and no file is written but the report. Launches:
  one per seat.
- R above 1 adds an author (`--author`, default the first seated vendor). After a round in
  which not every seat accepts, the author writes a revision as a new file under
  `subject/` and returns it with replies: a finding may be fixed or answered. The next
  round's referees are given the revision and the replies.
- The loop ends when every seat accepts or after round R. It always ends on a review, never
  on an unread revision.
- Launches of the review loop never exceed `R × seats + (R − 1)`.
- The user's original file is never written. The path of the last revision is printed.
- The author's vendor may also hold a seat. From round 2 on the report marks the seat whose
  vendor wrote the revision it is judging: in the committed studies a reviewer of the
  author's own model added nothing.

**C8. A seat that fails.** A seat fails when its CLI exits non-zero, times out (1,800 s a
call) or delivers a verdict outside the type.

- The other seats of the round finish and commit (runtime behavior, P5, P9).
- The command then runs `resume` once. Only failed seats are launched again.
- If a seat still fails, the command writes the report from what is committed, marks it
  **incomplete**, names the seat and the error code, prints the `--resume` line and exits 1.
- `orchestrator review --resume DIR` continues that run: no committed call is launched
  again, and the report is rewritten.
- An interrupt (Ctrl-C) ends the running seats, as `run` does, and the command exits 130
  with the `--resume` line. Nothing committed is lost.

**C9. The report.** `DIR/report.html` is one file with these sections, in order: the
header (subject name, size and digest; standard and digest; date; each seat's vendor, model
and effort; vendors absent; the single-vendor and incomplete lines when they apply; the
outcome line); the verdicts by round; where they disagree (C10); the cross-examination when
it ran (C13); what changed between rounds (the author's replies and a unified diff); usage
and cost (C12); the record (C11); the limits (referees are language models; the report
shows what they said, not whether it is true).

- Self-contained: the file has no `<script`, `<link`, `<iframe` or `src=`, and no `href=`
  other than to an anchor in itself. It renders with the dashboard stopped and the folder
  absent.
- Text from a referee, the author, the subject or the standard is escaped; Markdown in it is
  rendered by the existing `render_markdown_preview` in its inert form (no math, links and images
  as source text), and the page carries a content security policy that allows inline style only.
- It is a view. It is rendered from the read model (`report_snapshot`) and the folder's
  files, and nothing routes on it. `--resume` on a finished review rewrites it and launches
  nothing.

**C10. The disagreement view. Nothing is averaged.** For each round the report computes,
with no model call:

- the acceptance line: "all accept", "none accepts" or "split: k of n do not accept";
- the **passages**: findings whose located line ranges overlap form one row; each seat has a
  column holding its severity, claim and reason, or "raised nothing here";
- findings with an empty quote, as "about the whole document";
- findings whose quote was not found, listed apart;
- per seat, the count of passages that seat alone raised.

There is no merged score, no majority verdict and no synthesis by one model. Two findings
on different passages that mean the same thing stay two rows: grouping is by place, not by
meaning.

**C11. The record.** After a review the folder holds, for every launch: the composed prompt
(`prompt.txt`), the delivered result, `usage.json`, the output streams and the memo rows
with input and result digests. The report prints, per call: seat, round, attempt, the model
asked for and the model served, the digests of the subject and standard it was given, the
digest of its result, and in collapsed blocks the prompt and the verdict as delivered. It
prints the program's digest and the folder's path.

**C12. Usage and cost.** The report shows, per call and in total, tokens and the priced
cost from the packaged price table, and `unknown` cost for a model the table does not
price. `--max-cost-usd` is passed to the run unchanged and is refused, as the runtime
refuses it, for a panel with an unpriced model. A dollar figure is priced tokens, not a
bill.

**C13. Cross-examination (optional).** With `--cross-examine`, after the last round each
seat is given every verdict of that round and returns, per finding, a position: `uphold`,
`dispute` or `no_view`, with a reason. One more launch per seat. The report adds, under each
passage, the other seats' positions. A seat's position on its own finding is not shown.
This turns "raised nothing here" into a statement. It is the first task to cut if the plan
runs over.

## The Program

The whole application logic, as compiled and run in P1 and P2. It is a probe, not the
shipped text, and the prompts are placeholders: the plan's Task 2 writes them by the
[design lessons](../orc_workflow_design_lessons.md) (review criteria, not the author's
task; only findings that block, each naming what goes wrong; answered findings dropped).

```lisp
(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule review_panel)
  (import std/ask :only (ask))
  (export run)

  (defpath Subject :kind relpath :under "subject" :must-exist true)
  (defpath Standard :kind relpath :under "standard" :must-exist true)
  (defenum Severity blocker major minor)
  (defenum Stance uphold dispute no_view)
  (defrecord Finding (severity Severity) (quote String) (claim String) (why String))
  (defrecord Verdict (accept Bool) (summary String) (findings List[Finding]))
  (defrecord Revision (doc Subject) (replies String))
  (defrecord Position (seat String) (finding Int) (stance Stance) (why String))
  (defrecord Positions (items List[Position]))
  (defrecord Seat (name String) (vendor String) (model String) (effort String))
  (defrecord Round (doc Subject) (replies String) (verdicts List[Verdict]))
  (defrecord Outcome (converged Bool) (doc Subject) (rounds List[Round]) (final List[Verdict]))
  (defrecord Review (seats List[Seat]) (outcome Outcome) (positions List[Positions]))

  (defprompt judge (:fills (standard :doc Standard) (doc :doc Subject) (replies :text)) -> Verdict
    "Referee the injected document against the injected standard. ... The author's replies to earlier findings: {replies}")
  (defprompt revise (:fills (doc :doc Subject) (verdicts :value List[Verdict])) -> Revision
    "Revise the injected document as a new file under subject/. Fix each finding, or leave it and say why in your replies. ...\nReviews: {verdicts}")
  (defprompt examine (:fills (standard :doc Standard) (doc :doc Subject) (seats :value List[Seat]) (verdicts :value List[Verdict])) -> Positions
    "Other referees reviewed the injected document. For each finding give your position ...\nSeats: {seats}\nVerdicts: {verdicts}")

  (defproc seat-ask :forall (T) ((seat Seat) (prompt Prompt[T])) -> T
    (cond ((= seat.vendor "claude") (ask providers.claude seat.model seat.effort 1800 prompt))
          ((= seat.vendor "codex") (ask providers.codex seat.model seat.effort 1800 prompt))
          (else (ask providers.gemini seat.model seat.effort 1800 prompt))))

  (defworkflow run ((doc Subject) (standard Standard) (seats List[Seat]) (author Seat) (rounds Int) (cross Bool)) -> Review
    (let* ((outcome
             (loop/recur :max 4
               :state (loop-state (round Int 1) (doc Subject doc) (replies String "none") (history List[Round] (list :of Round)))
               :on-exhausted (record Outcome :converged false :doc s.doc :rounds s.history :final (list :of Verdict))
               (fn (s)
                 (let* ((verdicts
                          (list/map-effect ((seat seats)) :max 5 :parallel 5 :workspace (string/concat "seats/" seat.name)
                            (seat-ask seat (judge :standard standard :doc s.doc :replies s.replies))))
                        (history (list/append s.history (record Round :doc s.doc :replies s.replies :verdicts verdicts))))
                   (if (list/all (list/map ((v verdicts)) v.accept))
                     (done (record Outcome :converged true :doc s.doc :rounds history :final verdicts))
                     (if (>= s.round rounds)
                       (done (record Outcome :converged false :doc s.doc :rounds history :final verdicts))
                       (let* ((revision (seat-ask author (revise :doc s.doc :verdicts verdicts))))
                         (continue (loop-state :like s :round (+ s.round 1) :history history
                                     :doc revision.doc :replies revision.replies)))))))))
           (positions
             (if cross
               (list/map-effect ((seat seats)) :max 5 :parallel 5 :workspace (string/concat "seats/" seat.name)
                 (seat-ask seat (examine :standard standard :doc outcome.doc :seats seats :verdicts outcome.final)))
               (list :of Positions))))
      (record Review :seats seats :outcome outcome :positions positions)))
)
```

`providers.json` is the tracked example's:
`{"providers.claude": "claude_unrestricted_workspace", "providers.codex": "codex", "providers.gemini": "agy"}`.
The panel, the author, the rounds and the two paths arrive in `inputs.json`, which the
command writes. The typed `Review` is what the report renders; the report does not parse
identities to learn which verdict belongs to which seat and round.

## Mock: The Terminal

Every figure in the two mocks is invented.

```text
$ orchestrator review paper.tex --standard prl-referee-guide.md --rounds 2
panel    claude (claude-opus-5-5, high) · codex (gpt-6.2-astra, high)    2 vendors
absent   gemini: `agy` not found on PATH
subject  paper.tex   48,112 bytes   sha256 9f5bd35b23e7
standard prl-referee-guide.md   2,304 bytes   sha256 02c33bb2b826
folder   ./paper.review
round 1  claude   not accept   0 blocker  2 major  1 minor    6:12
round 1  codex    accept       0 blocker  0 major  3 minor    8:40
         split: 1 of 2 does not accept; 5 passages, 1 raised by both; 1 quote not found
revise   claude   subject/paper-r2.tex   replied to 1 finding     9:05
round 2  claude   accept       0 blocker  0 major  0 minor    4:02
round 2  codex    accept       0 blocker  0 major  1 minor    7:15
         all accept
usage    412,880 tokens   priced USD 3.87
revision ./paper.review/subject/paper-r2.tex   (paper.tex was not changed)
report   ./paper.review/report.html
```

A failed seat:

```text
round 1  gemini   failed   provider_exit_nonzero   retried once
incomplete: 2 of 3 verdicts. Continue with:  orchestrator review --resume ./paper.review
report   ./paper.review/report.html   (marked incomplete)
```

## Mock: The Report

```text
Review panel: paper.tex                                        2026-12-09
  subject   paper.tex · 48,112 bytes · sha256 9f5bd35b…
  standard  prl-referee-guide.md · sha256 02c33bb2…
  panel     claude (claude-opus-5-5, high) · codex (gpt-6.2-astra, high)
  absent    gemini (agy not found)
  outcome   all accept after 2 rounds

1. Verdicts
   Round 1   claude  not accept  0/2/1   "The scaling claim of section 3 is not derived…"
             codex   accept      0/0/3   "Fit to submit after small corrections."
   Round 2   …

2. Where they disagree                       Round 1: split, 1 of 2 does not accept
   passage          claude                              codex
   lines 212–218    MAJOR  The exponent is asserted…     raised nothing here
                    "we find the scaling ν = 2/3"
   lines 301–301    MINOR  Units missing                 MINOR  Units missing in Eq. 14
   whole document   raised nothing here                  MINOR  No data availability statement
   quote not found  MINOR  "as shown in Fig. 9" …        —
   raised by one seat only: claude 2 · codex 2

3. Cross-examination            (only with --cross-examine)
   lines 212–218  claude MAJOR  ·  codex: dispute, "the derivation is in the supplement, Eq. S4"

4. What changed between rounds
   Author's replies   "Left the Fig. 9 finding: the figure exists as Fig. 8; reference corrected."
   Diff round 1 → 2   unified diff of paper.tex against paper-r2.tex

5. Usage and cost     per call: seat, round, model served, time, tokens, priced USD or unknown; total

6. The record         per call (collapsed): prompt as sent · verdict as delivered · digests
                      folder ./paper.review · program sha256 … · continue or re-render:
                      orchestrator review --resume ./paper.review

7. Limits             Referees are language models. This report shows what each said and
                      where they differ. It does not say who is right.
```

## What The User Needs, As A Feature And As A Limit

Python 3.11 or later, the package, and at least two of `claude`, `codex` and `agy`
installed and logged in; `pdftotext` for a PDF and `git` for `--diff`.

- **Feature.** There is no server, no account and no key to create. The document goes to
  the vendors the user already works with and to nobody else: no third service receives an
  unpublished manuscript. Usage draws on the logins the user already pays for.
- **Limit.** Most researchers do not have two agent CLIs. The product reaches only those
  who do.
- **Limit.** It rests on each vendor allowing headless use of its CLI on a subscription
  login. Anthropic's help page for the Agent SDK (updated 2026-10-30, read 2026-12-09) says
  `claude -p` still draws on the plan's limits and that a change announced earlier, which
  would have metered it apart, is paused. A vendor can change this at any time; the terms
  for a tool handed to other people should be read by a lawyer before the outside cohort.
- **Limit.** Usage limits are the user's own. A seat cut off by a limit is a failed seat
  (C8) and is continued with `--resume` after the reset.

## The Experiment This Design Does Not Run

Whether a cross-vendor panel reviews better than a same-vendor panel is an experiment under
the [experiment rules](../../AGENTS.md), and this design and its plan contain none. The
plan's live checks report measure-free figures only. For the record, the experiment would
be: two arms with the same number of seats, tier and call budget, one seating three samples
of one vendor's model and one seating one model per vendor, on a task family of documents
whose required changes are known independently and arose naturally (an earlier version of a
document together with the referee reports or the corrected version that followed it;
never a flaw inserted by hand); the family qualified and the blind judge checked on known
controls under rules frozen before any spend; the measure a blind judgment of which known
required changes each panel raised and how many raised findings were wrong; a third arm of
the strongest single model alone, so that vendor diversity is not confused with model
strength as it is in the September studies; "better" read as Pareto dominance over quality
and priced cost. It needs its own plan, its own ledger and the owner's approval.

## What This Makes Harder Later

- **The verdict type becomes a public contract.** Standards, reports and users' folders
  depend on three severity names and four fields. A change needs a reader that still
  renders old folders.
- **Locations are quotes in a text.** A finding cannot point into a figure, a page of a
  PDF or a rendered equation. Native PDF review would need a second location form.
- **Three vendors are three branches of one `cond` and three externs.** A fourth vendor is
  an edit of the packaged program, and a folder made before it keeps its old copy.
- **A product command inside the engine's package** ties its releases to the engine's and
  to the engine's license. A folder written at one target cannot be resumed by a release
  that has retired it; its report stays readable.
- **The report embeds the prompts, which embed the subject.** Sending the report sends the
  manuscript. A redacted report is later work.
- **The default models are a table that ages** with every vendor release.
- **No confinement.** A later version for untrusted input (a contributor's pull request, a
  submitted manuscript) needs the isolation backend that `run` does not use today, or
  templates without the permission bypass, which cannot write the result file as delivery
  works now.
- **If the wedge works, the pressure is toward a hosted service** (no CLIs to install, an
  upload box, keys). That is a different product and gives up the one feature this has.

## Non-Goals

- A claim that a panel reviews better than one model, in any text or report.
- A synthesized or averaged verdict, a score, a recommendation written by a model.
- Untrusted subjects; confinement of referees.
- A GitHub Action or any CI integration. It needs credentials in CI and the pull request
  surface; `--diff` is the local half only.
- Word, slides, multi-file projects, figures, images.
- A server, accounts, telemetry, payment.
- New compiler or runtime behavior, a new dependency, retries inside the run, two-turn
  delivery for referees ([that design](provider_two_turn_contract_delivery.md) would give a
  correction turn; it is the first thing to try if live verdicts fail validation often).
- A generic HTML export of any run. The report is for reviews only.

## Spec Impact

Lands in the same change as the code that introduces each behavior:

- [`specs/cli.md`](../../specs/cli.md): the `review` command, its options, exit statuses,
  the folder layout and the statement that `report.html` is a view.
- A user guide, `docs/review_panel.md`: run a review, write a standard, read the report,
  continue after a failure. It is the copy-safe page.
- [`docs/capability_status_matrix.md`](../capability_status_matrix.md): one row.
- The route-readiness registry and the closed-program corpus test, if they require a row
  for a program shipped as package data.
- `pyproject.toml`: one package-data line for the program and the standards.
- No change to `specs/providers.md`, `specs/state.md`, `specs/io.md` or the frontend
  specification. If one becomes necessary the task stops.

Index, README and roadmap rows are added by the coordinator if the track goes ahead.

## Evidence Required Before Promotion

- An independent review of this page and the plan.
- The owner's word on the audience, the default seat table and the kill criterion.
- Task 1 of the plan demonstrated with stand-ins.
- The first live check (plan, L1), reported with measure-free figures.

Until then the command is for the owner's own use and for demonstration.

## Open Questions For The Owner

1. Researchers first, and the first ten from the owner's own circle: agreed?
2. The default seat table. This page uses the tracked example's models
   (`claude-opus-5-5`, `gpt-6.2-astra`, `gemini-4-neon`, effort `high`).
3. The package name. `pip install orchestrator` installs another project; the install line
   for the cohort is `pipx install git+<repository URL>` until a free name is chosen.
4. Whether a lawyer reads the vendors' terms before the tool is handed to others.
5. Whether the license (FSL-1.1-MIT) is the one wanted for a tool given to researchers.

## Alternatives Rejected

- **Ship it as a Claude Code workflow or plugin.** It would arrive inside a tool people
  already have, with the vendor's retries. But the agents are that vendor's models; another
  vendor's CLI could only be run from an agent's shell, so its verdict would pass through
  the first vendor's model, and the schema check would apply to the relay. That is the
  opposite of the product. A thin plugin that only calls `orchestrator review` may be worth
  having later as a way to be found.
- **Call the vendors' APIs, or one gateway, instead of their CLIs.** No CLIs to install, so
  it would reach far more researchers. Rejected for the test: it needs keys and per-token
  billing, which this repository rules out for its own calls; it gives up the agents'
  tools; and it is what the aggregators already do. It is the fork to take if the cohort
  says the CLIs are the barrier.
- **A chairman model that merges the verdicts.** One vendor's model would have the last
  word, and the disagreement, which is the product, would be summarized away.
- **Deduplication by meaning.** It needs a model call and makes the same objection.
  Grouping by place is deterministic and says what it is.
- **Line numbers reported by the referee.** Probed first; dropped. A revision has no line
  numbers, numbering it needs a command step and a boundary manifest, and a quote can be
  checked against the text where a number cannot.
- **One generated program per invocation.** Not needed: seats as input data serve any panel
  of up to five with one fixed program (P1, P4).
- **A PDF named by path for each agent to read.** Three CLIs would read it three ways, and
  two referees could not be compared passage by passage.
- **Engineers and the pull request first.** The larger market, and the one where this
  arrives last and does not own the surface.
- **`report --format html` for every run.** A different thing with a different reader; the
  dashboard already serves it.
