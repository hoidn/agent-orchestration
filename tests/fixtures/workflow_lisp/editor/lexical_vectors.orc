; Lexical vectors for editors/nvim/syntax/orc.vim; deliberately not a valid program.
(workflow-lisp
  (:language "0.1")
  (defmodule vectors)
  (defenum Decision APPROVE FINDINGS codex)
  (defunion Outcome :forall (T) (SELECTED (item T)) (EMPTY))
  (defrecord R (m Map[String, List[Int]]) (o Optional[ String ]) (p Prompt[T]))
  (defproc f ((list Int) (max Float)) -> Bool
    (let* ((n -2) (x 3.5) (y 1e5) (z .5) (w 3.) (b true) (c false) (ys (list/take list 2)))
      (if (and (= n 1) (not b)) (list/map ((v xs)) v) (list 1 2))))
  (defprompt p (:fills (task :text)) -> R
    "a \"q\" {task} {{x}} \n ; no comment \q {bad name}")
  ; a comment "not a string" (let* x)
  (defworkflow w ((task String)) -> R
    (match (provider-result providers.claude :prompt (p :task task) :returns Outcome[R])
      ((SELECTED s) s.item)
      ((EMPTY e) (list/map-effect ((s xs)) :max 4 (command-result check :argv ("true") :returns R)))))
  (broken "unterminated string
  (let* ((after (request-input (approve :what after) :returns Decision))) after)
  (review-revise-loop x) (phase-target y) (__with-phase__ z) (provider x) (trial y) (done)
  (let*
    x)
  (my-let* a) (list/map-effect-x b) (let*)
)
