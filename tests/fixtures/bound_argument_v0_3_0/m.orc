(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule m) (export run)
  (defproc count-from ((n Int) (k Int)) -> Int (loop/recur ((n 0)) :max 2 :on-exhausted n (if (> n k) (done n) (continue (+ n 1)))))
  (defworkflow run ((k Int)) -> Int
    (let* ((f (bind-proc (proc-ref count-from) :n 9))
           (v (f k)))
      (+ v (command-result c :argv ("python" "c.py" "gate" "0") :returns Int)))))
