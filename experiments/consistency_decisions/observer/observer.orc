(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule observer) (export run)

  (defprompt observe (:fills (update :text)) -> String
    "{update}\n\nRun $consistency-quality-pass read-only if warranted. Defer issues the author is fixing.")

  (defworkflow run ((updates List[String])) -> List[String]
    (let* ((reviewer (agent providers.codex :model "gpt-6-luna" :effort "medium")))
      (list/map-effect ((update updates)) :max (list/length updates)
        (if (= update "") ""
          (provider-result reviewer :prompt (observe :update update)))))))
