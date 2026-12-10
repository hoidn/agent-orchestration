"""Reading one reviewer call's transport stream (TB reviewers P1, docs/plans/2026-12-09-tb-reviewers-p1-plan.md,
sections 4 and 6): the typed verdict, whether the CLI ended normally, its error text, and the patterns that make a
call a usage `limit`, a `refusal` or a dialog `error`. Every pattern lives in `PATTERNS`; only the CLI's own error
text (stderr, an error result, a Codex error event, an `agy` result error) is matched, never the model's text.

Streams: `claude -p --output-format stream-json` (`system`/`assistant`/`result` lines), `codex exec --json`
(`thread.*`/`turn.*`/`item.*` lines), `agy --output-format stream-json` (`init`/`step_update`/`result` lines).
No live call has shown where each CLI puts its schema output, so `verdict` tries, in order: a structured field of the
final event (`STRUCTURED`) or Claude's last `StructuredOutput` tool call, Codex's `-o` file, the final message parsed as JSON, the last JSON object in the final
text; the first candidate that validates against the schema wins.
"""

import json
import re

import jsonschema

from experiments.seed_set import units
from orchestrator.providers.types import ProviderSessionMetadataMode

CLAUDE, CODEX, AGY = "claude", "codex", "agy"
MODES = {CLAUDE: ProviderSessionMetadataMode.CLAUDE_STREAM_JSON_STDOUT.value,
         CODEX: ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT.value,
         AGY: ProviderSessionMetadataMode.AGY_STREAM_JSON_STDOUT.value}
STRUCTURED = ("structured_output", "structuredOutput")
PATTERNS = {
    # a usage limit: the seed-set kit's vendor wordings, a 429, Google's quota answer
    "limit": re.compile(units.LIMIT_TEXT.pattern + r"|\b429\b|resource.?exhausted|quota", re.I),
    # the provider's safeguards
    "refusal": re.compile(r"usage polic|safety|flagged|refus|prohibited|blocklist|recitation|content filter", re.I),
    # a trust or login dialog the closed input cannot answer, or a login the CLI lacks
    "dialog": re.compile(r"log ?in\b|sign ?in\b|not logged|authenticat|do you trust|trust (?:this|the) "
                         r"(?:folder|directory|workspace)", re.I),
}
AGY_REFUSAL_REASONS = ("safety", "prohibited_content", "blocklist", "recitation", "spii")


def events(raw):
    """The JSON objects among a stream's lines; a cut or non-JSON line is skipped."""
    found = []
    for line in raw.decode(errors="replace").splitlines():
        value = units.json_object(line) if line.lstrip().startswith("{") else {}
        found += [value] if value else []
    return found


def results(evs, kind):
    if kind == CLAUDE:
        return [e for e in evs if e.get("type") == "result"]
    if kind == AGY:
        return [e["result"] for e in evs if e.get("event") == "result" and isinstance(e.get("result"), dict)]
    return [e for e in evs if e.get("type") in ("turn.completed", "turn.failed")]


def ended(kind, evs):
    """Whether the CLI ended its turn normally (it may still have given no valid verdict)."""
    if kind == CODEX:
        return units.succeeded(evs, units.CODEX)
    found = results(evs, kind)
    if kind == CLAUDE:
        return bool(found) and not any(e.get("is_error") for e in found)
    return bool(found) and found[-1].get("status") == "SUCCESS"


def claude_errors(evs):
    return [f"{e.get('api_error') or ''} {e.get('result') or ''}" for e in results(evs, CLAUDE) if e.get("is_error")]


def codex_errors(evs):
    return [line for e in evs for line in units.codex_error(e)]


def agy_errors(evs):
    return [f"{e.get('finished_reason') or ''} {e.get('error') or ''}" for e in results(evs, AGY)
            if e.get("status") != "SUCCESS"]


def error_text(kind, evs, stderr):
    """The CLI's own error lines: stderr, then the error results or events of its stream."""
    errors = {CLAUDE: claude_errors, CODEX: codex_errors, AGY: agy_errors}[kind](evs)
    return "\n".join(line.strip() for line in [stderr, *errors] if line.strip())


def usage_limit(kind, evs, stderr):
    """{"rule", "text"} when a usage limit may have cut the call, else None (fail closed: a limit wording in an error
    line counts). Claude's recorded answer (`api_error` usage_limit_reached, status 429) and a rejected
    `rate_limit_event` are read as the seed-set kit reads them."""
    if kind == CLAUDE:
        found = results(evs, kind)
        errors = [e for e in found if e.get("is_error")]
        if units.recorded_answer(found) or "429" in units.error_statuses(errors):
            return {"rule": "recorded usage-limit answer", "text": error_text(kind, evs, stderr)[:300]}
        if errors and any(map(units.rejected_event, evs)):
            return {"rule": "error beside a rejected rate_limit_event", "text": error_text(kind, evs, stderr)[:300]}
    text = error_text(kind, evs, stderr)
    if not ended(kind, evs) and (found := PATTERNS["limit"].search(text)):
        return {"rule": f"limit wording {found.group(0)!r}", "text": text[:300]}
    return None


