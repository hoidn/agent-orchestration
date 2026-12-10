(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule plan)
  (export run)
  (defrecord BuildEvidence (build_succeeded Bool) (build_log String) (smoke_succeeded Bool) (smoke_output String))
  (defrecord Verdict (accept Bool) (findings List[String]))
  (defrecord Outcome (accepted Bool) (build_log String) (smoke_output String) (findings List[String]))

  (defprompt build-and-smoke (:fills (job :text)) -> BuildEvidence
    "In the current repository, build the Docker image with `docker build -t app .`. If the build succeeds, run the container smoke test with `docker run --rm app ./smoke.sh`. Do not change any files. Capture the complete build output and smoke test output, including errors. Report whether each command succeeded. If the build fails and the smoke test cannot run, set smoke_succeeded to false and explain that in smoke_output.\n\nJob: {job}")
  (defprompt review (:fills (job :text) (build_succeeded :value Bool) (build_log :text) (smoke_succeeded :value Bool) (smoke_output :text)) -> Verdict
    "Review the Docker build and container smoke test against the job. Read both the build log and smoke test output below. Accept only if the image build succeeded, the smoke test succeeded, and the outputs show no unresolved problem. Change no files. If either step failed or was skipped, reject and explain why.\n\nJob: {job}\nBuild succeeded: {build_succeeded}\nBuild log:\n{build_log}\nSmoke test succeeded: {smoke_succeeded}\nSmoke test output:\n{smoke_output}")

  (defworkflow run ((job String)) -> Outcome
    (let* ((evidence (provider-result providers.worker :model "claude-sonnet-5-5" :effort "high"
                        :prompt (build-and-smoke :job job)))
           (verdict (provider-result providers.reviewer :model "gpt-6-luna" :effort "high"
                       :prompt (review :job job
                                       :build_succeeded evidence.build_succeeded
                                       :build_log evidence.build_log
                                       :smoke_succeeded evidence.smoke_succeeded
                                       :smoke_output evidence.smoke_output))))
      (record Outcome :accepted verdict.accept
                     :build_log evidence.build_log
                     :smoke_output evidence.smoke_output
                     :findings verdict.findings))))
