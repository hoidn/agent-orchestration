# Review Panel: Referee A Document With Several Vendors' Agents

**Status: current guide; not yet run against real agents.** So far the
command has run only with stand-in referees: no vendor's real CLI has been
seated, so how long a review takes, what it costs and how a CLI that is not
logged in behaves have not been measured. In the current version the Gemini
seat does not deliver: in the first live check `agy` wrote its verdict under
the seat's own directory, where the run does not look, and the seat failed.

`orchestrator review` seats agents from different
vendors (Claude, Codex, Gemini through `agy`) as referees of one document or
one change. Each referee works alone, in its own directory, against a written
standard, and returns a typed verdict. The command writes one HTML report:
what each referee said, where they disagree, what changed between rounds,
what it cost, and the record of every call. You need no Workflow Lisp. The
command's contract is in [the CLI spec](../specs/cli.md#review-panel-orchestrator-review);
what a referee can reach is in [the security spec](../specs/security.md#review-panel-orchestrator-review).

The commands below marked for it are run by
`tests/test_review_panel.py::test_guide_commands_run_as_written`, with stand-in
referees in place of the vendors' CLIs.

## What you need

- Python 3.11 or later and the package (`pip install ./agent-orchestration`
  from a clone gives you the `orchestrator` command).
- At least two of the vendors' CLIs installed and logged in: `claude`
  (Claude Code), `codex` (Codex CLI) and `agy` (Gemini). The command uses each
  CLI's own login and asks for no key. Usage counts against those logins.
- `pdftotext` (poppler-utils) to review a PDF, and `git` to review a change.

See what the command will find:

<!-- run -->
```bash
$ orchestrator review --check
```

It prints, per vendor, whether its CLI is on `PATH` and its version. Found is
not logged in. A CLI that is not logged in is expected to fail its seat, with
the CLI's own message in the report; that has not been checked against the
real CLIs.

## Run a review

<!-- file: note.md -->
```markdown
# A note

Line three claims x = 2.

Line five cites nothing.
```

<!-- run -->
```bash
$ orchestrator review note.md
```

The command makes the folder `note.review`, seats one referee per vendor
whose CLI it found, and prints a line as each referee starts and delivers.
At the end it prints a summary. This one was captured from a run with
stand-in referees, which return scripted verdicts and fixed usage in a
fraction of a second. The time and usage of real referees have not been
measured, and your findings will differ:

```text
panel    claude (claude-opus-5-5, high) · codex (gpt-6.2-astra, high) · gemini (gemini-4-neon, high)    3 vendors
subject  note.md   61 bytes   sha256 9f5bd35b23e7
standard paper.md   705 bytes   sha256 78f4a4d0b3eb
folder   note.review
round 1  claude   not accept   0 blocker  1 major  1 minor    0.2s
round 1  codex    accept       0 blocker  0 major  1 minor    0.1s
round 1  gemini   not accept   1 blocker  0 major  1 minor    0.3s
         split: 2 of 3 do not accept; 2 passages, 1 raised by more than one seat; 1 about the whole document; 1 quote not found
usage    44 tokens   priced at least USD 0.000209   (2 calls unknown)
report   note.review/report.html
```

Open `note.review/report.html` in a browser. It is one file with no script
and no link out, so you can send it as it is (but see `--no-prompts` below).
The exit status is 0 when every referee delivered a verdict, whatever the
verdicts say.

## What the report says

- **Verdicts.** Per round, each referee's accept or not, its findings by
  severity (`blocker`: the central claim is wrong or unsupported; `major`:
  must change before acceptance; `minor`: should change and does not block)
  and its summary. A verdict that accepts while holding a blocker or major
  finding is marked as contradicting itself.
- **Where they disagree.** Nothing is averaged and no model merges the
  verdicts. Each finding quotes the passage it is about; the report finds the
  quote in the document and groups findings whose lines overlap into one row,
  with a column per referee. A quote found only after collapsing whitespace
  and soft hyphens says so. Findings about something missing are listed as
  "about the whole document", and quotes that are not in the document are
  listed apart. Two findings on different lines that mean the same thing stay
  two rows: grouping is by place, not by meaning.
- **Usage and cost.** Tokens and a price per call from the packaged price
  table: priced tokens, not a bill. A model the table does not price shows
  `unknown`; the default Codex and Gemini models are not priced.
- **The record.** Every call with the digests of the files it was given, and
  the prompt and result as delivered.
- **Limits.** Referees are language models. The report shows what each said
  and where they differ; it does not say who is right.

## Choose the standard and the referees

A standard is a plain Markdown file of numbered rules, given whole to every
referee: a journal's referee guide, a review checklist, a house style.

<!-- file: guide.md -->
```markdown
# House guide

1. Every claim cites a source.
2. Every symbol is defined before it is used.
```

<!-- run -->
```bash
$ orchestrator review note.md --standard guide.md --out note-guide.review
```

Without `--standard` the packaged `paper` standard is used (`change` for a
diff); `--standard memo` selects the one for a business document.

The default referees use a strong model of each vendor at effort `high`:
`claude-opus-5-5`, `gpt-6.2-astra` and `gemini-4-neon`, each vendor's costliest
choice per call; what a review costs with them has not been measured. Seat others with `--seat NAME=VENDOR:MODEL[:EFFORT]`
(at most five; vendor `claude`, `codex` or `gemini`):

<!-- run -->
```bash
$ orchestrator review note.md --seat claude=claude:claude-haiku-5-5:low --seat codex=codex:gpt-6-luna:low --out note-cheap.review
```

A panel needs two vendors. With only one CLI installed, `--single-vendor`
runs it anyway and the report says so.

## Rounds with an author

`--rounds R` (up to 4) adds an author, by default the first referee's vendor
and model (`--author VENDOR:MODEL[:EFFORT]` to choose). After a round in which
not every referee accepts, the author writes a revision as a new file in the
folder's `subject/` and replies to the findings; the next round reviews the
revision with the replies. Your own file is never changed. The report shows
the replies and a diff, and marks a referee of the author's vendor, since it
judges its own vendor's text.

<!-- run -->
```bash
$ orchestrator review note.md --rounds 2 --out note-rounds.review
```

`--cross-examine` adds one call per referee after the last round: each says
whether it upholds or disputes the others' findings, shown under each finding.

## Review a change

In a git repository, `orchestrator review --diff` reviews the working tree
against `HEAD`, and `orchestrator review --diff main...HEAD` a range, against
the `change` standard. `orchestrator review -` reads the document from
standard input.

## When a referee fails

A referee fails when its CLI exits with an error, takes longer than 30
minutes or returns a verdict that does not fit the type. The others finish.
The command retries the failed referee once; if it fails again, the report is
written from what was delivered, marked incomplete with the referee and its
error, and the command exits 1:

```text
round 1  gemini   failed       provider_exit_nonzero   after 2 attempts
incomplete: 2 of 3 verdicts in round 1; round 1 gemini: provider_exit_nonzero. Continue with: orchestrator review --resume note.review
```

Fix the cause (a login, a usage limit that has reset), then continue. Only the
missing referee is called again; the report is rewritten:

<!-- run -->
```bash
$ orchestrator review --resume note.review
```

Ctrl-C, closing the terminal or a dropped ssh session (SIGHUP) and SIGTERM
all do the same: the running referees are stopped, the report of what was
delivered is written and the same `--resume` line is printed (exit 130, 129
or 143). Nothing already delivered is lost. If the command itself is killed
(`kill -9`, or its output piped into a command that exits early), the
referees are stopped too, on Linux, but no report is written: run
`orchestrator review --resume note.review` to finish it.

## Limits

- **Size.** The document and the standard together may be at most 200,000
  bytes. A longer one is refused, never cut: review it in parts.
- **PDF.** A PDF is converted once to text with `pdftotext -layout`, and every
  referee reads the same text. Figures and typeset equations are not read;
  give the LaTeX source if you have it. Word files and slides are refused:
  export them to text or PDF.
- **Absent vendors.** A vendor whose CLI is not installed is left out, and
  the terminal and the report name it.
- **A referee is a directory, not a sandbox.** Each CLI runs with its own
  permission checks bypassed, in its own directory of the folder. It can read
  anything you can, another referee's delivered verdict included. Review only
  your own documents: text written by someone else can carry instructions to
  agents that can run commands.
- **The report holds the document.** By default it embeds every prompt, and
  the prompts hold the document. `--no-prompts` leaves out the prompts,
  the results as delivered, the diffs and the error output of failed calls.
  What the referees and the author wrote stays, and it can quote your
  document at any length.
- **Spend.** `--max-cost-usd USD` stops the review before a call once the
  priced usage reaches the cap. It is refused when a referee's model is not in
  the price table. Neither default Codex model (`gpt-6.2-astra`) nor default
  Gemini model (`gemini-4-neon`) is priced, so the cap is refused for the
  default panel: to cap spend, seat priced models with `--seat`, and leave
  Gemini out.
- **The folder is an ordinary workspace.** `orchestrator report` and
  `orchestrator dashboard --workspace note.review` read it.
