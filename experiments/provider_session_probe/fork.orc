;; Probe tranche of docs/plans/2026-11-29-provider-session-context-plan.md: a fork of the seed session (P1, P2).
(workflow-lisp (:language "0.1") (:target-dsl "2.40") (defmodule fork) (export run)
  (defrecord Recall (word String))
  (defprompt recall (:fills (topic :text)) -> Recall
    "Which {topic} were you asked to remember earlier in this conversation? Put it in `word`. Change no other files.")
  (defworkflow run ((source_session String) (model String)) -> Recall
    (provider-result providers.probe :prompt (recall :topic "code word") :fork-session source_session
      :model model :effort "low")))
