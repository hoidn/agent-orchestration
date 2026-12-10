# Notes on the harness language

`parent.orc` is a harness program: it runs agents and commands on one task in one repository. `examples/` holds two
other harness programs in the same language and style. Your program is run the same way on tasks like those in
`trials.md` and is judged by a verifier that no step can see.

## Two rules

1. Keep `(defmodule NAME)` as it is in `parent.orc` and the entry `run ((task String) (repo String)) -> Outcome`.
2. Name no task: the program must work for any task it is given.

## The stage style

1. The body of `run` is one `let*` whose bindings are the stages, followed by one tail expression.
2. An agent call is `(provider-result providers.<vendor> :prompt (P :task task :repo repo :notes X) :model "..."
   :effort "..." :timeout-sec N)`, its settings as literals.
3. `notes` is the one context slot of every prompt: `""` or `binding.field`.
4. Roles return their own records: `Plan (summary steps)`, `Change (summary detail)`, `Fix (summary cause)`,
   `Review (ok findings)`; checks return `CheckReport (passed failing excerpt)`, the routing signal `Signal (files)`.
5. The stage that makes the change is the binding `draft`.
6. The tail is `(variant Outcome DONE :summary draft.summary)` or a check-and-repair `loop/recur` as in
   `examples/`.

## Forms

The forms the programs here use: `defrecord`, `defunion`, `defprompt` (with `:fills` and a returned record),
`defworkflow`, `let*`, `provider-result`, `command-result`, `if`, `=`, `variant`, `loop/recur` with `:max`, `:state`,
`loop-state`, `:on-exhausted`, `fn`, `done`, `continue`. These also work:

- a stage whose value is `(if COND (provider-result ...) (provider-result ...))`;
- `(if (> signal.files 20) X Y)` on a command's typed result;
- `:notes ""`;
- `cond`, `match` on a union, and `list/map-effect` with `:max`.

## Commands

Only these commands exist; the program names them as the examples do.

| Name | argv | Returns |
| --- | --- | --- |
| `dev-check` | `("python" "dev_check.py")` | `CheckReport (passed Bool) (failing List[String]) (excerpt String)` |
| `save` | `("python" "ws.py" "save" NAME)` | `String`, the saved tree |
| `restore` | `("python" "ws.py" "restore" NAME)` | `String`, the restored tree |
| `signal` | `("python" "ws.py" "signal")` | `Signal (files Int)`, the number of files in the tree |

`dev-check` is the visible check. `save` and `restore` keep and put back the working tree under a name, so candidates
can take turns in one repository.

## Worker models

| Vendor | `providers.<vendor>` | `:model` |
| --- | --- | --- |
| Claude | `providers.claude` | `claude-haiku-5-5`, `claude-sonnet-5-5` |
| Codex | `providers.codex` | `gpt-6-luna` |

`:effort` is `low`, `medium` or `high`.
