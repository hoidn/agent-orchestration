# Provider slash commands in Workflow Lisp

## Decision

The owner chose `(providers.codex /review focus)` for reusable skills and
headless built-ins. Use the provider call position with one bare command
token, zero or one String expression, and the usual optional `:model`,
`:effort` and `:timeout-sec` policies. For example, a procedure that
takes a Provider can run `(p /skill:triage log)`. A quoted string remains
an ordinary prompt. Division and ordinary procedure calls keep their meaning.

Use the checked provider effect, with `prompt = {"slash_command": "/review"}`,
an optional String input and a String result. Preserve ordinary program
fingerprints. Record the exact request, declaration, inputs and policy for
replay. The coordinator writes the final text as a JSON string after a
successful, complete transport. No file contract, injected context, chat,
second turn or shell parsing. An Agent requires a receipt inside its prompt,
and a typed record requires output instructions. Exclude both here.

| Transport | Headless behavior |
| --- | --- |
| Claude and agy | Native slash line, including namespaced commands. The CLI owns lookup and may treat unknown names as text. |
| Codex | Native `exec review` with custom instructions on stdin or `--uncommitted` when empty. Translate `/skill:name` into the native `$name` mention. Refuse other names. |
| Pi | Native `/skill:name` or `/template` with just the matching discovery flag relaxed. Preserve other opt-outs. |
| Other transports | Refuse before an attempted launch. No guessing by executable name or fallback for custom bindings, unmetered twins or pinned OMP lanes. |

Validate this table with the installed tools. If a CLI offers no reliable
dispatch, narrow its entry and document the evidence. No new language
version, command registry, local skill interpreter, provider defaults or
terminal automation. Provider configuration and discovered skill contents
stay external to the workflow closure. Use trusted project directories only.

## Implementation and checks

- [x] **1. Compiler.** Add failing compilation and malformed closed-node
  checks. Implement the chosen syntax in the existing callable provider
  path, including lexical provider values, diagnostics, source sites, WCC,
  closure checks and unsupported planning modes. Check ordinary calls and
  hidden-effect rules. Compile old and new forms with narrow pytest selectors.
- [x] **2. Provider dispatch.** Test and implement the built-in capability
  check and native invocation in registry, executor and adapters. Keep
  structured evidence and the final text distinct. Verify flags, arguments,
  failure handling, normal provider calls and optional adapter isolation.
- [x] **3. Integration.** Connect evaluation, delivery identity, dispatch
  preflight, result publication and recovery. Exercise public CLI compile,
  run and resume with recording stand-ins on a closed PATH. Verify refusal,
  result ownership, missing terminal, CLI failure and memo reuse.
- [x] **4. Authoring and verification.** Update the drafting guide, language
  and provider contracts and capability matrix. Run the example and a
  generated compiler differential against main. Collect changed test modules,
  run focused modules, the random tenth and the full suite under tmux.
  Commission independent review and recheck corrections before delivery.

Use subagent-driven development, test-first changes and scoped commits in
the isolated worktree. Run every command from the repository root. Keep
existing local edits intact.

## Experiment ledger

Functional checks only. No quality comparison, judging or external publishing.
Automated tests use only local stand-ins. Reserve at most three Claude Code
calls (`claude-haiku-5-5`, low effort), three Codex calls (`gpt-6-luna`,
low effort) and two agy calls (`gemini-3.8-flash`, low effort) for isolated
dispatch checks with subscription logins. Limit each to 120 seconds.
Count every dispatched attempt including a cutoff against the cap. Pause
that provider on a usage limit. Record actual calls and token evidence here.
Pi and OMP have no live spend authorized. Initial spend is zero.

The first agy launch returned an invalid model error before a turn. The
installed agy 1.6.4 omits Flash from `agy models`. Use `gemini-4-hydrogen`
with low effort for the second reserved call, with the same timeout and cap.
This changes the isolated check only. Keep the registry defaults intact.

### Dispatch evidence and cost

The host ran all eight reserved attempts in disposable repositories with
subscription logins. No rate-limit cutoff occurred. Counts below are
uncached input, output, cache read and cache write, in that order.

| Launch | Run | Tokens | Outcome |
| --- | --- | --- | --- |
| Codex 0.180.0, focused review | `20261227T011916Z-57qrsw` | nested usage unavailable | Native review returned text |
| Codex, uncommitted review | `20261227T012220Z-l33tvx` | nested usage unavailable | Native review returned text |
| Codex, skill | `20261227T011948Z-pq53jr` | 3916 / 14 / 9600 / 0 | Skill returned the fixture marker and argument |
| Claude Code 2.1.358, skill | `20261227T011934Z-5kzm8y` | 2 / 257 / 11901 / 20030 | Skill returned the marker and argument |
| Claude Code, `/context` | `20261227T012046Z-6mxs0w` | no usage rows | Local context report |
| Claude Code, unknown command | `20261227T012602Z-buxzoz` | 2 / 150 / 11901 / 20492 | CLI spent a turn on a typo. The corrected implementation refused this recorded response. |
| agy 1.6.4, Flash | `20261227T012034Z-xnhzq7` | no usage rows | CLI rejected the model and effort |
| agy, Hydrogen | `20261227T012123Z-u9ywzl` | 13616 / 99 / 0 / 0 | Skill returned the marker and argument |

The [packaged rates](../../orchestrator/providers/price_table.json) dated
2026-11-11 price the three metered Claude and Codex skill or typo calls at
$0.00904092 combined. This is a partial token-cost estimate. The table
has no Hydrogen price. Both Codex review envelopes returned zero counters
for the outer turn, with no accounting for nested work. The runtime now
marks those rows incomplete and blocks that route under a spend cap.

The final CLI replay used all seven completed captures with a closed
provider path. It reproduced six exact String results, rejected the
unlisted Claude command and ran the guide example. Pi 0.84.2 expanded a
skill and a prompt template through its installed local implementation.
Pi transport and recovery checks used stand-ins. No Pi or OMP model ran.
Only synthetic test data belongs in the repository.

## Verification

Independent review approved `2c68a7b37` after checking that a Codex tool
call or an unfinished reply invalidates earlier progress text. A completed
reply after a tool remains eligible.

- All 182 tests in the six changed modules passed on Python 3.13.
  The 10% sample (seed `995661`) passed 2,975 tests with 85 skips.
  The full suite passed 30,054 with 1,022 skips and two expected failures.
- The compiler matched `main` at `829f1582d` on 231 generated pre-existing
  forms, including division, bound names and quoted slash prompts.
  Both revisions accepted 161 cases and rejected 70.
- The full, core and Pi packages built. Stand-ins confirmed the full
  distribution supports Codex and Pi, core plus Pi dispatches a skill,
  and core alone diagnoses both missing adapters before launch.
- In a copy with the owner's local changes, 322 provider and recovery
  tests passed. The CLI also ran a reusable `Provider` procedure over
  three isolated workspaces with two workers, returning results in order.
