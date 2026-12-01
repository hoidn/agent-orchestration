(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule lsp_builtin_hover/erased)
  (export run)

  (defproc apply-twice ((f ProcRef[(Int) -> Int]) (x Int)) -> Int
    (f (f x)))
  (defproc dec ((m Int)) -> Int (- m 1))
  (defworkflow run ((n Int)) -> Int
    (let-proc ((inc ((m Int)) -> Int (+ m 1)))
      (+ (apply-twice (proc-ref inc) n) (apply-twice (proc-ref dec) n)))))
