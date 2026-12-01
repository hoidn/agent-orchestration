(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule lsp_completion/other)
  (export only-here)

  (defrecord Elsewhere (far String))

  (defworkflow only-here ((far-away String)) -> Elsewhere
    (record Elsewhere :far far-away)))
