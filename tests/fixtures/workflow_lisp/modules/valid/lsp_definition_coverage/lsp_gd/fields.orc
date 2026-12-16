(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule lsp_gd/fields)
  (export first-reason)

  ;; variant fields and `loop-state` fields; two loops whose states both have a field `round`
  (defunion Verdict (MET (notes String)) (NOT_MET (reasons List[String])))

  (defproc first-reason ((verdict Verdict)) -> String
    (match verdict
      ((MET met) met.notes)
      ((NOT_MET gap) (or-else (list/head gap.reasons) "none"))))

  (defproc refuse ((why List[String])) -> Verdict
    (variant Verdict NOT_MET :reasons why))

  (defproc rounds ((limit Int)) -> String
    (loop/recur :max 3 :state (loop-state (round Int 0) (notes String "start")) :on-exhausted state.notes
      (fn (state) (if (> state.round limit) (done state.notes) (continue (loop-state :like state :round (+ state.round 1)))))))

  (defproc rounds-again ((limit Int)) -> String
    (loop/recur :max 4 :state (loop-state (round Int 1) (notes String "again")) :on-exhausted s.notes
      (fn (s) (if (> s.round limit) (done s.notes) (continue (loop-state :like s :round (+ s.round 2)))))))

  ;; nested loops whose states are both bound `s`: the inner one shadows the outer
  (defproc nested ((limit Int)) -> Int
    (loop/recur :max 3 :state (loop-state (round Int 0) (total Int 0)) :on-exhausted s.total
      (fn (s)
        (let* ((inner (loop/recur :max 2 :state (loop-state (round Int 10) (acc Int 0)) :on-exhausted s.acc
                        (fn (s) (if (> s.round limit) (done s.acc) (continue (loop-state :like s :round (+ s.round 1))))))))
          (if (> s.round limit) (done s.total) (continue (loop-state :like s :round (+ s.round 1) :total inner)))))))

  ;; a field of a generic union's variant, then a field of the record it holds
  (defrecord Pair (left String) (right String))
  (defunion Box :forall (T) (FULL (value T)) (EMPTY (why String)))

  (defproc left-of ((box Box[Pair])) -> String
    (match box
      ((FULL full) full.value.left)
      ((EMPTY e) e.why)))

  ;; a `loop-state` field of an authored type
  (defproc pair-loop ((limit Int)) -> String
    (loop/recur :max 2 :state (loop-state (pair Pair (record Pair :left "a" :right "b")) (n Int 0)) :on-exhausted s.pair.left
      (fn (s) (if (> s.n limit) (done s.pair.right) (continue (loop-state :like s :n (+ s.n 1)))))))

  ;; constructors written as `:on-exhausted`: the typechecker keeps no row for them
  (defproc give-up ((limit Int) (why List[String])) -> Verdict
    (loop/recur :max 2 :state (loop-state (n Int 0)) :on-exhausted (variant Verdict NOT_MET :reasons why)
      (fn (s) (if (> s.n limit) (done (variant Verdict MET :notes "met")) (continue (loop-state :like s :n (+ s.n 1)))))))

  (defproc pair-or ((limit Int)) -> Pair
    (loop/recur :max 2 :state (loop-state (n Int 0)) :on-exhausted (record Pair :left "l" :right "r")
      (fn (s) (if (> s.n limit) (done (record Pair :left "a" :right "b")) (continue (loop-state :like s :n (+ s.n 1)))))))

  ;; a body form that can only end the loop
  (defproc only-done ((limit Int)) -> Int
    (loop/recur :max 2 :state (loop-state (n Int 0)) :on-exhausted 0
      (fn (s) (if (> s.n limit) (done 1) (done 2)))))
)
