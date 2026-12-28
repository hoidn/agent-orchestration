(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.41")
  (defmodule beta/common)
  (export OtherReport)
  (defpath OtherReport
    :kind relpath
    :under "artifacts/work"
    :must-exist true))
