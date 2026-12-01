(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule lsp_completion/entry)
  (import lsp_completion/lib :as lib :only (Note Mood shared))
  (import std/ask :only (ask))
  (export run)

  (defrecord Plan (steps List[String]) (text String))
  (defunion Outcome (DONE (plan Plan)) (FAILED (why String)))
  (defpath Notes :kind relpath :under "notes" :must-exist false)
  (defenum Pace SLOW FAST)

  (defprompt judge (:fills (task :text) (steps :value List[String])) -> Note
    "Judge {task} with {steps}")

  (defproc describe ((plan Plan) (mood Mood)) -> String
    plan.text)

  (defproc pick ((plan Note)) -> String
    plan.text)

  (defproc outline-of ((outline Plan)) -> String
    outline.text)

  (defworkflow review ((task String) (depth Int)) -> Plan
    (record Plan :steps (list task) :text task))

  (defworkflow run ((task String)) -> Note
    (let* ((plan (record Plan :steps (list task) :text task))
           (reviewer (bind-proc (proc-ref ask) :who providers.review :model "m" :effort "low" :timeout 60))
           (label (describe plan Mood.CALM)))
      (reviewer (judge :task task :steps plan.steps)))))
