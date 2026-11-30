;; Probe tranche of docs/plans/2026-11-29-provider-session-context-plan.md: an append to the seed conversation (P3).
(workflow-lisp (:language "0.1") (:target-dsl "2.40") (defmodule continue) (export run)
  (defrecord Recall (word String))
  (defprompt recall (:fills (topic :text)) -> Recall
    "Which {topic} were you asked to remember earlier in this conversation? Put it in `word`. Change no other files.")
  (defworkflow run ((target_session String) (model String)) -> Recall
    (provider-result providers.probe :prompt (recall :topic "code word") :continue-session target_session
      :model model :effort "low")))
