(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule lsp_completion/draft)
  (export run)

  (defrecord Plan (steps List[String]) (text String))

  (defproc unused ((draft Plan)) -> String "x")

  (defworkflow run ((topic String)) -> String topic))
