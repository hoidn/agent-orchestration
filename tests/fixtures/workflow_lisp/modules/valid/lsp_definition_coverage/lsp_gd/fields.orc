(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule lsp_gd/fields)
  (export first-reason)

  ;; variant fields and `loop-state` fields; two loops whose states both have a field `round`
  (defunion Verdict (MET (notes String)) (NOT_MET (reasons List[String])))

  (defproc first-reason ((verdict Verdict)) -> String
    (match verdict
      ((MET met) met.notes)
      ((NOT_MET gap) (or-else (list/head gap.reasons) "none"))))

  (defproc refuse ((why List[String])) -> Verdict
    (variant Verdict NOT_MET :reasons why))

  (defproc rounds ((limit Int)) -> String
    (loop/recur :max 3 :state (loop-state (round Int 0) (notes String "start")) :on-exhausted state.notes
      (fn (state) (if (> state.round limit) (done state.notes) (continue (loop-state :like state :round (+ state.round 1)))))))

  (defproc rounds-again ((limit Int)) -> String
    (loop/recur :max 4 :state (loop-state (round Int 1) (notes String "again")) :on-exhausted s.notes
      (fn (s) (if (> s.round limit) (done s.notes) (continue (loop-state :like s :round (+ s.round 2)))))))
)
