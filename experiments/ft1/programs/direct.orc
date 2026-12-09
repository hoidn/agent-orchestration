(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule direct)
  (export run)

  ;; One implementer call; the arm binds the model and the effort.

  (defrecord Change (summary String) (account String))
  (defunion Outcome (DONE (summary String)) (BLOCKED (reason String)))

  (defprompt implement-prompt
    (:fills (task :text) (repo :text))
    -> Change
    "Work in the git repository at {repo} and nowhere else. This call ends after 40 minutes of wall-clock time; work that is not finished and reported by then is lost. Implement this change there:\n\n{task}\n\nReport `summary`, one sentence, and `account`, what you changed and why.")

  (defworkflow run
    ((task String) (repo String) (model String) (effort String))
    -> Outcome
    (let* ((change (provider-result providers.coder :prompt (implement-prompt :task task :repo repo)
                     :model model :effort effort :timeout-sec 2400)))
      (variant Outcome DONE :summary change.summary)))
)
