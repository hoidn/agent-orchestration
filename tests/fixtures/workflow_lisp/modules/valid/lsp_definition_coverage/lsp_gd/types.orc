(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule lsp_gd/types)
  (export Note Mood Outcome describe)

  (defrecord Note (text String))
  (defenum Mood CALM ANGRY)
  (defunion Outcome
    (DONE (note Note))
    (FAILED (reason String)))

  (defproc describe ((note Note)) -> String
    note.text))
