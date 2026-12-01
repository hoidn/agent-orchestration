(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule lsp_builtin_hover/names)
  (import std/phase :as sp :only (ReviewDecision ReviewFindings ReviewLoopResult review-revise-loop))
  (export run)

  (defrecord Note (text String))
  (defrecord PhaseInputContext (n Int))
  (defrecord Completed (n Int))
  (defrecord Inputs (n Int))
  (defprompt ask-twice (:fills (topic :text) (run-ref :text)) -> Note
    "{topic} {run-ref}")
  (defprompt rp (:fills (n :value Int)) -> ReviewDecision "{n}")
  (defprompt fp (:fills (n :value Int)) -> Completed "{n}")
  (defproc review-plan ((completed Completed) (inputs Inputs)) -> ReviewDecision
    (provider-result providers.review :prompt (rp :n completed.n) :delivery :phased :timeout-sec 9))
  (defproc fix-plan ((completed Completed) (inputs Inputs) (findings ReviewFindings)) -> Completed
    (provider-result providers.review :prompt (fp :n completed.n)))
  (defworkflow child ((topic String) (agent String :default "a")) -> Value
    (let* ((r (run-ref :source (:repo "/tmp/x" :commit "0123456789abcdef0123456789abcdef01234567")
                :program (:path "a.orc" :entry main) :inputs (:path topic :repo agent)
                :policy (:environment :deterministic-effect-free :setup ((:argv ("/bin/true") :env (:repo "x")))))))
      r.value))
  (defworkflow shape ((topic String)) -> Note
    (let* ((s (loop-state (list Int 1) (agent String topic)))
           (c (command-result run_checks :inputs ((max topic)) :returns Note)))
      c))
  (defworkflow run ((ctx PhaseInputContext) (completed Completed) (inputs Inputs)) -> ReviewLoopResult
    (sp.review-revise-loop plan :ctx ctx :completed completed :inputs inputs
      :review (proc-ref review-plan) :fix (proc-ref fix-plan) :max 3)))
