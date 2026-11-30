(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule lsp_prompt_tokens/entry)
  (import lsp_prompt_tokens/lib :as lib :only (Note shared relay-on))
  (import std/ask :only (ask))
  (import std/host :only (HostReply))
  (export exercise)

  (defprompt local-ask (:fills (message :text)) -> Note
    "Answer {message}")

  (defenum Approval YES NO)
  (defprompt approve (:fills (message :text)) -> Approval
    "Approve {message}?")

  (defproc confirm ((message String)) -> HostReply[Approval]
    (request-input (approve :message message) :timeout-sec 60))

  (defworkflow exercise ((message String)) -> Note
    (let* ((reviewer (bind-proc (proc-ref ask) :who providers.review :model "m" :effort "low" :timeout 60))
           (in-place (provider-result providers.review :prompt (local-ask :message message)))
           (aliased (provider-result providers.review :prompt (lib.shared :message message)))
           (canonical (provider-result providers.review :prompt (lsp_prompt_tokens/lib/shared :message message)))
           (phased (provider-result providers.review :prompt (shared :message message)
                     :delivery :phased :timeout-sec 60))
           (passed (relay-on providers.review (shared :message message)))
           (role (reviewer (local-ask :message message)))
           (external (provider-result providers.review :prompt prompts.review
                       :inputs (message) :returns Note))
           (reply (confirm message)))
      role))
)
