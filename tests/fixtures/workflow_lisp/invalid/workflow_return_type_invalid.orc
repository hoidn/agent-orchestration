(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.41")
  (defworkflow invalid-return
    ((prompt Prompt))
    -> Provider
    prompt))
