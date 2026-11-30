(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule lsp_gd/twins)
  (import lsp_gd/types :only (Note Outcome Mood))
  (export memo-text)

  ;; names shared with lsp_gd/types: the field `text`, the variant `DONE`; and a variant and an enum value both `DONE`
  (defrecord Memo (text String))
  (defunion Result (DONE (memo Memo)) (LATER (why String)))
  (defenum Stage DONE OPEN)
  (defpath Notes :kind relpath :under "notes" :must-exist true)

  (defproc memo-text ((memo Memo) (note Note)) -> String
    (string/concat memo.text note.text))

  (defproc make-memo ((note Note)) -> Memo
    (record Memo :text note.text))

  (defproc make-note ((memo Memo)) -> Note
    (record Note :text memo.text))

  (defproc result-of ((result Result)) -> String
    (match result
      ((DONE done) "result")
      ((LATER later) later.why)))

  (defproc outcome-of ((outcome Outcome)) -> String
    (match outcome
      ((DONE done) "outcome")
      ((FAILED failed) failed.reason)))

  (defproc finished? ((stage Stage)) -> Bool
    (= stage Stage.DONE))

  (defproc calm? ((mood Mood)) -> Bool
    (= mood Mood.CALM))
)
