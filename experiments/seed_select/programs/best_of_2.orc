(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule best_of_2)
  (export run)

  ;; Two attempts kept apart (Haiku, then Luna); the wide check picks, a selector when it cannot.

  (defrecord Change (summary String) (detail String))
  (defunion Outcome (DONE (summary String)) (BLOCKED (reason String)))

  (defprompt implement (:fills (task :text) (repo :text) (notes :text)) -> Change
    "Work in the git repository at {repo} and nowhere else. This call ends after 40 minutes of wall-clock time; work that is not finished and reported by then is lost. Implement this change there:\n\n{task}\n\n{notes}\n\nReport `summary`, one sentence, and `detail`, what you changed and why.")

  (defrecord CheckReport (passed Bool) (failing List[String]) (excerpt String))

  (defrecord Pick (first Bool) (reason String))
  (defprompt select-prompt (:fills (task :text) (repo :text)) -> Pick
    "Two attempts at the task below are saved as patches in {repo}/.git/ws/a.patch and {repo}/.git/ws/b.patch. Read both and the code they change, without editing any file; this call ends after 40 minutes of wall-clock time.\n\n{task}\n\nReport `first`, true if attempt a does the task better, and `reason`.")

  (defworkflow run ((task String) (repo String)) -> Outcome
    (let* ((a (provider-result providers.claude :prompt (implement :task task :repo repo :notes "")
                :model "claude-haiku-5-5" :effort "medium" :timeout-sec 2400))
           (check-a (command-result wide-check :argv ("python" "wide_check.py") :returns CheckReport))
           (keep-a (command-result ws-save :argv ("python" "ws.py" "save" "a") :returns String))
           (reset (command-result reset-clone :argv ("python" "reset_clone.py") :returns Bool))
           (b (provider-result providers.codex :prompt (implement :task task :repo repo :notes "")
                :model "gpt-6-luna" :effort "medium" :timeout-sec 2400))
           (check-b (command-result wide-check :argv ("python" "wide_check.py") :returns CheckReport))
           (keep-b (command-result ws-save :argv ("python" "ws.py" "save" "b") :returns String))
           (first (if (= check-a.passed check-b.passed)
                    (let* ((pick (provider-result providers.claude :prompt (select-prompt :task task :repo repo)
                                :model "claude-haiku-5-5" :effort "medium" :timeout-sec 2400)))
                      pick.first)
                    check-a.passed))
           (kept (command-result ws-restore :argv ("python" "ws.py" "restore" (if first "a" "b")) :returns String)))
      (variant Outcome DONE :summary (if first a.summary b.summary))))
)
