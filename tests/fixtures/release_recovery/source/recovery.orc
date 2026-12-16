(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule recovery)
  (export run)
  (defworkflow run ((scenario String)) -> Int
    (let* ((seed (command-result seed :argv ("/bin/sh" "probe.sh" "seed" scenario) :returns Int))
           (finish (command-result finish :argv ("/bin/sh" "probe.sh" "finish" scenario seed) :returns Int)))
      finish)))
