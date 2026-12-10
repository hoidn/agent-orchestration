(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule retry)
  (export run)

  ;; Pilot program: up to three fresh attempts by one agent; the tree is reset before each and the visible check
  ;; stops at the first pass.

  (defrecord Change (summary String) (detail String))
  (defunion Outcome (DONE (summary String)) (BLOCKED (reason String)))

  (defprompt implement (:fills (task :text) (repo :text) (notes :text)) -> Change
    "Work in the git repository at {repo} and nowhere else. This call ends after 40 minutes of wall-clock time; work that is not finished and reported by then is lost. Implement this change there:\n\n{task}\n\n{notes}\n\nReport `summary`, one sentence, and `detail`, what you changed and why.")

  (defrecord CheckReport (passed Bool) (failing List[String]) (excerpt String))

  (defworkflow run ((task String) (repo String)) -> Outcome
    (loop/recur :max 3
      :state (loop-state (attempt Int 1))
      :on-exhausted (variant Outcome BLOCKED :reason "the visible check failed after three attempts")
      (fn (state)
        (let* ((reset (command-result reset-clone :argv ("python" "reset_clone.py") :returns Bool))
               (draft (provider-result providers.claude :prompt (implement :task task :repo repo :notes "")
                        :model "claude-haiku-5-5" :effort "medium" :timeout-sec 2400))
               (report (command-result dev-check :argv ("python" "dev_check.py") :returns CheckReport)))
          (if report.passed
            (done (variant Outcome DONE :summary draft.summary))
            (continue (loop-state :like state :attempt (+ state.attempt 1))))))))
)
