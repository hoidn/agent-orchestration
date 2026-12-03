(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule lsp_mdef/entry)
  (import lsp_mdef/macros :as m :only (twice))
  (export run)
  (defmacro shout (text) (string/concat text "!"))
  (defmacro shout-twice (text) (shout (twice text)))
  (defworkflow run ((topic String)) -> String
    (let* ((a (shout topic))
           (b (twice topic))
           (c (m.twice (shout topic)))
           (d (shout-twice topic)))
      (string/concat a b c d)))
  (defproc first-two ((items List[String])) -> List[String]
    (list/take items 2)))