def paid_usage(kind, evs):
    """Claude's rate_limit_event shows extra (paid) usage in use: every start pauses, as a limit does."""
    return kind == CLAUDE and any(map(units.paid_usage, evs))


def claude_window(kind, evs):
    """The highest utilization (0 to 1) any of Claude's `rate_limit_event`s reports for a window, else None."""
    if kind != CLAUDE:
        return None
    found = [float(window["utilization"]) for e in evs if e.get("type") == "rate_limit_event"
             for window in [e.get("rate_limit_info") or {}, *((e.get("rate_limit_info") or {}).get("unifiedWindows")
                                                              or {}).values()]
             if isinstance(window, dict) and isinstance(window.get("utilization"), (int, float))]
    return max(found, default=None)


def stop_reasons(kind, evs):
    """The stop reasons a stream names: Claude's (an event's or its message's), agy's result `finished_reason`."""
    if kind == AGY:
        return {str(e.get("finished_reason")).lower() for e in results(evs, kind)}
    messages = [e.get("message") for e in evs if isinstance(e.get("message"), dict)]
    return {e.get("stop_reason") for e in evs} | {m.get("stop_reason") for m in messages} if kind == CLAUDE else set()


def refusal(kind, evs, stderr):
    """Why the provider's safeguards stopped the call, or None."""
    if found := sorted(stop_reasons(kind, evs) & {"refusal", *AGY_REFUSAL_REASONS}):
        return f"stop reason {found[0]}"
    found = not ended(kind, evs) and PATTERNS["refusal"].search(error_text(kind, evs, stderr))
    return f"safeguard wording {found.group(0)!r}" if found else None


def dialog(kind, evs, stderr):
    """Why a call that did not end normally stopped at a dialog or a missing login, or None."""
    found = not ended(kind, evs) and PATTERNS["dialog"].search(error_text(kind, evs, stderr))
    return f"dialog or login wording {found.group(0)!r}" if found else None


def final_text(kind, evs):
    """The final message: Claude's last result text, Codex's last agent message, agy's last result response."""
    if kind == CODEX:
        items = [e["item"] for e in evs if e.get("type") == "item.completed" and isinstance(e.get("item"), dict)]
        found = [item.get("text") for item in items if item.get("type") == "agent_message"]
    else:
        found = [e.get("result" if kind == CLAUDE else "response") for e in results(evs, kind)]
    found = [text for text in found if isinstance(text, str)]
    return found[-1] if found else ""


def structured(kind, evs):
    """A structured field of the final event, else (Claude) the input of the last `StructuredOutput` tool call."""
    found = results(evs, kind)
    final = found[-1] if found and kind != CODEX else {}
    if value := next((final[key] for key in STRUCTURED if key in final), None):
        return value
    calls = structured_calls(evs) if kind == CLAUDE else []
    return calls[-1] if calls else None


def structured_calls(evs):
    """The inputs of Claude's `StructuredOutput` tool calls, in order."""
    blocks = [block for e in evs if e.get("type") == "assistant"
              for block in (e.get("message") or {}).get("content") or [] if isinstance(block, dict)]
    return [block.get("input") for block in blocks if block.get("type") == "tool_use"
            and block.get("name") == "StructuredOutput"]


def json_values(candidate):
    """The objects a candidate may hold: itself (a dict), its whole text as JSON, its last JSON object."""
    if isinstance(candidate, dict):
        return [candidate]
    if not isinstance(candidate, str):
        return []
    found = []
    try:
        whole = json.loads(candidate.strip())
        found += [whole] if isinstance(whole, dict) else []
    except ValueError:
        pass
    decoder = json.JSONDecoder()
    for start in reversed([m.start() for m in re.finditer(r"\{", candidate)]):
        try:
            value, _ = decoder.raw_decode(candidate, start)
        except ValueError:
            continue
        if isinstance(value, dict):
            return found + [value]
    return found


def verdict(kind, evs, schema, out_text=None):
    """(the first candidate object that validates, None) or (None, why none does)."""
    candidates = [structured(kind, evs), out_text, final_text(kind, evs)]
    validator = jsonschema.Draft202012Validator(schema)
    seen = 0
    for candidate in candidates:
        for value in json_values(candidate):
            seen += 1
            if validator.is_valid(value):
                return value, None
    return None, "no JSON object in the output" if not seen else f"{seen} JSON objects, none valid against the schema"


def reported_models(kind, evs):
    """Every model id the stream names (Claude: init, messages, modelUsage; agy: init; any event's top-level
    `model`)."""
    found = {e["model"] for e in evs if isinstance(e.get("model"), str)}
    for e in evs:
        message = e.get("message") if isinstance(e.get("message"), dict) else {}
        init = e.get("init") if isinstance(e.get("init"), dict) else {}
        found |= {value for value in (message.get("model"), init.get("model")) if isinstance(value, str)}
        if isinstance(e.get("modelUsage"), dict):
            found |= set(e["modelUsage"])
    return sorted(found)
