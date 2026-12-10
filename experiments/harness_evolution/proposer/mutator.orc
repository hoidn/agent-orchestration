(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule mutator)
  (export run)

  ;; One proposal of experiment 1 (the harness-evolution plan, section 2): an author reads a harness program, three
  ;; failed stand-in runs of it and the notes on the language, and writes a changed program. The launcher binds the
  ;; author's model and effort; the files are named by their workspace paths.

  (defpath ChildProgram :kind relpath :under "out" :must-exist true)
  (defrecord Proposal (child ChildProgram) (rationale String))

  (defprompt propose (:fills (parent :text) (trials :text) (notes :text)) -> Proposal
    "The harness program in {parent} failed the runs shown in {trials}, and {notes} says what its language allows. Write a changed program to out/child.orc that you expect to pass more often on tasks like these without costing much more. Report `child`, the path out/child.orc, and `rationale`, one sentence on what you changed and why.")

  (defworkflow run ((parent String) (trials String) (notes String) (model String) (effort String)) -> Proposal
    (provider-result providers.author :prompt (propose :parent parent :trials trials :notes notes)
      :model model :effort effort :timeout-sec 900))
)
