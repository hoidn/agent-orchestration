(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule direct_sonnet)
  (export run)

  ;; One agent does the task, on claude-sonnet-5-5: the calibration's stronger arm and the reference.

  (defrecord Change (summary String) (detail String))
  (defunion Outcome (DONE (summary String)) (BLOCKED (reason String)))

  (defprompt implement (:fills (task :text) (repo :text) (notes :text)) -> Change
    "Work in the git repository at {repo} and nowhere else. This call ends after 40 minutes of wall-clock time; work that is not finished and reported by then is lost. Implement this change there:\n\n{task}\n\n{notes}\n\nReport `summary`, one sentence, and `detail`, what you changed and why.")

  (defworkflow run ((task String) (repo String)) -> Outcome
    (let* ((draft (provider-result providers.claude :prompt (implement :task task :repo repo :notes "")
                    :model "claude-sonnet-5-5" :effort "medium" :timeout-sec 2400)))
      (variant Outcome DONE :summary draft.summary)))
)
