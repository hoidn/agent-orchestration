(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule ask_roles)
  (import std/ask :only (ask))
  (export run)

  ;; Three roles, each bound once with `std/ask` (provider, model, effort, timeout) and called with a
  ;; prompt: a planner splits the task into steps, a coder carries out at most four of them, and a
  ;; reviewer judges the result. The models and the timeout are inputs.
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

  (defworkflow run ((task String) (plan_model String :default "claude-opus-5-5")
                    (code_model String :default "claude-sonnet-5-5") (timeout Int :default 1800)) -> Verdict
    (let* ((planner (bind-proc (proc-ref ask) :who providers.claude :model plan_model :effort "high" :timeout timeout))
           (coder (bind-proc (proc-ref ask) :who providers.claude :model code_model :effort "medium" :timeout timeout))
           (reviewer (bind-proc (proc-ref ask) :who providers.claude :model plan_model :effort "high" :timeout timeout))
           (plan (planner (plan-steps :task task)))
           (changes (list/map-effect ((step (list/take plan.steps 4))) :max 4
                      (coder (do-step :task task :step step)))))
      (reviewer (judge :task task :steps plan.steps :changes changes))))
)
