# Dashboard: The Workflow Source On The Run Page

Status: executed 2026-11-30 (on `main`; see the ledger). Implementation plan, written 2026-11-30 for the owner's request
"ui improvements eg orc code scroll highlight select by step interactive"
(the run dashboard, `orchestrator dashboard`). No provider call. The
dashboard's contract is in the [CLI specification](../../specs/cli.md)
(`dashboard`); this plan holds what exists, the decisions, the tasks and the
ledger.

## What exists

- The run page (`orchestrator/dashboard/run_page.py`) has two columns: the
  steps, and a panel for the selected step with five tabs (Activity, Prompt,
  Result, Errors, Chat). A step is selected by a link
  (`?step=<identity>&tab=<tab>`); a live run's page reloads every 5 seconds.
- The page shows no workflow source. A reader who wants to know which form
  ran a step opens the `.orc` file elsewhere and matches names by eye.
- The dashboard serves no script: its content security policy has
  `script-src 'none'`, and the specification says its routes are "GET only,
  read-only, no script".
- Every run directory holds `closed_program.json`, the program the run
  executes. Its `sites` table lists each effect site as
  `(definition, path)`, for example
  `("workflow:seeded::run", "loop:s[*] / fable / body / #1 / body / par-map:dir[*] / #1")`;
  a step's identity is such a path with the indices filled in
  (`loop:s[1] … par-map:dir[0]`). The program's nodes carry a `site`
  annotation and an `@` provenance whose `span` is the authored form's start,
  `file:line:column`.
- `state.json` records `workflow_file` and `workflow_checksum` (SHA-256 of
  the entry source).
- The lexical classes of the language exist twice already: the reader, and
  the Vim syntax file generated from the form registry
  (`orchestrator/lsp/vim_syntax.py`).

## Approach

A sixth tab, **Source**, in the selected step's panel: the `.orc` file that
holds the form which ran the step, coloured, with that form marked and
scrolled into view; each form that is an effect site links to its step.
Everything is rendered by the server and driven by links and CSS, so the
no-script rule stays.

What this makes harder:

- The dashboard reads source files from disk, a new kind of file read for
  it. The read is confined (below); a later wish to show sources elsewhere
  must keep the same confinement.
- The marks depend on the closed program's node shape (`site`, `@` and its
  `span`). A change to that shape drops the marks; the tests over a real
  compiled run are the guard.
- Each click is a page load. Without script there is no scrolling of the
  code without a navigation, and a live run's reload every 5 seconds returns
  the code to the selected form.
- A third place knows the language's lexical classes unless the reader's
  own tokens are reused; the task says which.

## Decisions

1. **No script.** The policy and the specification sentence are unchanged.
   Selection is a link; scrolling is the URL fragment; marking is a class the
   server writes; hover marking is CSS.
2. **A tab, not a third column.** The steps stay on the left and the code is
   on the right, so a step and its form are seen together; the output tabs are
   one click away. The step list's links keep the current tab, so with Source
   open, clicking steps walks through the code. Above the code, links to the
   previous and the next step in the step list's order, with the position
   (`3 of 8`) and the step's label between them, keep the tab and the
   fragment; at an end the link is plain text. They are how a reader walks a
   long run whose selected row has scrolled out of its column (decision 9).
3. **Step to form.** The step's identity is joined to its site row by the
   runtime's own rule for a site path (the function the runtime or `resume`
   uses; no pattern written for the dashboard), the site to its node in the
   program that ran the step (the row's `program` in a run with several, the
   recorded `closed_program.<digest>.json` checked against that digest; else
   `closed_program.json`), the node to its `@` span, a relative file joined to
   the workspace root and a span holding a NUL counted as none. The form's end is
   the matching parenthesis, found over the same tokens that colour the file.
   A step whose node has no span (a form a macro produced, a generated
   procedure) shows the entry file unmarked and a line that says no source
   position is recorded for it.
4. **Which file.** The file the step's span names; without a selected step
   or a span, the run's entry file. A file is read only when its resolved
   path is inside the run's workspace root (by the dashboard's existing file
   policy, symbolic links included) or inside the packaged standard-library
   root. Any other path is named and not read.
5. **A changed file.** For a step of the run's first program, when the entry
   file's SHA-256 differs from the run's `workflow_checksum` (a `rebased`
   record carries none for a later program), a line above the code says the file changed after the
   run and positions may not match; the code is still shown, without marks.
   A file other than the entry file has no recorded checksum: a line says its
   text is the current file's. (If the closed program records a hash for it,
   use that instead and say so in the ledger.)
