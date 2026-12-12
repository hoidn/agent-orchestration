(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule recover)
  (export run)

  (defrecord Batch (figures List[String]) (stage String))
  (defrecord Attempt (matches Bool) (receipt String))
  (defrecord Outcome (figure String) (status String) (receipt String))

  (defworkflow recover-one ((figure String) (stage String)) -> Outcome
    (let* ((ordinary (command-result render
                      :argv ("python" "-B" "recover.py" "attempt" stage figure "default") :returns Attempt)))
      (if ordinary.matches
        (command-result accept :argv ("python" "-B" "recover.py" "accept" stage figure "default" ordinary.receipt)
          :returns Outcome)
        (let* ((fallback (command-result render
                          :argv ("python" "-B" "recover.py" "attempt" stage figure "documented") :returns Attempt)))
          (if fallback.matches
            (command-result accept :argv ("python" "-B" "recover.py" "accept" stage figure "documented" fallback.receipt)
              :returns Outcome)
            (record Outcome :figure figure :status "withheld" :receipt fallback.receipt))))))

  (defworkflow run () -> List[Outcome]
    (let* ((batch (command-result discover
                   :argv ("python" "-B" "recover.py" "discover") :returns Batch)))
      (list/map-effect ((figure batch.figures)) :max (list/length batch.figures)
        (call recover-one :figure figure :stage batch.stage)))))
