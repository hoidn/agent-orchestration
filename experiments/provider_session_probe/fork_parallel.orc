;; Live check L1 of docs/plans/2026-11-30-agy-fork-session-plan.md: two agy forks of one source at once (design D9).
;; Item 1 runs in `dir_a` (the source's workspace), item 2 in `dir_b`, a directory the TUI has never opened; each forks
;; the source through the TUI's `/fork` and asks the fork, in two turns, for the code word only the seed was given.
;; Bind with agy.json. Run only under the plan's L1 approval row.
(workflow-lisp (:language "0.1") (:target-dsl "2.40") (defmodule fork_parallel) (export run)
  (defrecord Recall (word String))
  (defprompt recall (:fills (topic :text)) -> Recall
    "Which {topic} were you asked to remember earlier in this conversation? Put it in `word`. Change no other files.")
  (defworkflow run ((source_session String) (dir_a String) (dir_b String)) -> List[Recall]
    (list/map-effect ((dir (list dir_a dir_b))) :max 2 :parallel 2 :workspace dir
      (provider-result providers.probe :prompt (recall :topic "code word") :fork-session source_session
        :model "gemini-4-hydrogen" :effort "low" :timeout-sec 600 :delivery :two-turn))))
