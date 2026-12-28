(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule live) (export run)
  (defrecord Observed (value String) (reviews List[String]))
  (defprompt write-guide (:fills (brief :text)) -> String "{brief}")
  (defprompt review-inline (:fills) -> String "Run $consistency-quality-pass if warranted. Defer work in progress.")
  (defworkflow run ((brief String)) -> Observed
    (let* ((monitor (agent providers.codex :model "gpt-6-luna" :effort "medium"))
           (observed
             (with-observer (monitor :every "5m" :max 4)
               (review-inline)
               (providers.codex (write-guide :brief brief)))))
      (record Observed :value observed.value :reviews observed.reviews))))
