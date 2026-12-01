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

  (defproc fetch ((answer Answer)) -> Report
    (command-result fetch-report :adapter fetch_report :inputs ((answer answer)) :returns Report))

  (defproc relay ((who Provider) (task String)) -> Answer
    (provider-result who :prompt prompts.ask :inputs (task) :returns Answer))

  (defproc relayed ((task String)) -> Answer
    (let* ((one (relay providers.coder task))
           (two (relay providers.coder task)))
      two))
)
