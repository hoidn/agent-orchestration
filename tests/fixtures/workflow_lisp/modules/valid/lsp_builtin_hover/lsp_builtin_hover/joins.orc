(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule lsp_builtin_hover/joins)
  (export run)

  (defenum Pace SLOW FAST)
  (defproc pick ((p Pace)) -> Int
    (cond ((= p Pace.SLOW) 1) (else 2)))
  (defun twice ((x Int)) -> Int (* x 2))
  (defworkflow run ((n Int)) -> Int
    (let* ((a (loop/recur :max 3 :on-exhausted state :state n (fn (state) (done state))))
           (b (let-proc ((inc ((m Int)) -> Int (+ m n))) (inc a))))
      (+ (pick Pace.FAST) (twice b)))))
