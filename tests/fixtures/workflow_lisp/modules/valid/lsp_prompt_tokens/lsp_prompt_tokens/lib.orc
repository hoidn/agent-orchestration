(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule lsp_prompt_tokens/lib)
  (export Note shared relay relay-on)

  (defrecord Note (text String))

  (defprompt shared (:fills (message :text)) -> Note
    "Review {message}")

  (defproc relay :forall (T) ((who Provider) (prompt Prompt[T])) -> T
    (provider-result who :prompt prompt))

  (defproc relay-on :forall (T) ((who Provider) (asked Prompt[T])) -> T
    (relay who asked)))
