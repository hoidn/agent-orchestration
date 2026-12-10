(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule plan)
  (export run)
  (defrecord CheckRun (passed Bool) (exit_code Int) (tail String))
  (defrecord Patch (summary String) (files List[String]))
  (defrecord Verdict (accept Bool) (findings List[String]))
  (defrecord Outcome (done Bool) (rounds Int) (summary String))

  (defprompt implement (:fills (job :text)) -> Patch
    "Write docs/pager.md, a document describing the pager module in this repository. Read the module's code first and describe what it actually does: its purpose, its public functions and classes, their parameters and return values, and how they behave. Change no code files; only write docs/pager.md.\n\nJob: {job}")
  (defprompt review (:fills (job :text) (summary :text) (files :value List[String]) (tail :text)) -> Verdict
    "Check docs/pager.md against the code it describes. Accept only if every statement in the document matches the code and nothing needs to change. Change no files.\n\nJob: {job}\nSummary: {summary}\nFiles: {files}\nTest output: {tail}")
  (defprompt revise (:fills (job :text) (findings :value List[String]) (tail :text)) -> Patch
    "Address every finding by correcting docs/pager.md so it matches the code. Change no code files.\n\nJob: {job}\nFindings: {findings}\nTest output: {tail}")

  (defworkflow run ((job String)) -> Outcome
    (loop/recur :max 3
      :state (loop-state (rounds Int 0)
               (patch Patch (provider-result providers.worker :model "claude-sonnet-5-5" :effort "high"
                              :prompt (implement :job job))))
      :on-exhausted (record Outcome :done false :rounds s.rounds :summary s.patch.summary)
      (fn (s)
        (let* ((round (+ s.rounds 1))
               (tests (command-result tests :returns CheckRun))
               (verdict (provider-result providers.reviewer :model "gpt-6-luna" :effort "high"
                          :prompt (review :job job :summary s.patch.summary :files s.patch.files :tail tests.tail))))
          (if (and tests.passed verdict.accept)
            (done (record Outcome :done true :rounds round :summary s.patch.summary))
            (if (= round 3)
              (done (record Outcome :done false :rounds round :summary s.patch.summary))
              (continue (loop-state :like s :rounds round
                          :patch (provider-result providers.worker :model "claude-sonnet-5-5" :effort "high"
                                   :prompt (revise :job job :findings verdict.findings :tail tests.tail))))))))))
