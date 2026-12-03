(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule lsp_mdef/macros)
  (export twice long-concat)
  (defmacro twice (text) (string/concat text text))
  (defmacro long-concat (a)
    (string/concat
      a
      a
      a
      a
      a
      a
      a
      a
      a
      a
      a
      a))
  (defmacro last-in-file (text) text))
