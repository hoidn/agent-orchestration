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

- [ ] **1. Compiler.** Add failing compilation and malformed closed-node
  checks. Implement the chosen syntax in the existing callable provider
  path, including lexical provider values, diagnostics, source sites, WCC,
  closure checks and unsupported planning modes. Check ordinary calls and
  hidden-effect rules. Compile old and new forms with narrow pytest selectors.
- [ ] **2. Provider dispatch.** Test and implement the built-in capability
  check and native invocation in registry, executor and adapters. Keep
  structured evidence and the final text distinct. Verify flags, arguments,
  failure handling, normal provider calls and optional adapter isolation.
- [ ] **3. Integration.** Connect evaluation, delivery identity, dispatch
  preflight, result publication and recovery. Exercise public CLI compile,
  run and resume with recording stand-ins on a closed PATH. Verify refusal,
  result ownership, missing terminal, CLI failure and memo reuse.
- [ ] **4. Authoring and verification.** Update the drafting guide, language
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
