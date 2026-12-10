(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule plan)
  (export run)
  (defrecord CheckRun (passed Bool) (exit_code Int) (tail String))
  (defrecord Split (steps List[String]))
  (defrecord WorkNote (summary String))
  (defrecord StepRecord (step String) (finished Bool) (summary String))
  (defrecord Report (steps List[StepRecord]))

  (defprompt split_job (:fills (job :text)) -> Split
    "Split this job into at most four steps, in the order they must be done. Each step must be small enough to finish on its own and must leave the test suite passing. Change no files.\n\nJob: {job}")
  (defprompt do_step (:fills (job :text) (step :text)) -> WorkNote
    "Do only this step of the job in the current repository. Do not start any later step. Report what you changed.\n\nJob: {job}\nStep: {step}")
  (defprompt fix_step (:fills (job :text) (step :text) (tail :text)) -> WorkNote
    "The test suite fails after this step. Make the tests pass without starting any later step. Report what you changed.\n\nJob: {job}\nStep: {step}\nTest output: {tail}")

  (defworkflow run ((job String)) -> Report
    (let* ((split (provider-result providers.worker :model "claude-sonnet-5-5" :effort "high"
                    :prompt (split_job :job job)))
           (results (list/map-effect ((item (list/take split.steps 4)))
                      :max 4
                      (let* ((impl (provider-result providers.worker :model "claude-sonnet-5-5" :effort "high"
                                     :prompt (do_step :job job :step item)))
                             (tests1 (command-result tests :returns CheckRun)))
                        (if tests1.passed
                          (record StepRecord :step item :finished true :summary impl.summary)
                          (let* ((fix (provider-result providers.worker :model "claude-sonnet-5-5" :effort "high"
                                        :prompt (fix_step :job job :step item :tail tests1.tail)))
                                 (tests2 (command-result tests :returns CheckRun)))
                            (record StepRecord :step item :finished tests2.passed :summary fix.summary)))))))
      (record Report :steps results))))
