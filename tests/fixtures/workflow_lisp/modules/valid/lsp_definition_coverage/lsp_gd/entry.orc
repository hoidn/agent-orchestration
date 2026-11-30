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

  (defproc count-to ((s Int)) -> Int
    (loop/recur ((s 0)) :max 3 :on-exhausted s
      (if (> s 1) (done s) (continue (+ s 1)))))

  (defproc state-loop ((state String)) -> Int
    (loop/recur :max 3 :state (loop-state (i Int 0)) :on-exhausted state.i
      (fn (state) (if (> state.i 1) (done state.i) (continue (loop-state :like state :i (+ state.i 1)))))))

  (defproc local-add ((n Int)) -> Int
    (let-proc ((add ((x Int)) -> Int (+ x n)))
      (add 1)))

  (defproc make-note ((text String)) -> Note
    (record Note :text text))

  (defproc label ((prefix String) (note Note)) -> String
    (string/concat prefix note.text))

  (defproc labelled ((note Note)) -> String
    (let* ((tag (bind-proc (proc-ref label) :prefix "- ")))
      (tag note)))

  (defworkflow again ((task String)) -> Plan
    (call run :task task))

  (defenum Pace SLOW FAST)

  (defproc fast? ((pace Pace)) -> Bool
    (= pace Pace.FAST))
)
