(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule review_panel)
  (import std/ask :only (ask))
  (export run)

  (defpath Subject :kind relpath :under "subject" :must-exist true)
  (defpath Standard :kind relpath :under "standard" :must-exist true)
  (defenum Severity blocker major minor)
  (defenum Stance uphold dispute no_view)
  (defrecord Finding (severity Severity) (quote String) (claim String) (why String))
  (defrecord Verdict (accept Bool) (summary String) (findings List[Finding]))
  (defrecord Revision (doc Subject) (replies String))
  (defrecord Position (seat String) (finding Int) (stance Stance) (why String))
  (defrecord Positions (items List[Position]))
  (defrecord Seat (name String) (vendor String) (model String) (effort String))
  (defrecord Round (doc Subject) (replies String) (verdicts List[Verdict]))
  (defrecord Outcome (converged Bool) (doc Subject) (rounds List[Round]) (final List[Verdict]))
  (defrecord Review (seats List[Seat]) (outcome Outcome) (positions List[Positions]))

  (defprompt judge (:fills (standard :doc Standard) (doc :doc Subject) (replies :text)) -> Verdict
    "You are a referee. Judge the injected document against the injected standard and report only what must change for it to meet the standard. For each finding give its severity (blocker: the central claim is wrong or unsupported; major: must change before acceptance; minor: should change and does not block), a short quote copied exactly from the document (empty when the finding is about something missing), the claim, and why it fails, naming the rule of the standard it breaks. A finding's claim is what is wrong, in your own words. Accept only if no blocker or major finding remains; drop a finding the author has answered.\n\nThe author's replies to earlier findings: {replies}")
  (defprompt revise (:fills (doc :doc Subject) (verdicts :value List[Verdict])) -> Revision
    "Revise the injected document to answer the referees' reviews below, and write the revision as a new file under subject/, leaving the existing files as they are. Fix a finding, or leave it and say why in your replies: a finding can be wrong. Replace the passage a finding is about instead of adding a second version beside it. Return the new file's path and your replies.\nReviews: {verdicts}")
  (defprompt examine (:fills (standard :doc Standard) (doc :doc Subject) (seats :value List[Seat]) (verdicts :value List[Verdict])) -> Positions
    "Other referees reviewed the injected document against the injected standard. Their verdicts follow in seat order. For each finding of another seat give your position: uphold, dispute or no_view, and why, naming the seat and the finding's number in that seat's list, counting from 1.\nSeats: {seats}\nVerdicts: {verdicts}")

  (defproc seat-ask :forall (T) ((seat Seat) (prompt Prompt[T])) -> T
    (cond ((= seat.vendor "claude") (ask providers.claude seat.model seat.effort 1800 prompt))
          ((= seat.vendor "codex") (ask providers.codex seat.model seat.effort 1800 prompt))
          (else (ask providers.gemini seat.model seat.effort 1800 prompt))))

  (defworkflow run ((doc Subject) (standard Standard) (seats List[Seat]) (author Seat) (rounds Int) (cross Bool)) -> Review
    (let* ((outcome
             (loop/recur :max 4
               :state (loop-state (round Int 1) (doc Subject doc) (replies String "none") (history List[Round] (list :of Round)))
               :on-exhausted (record Outcome :converged false :doc s.doc :rounds s.history :final (list :of Verdict))
               (fn (s)
                 (let* ((verdicts
                          (list/map-effect ((seat seats)) :max 5 :parallel 5 :workspace (string/concat "seats/" seat.name)
                            (seat-ask seat (judge :standard standard :doc s.doc :replies s.replies))))
                        (history (list/append s.history (record Round :doc s.doc :replies s.replies :verdicts verdicts))))
                   (if (list/all (list/map ((v verdicts)) v.accept))
                     (done (record Outcome :converged true :doc s.doc :rounds history :final verdicts))
                     (if (>= s.round rounds)
                       (done (record Outcome :converged false :doc s.doc :rounds history :final verdicts))
                       (let* ((revision (seat-ask author (revise :doc s.doc :verdicts verdicts))))
                         (continue (loop-state :like s :round (+ s.round 1) :history history
                                     :doc revision.doc :replies revision.replies)))))))))
           (positions
             (if cross
               (list/map-effect ((seat seats)) :max 5 :parallel 5 :workspace (string/concat "seats/" seat.name)
                 (seat-ask seat (examine :standard standard :doc outcome.doc :seats seats :verdicts outcome.final)))
               (list :of Positions))))
      (record Review :seats seats :outcome outcome :positions positions)))
)
