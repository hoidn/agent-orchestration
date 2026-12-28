(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule live-sequence) (export run)
  (defrecord Observed (value String) (reviews List[String]))
  (defprompt write-guide (:fills (brief :text)) -> String "{brief}")
  (defprompt revise-guide (:fills (draft :text)) -> String
    "Check and finish this guide: {draft}")
  (defprompt review-inline (:fills) -> String "Run $consistency-quality-pass if warranted. Defer work in progress.")
  (defworkflow run ((brief String)) -> Observed
    (let* ((monitor (agent providers.codex :model "gpt-6-luna" :effort "medium"))
           (observed
             (with-observer (monitor :every "5m" :max 4)
               (review-inline)
               (let* ((draft (providers.codex (write-guide :brief brief)))
                      (finished (providers.codex (revise-guide :draft draft))))
                 finished))))
      (record Observed :value observed.value :reviews observed.reviews))))
