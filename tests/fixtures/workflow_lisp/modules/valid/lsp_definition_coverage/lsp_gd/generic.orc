(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule lsp_gd/generic)
  (export note-of)

  ;; a variant known only from a `:where` constraint: its field has no `defunion` to go to
  (defproc note-of
    :forall (SelectionT)
    ((selection SelectionT))
    :where ((SelectionT is-union)
            (SelectionT has-union-variant EMPTY)
            (SelectionT has-union-variant PROGRESS (note String)))
    -> String
    (match selection
      ((EMPTY e) "none")
      ((PROGRESS p) p.note)))
)
