(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule consistency_decisions)
  (export run)

  (defenum EvidenceStatus READY INCOMPLETE RECONSTRUCTION_REQUIRED)
  (defenum Action INACTIVE CLOSED CORRECTION_READY NEEDS_DECISION PENDING REUSED WAITING INCOMPLETE RECONSTRUCTION_REQUIRED)
  (defrecord Question
    (status EvidenceStatus) (question_id String) (question String) (context Value)
    (evidence List[String]) (reusable Bool) (waiting Bool)
    (reason String) (reopening_condition String))
  (defunion Finding
    (AGREES (inactive Bool) (evidence List[String]) (reason String) (reopening_condition String))
    (DRIFT (evidence List[String]) (reason String) (reopening_condition String))
    (CONFLICT (evidence List[String]) (reason String) (reopening_condition String))
    (UNCHECKED (evidence List[String]) (reason String) (reopening_condition String)))
  (defunion Assessment
    (RESOLVED (finding Finding))
    (INVESTIGATE (reader_question String)))
  (defrecord Validation (valid Bool) (reason String))
  (defrecord Disposition
    (question_id String) (action Action) (evidence List[String])
    (reason String) (reopening_condition String))

  (defprompt assess (:fills (question :text) (context :value Value)) -> Assessment
    "Assess this reader question against the pinned evidence: {question}\n\n{context}\n\nCompare the governing choice with the reader's route from the index, including prerequisites and examples. Return RESOLVED with AGREES when that route supports the answer; set inactive only when this obligation does not apply. Return DRIFT for a supported mismatch, CONFLICT for conflicting governing sources, or UNCHECKED for an unfinished check. Cite receipt identifiers from the packet and state the reason and concrete reopening condition. An execution claim needs a successful command receipt. If one specific uncertainty requires another reader, return INVESTIGATE with a concrete reader_question and no proposed correction.")
  (defprompt read-question
    (:fills (question :text) (reader_question :text) (context :value Value)) -> Finding
    "Independently trace this reader action from the index: {question}\n\nResolve this specific uncertainty: {reader_question}\n\nPinned evidence: {context}\n\nReturn AGREES, DRIFT, CONFLICT or UNCHECKED with receipt identifiers, a reason and a concrete reopening condition. Check prerequisites, the governing source and the original reader route. Set AGREES.inactive only when this obligation does not apply. An execution claim needs a successful command receipt. Report what the evidence supports; do not propose an edit.")

  (defun disposition
    ((question_id String) (action Action) (evidence List[String])
     (reason String) (reopening_condition String)) -> Disposition
    (record Disposition :question_id question_id :action action :evidence evidence
      :reason reason :reopening_condition reopening_condition))

  (defproc settle ((packet String) (question Question) (finding Finding)) -> Disposition
    (let* ((checked (command-result validate-finding
                     :inputs ((packet packet) (finding finding)) :returns Validation)))
      (if checked.valid
        (match finding
          ((AGREES f)
            (disposition question.question_id
              (if f.inactive Action.INACTIVE Action.CLOSED)
              f.evidence f.reason f.reopening_condition))
          ((DRIFT f)
            (disposition question.question_id Action.CORRECTION_READY
              f.evidence f.reason f.reopening_condition))
          ((CONFLICT f)
            (disposition question.question_id Action.NEEDS_DECISION
              f.evidence f.reason f.reopening_condition))
          ((UNCHECKED f)
            (disposition question.question_id Action.PENDING
              f.evidence f.reason f.reopening_condition)))
        (disposition question.question_id Action.INCOMPLETE question.evidence checked.reason
          "Supply valid cited evidence and successful receipts for execution claims."))))

  (defworkflow run ((packet String) (state String)) -> Disposition
    (let* ((question (command-result load-question
                      :inputs ((packet packet) (state state)) :returns Question))
           (selected
             (cond
               ((= question.status EvidenceStatus.RECONSTRUCTION_REQUIRED)
                 (disposition question.question_id Action.RECONSTRUCTION_REQUIRED question.evidence
                   question.reason question.reopening_condition))
               ((= question.status EvidenceStatus.INCOMPLETE)
                 (disposition question.question_id Action.INCOMPLETE question.evidence
                   question.reason question.reopening_condition))
               (question.reusable
                 (disposition question.question_id Action.REUSED question.evidence
                   question.reason question.reopening_condition))
               (question.waiting
                 (disposition question.question_id Action.WAITING question.evidence
                   question.reason question.reopening_condition))
               (else
                 (let* ((assessment (provider-result providers.assessor
                                      :prompt (assess :question question.question :context question.context)
                                      :model "scripted-assessor" :effort "low" :timeout-sec 60)))
                   (match assessment
                     ((RESOLVED answer) (settle packet question answer.finding))
                     ((INVESTIGATE uncertainty)
                       (let* ((finding (provider-result providers.reader
                                         :prompt (read-question :question question.question
                                                   :reader_question uncertainty.reader_question :context question.context)
                                         :model "scripted-reader" :effort "low" :timeout-sec 60)))
                         (settle packet question finding)))))))))
      (command-result save-disposition
        :inputs ((packet packet) (state state) (disposition selected)) :returns Disposition)))
)
