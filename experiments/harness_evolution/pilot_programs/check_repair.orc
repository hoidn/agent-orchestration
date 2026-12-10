(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule check_repair)
  (export run)

  ;; Pilot program: `single` with the check-and-repair tail, up to two rounds (`check_repair/add`).

  (defrecord Change (summary String) (detail String))
  (defunion Outcome (DONE (summary String)) (BLOCKED (reason String)))

  (defprompt implement (:fills (task :text) (repo :text) (notes :text)) -> Change
    "Work in the git repository at {repo} and nowhere else. This call ends after 40 minutes of wall-clock time; work that is not finished and reported by then is lost. Implement this change there:\n\n{task}\n\n{notes}\n\nReport `summary`, one sentence, and `detail`, what you changed and why.")

  (defrecord Fix (summary String) (cause String))

  (defrecord CheckReport (passed Bool) (failing List[String]) (excerpt String))

  (defprompt repair-prompt (:fills (task :text) (repo :text) (notes :text)) -> Fix
    "Work in the git repository at {repo} and nowhere else. This call ends after 40 minutes of wall-clock time; work that is not finished and reported by then is lost. Your change for the task below fails its check; fix the cause.\n\nTask: {task}\n\nCheck output:\n{notes}\n\nReport `summary`, one sentence, and `cause`, what was wrong.")

  (defworkflow run ((task String) (repo String)) -> Outcome
    (let* ((draft (provider-result providers.claude :prompt (implement :task task :repo repo :notes "")
                    :model "claude-haiku-5-5" :effort "medium" :timeout-sec 2400)))
      (loop/recur :max 2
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
