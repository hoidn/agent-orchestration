(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule std/ask)
  (export ask)
  (defproc ask
    :forall (T)
    ((who Provider)
     (model String)
     (effort String)
     (timeout Int)
     (prompt Prompt[T]))
    -> T
    (provider-result who :model model :effort effort :timeout-sec timeout :prompt prompt)))
