(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule lsp_gd/entry)
  (import lsp_gd/types :as types :only (Note Outcome describe))
  (export run)

  (defrecord Plan (steps List[Note]) (mood types.Mood))
  (defprompt split (:fills (task :text)) -> Plan
    "Split {task}")

  (defproc first-text ((plan Plan)) -> String
    (let* ((notes plan.steps)
           (count (list/length notes)))
      (let* ((notes (list/map ((note notes)) (describe note))))
        (or-else (list/head notes) "none"))))

  (defproc outcome-text ((outcome Outcome)) -> String
    (match outcome
      ((DONE done) (describe done.note))
      ((FAILED failed) failed.reason)))

  (defproc wrap ((note Note)) -> Outcome
    (variant Outcome DONE :note (record Note :text note.text)))

  (defworkflow run ((task String)) -> Plan
    (provider-result providers.review :prompt (split :task task)))

  (defproc count-up ((limit Int)) -> Int
    (loop/recur ((step 0)) :max 6 :on-exhausted 99
      (if (> step limit) (done step) (continue (+ step 1)))))
)
