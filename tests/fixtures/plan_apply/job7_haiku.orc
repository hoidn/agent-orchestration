(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule plan)
  (export run)
  (defrecord BuildRun (build_exit Int) (smoke_exit Int) (build_log String) (smoke_log String))
  (defrecord Verdict (accept Bool) (findings List[String]))

  (defprompt build_and_smoke (:fills (job :text)) -> BuildRun
    "Do this job in the current repository. Change no files. Run exactly these two commands, in this order, even if the first one fails: first docker build -t app . and then docker run --rm app ./smoke.sh. Record the exit code of each command as an integer. Report the output of the build as build_log and the output of the smoke test as smoke_log. If an output is longer than 300 lines, keep only its last 300 lines.\n\nJob: {job}")

  (defprompt review_logs (:fills (job :text) (build_exit :value Int) (smoke_exit :value Int) (build_log :text) (smoke_log :text)) -> Verdict
    "Read the build log and the smoke test output below. Change no files and run no commands. Accept only if the build exit code is 0, the smoke test exit code is 0, and the logs show no errors or failed checks. List each problem you find as a finding.\n\nJob: {job}\nBuild exit code: {build_exit}\nSmoke test exit code: {smoke_exit}\n\nBuild log:\n{build_log}\n\nSmoke test output:\n{smoke_log}")

  (defworkflow run ((job String)) -> Verdict
    (let* ((build (provider-result providers.worker :model "claude-sonnet-5-5" :effort "high"
                    :prompt (build_and_smoke :job job))))
      (provider-result providers.reviewer :model "gpt-6-luna" :effort "high"
        :prompt (review_logs :job job :build_exit build.build_exit :smoke_exit build.smoke_exit
                             :build_log build.build_log :smoke_log build.smoke_log)))))
