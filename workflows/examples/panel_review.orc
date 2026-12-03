(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule panel_review)
  (import std/ask :only (ask))
  (export run)

  ;; Claude writes a document; Claude, Codex and Gemini review it side by side;
  ;; unless all three accept, Claude revises it with their findings. At most
  ;; four rounds; running out of rounds is an outcome, not an error. Each
  ;; reviewer works in its own directory, which must exist before the run:
  ;; mkdir -p reviews/claude reviews/codex reviews/gemini
  ;;
  ;;   python -m orchestrator compile workflows/examples/panel_review.orc \
  ;;     --provider-externs-file workflows/examples/inputs/panel_review/providers.json

  (defpath Doc :kind relpath :under "drafts" :must-exist true)
  (defrecord Verdict (accept Bool) (findings List[String]))
  (defrecord Outcome (converged Bool) (doc Doc) (rounds Int))

  (defprompt write (:fills (task :text)) -> Doc
    "Write the document this task asks for as a new file under drafts/. Your result is its path.\n\nTask: {task}")
  (defprompt judge (:fills (task :text) (doc :doc Doc)) -> Verdict
    "Review the injected document against the task. Accept it only if nothing needs to change. Change no files.\n\nTask: {task}")
  (defprompt revise (:fills (task :text) (doc :doc Doc) (verdicts :value List[Verdict])) -> Doc
    "Revise the injected document so that every finding is addressed, as a new file under drafts/. Your result is its path.\n\nTask: {task}\nReviews: {verdicts}")

  (defworkflow run ((task String)) -> Outcome
    (let* ((claude (bind-proc (proc-ref ask) :who providers.claude :model "claude-opus-5-5" :effort "high" :timeout 1800))
           (codex (bind-proc (proc-ref ask) :who providers.codex :model "gpt-6.2-astra" :effort "high" :timeout 1800))
           (gemini (bind-proc (proc-ref ask) :who providers.gemini :model "gemini-4-neon" :effort "high" :timeout 1800)))
      (loop/recur :max 4
        :state (loop-state (rounds Int 0) (doc Doc (claude (write :task task))))
        :on-exhausted (record Outcome :converged false :doc s.doc :rounds s.rounds)
        (fn (s)
          (let* ((round (+ s.rounds 1))
                 (verdicts
                   (list/map-effect ((who (list "claude" "codex" "gemini"))) :max 3 :parallel 3
                                    :workspace (string/concat "reviews/" who)
                     (cond ((= who "claude") (claude (judge :task task :doc s.doc)))
                           ((= who "codex") (codex (judge :task task :doc s.doc)))
                           (else (gemini (judge :task task :doc s.doc)))))))
            (if (list/all (list/map ((v verdicts)) v.accept))
              (done (record Outcome :converged true :doc s.doc :rounds round))
              (continue (loop-state :like s :rounds round
                          :doc (claude (revise :task task :doc s.doc :verdicts verdicts))))))))))
)
