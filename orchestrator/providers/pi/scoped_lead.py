"""Evidence for proposals from the single restricted Pi lead tool."""

from collections import deque
from dataclasses import dataclass

from .transport import parse_pi_event

TOOL_NAME = "orc_steer"
_READY_DIAGNOSTIC = b'{"type":"orc.pi_scoped_lead","version":1}\n'
_SYSTEM_SECTIONS = {"preamble", "tools", "rules", "docs", "model", "cwd"}
_RESULT = {"content": [{"type": "text", "text": "Steering proposal recorded for validation."}],
           "details": {"status": "proposed"}}
_BOUNDARIES = {"session", "agent_start", "agent_end", "agent_settled", "response"}
_EVIDENCE = _BOUNDARIES | {"message_end", "tool_execution_start", "tool_execution_end", "tool_execution_update"}


@dataclass(frozen=True)
class Proposal:
    call_id: str
    selection: str
    text: str


def checked_proposals(raw, diagnostics, messages, session_id):
    """Match every native message, plus the exact wire execution of each tool call."""
    if diagnostics != _READY_DIAGNOSTIC or not raw.endswith(b"\n"):
        return None
    events = [parse_pi_event(line) for line in raw.splitlines() if line.strip()]
    related = [event for event in events if event["type"] in _EVIDENCE]
    boundaries = [event for event in related if event["type"] in _BOUNDARIES]
    if [event["type"] for event in boundaries] != ["session", "agent_start", "agent_end", "agent_settled"]:
        return None
    header, start, end, settled = boundaries
    if related[:2] != [header, start] or related[-2:] != [end, settled]:
        return None
    if (header.get("id") != session_id or settled.get("aborted") is not False
            or end.get("willRetry", False) is not False):
        return None
    exchange = related[2:-2]
    if [event.get("message") for event in exchange if event["type"] == "message_end"] != messages:
        return None
    if end.get("messages") != messages:
        return None
    return _cycles(deque(exchange))


def _cycles(events):
    setup = _next_message(events, "system")
    if setup is not None and not _setup_message(setup):
        return None
    if _next_message(events, "user") is None:
        return None
    proposals = {}
    while (assistant := _next_message(events, "assistant")) is not None:
        blocks = assistant.get("content")
        if not isinstance(blocks, list):
            return None
        calls = _proposals(blocks)
        if calls is None or proposals.keys() & calls.keys():
            return None
        if assistant.get("stopReason") == "stop" and not calls and not events:
            return tuple(proposals.values())
        if assistant.get("stopReason") != "toolUse" or not calls or not _cycle(events, calls):
            return None
        proposals.update(calls)
    return None


def _setup_message(message):
    """Pi may prepend a system patch and the active tool declaration before the user."""
    sections = message.get("sections", {})
    tools = message.get("toolsAdded", [])
    return (message.get("content") == "" and message.get("toolsRemoved", []) == []
            and isinstance(sections, dict) and sections.keys() <= _SYSTEM_SECTIONS
            and all(value is None or isinstance(value, str) for value in sections.values())
            and isinstance(tools, list) and len(tools) <= 1
            and all(isinstance(tool, dict) and tool.get("name") == TOOL_NAME for tool in tools))


def _next_message(events, role):
    if events and events[0]["type"] == "message_end":
        message = events[0].get("message")
        if isinstance(message, dict) and message.get("role") == role:
            events.popleft()
            return message


def _bounded_text(value, bound):
    return (isinstance(value, str) and 0 < len(value) <= bound and "\0" not in value
            and len(value.encode("utf-8")) <= bound)


def _proposals(blocks):
    proposals = {}
    for block in blocks:
        if not isinstance(block, dict):
            return None
        if block.get("type") in ("text", "thinking"):
            continue
        key, args = block.get("id"), block.get("arguments")
        if (block.get("type") != "toolCall" or block.get("name") != TOOL_NAME or block.get("argumentsError") is not None
                or not _bounded_text(key, 128) or key in proposals or not isinstance(args, dict)
                or args.keys() != {"selection", "text"} or not _bounded_text(args["selection"], 128)
                or not _bounded_text(args["text"], 8192)):
            return None
        proposals[key] = Proposal(key, args["selection"], args["text"])
    return proposals


def _cycle(events, calls):
    started, ended = set(), set()
    for call_id in calls:
        while events and events[0]["type"] != "message_end":
            if not _execution(events.popleft(), calls, started, ended):
                return False
        message = _next_message(events, "toolResult")
        if message is None or call_id not in ended or not _result(message, call_id):
            return False
    return True


def _execution(event, calls, started, ended):
    key = event.get("toolCallId")
    if not isinstance(key, str) or key not in calls or event.get("toolName") != TOOL_NAME:
        return False
    if event["type"] == "tool_execution_start":
        proposal = calls[key]
        if key in started or event.get("args") != {"selection": proposal.selection, "text": proposal.text}:
            return False
        started.add(key)
        return True
    if event["type"] != "tool_execution_end" or key not in started or key in ended:
        return False
    if event.get("result") != _RESULT or event.get("isError") is not False:
        return False
    ended.add(key)
    return True


def _result(message, call_id):
    return (message.get("toolCallId") == call_id and message.get("toolName") == TOOL_NAME
            and message.get("isError") is False
            and all(message.get(key) == value for key, value in _RESULT.items()))
