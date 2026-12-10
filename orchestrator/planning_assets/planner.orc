(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule planner)
  (export run)
  (defrecord Draft (source String) (declined Bool) (reason String) (missing List[String]))
  (defrecord Check (accepted Bool) (report String))
  (defrecord PlanOutcome (planned Bool) (declined Bool) (reason String) (missing List[String]) (drafts Int)
    (refusals List[String]))

  (defprompt draft (:fills (job :text) (reference :text)) -> Draft
    "{reference}\n\nWrite the plan for this job. Your result is its complete source, or a decline.\n\nJob: {job}")
  (defprompt repair (:fills (job :text) (reference :text) (source :text) (report :text)) -> Draft
    "{reference}\n\nThe checker refused the plan below. Correct it. Your result is the complete corrected source, or a decline.\n\nJob: {job}\n\nPlan:\n{source}\n\nChecker:\n{report}")

  (defworkflow run ((job String) (reference String) (model String) (effort String)) -> PlanOutcome
    (loop/recur :max 5
      :state (loop-state (drafts Int 1) (refusals List[String] (list :of String))
               (draft Draft (provider-result providers.planner :model model :effort effort
                              :prompt (draft :job job :reference reference))))
      :on-exhausted (record PlanOutcome :planned false :declined false :reason "" :missing (list :of String)
                      :drafts s.drafts :refusals s.refusals)
      (fn (s)
        (if s.draft.declined
          (done (record PlanOutcome :planned false :declined true :reason s.draft.reason :missing s.draft.missing
                  :drafts s.drafts :refusals s.refusals))
          (let* ((source s.draft.source)
                 (check (command-result plan-check :inputs ((source source)) :returns Check)))
            (if check.accepted
              (done (record PlanOutcome :planned true :declined false :reason "" :missing (list :of String)
                      :drafts s.drafts :refusals s.refusals))
              (let* ((report check.report)
                     (refusals (list/append s.refusals report)))
                (if (= s.drafts 5)
                  (done (record PlanOutcome :planned false :declined false :reason "" :missing (list :of String)
                          :drafts s.drafts :refusals refusals))
                  (continue (loop-state :like s :drafts (+ s.drafts 1) :refusals refusals
                              :draft (provider-result providers.planner :model model :effort effort
                                       :prompt (repair :job job :reference reference :source source
                                                 :report report)))))))))))))
