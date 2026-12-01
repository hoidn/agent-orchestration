(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule externs/entry)
  (export run)

  (defrecord Answer (text String))
  (defrecord Report (passed Bool))

  (defworkflow run ((task String)) -> Report
    (let* ((plan (provider-result providers.planner :prompt prompts.ask :inputs (task) :returns Answer))
           (code (provider-result providers.coder :prompt prompts.ask :inputs (plan.text) :returns Answer))
           (again (provider-result providers.planner :inputs (code.text) :returns Answer :prompt prompts.ask)))
      (command-result dev-check :returns Report)))
)
