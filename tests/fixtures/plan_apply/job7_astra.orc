(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule plan)
  (export run)
  (defrecord Outcome (job String) (status String) (reason String))

  (defworkflow run ((job String)) -> Outcome
    (record Outcome :job job :status "BLOCKED"
      :reason "The command catalog needs entries for docker build -t app . and docker run --rm app ./smoke.sh. The reviewer needs access to the output from both commands.")))
