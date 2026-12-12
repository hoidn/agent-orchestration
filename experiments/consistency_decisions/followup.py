"""Pure queue transitions for focused consistency follow-ups."""

from __future__ import annotations

from collections.abc import Mapping
import re
from typing import Any

_FIELDS = {
    "action",
    "key",
    "rule_path",
    "rule_quote",
    "guide_path",
    "guide_quote",
    "reason",
}
_ISSUE_FIELDS = _FIELDS - {"action"} | {"head", "reviewed"}
_SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
_HASH = re.compile(r"(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})\Z")


def decide(
    prior: Mapping[str, Any], packet: Mapping[str, Any], answer: Mapping[str, Any]
) -> dict[str, Any]:
    """Return the next open queue, action, detail and optional new draft."""
    opened = dict(prior) if isinstance(prior, Mapping) else {}
    if not isinstance(prior, Mapping) or not _valid_prior(opened):
        return _result(opened, "INCOMPLETE", "Prior queue is malformed.")
    if not _valid_packet(packet) or not _valid_answer(answer):
        return _result(opened, "INCOMPLETE", "Packet or answer is malformed.")
    action, key = answer["action"], answer["key"]
    if action == "QUIET":
        return _result(opened, "QUIET", answer["reason"])
    issue = opened.get(key)
    if action == "WAIT":
        return _wait(opened, issue, packet, answer)
    if action == "REVIEW":
        return _review(opened, issue, packet, answer)
    return _close(opened, issue, packet, answer)


def _wait(opened: dict, issue: Any, packet: Mapping, answer: Mapping) -> dict:
    pair = (answer["rule_path"], answer["guide_path"])
    rule, guide = pair
    if bool(rule) != bool(guide) or (
        rule and (not _safe_path(rule) or not _safe_path(guide))
    ):
        return _result(
            opened, "INCOMPLETE", "WAIT requires both safe source paths or neither."
        )
    if pair == ("", "") and (answer["rule_quote"] or answer["guide_quote"]):
        return _result(opened, "INCOMPLETE", "WAIT quotes require source paths.")
    if rule and any(path not in packet["sources"] for path in pair):
        return _result(
            opened, "INCOMPLETE", "WAIT sources must be present in this packet."
        )
    if issue is None:
        opened[answer["key"]] = _record(answer, packet["head"], reviewed=False)
    else:
        old_pair = (issue["rule_path"], issue["guide_path"])
        if rule and all(old_pair) and pair != old_pair:
            return _result(
                opened, "INCOMPLETE", "Issue key collides with a different source pair."
            )
        if not issue["reviewed"]:
            updated = dict(issue)
            if rule:
                updated.update(
                    rule_path=rule,
                    guide_path=guide,
                    rule_quote=answer["rule_quote"],
                    guide_quote=answer["guide_quote"],
                )
            updated.update(head=packet["head"], reason=answer["reason"])
            opened[answer["key"]] = updated
    return _result(opened, "WAIT", answer["reason"])


def _review(opened: dict, issue: Any, packet: Mapping, answer: Mapping) -> dict:
    sources = packet["sources"]
    if not _quoted(sources, answer["rule_path"], answer["rule_quote"]) or not _quoted(
        sources, answer["guide_path"], answer["guide_quote"]
    ):
        return _result(
            opened,
            "INCOMPLETE",
            "REVIEW needs exact, nonblank quotes in current sources.",
        )
    pair = (answer["rule_path"], answer["guide_path"])
    if issue is not None:
        old_pair = (issue["rule_path"], issue["guide_path"])
        if all(old_pair) and pair != old_pair:
            return _result(
                opened, "INCOMPLETE", "Issue key collides with a different source pair."
            )
        old_quotes_hold = all(
            issue[name] in sources[path]
            for name, path in (("rule_quote", pair[0]), ("guide_quote", pair[1]))
            if issue[name]
        )
        if issue["reviewed"] and old_quotes_hold:
            updated = dict(issue)
            updated["head"] = packet["head"]
            opened[answer["key"]] = updated
            return _result(
                opened,
                "PENDING",
                f"Issue {answer['key']} remains open on retained evidence.",
            )
        if issue["reviewed"] and issue["head"].lower() == packet["head"].lower():
            return _result(
                opened,
                "INCOMPLETE",
                "Changed evidence requires a fresh packet revision.",
            )
    opened[answer["key"]] = _record(answer, packet["head"], reviewed=True)
    draft = (
        f"Use the consistency skill for revision {packet['head']}. Question or next step: {answer['reason']} "
        f"Check {pair[0]} ({answer['rule_quote']}) against {pair[1]} ({answer['guide_quote']})."
    )
    return _result(
        opened, "REVIEW", f"New review evidence recorded for {answer['key']}.", draft
    )


