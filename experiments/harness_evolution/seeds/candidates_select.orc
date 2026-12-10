(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule candidates_select)
  (export run)

  ;; Seed 3: two candidates from two vendors, one after another in the same repository
  ;; (the tree is saved and put back between them, so the program stays serial); the
  ;; visible check selects (the first candidate that passes, else the last); the
  ;; selected tree is put back, then one round of the visible check and a repair.
  ;; Stage style (README, "Stage style").

  (defrecord Change (summary String) (detail String))
  (defrecord Fix (summary String) (cause String))
  (defrecord CheckReport (passed Bool) (failing List[String]) (excerpt String))
  (defunion Outcome (DONE (summary String)) (BLOCKED (reason String)))

  (defprompt implement (:fills (task :text) (repo :text) (notes :text)) -> Change
    "Work in the git repository at {repo} and nowhere else. Implement this change there:\n\n{task}\n\n{notes}\n\nReport `summary`, one sentence, and `detail`, what you changed and why.")

  (defprompt repair-prompt (:fills (task :text) (repo :text) (notes :text)) -> Fix
    "Work in the git repository at {repo} and nowhere else. Your change for the task below fails its check; fix the cause.\n\nTask: {task}\n\nCheck output:\n{notes}\n\nReport `summary`, one sentence, and `cause`, what was wrong.")

  (defworkflow run ((task String) (repo String)) -> Outcome
    (let* ((base (command-result save :argv ("python" "ws.py" "save" "base") :returns String))
           (draft-a (provider-result providers.claude :prompt (implement :task task :repo repo :notes "")
                      :model "claude-haiku-5-5" :effort "medium" :timeout-sec 2400))
           (check-a (command-result dev-check :argv ("python" "dev_check.py") :returns CheckReport))
           (keep-a (command-result save :argv ("python" "ws.py" "save" "a") :returns String))
           (back-a (command-result restore :argv ("python" "ws.py" "restore" "base") :returns String))
           (draft-b (provider-result providers.codex :prompt (implement :task task :repo repo :notes "")
                      :model "gpt-6-luna" :effort "medium" :timeout-sec 2400))
           (check-b (command-result dev-check :argv ("python" "dev_check.py") :returns CheckReport))
           (keep-b (command-result save :argv ("python" "ws.py" "save" "b") :returns String))
           (winner (if check-a.passed "a" "b"))
           (chosen (command-result restore :argv ("python" "ws.py" "restore" winner) :returns String))
           (draft (if (= winner "a") draft-a draft-b)))
      (loop/recur :max 1
        :state (loop-state (summary String draft.summary))
        :on-exhausted (variant Outcome BLOCKED :reason "round limit reached; the last repair was not checked")
        (fn (state)
          (let* ((report (command-result dev-check :argv ("python" "dev_check.py") :returns CheckReport)))
            (if report.passed
              (done (variant Outcome DONE :summary state.summary))
              (let* ((repair (provider-result providers.claude
                               :prompt (repair-prompt :task task :repo repo :notes report.excerpt)
                               :model "claude-haiku-5-5" :effort "medium" :timeout-sec 2400)))
                (continue (loop-state :like state :summary repair.summary)))))))))
)
