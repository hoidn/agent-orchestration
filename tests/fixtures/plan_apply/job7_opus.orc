; NOTE: The job asks for `docker build -t app .` and `docker run --rm app ./smoke.sh`.
; Neither command is among the commands this plan may use (only `tests`, `lint`,
; and `commit` are allowed, each run exactly as listed and without arguments).
; This plan therefore does NOT build the image or run the smoke test, and it does
; not ask any agent to run them, because that would bypass the approved command list.
; Instead it reads the Dockerfile and smoke.sh without running anything, has the reviewer
; review them, and reports plainly that the build and smoke test never ran and
; that no build log or smoke output exists for the reviewer to read.
(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule plan)
  (export run)

  (defrecord RepoFacts
    (dockerfile_found Bool)
    (smoke_script_found Bool)
    (summary String)
    (concerns List[String]))
  (defrecord Verdict (accept Bool) (findings List[String]))
  (defrecord Outcome
    (build_ran Bool)
    (smoke_ran Bool)
    (blocked_reason String)
    (static_review_accept Bool)
    (findings List[String])
    (summary String))

  (defprompt inspect (:fills (job :text)) -> RepoFacts
    "Read the repository; do not change, build, or run anything. In particular, do NOT run docker or any other command that builds images or starts containers.\n\nThe job below cannot be run by this plan because the docker commands are not on its approved command list. Instead, find the Dockerfile and smoke.sh (and any files they rely on: .dockerignore, copied sources, entrypoints). Report whether each exists, summarize what the build would do and what the smoke test checks, and list concrete concerns that would likely make the build or the smoke test fail (missing files, wrong paths, smoke.sh not executable or missing a shebang, base image issues, missing dependencies).\n\nJob: {job}")

  (defprompt review-static (:fills (job :text) (summary :text) (concerns :value List[String])) -> Verdict
    "Change no files and run no commands. The docker build and smoke test in the job below were NOT run, because those commands are not approved for this plan, so there is no build log or smoke test output to read. Review the Dockerfile and smoke.sh yourself, using the scout's notes below as a starting point. Accept only if you find nothing likely to break the build or the smoke test. Say in your findings that this is a review of the files only, not a check of a real build.\n\nJob: {job}\nScout summary: {summary}\nScout concerns: {concerns}")

  (defworkflow run ((job String)) -> Outcome
    (let* ((facts (provider-result providers.scout :model "claude-haiku-5-5" :effort "high"
                    :prompt (inspect :job job)))
           (verdict (provider-result providers.reviewer :model "gpt-6-luna" :effort "high"
                      :prompt (review-static :job job :summary facts.summary :concerns facts.concerns))))
      (record Outcome
        :build_ran false
        :smoke_ran false
        :blocked_reason "`docker build -t app .` and `docker run --rm app ./smoke.sh` are not approved commands for this plan (only tests, lint, commit). No build log or smoke output exists; the reviewer read the Dockerfile and smoke.sh instead."
        :static_review_accept verdict.accept
        :findings verdict.findings
        :summary facts.summary))))
