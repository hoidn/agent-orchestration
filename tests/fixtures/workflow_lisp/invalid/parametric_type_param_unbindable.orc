(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.41")
  (defproc orphan
    :forall (T)
    ((seed String))
    :where ((T is-record))
    -> String
    seed))
