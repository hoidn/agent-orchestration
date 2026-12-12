(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule triage)
  (export run)

  (defrecord Tree (root String) (head String))
  (defrecord Batch (source String) (sha256 String) (selectors List[String])
                   (candidate Tree) (base Tree) (output String))
  (defrecord Evidence (failed List[String]) (report String))
  (defrecord Case (selector String) (ordinary Evidence) (original Evidence) (baseline Evidence))
  (defrecord Receipt (file String) (cases Int))

  (defproc check ((tree Tree) (selectors List[String]) (mask String) (workers Int) (output String)) -> Evidence
    (command-result probe :inputs ((tree tree) (selectors selectors) (mask mask)
                                   (workers workers) (output output)) :returns Evidence))

  (defworkflow run ((log String) (candidate String) (base String)
                    (mask String) (workers Int) (output String)) -> Receipt
    (let* ((batch (command-result discover :inputs ((log log) (candidate candidate) (base base)
                          (mask mask) (workers workers) (output output)) :returns Batch))
           (omitted (record Evidence :failed (list) :report ""))
           (cases (list/map-effect ((selector batch.selectors)) :max 100
             (let* ((one (list selector))
                    (ordinary (check batch.candidate one "0002" 0 output))
                    (original (if (= mask "0077") (check batch.candidate one mask 0 output) ordinary))
                    (baseline (if (or (= mask "0002") (> (list/length original.failed) 0))
                                  (check batch.base one mask 0 output) omitted)))
               (record Case :selector selector :ordinary ordinary :original original :baseline baseline))))
           (grouped (if (= mask "0002") (check batch.candidate batch.selectors mask workers output) omitted))
           (base_group (if (> (list/length grouped.failed) 0)
                           (check batch.base batch.selectors mask workers output) omitted)))
      (command-result publish :inputs ((batch batch) (cases cases) (grouped grouped)
                        (base_group base_group) (mask mask) (workers workers)) :returns Receipt))))
