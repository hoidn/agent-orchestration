(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule test_first)
  (export run)

  ;; Tests for the stated behaviour first, then the change, the wide check and one repair.

  (defrecord Change (summary String) (detail String))
  (defunion Outcome (DONE (summary String)) (BLOCKED (reason String)))

  (defprompt implement (:fills (task :text) (repo :text) (notes :text)) -> Change
    "Work in the git repository at {repo} and nowhere else. This call ends after 40 minutes of wall-clock time; work that is not finished and reported by then is lost. Implement this change there:\n\n{task}\n\n{notes}\n\nReport `summary`, one sentence, and `detail`, what you changed and why.")

  (defrecord CheckReport (passed Bool) (failing List[String]) (excerpt String))

  (defrecord Fix (summary String) (cause String))
  (defprompt repair-prompt (:fills (task :text) (repo :text) (notes :text)) -> Fix
    "Work in the git repository at {repo} and nowhere else. This call ends after 40 minutes of wall-clock time; work that is not finished and reported by then is lost. Your change for the task below fails its check; fix the cause.\n\nTask: {task}\n\nCheck output:\n{notes}\n\nReport `summary`, one sentence, and `cause`, what was wrong.")

  (defrecord Tests (summary String) (command String))
  (defprompt tests-prompt (:fills (task :text) (repo :text)) -> Tests
    "Work in the git repository at {repo} and nowhere else. This call ends after 40 minutes of wall-clock time. Write tests for each behaviour the task below names, in the repository's test layout, and change no source file.\n\n{task}\n\nReport `summary`, one sentence, and `command`, the command that runs those tests.")

  (defworkflow run ((task String) (repo String)) -> Outcome
    (let* ((tests (provider-result providers.claude :prompt (tests-prompt :task task :repo repo)
                    :model "claude-haiku-5-5" :effort "medium" :timeout-sec 2400))
           (notes (string/concat "Tests for this change are written; make them pass: " tests.command))
           (draft (provider-result providers.claude :prompt (implement :task task :repo repo :notes notes)
                    :model "claude-haiku-5-5" :effort "medium" :timeout-sec 2400))
           (report (command-result wide-check :argv ("python" "wide_check.py") :returns CheckReport)))
      (if report.passed
        (variant Outcome DONE :summary draft.summary)
        (let* ((repair (provider-result providers.claude :prompt (repair-prompt :task task :repo repo :notes report.excerpt)
                         :model "claude-haiku-5-5" :effort "medium" :timeout-sec 2400))
               (final (command-result wide-check :argv ("python" "wide_check.py") :returns CheckReport)))
          (if final.passed
            (variant Outcome DONE :summary repair.summary)
            (variant Outcome BLOCKED :reason final.excerpt))))))
)
