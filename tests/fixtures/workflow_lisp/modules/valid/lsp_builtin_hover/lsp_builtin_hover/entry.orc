(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule lsp_builtin_hover/entry)
  (export run count-all)

  (defrecord Note (text String))

  (defprompt ask-model (:fills (model :text) (topic :text)) -> Note
    "Use {model} on {topic}")

  (defmacro make-prompt (name) (defprompt name (:fills) -> Note "Made."))
  (make-prompt made)

  (defmacro wrap (body) (let* ((inner body)) inner))

  (defproc count-all ((items List[String])) -> Int
    (list/length items))

  (defworkflow run ((topic String)) -> Note
    (let* ((first (provider-result providers.review :model "m" :prompt (ask-model :model "x" :topic topic)))
           (second (wrap (provider-result providers.review :prompt (ask-model :model "y" :topic topic)))))
      second)))
