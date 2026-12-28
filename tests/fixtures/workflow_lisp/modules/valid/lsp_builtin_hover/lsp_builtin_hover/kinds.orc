(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.41")
  (defmodule lsp_builtin_hover/kinds)
  (export Pick)

  (defrecord Pick (choice String))
  (defenum Size SMALL LARGE))
