(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule ask_roles)
  (import std/ask :only (ask))
  (export run)

  ;; Three roles, each bound once with `std/ask` (provider, model, effort, timeout) and called with a
  ;; prompt: a planner splits the task into steps, a coder carries out at most four of them, and a
  ;; reviewer judges the result. The roles are fixed, so their models are written where they are
  ;; bound; only the task changes from run to run.
  ;;
  ;;   python -m orchestrator compile workflows/examples/ask_roles.orc \
  ;;     --provider-externs-file workflows/examples/inputs/ask_roles/providers.json

  (defrecord Plan (steps List[String]))
  (defrecord Change (summary String))
  (defrecord Verdict (approved Bool) (findings List[String]))

  (defprompt plan-steps (:fills (task :text)) -> Plan
    "Split this task into ordered steps, naming the files each step touches. Change no files.\n\nTask: {task}")
  (defprompt do-step (:fills (task :text) (step :text)) -> Change
    "Carry out this one step of the task in the current repository.\n\nTask: {task}\nStep: {step}")
  (defprompt judge (:fills (task :text) (steps :value List[String]) (changes :value List[Change])) -> Verdict
    "Review the repository against the task and its plan. Change nothing.\n\nTask: {task}\nPlan: {steps}\nChanges: {changes}")

  (defworkflow run ((task String)) -> Verdict
    (let* ((planner (bind-proc (proc-ref ask) :who providers.claude :model "claude-opus-5-5" :effort "high" :timeout 1800))
           (coder (bind-proc (proc-ref ask) :who providers.claude :model "claude-sonnet-5-5" :effort "medium" :timeout 1800))
           (reviewer (bind-proc (proc-ref ask) :who providers.claude :model "claude-opus-5-5" :effort "high" :timeout 1800))
           (plan (planner (plan-steps :task task)))
           (changes (list/map-effect ((step (list/take plan.steps 4))) :max 4
                      (coder (do-step :task task :step step)))))
      (reviewer (judge :task task :steps plan.steps :changes changes))))
)
