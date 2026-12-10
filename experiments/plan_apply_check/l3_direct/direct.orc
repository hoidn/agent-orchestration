(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule direct)
  (export run)
  (defrecord Change (summary String) (account String))
  (defprompt implement (:fills (task :text)) -> Change
    "Do this job in the current repository.\n\n{task}\n\nReport `summary`, one sentence, and `account`, what you changed and why.")
  (defworkflow run ((task String) (model String) (effort String)) -> Change
    (provider-result providers.coder :model model :effort effort :prompt (implement :task task))))