def _close(opened: dict, issue: Any, packet: Mapping, answer: Mapping) -> dict:
    pair = (answer["rule_path"], answer["guide_path"])
    if issue is None or (issue["rule_path"], issue["guide_path"]) != pair:
        return _result(
            opened,
            "INCOMPLETE",
            "CLOSED must name an open issue in the same source pair.",
        )
    sources = packet["sources"]
    if not _quoted(sources, pair[0], answer["rule_quote"]) or not _quoted(
        sources, pair[1], answer["guide_quote"]
    ):
        return _result(
            opened,
            "INCOMPLETE",
            "CLOSED needs exact, nonblank quotes in current sources.",
        )
    if issue["head"].lower() == packet["head"].lower():
        return _result(opened, "INCOMPLETE", "CLOSED requires a fresh packet revision.")
    old = (issue["rule_quote"], issue["guide_quote"])
    live = tuple(
        bool(quote) and quote in sources[path]
        for quote, path in zip(old, pair, strict=True)
    )
    if (
        not any(old)
        or all(live)
        or (not old[0] and live[1])
        or (not old[1] and live[0])
    ):
        return _result(
            opened,
            "INCOMPLETE",
            "CLOSED requires changed evidence from the open issue.",
        )
    del opened[answer["key"]]
    return _result(
        opened, "CLOSED", f"Issue {answer['key']} closed on changed evidence."
    )


def _valid_prior(opened: Mapping) -> bool:
    return all(_valid_issue(key, issue) for key, issue in opened.items())


def _valid_issue(key: Any, issue: Any) -> bool:
    if (
        not isinstance(key, str)
        or not _SLUG.fullmatch(key)
        or not isinstance(issue, Mapping)
    ):
        return False
    if set(issue) != _ISSUE_FIELDS or issue.get("key") != key:
        return False
    if not all(
        isinstance(issue.get(name), str) for name in _ISSUE_FIELDS - {"reviewed"}
    ):
        return False
    rule, guide = issue["rule_path"], issue["guide_path"]
    return (
        bool(rule) == bool(guide)
        and (not rule or (_safe_path(rule) and _safe_path(guide)))
        and bool(_HASH.fullmatch(issue["head"]))
        and type(issue["reviewed"]) is bool
        and bool(issue["reason"].strip())
        and (
            not issue["reviewed"]
            or (
                bool(rule)
                and issue["rule_quote"].strip()
                and issue["guide_quote"].strip()
            )
        )
        and (bool(rule) or not (issue["rule_quote"] or issue["guide_quote"]))
    )


def _valid_packet(packet: Any) -> bool:
    if (
        not isinstance(packet, Mapping)
        or not isinstance(packet.get("head"), str)
        or not _HASH.fullmatch(packet["head"])
    ):
        return False
    sources = packet.get("sources")
    return isinstance(sources, Mapping) and all(
        isinstance(path, str) and _safe_path(path) and isinstance(text, str)
        for path, text in sources.items()
    )


def _valid_answer(answer: Any) -> bool:
    if not isinstance(answer, Mapping) or set(answer) != _FIELDS:
        return False
    if (
        not all(isinstance(value, str) for value in answer.values())
        or not answer["reason"].strip()
    ):
        return False
    action, key = answer["action"], answer["key"]
    return action in {"REVIEW", "WAIT", "QUIET", "CLOSED"} and (
        key == "" if action == "QUIET" else bool(_SLUG.fullmatch(key))
    )


def _quoted(sources: Mapping, path: str, quote: str) -> bool:
    text = sources.get(path)
    return (
        _safe_path(path)
        and isinstance(text, str)
        and bool(quote.strip())
        and quote in text
    )


def _safe_path(path: str) -> bool:
    return (
        bool(path)
        and "\\" not in path
        and not path.startswith("/")
        and all(part not in {"", ".", ".."} for part in path.split("/"))
    )


def _record(answer: Mapping, head: str, *, reviewed: bool) -> dict:
    issue = {name: value for name, value in answer.items() if name != "action"}
    issue.update(head=head, reviewed=reviewed)
    return issue


def _result(opened: dict, action: str, detail: str, draft: str = "") -> dict:
    return {"open": opened, "action": action, "detail": detail, "draft": draft}
