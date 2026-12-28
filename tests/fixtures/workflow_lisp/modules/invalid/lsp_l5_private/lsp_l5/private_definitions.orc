(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.41")
  (defmodule lsp_l5/private_definitions)

  (defproc hidden
    ((input String))
    -> String
    input))
