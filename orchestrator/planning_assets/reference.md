# Writing a plan

A plan is one Workflow Lisp file. It is compiled before anything runs, and a
person reads a summary of it before approving it. Write the whole file; do not
wrap it in a code fence. A comment starts with `;`.

## Fixed parts

```lisp
(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule plan)
  (export run)
  ; type declarations, then prompts, then:
  (defworkflow run ((job String)) -> ResultType
    body))
```

`run` takes exactly `((job String))`: the job as the person wrote it.

## Types

`String`, `Int`, `Float`, `Bool`, `List[T]`, and the records and unions you
declare. There is no null value and no optional field.

```lisp
(defrecord Verdict (accept Bool) (findings List[String]))
(defunion StepResult (DONE (summary String)) (BLOCKED (reason String)))
```

Build values with `(record Verdict :accept true :findings (list))` and
`(variant StepResult DONE :summary "ok")`. Read a record field as `v.accept`.
Read a union only inside `match`, which must cover every variant:
`(match r ((DONE d) d.summary) ((BLOCKED b) b.reason))`.

## Prompts and agent steps

```lisp
(defprompt review (:fills (job :text) (files :value List[String])) -> Verdict
  "Review the change against the job. Change no files.\n\nJob: {job}\nFiles: {files}")

(provider-result providers.reviewer :model "MODEL" :effort "EFFORT"
  :prompt (review :job job :files patch.files))
```

- A string is one line of source. Write a line break as `\n`. The only escapes
  are `\\`, `\"`, `\n`, `\t`. Write a literal brace as `{{` or `}}`.
- `-> Verdict` is what the agent must return; the runtime tells the agent the
  shape and refuses anything else.
- A fill is `:text` for a `String` and `:value T` for any other type. Every
  fill appears in the text as `{name}`, and every `{name}` is a declared fill.
- A fill's value is a name or a field of a name (`job`, `s.patch.files`), never
  a call. Bind a computed value with `let*` first.
- Use only the roles listed under "What this plan may use", each with exactly
  the `:model` and `:effort` given there.

## Command steps

```lisp
(defrecord CheckRun (passed Bool) (exit_code Int) (tail String))
(command-result tests :returns CheckRun)
```

Declare `CheckRun` exactly so. A command takes no arguments and runs exactly
as listed under "What this plan may use". A failing command does not stop the
plan: read `.passed`; `.tail` holds its last output lines.

## Control

```lisp
(let* ((a expr) (b expr-that-may-use-a)) body)   ; exactly one body; there is no `do`
(if cond then else)                               ; both branches, same type; cond is a Bool
(and a b) (or a b) (not a) (= a b) (< a b) (+ a 1)
(string/concat a b) (list/length xs) (list/take xs 4) (list a b)
(list/map ((x xs)) expr-without-steps)
(list/map-effect ((x (list/take xs 4))) :max 4 step-expr)   ; one step per item, in order
```

A loop carries its state in a record and must be bounded by a literal:

```lisp
(loop/recur :max 3
  :state (loop-state (rounds Int 0) (patch Patch first-patch-expr))
  :on-exhausted (record Outcome :done false :rounds s.rounds)
  (fn (s)
    (if finished
      (done (record Outcome :done true :rounds s.rounds))
      (continue (loop-state :like s :rounds (+ s.rounds 1) :patch next-patch-expr)))))
```

Every branch of the loop body ends in `(done value)` or `(continue state)`.
`:max` of a loop and of `list/map-effect` is an integer literal: the person
approves the largest number of steps, so it cannot depend on a result.

## A complete plan

```lisp
(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule plan)
  (export run)
  (defrecord CheckRun (passed Bool) (exit_code Int) (tail String))
  (defrecord Patch (summary String) (files List[String]))
  (defrecord Verdict (accept Bool) (findings List[String]))
  (defrecord Outcome (done Bool) (rounds Int) (summary String))

  (defprompt implement (:fills (job :text)) -> Patch
    "Do this job in the current repository. Report what you changed.\n\nJob: {job}")
  (defprompt review (:fills (job :text) (summary :text) (files :value List[String]) (tail :text)) -> Verdict
    "Review the change against the job. Change no files. Accept only if the tests pass and nothing needs to change.\n\nJob: {job}\nSummary: {summary}\nFiles: {files}\nTest output: {tail}")
  (defprompt revise (:fills (job :text) (findings :value List[String]) (tail :text)) -> Patch
    "Address every finding and make the tests pass.\n\nJob: {job}\nFindings: {findings}\nTest output: {tail}")

  (defworkflow run ((job String)) -> Outcome
    (loop/recur :max 3
      :state (loop-state (rounds Int 0)
               (patch Patch (provider-result providers.worker :model "MODEL" :effort "EFFORT"
                              :prompt (implement :job job))))
      :on-exhausted (record Outcome :done false :rounds s.rounds :summary s.patch.summary)
      (fn (s)
        (let* ((round (+ s.rounds 1))
               (tests (command-result tests :returns CheckRun))
               (verdict (provider-result providers.reviewer :model "MODEL" :effort "EFFORT"
                          :prompt (review :job job :summary s.patch.summary :files s.patch.files :tail tests.tail))))
          (if (and tests.passed verdict.accept)
            (done (record Outcome :done true :rounds round :summary s.patch.summary))
            (continue (loop-state :like s :rounds round
                        :patch (provider-result providers.worker :model "MODEL" :effort "EFFORT"
                                 :prompt (revise :job job :findings verdict.findings :tail tests.tail))))))))))
```

## When the job cannot be done

If the job cannot be done with what this plan may use, do not write a plan
that works around it: decline. A decline sets `declined` to true, says why in
`reason`, lists in `missing` what the person would have to add (a command
row, a role), and leaves `source` empty. A plan sets `declined` to false,
`reason` to an empty string and `missing` to an empty list.

## What this plan may use

(The tool writes this section from the workspace's bindings: one line per role
with its use, model and effort; one line per command with its use and exact
command line; and the largest number of agent steps a plan may reach.)
