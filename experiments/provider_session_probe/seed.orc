;; Probe tranche of docs/plans/2026-11-29-provider-session-context-plan.md: the seed call (P2, P3).
(workflow-lisp (:language "0.1") (:target-dsl "2.40") (defmodule seed) (export run)
  (defrecord Ack (ok Bool))
  (defprompt remember (:fills (word :text)) -> Ack
    "Remember the code word {word}; you will be asked for it later. Change no other files.")
  (defworkflow run ((word String) (model String)) -> Ack
    (provider-result providers.probe :prompt (remember :word word) :model model :effort "low")))
