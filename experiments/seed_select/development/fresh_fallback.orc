(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule fresh_fallback)
  (export run)

  (defrecord Change (summary String) (detail String))
  (defunion Outcome (DONE (summary String)) (BLOCKED (reason String)))

  (defprompt implement (:fills (task :text) (repo :text) (notes :text)) -> Change
    "Work in the git repository at {repo} and nowhere else. This call ends after 40 minutes of wall-clock time; work that is not finished and reported by then is lost. Implement this change there:\n\n{task}\n\n{notes}\n\nReport `summary`, one sentence, and `detail`, what you changed and why.")

  (defrecord CheckReport (passed Bool) (failing List[String]) (excerpt String))

  (defworkflow run ((task String) (repo String)) -> Outcome
    (let* ((first (provider-result providers.claude :prompt (implement :task task :repo repo :notes "")
                    :model "claude-haiku-5-5" :effort "medium" :timeout-sec 2400))
           (report (command-result wide-check :argv ("python" "pytest_wide_check.py") :returns CheckReport)))
      (if report.passed
        (variant Outcome DONE :summary first.summary)
        (let* ((reset (command-result reset-clone :argv ("python" "reset_clone.py") :returns Bool))
               (second (provider-result providers.claude :prompt (implement :task task :repo repo :notes "")
                         :model "claude-sonnet-5-5" :effort "medium" :timeout-sec 2400)))
          (variant Outcome DONE :summary second.summary)))))
)
