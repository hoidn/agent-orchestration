(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule batch)
  (export run)

  (defenum Action QUIET REVIEW PENDING CLOSED INCOMPLETE)
  (defrecord Outcome (action Action) (detail String))

  (defworkflow run () -> Outcome
    (let* ((observed (command-result observe
                      :argv ("python" "post_batch.py" "observe")
                      :returns Outcome)))
      (if (= observed.action Action.REVIEW)
        (command-result prepare
          :argv ("python" "post_batch.py" "prepare" observed.detail)
          :returns Outcome)
        observed))))
