(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule plan_implement)
  (export run)

  ;; A read-only plan, then the change following it.

  (defrecord Change (summary String) (detail String))
  (defunion Outcome (DONE (summary String)) (BLOCKED (reason String)))

  (defprompt implement (:fills (task :text) (repo :text) (notes :text)) -> Change
    "Work in the git repository at {repo} and nowhere else. This call ends after 40 minutes of wall-clock time; work that is not finished and reported by then is lost. Implement this change there:\n\n{task}\n\n{notes}\n\nReport `summary`, one sentence, and `detail`, what you changed and why.")

  (defprompt plan-prompt (:fills (task :text) (repo :text)) -> Change
    "Read the git repository at {repo} and plan the change below, without editing any file. This call ends after 40 minutes of wall-clock time.\n\n{task}\n\nReport `summary`, one sentence, and `detail`, the plan: which files to change and what to do in each.")

  (defworkflow run ((task String) (repo String)) -> Outcome
    (let* ((plan (provider-result providers.claude :prompt (plan-prompt :task task :repo repo)
                   :model "claude-haiku-5-5" :effort "medium" :timeout-sec 2400))
           (notes (string/concat "Plan:\n" plan.detail))
           (draft (provider-result providers.claude :prompt (implement :task task :repo repo :notes notes)
                    :model "claude-haiku-5-5" :effort "medium" :timeout-sec 2400)))
      (variant Outcome DONE :summary draft.summary)))
)
