(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule review_fix)
  (export run)

  ;; Change, an independent review on the other vendor, one fix when it objects.

  (defrecord Change (summary String) (detail String))
  (defunion Outcome (DONE (summary String)) (BLOCKED (reason String)))

  (defprompt implement (:fills (task :text) (repo :text) (notes :text)) -> Change
    "Work in the git repository at {repo} and nowhere else. This call ends after 40 minutes of wall-clock time; work that is not finished and reported by then is lost. Implement this change there:\n\n{task}\n\n{notes}\n\nReport `summary`, one sentence, and `detail`, what you changed and why.")

  (defrecord Review (ok Bool) (findings String))
  (defprompt review-prompt (:fills (task :text) (repo :text) (notes :text)) -> Review
    "Review the uncommitted change in the git repository at {repo} for the task below, without editing any file. This call ends after 40 minutes of wall-clock time.\n\n{task}\n\nThe author's account: {notes}\n\nReport `ok`, whether the change does the task, and `findings`, what is missing or wrong.")

  (defworkflow run ((task String) (repo String)) -> Outcome
    (let* ((draft (provider-result providers.claude :prompt (implement :task task :repo repo :notes "")
                    :model "claude-haiku-5-5" :effort "medium" :timeout-sec 2400))
           (review (provider-result providers.codex :prompt (review-prompt :task task :repo repo :notes draft.detail)
                     :model "gpt-6-luna" :effort "medium" :timeout-sec 2400)))
      (if review.ok
        (variant Outcome DONE :summary draft.summary)
        (let* ((revision (provider-result providers.claude :prompt (implement :task task :repo repo :notes review.findings)
                         :model "claude-haiku-5-5" :effort "medium" :timeout-sec 2400)))
          (variant Outcome DONE :summary revision.summary)))))
)
