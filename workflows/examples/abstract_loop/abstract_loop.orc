;; Workflow Lisp 2.40. Run with python3 run.py in this directory.
(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule abstract_loop)
  (export run)

  (defenum Verdict SUPPORTED CORRECTABLE UNSUPPORTED UNCHECKED)
  (defrecord Check (verdict Verdict) (evidence String) (correction String))
  (defrecord Form (words Int) (issues List[String]))
  (defrecord Candidate (abstract String) (words Int) (issues List[String]) (check Check))
  (defenum Choice A B TIE)
  (defrecord Vote (argument Choice) (prose Choice) (reason String))
  (defrecord Panel (votes List[Vote]) (won Bool))
  (defrecord Trial (candidate Candidate) (astraFirstIsIncumbent Bool)
                   (votes List[Vote]) (originalVotes List[Vote]) (accepted Bool))
  (defrecord Round (proposal Trial) (synthesis Trial))
  (defunion Outcome
    (SELECTED (best Candidate) (unchanged Bool) (rounds Int) (seed Candidate)
              (baseline Candidate) (baselineVotes List[Vote]) (history List[Round]))
    (NEEDS_EDIT (rounds Int) (seed Candidate) (baseline Candidate)
                (baselineVotes List[Vote]) (history List[Round])))

  (defrecord Task (seed String) (paper String) (brief String))

  ;; Selection policy

  (defun fits ((words Int) (issues List[String])) -> Bool
    (and (> words 0) (<= words 150) (= (list/length issues) 0)))

  (defun eligible ((draft Candidate)) -> Bool
    (and (fits draft.words draft.issues) (= draft.check.verdict Verdict.SUPPORTED)))

  (defun needs-repair ((draft Candidate)) -> Bool
    (cond
      ((= draft.check.verdict Verdict.UNSUPPORTED) false)
      ((= draft.check.verdict Verdict.UNCHECKED) (> draft.words 150))
      ((= draft.check.verdict Verdict.CORRECTABLE) true)
      (else (not (eligible draft)))))

  ;; Keep optional evidence out of the writing prompts.
  (defun correction ((draft Candidate)) -> String
    (if (= draft.check.verdict Verdict.CORRECTABLE) draft.check.correction ""))

  ;; Only a minimal repair of the seed may tie on both axes.
  (defun approves ((vote Vote) (wanted Choice) (repair-only Bool)) -> Bool
    (and (or (= vote.prose wanted) (= vote.prose Choice.TIE))
         (or (= vote.argument wanted) (= vote.argument Choice.TIE))
         (or repair-only (= vote.prose wanted) (= vote.argument wanted))))

  ;; Candidate preparation

  (defproc assess ((text String) (original Bool) (task Task)) -> Candidate
    (let* ((form (command-result wordcount :argv ("python3" "words.py" text "--form") :returns Form))
           ;; Check the seed before trimming so one edit can fix both length and facts.
           (check (if (or (and original (> form.words 0)) (fits form.words form.issues))
                    (provider-result providers.pi :model "gpt-6.3-astra" :effort "high" :timeout-sec 900
                      :prompt (verify :paper task.paper :text text))
                    (record Check :verdict Verdict.UNCHECKED :evidence "Outside submission format" :correction ""))))
      (record Candidate :abstract text :words form.words :issues form.issues :check check)))

  (defproc correct ((draft Candidate) (task Task)) -> Candidate
    (if (needs-repair draft)
      (let* ((needed (correction draft))
             (edit (provider-result providers.pi :model "gemini-4-neon" :effort "high" :timeout-sec 900
                     :prompt (repair :brief task.brief :text draft.abstract :words draft.words
                                     :issues draft.issues :correction needed))))
        (if (= edit draft.abstract) draft (assess edit false task)))
      draft))

  (defproc prepare-candidate ((text String) (task Task)) -> Candidate
    (correct (assess text false task) task))

  ;; Editorial comparison. Each editor sees the opposite order.
  (defproc panel ((incumbent String) (draft String) (incumbent-first Bool)
                  (repair-only Bool) (task Task)) -> Panel
    (let* ((a (if incumbent-first incumbent draft))
           (b (if incumbent-first draft incumbent))
           (astra (provider-result providers.pi :model "gpt-6.3-astra" :effort "high" :timeout-sec 900
                    :prompt (compare :brief task.brief :a a :b b)))
           (neon (provider-result providers.pi :model "gemini-4-neon" :effort "high" :timeout-sec 900
                   :prompt (compare :brief task.brief :a b :b a))))
      (record Panel :votes (list astra neon)
        :won (and (approves astra (if incumbent-first Choice.B Choice.A) repair-only)
                  (approves neon (if incumbent-first Choice.A Choice.B) repair-only)))))

  (defun skipped ((draft Candidate) (incumbent-first Bool)) -> Trial
    (record Trial :candidate draft :astraFirstIsIncumbent incumbent-first
                  :votes (list) :originalVotes (list) :accepted false))

  ;; Comparing against the original catches gradual losses across rounds.
  (defproc challenge ((incumbent Candidate) (draft Candidate) (incumbent-first Bool) (task Task)) -> Trial
    (if (or (not (eligible draft)) (= draft.abstract incumbent.abstract) (= draft.abstract task.seed))
      (skipped draft incumbent-first)
      (let* ((against-best (panel incumbent.abstract draft.abstract incumbent-first false task))
             (against-seed (if (and against-best.won (not (= incumbent.abstract task.seed)))
                             (panel task.seed draft.abstract (not incumbent-first) false task)
                             (record Panel :votes (list) :won against-best.won))))
        (record Trial :candidate draft :astraFirstIsIncumbent incumbent-first
                      :votes against-best.votes :originalVotes against-seed.votes
                      :accepted (and against-best.won against-seed.won)))))

  ;; One round

  (defproc compose ((model String) (incumbent Candidate) (alternative String) (task Task)) -> String
    (let* ((needed (correction incumbent)))
      (provider-result providers.pi :model model :effort "high" :timeout-sec 1200
        :prompt (write :paper task.paper :brief task.brief :original task.seed
                       :current incumbent.abstract :correction needed :proposal alternative))))

  (defproc run-round ((incumbent Candidate) (index Int) (task Task)) -> Round
    (let* ((incumbent-first (= (int/mod index 2) 0))
           (proposer (if incumbent-first "gemini-4-neon" "gpt-6.3-astra"))
           (synthesizer (if incumbent-first "gpt-6.3-astra" "gemini-4-neon"))

           ;; Both writers start from the incumbent. Share only an eligible alternative.
           (proposal-text (compose proposer incumbent "" task))
           (draft (if (= proposal-text incumbent.abstract) incumbent (prepare-candidate proposal-text task)))
           (alternative (if (and (eligible draft) (not (= draft.abstract incumbent.abstract)))
                          draft.abstract ""))
           (synthesis-text (compose synthesizer incumbent alternative task))

           ;; A synthesis still has to beat the stronger of the two drafts.
           (proposal (challenge incumbent draft incumbent-first task))
           (leader (if proposal.accepted draft incumbent))
           (reverse-order (not incumbent-first))
           (synthesis (cond
             ((or (= synthesis-text proposal-text) (= synthesis-text draft.abstract))
              (skipped draft reverse-order))
             ((= synthesis-text incumbent.abstract) (skipped incumbent reverse-order))
             (else (challenge leader (prepare-candidate synthesis-text task) reverse-order task)))))
      (record Round :proposal proposal :synthesis synthesis)))

  ;; Search and final selection

  (defun winner ((incumbent Candidate) (round Round)) -> Candidate
    (cond
      (round.synthesis.accepted round.synthesis.candidate)
      (round.proposal.accepted round.proposal.candidate)
      (else incumbent)))

  (defun finish ((best Candidate) (original Candidate) (baseline Candidate)
                 (review Panel) (history List[Round])) -> Outcome
    (if (eligible best)
      (variant Outcome SELECTED :best best :unchanged (= best.abstract original.abstract)
        :rounds (list/length history) :seed original :baseline baseline :baselineVotes review.votes :history history)
      (variant Outcome NEEDS_EDIT :rounds (list/length history) :seed original :baseline baseline
        :baselineVotes review.votes :history history)))

  (defworkflow run ((seed String) (limit Int :default 6)) -> Outcome
    (let* ((task (editing-task seed))
           (original (assess seed true task))
           (baseline (correct original task))
           (review (if (and (eligible baseline) (not (= baseline.abstract seed)))
                     (panel seed baseline.abstract true true task)
                     (record Panel :votes (list) :won false)))
           (initial (if review.won baseline original)))
      (loop/recur :max limit
        :state (loop-state (best Candidate initial) (no-gain Int 0) (history List[Round] (list)))
        :on-exhausted (finish s.best original baseline review s.history)
        (fn (s)
          (let* ((round (run-round s.best (list/length s.history) task))
                 (best (winner s.best round))
                 (history (list/append s.history round))
                 (improved (or round.proposal.accepted round.synthesis.accepted))
                 (no-gain (if improved 0 (+ s.no-gain 1))))
            (if (or (>= no-gain 2) (>= (list/length history) limit))
              (done (finish best original baseline review history))
              (continue (loop-state :like s :best best :no-gain no-gain :history history))))))))

  ;; Editorial brief and inline prompts. Each template is a single string in Workflow Lisp.
  (defun editing-task ((seed String)) -> Task
    (record Task :seed seed
      :paper "manuscript/manuscript.pdf"
      :brief "Apply the abstract guidance in manuscript/ABSTRACT-STYLE-GUIDE.md sections 1–3, manuscript/PROSE-EDITING.md rule 1, manuscript/prompts/scientific-writing-agent.md and manuscript/TERMS.md. Follow the author's parallel local and global phrasing and use finite verbs. Spell out integer multipliers through ten, use the form 2.7- to 4.5-fold and report patterns/s. Scope speed with a short positive condition such as ‘Once trained with known illumination’ and name the GPU count with the rate. Keep accounting details in Methods. Express prospective applications conditionally."))

  (defprompt verify (:fills (paper :text) (text :text)) -> Check
    "As a scientific fact checker, read the relevant body, figures and tables in {paper}. The printed abstract is not evidence. Check what a reasonable reader would infer about the comparison, metric, timing, transfer and applications. An abstract can omit protocol details. A post-training condition with known illumination and a rate on one GPU can adequately scope a reconstruction result. Distinguish matching an acquisition rate from demonstrating live operation. Return SUPPORTED unless a specific inference is materially false or misleading. Use CORRECTABLE for a local factual error and UNSUPPORTED for a central claim without support. Never use UNCHECKED. In evidence give the source and the inference it supports or contradicts. Only for CORRECTABLE, put the offending words and smallest necessary replacement in correction. Otherwise leave correction empty. Keep methodological detail and optional precision in evidence.\n\n{text}")

  (defprompt repair (:fills (brief :text) (text :text) (words :value Int) (issues :value List[String]) (correction :text)) -> String
    "Copyedit this abstract for submission. {brief}\n\nReturn one plain-text paragraph of at most 150 whitespace-separated words. Change only what the length, formatting and factual corrections require. Keep working sentences, their order, rhythm, parallel verbs and scientific qualifications. Trim redundant words before cutting an idea. If nothing needs changing, return the text unchanged.\n\nText ({words} words)\n{text}\n\nFormatting\n{issues}\n\nNecessary factual correction, if any\n{correction}")

  (defprompt write (:fills (paper :text) (brief :text) (original :text) (current :text) (correction :text) (proposal :text)) -> String
    "Coauthor a Nature Computational Science abstract for computational scientists outside ptychography. {brief}\n\nUse the body of {paper} to check any changes. Preserve the author's voice. Improve one consequential weakness in the argument or its expression. Keep the physical contrast, the distinction between the two benchmarks, and the connection from transfer to experimental use and the broader insight. If a coauthor offers an alternative, borrow only what makes the whole paragraph stronger. Retain the starting text if you see no improvement. Return one plain-text paragraph of at most 150 whitespace-separated words.\n\nAuthor's wording\n{original}\n\nStarting text\n{current}\n\nNecessary factual correction, if any\n{correction}\n\nCoauthor alternative, if any\n{proposal}")

  (defprompt compare (:fills (brief :text) (a :text) (b :text)) -> Vote
    "Edit for a Nature Computational Science reader outside ptychography. {brief}\n\nCompare these two anonymous abstracts on independent axes. For prose choose the one that reads more naturally in a single pass. Weigh clarity, rhythm, parallel structure and how much work the reader must do to find the results. Treat intrusions of Methods prose and stacked parentheticals as losses even when technically informative. For argument judge the explanatory insight, evidence, practical consequence and close as a whole. Extra conditions help only when their omission would materially mislead a reader. Judge the writing independently of length compliance and technical auditing. On each axis use A or B for a material advantage and TIE otherwise. In reason quote the decisive wording and explain the tradeoff.\n\nA\n{a}\n\nB\n{b}")
)
