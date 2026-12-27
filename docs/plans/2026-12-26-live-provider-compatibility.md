# Installed provider checks for live workflows

The [live workflow roadmap](2026-12-26-live-workflows-roadmap.md#verification)
requires separate installed evidence. This ledger covers transport mechanics
only. It makes no quality comparison or release decision. Keep every pytest
process on a closed path with stand-ins. Run these checks separately.

## Scope and limit

The coordinator authorizes up to eight Codex turns with ChatGPT subscription
login on the host, model `gpt-6-luna` at low effort, up to 120 seconds each.
Count each attempted dispatch, including a timeout or cutoff. No subagent
may spend this allowance. Stop on a usage limit. No fallback model,
other vendor, API key or container. Use only short synthetic data in a
disposable directory, read-only model access and no human approvals.
Keep session locators, account state, raw events and credentials out of
the repository. Report actual counts and token cost using the
[packaged rates](../../orchestrator/providers/price_table.json).

## Checks

- Compare an ordinary terminal response to the exact decoded text. Confirm
  there is a unique successful completion for the original request.
- Submit a fresh turn and a continuation using the same prompt. Check
  whether the native store distinguishes their independent request keys,
  response bytes, predecessor and generation after the transport exits.
- For a dedicated ORC question tool, check whether an exact tool completion
  distinguishes a delivered answer from server request cleanup. Check
  steering separately against the active turn and an expired selection.
- Use remaining calls only to settle a specific integration uncertainty
  or check a real ORC adapter route. A low-level protocol event proves
  only that event. A shim cannot qualify an installed integration.

The [App Server reference](https://developers.openai.com/codex/app-server)
and schemas exported by the installed CLI describe the protocol. Keep
unproven combinations disabled.

## Evidence

Preflight found Codex 0.180.0 and a ChatGPT login. Exporting the local
schema and checking login status dispatched no model turns.

### Native protocol, Codex 0.180.0

Three of eight authorized turns were dispatched. All completed on
`gpt-6-luna`, effort `low`, with read-only sandbox and approvals disabled.
Counts subtract the prior thread total on resume. Input excludes cache
reads. The price column estimates compute at the packaged rates.

| Turn | Input | Output | Cache read | Cache write | Priced tokens in USD |
| --- | ---: | ---: | ---: | ---: | ---: |
| Isolated question and steer | 458 | 27 | 0 | 0 | 0.00005930 |
| Persistent fresh turn | 2,071 | 7 | 3,712 | 0 | 0.00024772 |
| Same prompt after restart | 39 | 7 | 5,780 | 0 | 0.00006520 |
| Total | 2,568 | 41 | 9,492 | 0 | 0.00037222 |

The isolated thread had explicit base and developer instructions, no
inherited environments or capability roots, and a single dynamic tool.
A matching `item/tool/call` received a synthetic answer. The subsequent
`item/completed` identified the same dynamic tool call, successful status
and matching result. A concurrent `turn/steer` with the active
`expectedTurnId` returned that turn ID. The turn completed with one
matching final answer. This does not demonstrate blocking of a stale steer.

For the persistent thread, stop the server after the first turn. Resume
the thread in a second process. Dispatch the same text with a different
`clientUserMessageId`. In each turn the completed user item carried its
own `clientId`. The native log retained it as `item.client_id` in the
completed `UserMessage` event. Each turn had one completed
`AgentMessage` in `final_answer` phase and one matching task completion.
The existing native walker found two successive positions and no open turn.
No request key appeared in the prompt. Check the message identifier,
not the separate `clientTurnId` field. An isolated ephemeral session
does not establish this persistence property.

These are protocol observations. Admission of a production ORC route still
requires adapter integration, negative tests and crash recovery.
