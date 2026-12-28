(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.41")
  (defmodule cycle/entry)
  (import cycle/left)
  (export Root)
  (defrecord Root
    (status String)))