6. **Form to step.** A site's form is wrapped in a `span`; its head atom is
   the link. The link selects the latest step of that site (a loop or a map
   runs a site many times) and keeps the Source tab. A site no step has
   reached yet is marked as not run and has no link.
7. **Marking.** The selected step's form has the selected class and the
   fragment's `id`; every other form of a site that has run has a quieter
   mark, with its status (completed, failed, running) as in the step list's
   icons. Hovering a step row marks its form and hovering a form marks its
   step rows, by one generated CSS rule per site with `:has()`; a browser
   without `:has()` loses only the hover.
8. **Colours.** Comments, strings (with escapes), numbers, keywords, and form
   heads by the form registry's kind, the classes of
   `orchestrator/lsp/vim_syntax.py`. Reuse the reader's tokenizer if it gives
   token spans for a whole file, including one the reader would refuse later
   (an unclosed form must still be shown, as plain text from the failure on);
   otherwise one small lexer in the dashboard package, with the head table
   imported from the registry, not copied. Line numbers are shown; a line is
   addressable (`#L21`).
9. **Size and layout.** The page must not jump. On a viewport wider than
   720 pixels the page with the Source tab is one screen tall: the header bar
   and the summary stay, the steps and the panel fill the remaining height and
   scroll each on its own, and the code takes the panel's remaining height, so
   the fragment moves only the code, bringing the selected form into view with
   some lines of context above it (`scroll-margin-top`). To leave the code room,
   that layout leaves out the panel's file list and the sections below the
   columns (they are on the other tabs) and the tab bar's unmasked-output
   label. A narrower viewport keeps the page's flow with the code in a box at
   most 70% of the viewport tall. Long lines wrap with a hanging indent, their
   continuation rows ticked in the gutter. All of it is CSS scoped by
   `:has(.code)`; no other tab changes. A file above the dashboard's existing
   preview size limit is not rendered; the line says so and links the file.
10. Everything shown is escaped; the source is text, never markup.

## Tasks

Tests first and failing first, in the style of `tests/test_dashboard_pages.py`
and `tests/test_workflow_evaluated_dashboard.py` (a run produced by the real
compiler and a stand-in provider; assertions on the page's structure, never
on prompt text).

1. Step to form: for a run of a workflow with a loop, a map and a call into a
   second module, each step's Source tab marks the form at the right line and
   column, and the form's extent ends at its closing parenthesis (a string
   holding `)` and a comment holding `(` inside it).
2. The tab and its links: Source is a tab; the step list keeps the tab; a
   site's head links to its latest step with the fragment; a site not run has
   no link; hover rules exist for each site.
3. Confinement and staleness: a span naming a file outside the workspace is
   named and not read (a `closed_program.json` edited to name `/etc/hostname`,
   and a symbolic link inside the workspace pointing out of it); a changed
   entry file shows the line and no marks; a missing file shows a line.
4. Escaping and the policy: a source holding `<script>` and `&` is shown
   escaped; the response's policy header is unchanged.
