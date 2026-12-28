(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.41")
  (defmodule other/place)
  (export Broken)
  (defrecord Broken
    (status String)))
