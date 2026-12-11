(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule check_repair)
  (export run)

  ;; Change, the wide check, up to two repairs with its output. Declared dimension: the repairer's model.

  (defrecord Change (summary String) (detail String))
  (defunion Outcome (DONE (summary String)) (BLOCKED (reason String)))

  (defprompt implement (:fills (task :text) (repo :text) (notes :text)) -> Change
    "Work in the git repository at {repo} and nowhere else. This call ends after 40 minutes of wall-clock time; work that is not finished and reported by then is lost. Implement this change there:\n\n{task}\n\n{notes}\n\nReport `summary`, one sentence, and `detail`, what you changed and why.")

  (defrecord CheckReport (passed Bool) (failing List[String]) (excerpt String))

  (defrecord Fix (summary String) (cause String))
  (defprompt repair-prompt (:fills (task :text) (repo :text) (notes :text)) -> Fix
    "Work in the git repository at {repo} and nowhere else. This call ends after 40 minutes of wall-clock time; work that is not finished and reported by then is lost. Your change for the task below fails its check; fix the cause.\n\nTask: {task}\n\nCheck output:\n{notes}\n\nReport `summary`, one sentence, and `cause`, what was wrong.")

  (defworkflow run ((task String) (repo String)) -> Outcome
    (let* ((draft (provider-result providers.claude :prompt (implement :task task :repo repo :notes "")
                    :model "claude-haiku-5-5" :effort "medium" :timeout-sec 2400))
           (initial (command-result wide-check :argv ("python" "wide_check.py") :returns CheckReport)))
      (if initial.passed
        (variant Outcome DONE :summary draft.summary)
        (loop/recur ((failure initial.excerpt)) :max 2
          :on-exhausted (variant Outcome BLOCKED :reason failure)
          (let* ((repair (provider-result providers.claude :prompt (repair-prompt :task task :repo repo :notes failure)
                           :model "claude-haiku-5-5" :effort "medium" :timeout-sec 2400))
                 (report (command-result wide-check :argv ("python" "wide_check.py") :returns CheckReport)))
            (if report.passed
              (done (variant Outcome DONE :summary repair.summary))
              (continue report.excerpt)))))))
)
