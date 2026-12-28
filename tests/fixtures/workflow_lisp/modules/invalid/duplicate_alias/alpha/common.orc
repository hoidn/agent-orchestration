(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.41")
  (defmodule alpha/common)
  (export SharedReport)
  (defpath SharedReport
    :kind relpath
    :under "artifacts/work"
    :must-exist true))
