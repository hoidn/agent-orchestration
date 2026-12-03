(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule lsp_mdef/library)
  (import std/ask :only (ask))
  (import std/context :only (PhaseCtx))
  (import std/host :only (HostReply))
  (import std/phase :as sp :only (BlockerClass ReviewDecision ReviewFindings ReviewReportPath with-phase))
  (export run)
  (defproc kinds ((blocker BlockerClass) (decision ReviewDecision) (findings ReviewFindings)
                  (report ReviewReportPath) (reply HostReply[String])) -> String
    "x")
  (defworkflow run ((ctx PhaseCtx) (topic String)) -> String
    (let* ((who (bind-proc (proc-ref ask) :who providers.review :model "m" :effort "low" :timeout 60)))
      (with-phase ctx ctx.phase-name topic))))
