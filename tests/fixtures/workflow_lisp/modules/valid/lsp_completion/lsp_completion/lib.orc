(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.41")
  (defmodule lsp_completion/lib)
  (export Note Mood shared)

  (defrecord Note (text String) (score Int))
  (defenum Mood CALM ANGRY)
  (defprompt shared (:fills (topic :text)) -> Note
    "About {topic}"))
