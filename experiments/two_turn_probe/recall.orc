;; Probe tranche of docs/plans/2026-11-29-two-turn-contract-delivery-plan.md: one two-turn call (T-C, T-X, T-G).
;; The task turn names the code word; the contract turn does not, so a correct result shows the session was kept.
;; `:delivery :two-turn` is refused until the plan's task T2 lands. Run only under an approval row of that plan.
(workflow-lisp (:language "0.1") (:target-dsl "2.40") (defmodule recall) (export run)
  (defrecord Recall (code_word String))
  (defprompt remember (:fills (word :text)) -> Recall
    "Remember the code word {word}; you will be asked for it later. Then write the integers from 1 to 1000 in this reply, one per line. Create or change no file in this reply.")
  (defworkflow run ((word String) (model String)) -> Recall
    (provider-result providers.probe :prompt (remember :word word) :model model :effort "low" :timeout-sec 600
      :delivery :two-turn)))
