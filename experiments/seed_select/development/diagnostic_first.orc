(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule diagnostic_first)
  (export run)

  (defrecord Change (summary String) (detail String))
  (defunion Outcome (DONE (summary String)) (BLOCKED (reason String)))

  (defprompt implement (:fills (task :text) (repo :text) (notes :text)) -> Change
    "Work in the git repository at {repo} and nowhere else. This call ends after 40 minutes of wall-clock time; work that is not finished and reported by then is lost. Implement this change there:\n\n{task}\n\n{notes}\n\nReport `summary`, one sentence, and `detail`, what you changed and why.")

  (defrecord CheckReport (passed Bool) (failing List[String]) (excerpt String))

  (defworkflow run ((task String) (repo String)) -> Outcome
    (let* ((report (command-result wide-check :argv ("python" "pytest_wide_check.py") :returns CheckReport))
           (notes (if report.passed "" report.excerpt))
           (change (provider-result providers.claude :prompt (implement :task task :repo repo :notes notes)
                     :model "claude-haiku-5-5" :effort "medium" :timeout-sec 2400)))
      (variant Outcome DONE :summary change.summary)))
)
