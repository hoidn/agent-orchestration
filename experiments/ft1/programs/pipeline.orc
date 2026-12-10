(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule pipeline)
  (export run)

  ;; Plan, change, the visible check, and one repair when the check fails.
  ;; Every provider step runs claude-sonnet-5-5 at effort medium.

  (defrecord Change (summary String) (account String))
  (defrecord CheckReport (passed Bool) (failing List[String]) (excerpt String))
  (defunion Outcome (DONE (summary String)) (BLOCKED (reason String)))

  (defprompt plan-prompt
    (:fills (task :text) (repo :text))
    -> Change
    "Read the git repository at {repo} and plan the change below, without editing any file. This call ends after 40 minutes of wall-clock time.\n\n{task}\n\nReport `summary`, one sentence, and `account`, the plan: which files to change and what to do in each.")

  (defprompt change-prompt
    (:fills (task :text) (repo :text) (plan :text))
    -> Change
    "Work in the git repository at {repo} and nowhere else. This call ends after 40 minutes of wall-clock time; work that is not finished and reported by then is lost. Implement this change there, following the plan:\n\n{task}\n\nPlan:\n{plan}\n\nReport `summary`, one sentence, and `account`, what you changed and why.")

  (defprompt repair-prompt
    (:fills (task :text) (repo :text) (excerpt :text))
    -> Change
    "Work in the git repository at {repo} and nowhere else. This call ends after 40 minutes of wall-clock time; work that is not finished and reported by then is lost. Your change for the task below fails its check; fix the cause.\n\nTask: {task}\n\nCheck output:\n{excerpt}\n\nReport `summary`, one sentence, and `account`, the state of the whole change now.")

  (defworkflow run
    ((task String) (repo String))
    -> Outcome
    (let* ((plan (provider-result providers.coder :prompt (plan-prompt :task task :repo repo)
                   :model "claude-sonnet-5-5" :effort "medium" :timeout-sec 2400))
           (change (provider-result providers.coder :prompt (change-prompt :task task :repo repo :plan plan.account)
                     :model "claude-sonnet-5-5" :effort "medium" :timeout-sec 2400))
           (report (command-result dev-check :argv ("python" "dev_check.py") :returns CheckReport)))
      (if report.passed
        (variant Outcome DONE :summary change.summary)
        (let* ((repair (provider-result providers.coder
                         :prompt (repair-prompt :task task :repo repo :excerpt report.excerpt)
                         :model "claude-sonnet-5-5" :effort "medium" :timeout-sec 2400)))
          (variant Outcome DONE :summary repair.summary)))))
)
