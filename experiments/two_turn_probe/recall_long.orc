;; Second Codex probe (T-X2) of docs/plans/2026-11-29-two-turn-contract-delivery-plan.md: check 6 only.
;; The task turn asks for a long reply the model will write, so its output tokens dwarf the contract turn's;
;; the contract turn does not name the word. Run only under that plan's approval row for T-X2.
(workflow-lisp (:language "0.1") (:target-dsl "2.40") (defmodule recall_long) (export run)
  (defrecord Recall (code_word String))
  (defprompt remember (:fills (word :text)) -> Recall
    "Write 200 short numbered lines in this reply, one per line, each a different everyday object, for example \"1. a cup\". Then remember the code word {word}; you will be asked for it later. Create or change no file in this reply.")
  (defworkflow run ((word String) (model String)) -> Recall
    (provider-result providers.probe :prompt (remember :word word) :model model :effort "low" :timeout-sec 600
      :delivery :two-turn)))
