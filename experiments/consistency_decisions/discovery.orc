(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule discovery)
  (export run)

  (defenum Action QUIET REVIEW WAIT PENDING CLOSED INCOMPLETE)
  (defrecord Result (action Action))

  (defworkflow run () -> Result
    (let* ((decision (command-result reconcile
                      :argv ("python" "respond.py" "reconcile") :returns Result)))
      (if (= decision.action Action.REVIEW)
        (command-result follow
          :argv ("python" "respond.py" "follow") :returns Result)
        decision))))