5. Colours: literal `(text, class)` rows for one line of each kind.
6. Docs: the `dashboard` part of `specs/cli.md` (the tab, what it reads, the
   confinement), [monitoring](../workflow_monitoring.md), the
   [capability matrix](../capability_status_matrix.md#run-visibility) row,
   this plan's ledger.
7. Smoke: a dashboard from the worktree on a free loopback port over a real
   workspace, the Source tab of a finished run fetched, and a headless
   Chromium screenshot of it at 1440 by 900 kept for the coordinator.

## Not selected

- Script of any kind; scrolling the code without a page load.
- Source on the run list, in `report`, or for a retired run.
- Editing, or opening the file in an editor.
- Types, hover text or go-to-definition in the browser (the language server
  has them in the editor).

## Ledger

| Date | Entry |
| --- | --- |
| 2026-11-30 | Plan written. Decisions 1 to 10 taken by the coordinator; decision 1 (no script) keeps the specification's rule and is the one the owner may want otherwise. Branch `dashboard-source-pane`. |
| 2026-11-30 | Built (tasks 1 to 7). One module, `orchestrator/dashboard/source_view.py` (the lexer and the step-to-form join); `run_page.py` adds the sixth tab and the rows' site classes; the selection link moved to `effect_html.select_href` (shared by the run page and the tab; the Source tab's links end in `#form`); the stylesheet in `file_pages.py` holds the code box, token and mark rules. Tests: `tests/test_dashboard_source_tab.py` over a real compiled run (a step, a loop, a map, a call into a second module), the stand-in live run, and the lexer. Find-first answers. (1) Step to site: no function maps an identity to its site row as such; the runtime's lookup is `memo_reducer.class_in` (the identity, else the identity with `[n]` replaced by `[*]`), used with `machine.site_nodes(program)`, which `recovery._changed_sites` also uses and which keys each node by its full identity (entry or call frame, then the definition-local `site`). The dashboard calls the two; `class_in`'s type was widened from classes to any site-table value, its behaviour unchanged. (2) Site to span: every `perform` node carries `site` (definition-local, written by `assign_sites`) and `@` = `{"form": [...], "span": "<absolute file>:<line>:<column>"}`, line and column from 1 at the form's `(`; checked on run `20261130T214505Z-0d8661` (35:27, 40:27, 51:21 of `discuss/seeded.orc`, each a `provider-result`). The span sits outside the program digest, so `closed_program.json` is read with `ClosedProgram.from_artifact` and its spans are treated as untrusted. (3) Tokens: the reader (`reader._Reader`) keeps no comments and raises at the first error, and the language server's tokens need a compile; so one regex lexer in the dashboard, whose head classes come from `orchestrator.lsp.vim_syntax.head_group` (imported). An unclosed form's mark runs to the end of the file; an unterminated string ends at its line. Decision 5: the closed program records no hash for an imported file, so the line for it stands. Decision 3 reading: "the entry file unmarked" leaves the other sites' marks and marks no form as selected. Visual checks at 1440 by 900 led to a hanging indent for wrapped lines (`--i` per line), a wider code column while the tab is shown (`.columns:has(.code)`), and the selected form's line numbers in blue with a bar. Following the fragment scrolls the window as well as the code box, so the summary and tabs scroll out of view; without script that is the cost of decision 1. A rebased run is read from its first program (`closed_program.json`): when its entry file was edited it differs from the recorded checksum and is shown unmarked; a rebase that changed only a manifest keeps the first program's positions, which then still match the file. |
| 2026-11-30 | Revision after an independent review (verdict "merge after fixes"; confinement held against every attempt, escaping complete) and the coordinator's reading of the screenshots; decisions 2, 3, 5 and 9 above now say what was built. Fixed: a span holding a NUL (which crashed the tab for every step) counts as no span; each row is read in the program that ran it, a later program verified by its digest with `authority.verified_program` the way the runtime reads it, so a step added by an accepted change is marked in the edited file (a real `resume --accept-changes=TOKEN` run in the test); the header's checksum is compared only for the first program, as a `rebased` record carries none, and a file of a later program is shown with marks and the current-text line (detecting an edit after a rebase would need the rebase to record the source's checksum, a runtime change not made here); a relative span is joined to the workspace root for both the read and the marks; a NUL in the text shows as U+FFFD; the annotation change to `memo_reducer.class_in` is reverted (no type checker gates the repository; the call works on the node table unchanged). New tests: the standard-library read (failing when its fallback is removed), the size-limit line and its link, a directory-level symbolic link and a `..` span, an entry file outside the workspace named by the header, the failed and running tones, an unclosed form and string, a CRLF tab-indented source, the walk links at the first, a middle and the last step. Usability: the one-screen layout (decision 9), measured over the DevTools protocol on the `ptycho-2026` runs: the window does not scroll at 1440 by 900 or 1024 by 700, header, summary, tab bar and the top of the step list stay in view, and the selected form sits about four lines below the code box's top; previous and next links (decision 2); wrapped rows ticked in the gutter. |
| 2026-11-30 | On `main` (`b4d78c6e6`). Independent review: "merge after fixes"; file confinement held against every attempt and escaping was complete; the fixes are the rows above. Whole suite on the branch: 26,426 passed, 6 failed, none in the dashboard (the four `nanoBragg` harness tests that fail in any worktree; `test_observed_nonstream_timeout_is_not_blocked_by_unread_large_stdin[False]` and `test_k4_inherits_visit_charge_but_not_previous_ordinal_release[10]`, timing tests that pass when rerun alone; load average 60 to 80). After merging `main`: 335 dashboard tests passed. A dashboard started before the merge keeps its loaded code and shows the tab after a restart. |
