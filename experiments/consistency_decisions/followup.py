"""Pure queue transitions for focused consistency follow-ups."""

from collections.abc import Mapping
from hashlib import sha256
import re

_FIELDS = set("action key rule_path rule_quote guide_path guide_quote reason".split())
_ISSUE_FIELDS = _FIELDS - {"action"} | {"head", "reviewed"}
_SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
_HASH = re.compile(r"(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})\Z")
_NAMES = ("rule", "guide")


def decide(prior: Mapping, packet: Mapping, answer: Mapping) -> dict:
    """Validate the snapshot and return a queue, disposition and optional draft."""
    opened = dict(prior) if isinstance(prior, Mapping) else {}
    if not isinstance(prior, Mapping) or not all(_valid_issue(k, v) for k, v in opened.items()):
        return _result(opened, "INCOMPLETE", "Prior queue is malformed.")
    if not _valid_packet(packet) or not _valid_answer(answer):
        return _result(opened, "INCOMPLETE", "Packet or answer is malformed.")
    action, key = answer["action"], answer["key"]
    issue = opened.get(key)
    if action == "QUIET":
        return _result(opened, action, answer["reason"])
    pair = tuple(answer[f"{name}_path"] for name in _NAMES)
    if issue and issue["rule_path"] and pair != ("", "") and pair != tuple(issue[f"{n}_path"] for n in _NAMES):
        return _result(opened, "INCOMPLETE", "Issue key collides with a different source pair.")
    if action == "WAIT":
        return _wait(opened, issue, packet, answer)
    if not all(_quoted(packet["sources"], answer, name) for name in _NAMES):
        return _result(opened, "INCOMPLETE", f"{action} needs exact, nonblank quotes in current sources.")
    if action == "CLOSED":
        return _close(opened, issue, packet, answer)
    if issue and issue["reviewed"]:
        if _retained(issue, packet["sources"]):
            opened[key] = {**issue, "head": packet["head"]}
            return _result(opened, "PENDING", f"Issue {key} remains open on retained evidence.")
        if issue["head"].lower() == packet["head"].lower():
            return _result(opened, "INCOMPLETE", "Changed evidence requires a fresh packet revision.")
    opened[key] = _record(answer, packet, reviewed=True)
    draft = (
        f"Use the consistency skill for revision {packet['head']}. Question or next step: {answer['reason']} "
        f"Check {pair[0]} ({answer['rule_quote']}) against {pair[1]} ({answer['guide_quote']})."
    )
    return _result(opened, "REVIEW", f"New review evidence recorded for {key}.", draft)


def _wait(opened, issue, packet, answer):
    pair = tuple(answer[f"{name}_path"] for name in _NAMES)
    if bool(pair[0]) != bool(pair[1]) or any(p and not _safe_path(p) for p in pair):
        return _result(opened, "INCOMPLETE", "WAIT requires both safe source paths or neither.")
    if not pair[0] and any(answer[f"{n}_quote"] for n in _NAMES):
        return _result(opened, "INCOMPLETE", "WAIT quotes require source paths.")
    if pair[0] and any(p not in packet["sources"] for p in pair):
        return _result(opened, "INCOMPLETE", "WAIT sources must be present in this packet.")
    if not issue or not issue["reviewed"]:
        updated = _record(answer, packet, reviewed=False)
        if issue and not pair[0]:
            updated.update({k: issue[k] for k in ("rule_path", "rule_quote", "guide_path", "guide_quote")})
        opened[answer["key"]] = updated
    return _result(opened, "WAIT", answer["reason"])


def _close(opened, issue, packet, answer):
    if not issue:
        return _result(opened, "INCOMPLETE", "CLOSED must name an open issue.")
    if issue["head"].lower() == packet["head"].lower():
        return _result(opened, "INCOMPLETE", "CLOSED requires a fresh packet revision.")
    if issue["reviewed"] and _retained(issue, packet["sources"]):
        return _result(opened, "INCOMPLETE", "CLOSED requires changed evidence from the open issue.")
    del opened[answer["key"]]
    return _result(opened, "CLOSED", f"Issue {answer['key']} closed on current evidence.")


def _valid_issue(key, issue):
    if not isinstance(key, str) or not _SLUG.fullmatch(key) or not isinstance(issue, Mapping):
        return False
    if set(issue) - {"context"} != _ISSUE_FIELDS or issue.get("key") != key:
        return False
    if not all(isinstance(issue[n], str) for n in _ISSUE_FIELDS - {"reviewed"}):
        return False
    pair = tuple(issue[f"{n}_path"] for n in _NAMES)
    context = issue.get("context", [])
    return (
        type(issue["reviewed"]) is bool and bool(_HASH.fullmatch(issue["head"]))
        and bool(issue["reason"].strip()) and bool(pair[0]) == bool(pair[1])
        and all(not p or _safe_path(p) for p in pair)
        and (bool(pair[0]) or not any(issue[f"{n}_quote"] for n in _NAMES))
        and (not issue["reviewed"] or all(pair) and all(issue[f"{n}_quote"].strip() for n in _NAMES))
        and isinstance(context, list) and len(context) in (0, 2)
        and all(isinstance(h, str) and len(h) == 64 and _HASH.fullmatch(h) for h in context)
    )


def _valid_packet(packet):
    if not isinstance(packet, Mapping) or not isinstance(packet.get("head"), str) or not _HASH.fullmatch(packet["head"]):
        return False
    sources = packet.get("sources")
    return isinstance(sources, Mapping) and all(
        isinstance(p, str) and _safe_path(p) and isinstance(t, str) for p, t in sources.items()
    )


def _valid_answer(answer):
    return (
        isinstance(answer, Mapping) and set(answer) == _FIELDS
        and all(isinstance(v, str) for v in answer.values()) and bool(answer["reason"].strip())
        and answer["action"] in {"REVIEW", "WAIT", "QUIET", "CLOSED"}
        and (answer["key"] == "" if answer["action"] == "QUIET" else bool(_SLUG.fullmatch(answer["key"])))
    )


def _quoted(sources, record, name):
    path, quote = record[f"{name}_path"], record[f"{name}_quote"]
    return _safe_path(path) and bool(quote.strip()) and quote in sources.get(path, "")


def _contexts(text, quote):
    """Fingerprint cited lines and the preceding nonempty Markdown paragraph.

    Skip blank separators before the citation; additions after it do not retire
    evidence. This bounded context check does not prove unchanged meaning.
    """
    for match in re.finditer(re.escape(quote), text):
        start = text.rfind("\n", 0, match.start()) + 1
        preceding = re.split(r"\n[ \t]*\n", text[:start].rstrip())[-1]
        end = text.find("\n", match.end() - 1)
        passage = text[start:end if end >= 0 else len(text)]
        context = preceding + "\n" + passage if preceding else passage
        yield sha256(context.encode()).hexdigest()


def _retained(issue, sources):
    context = issue.get("context")
    return all(
        _quoted(sources, issue, name)
        and (not context or context[i] in _contexts(sources[issue[f"{name}_path"]], issue[f"{name}_quote"]))
        for i, name in enumerate(_NAMES)
    )


def _safe_path(path):
    return bool(path) and "\\" not in path and not path.startswith("/") and all(
        part not in {"", ".", ".."} for part in path.split("/")
    )


def _record(answer, packet, *, reviewed):
    issue = {k: v for k, v in answer.items() if k != "action"}
    issue.update(head=packet["head"], reviewed=reviewed)
    if reviewed:
        issue["context"] = [next(_contexts(packet["sources"][issue[f"{n}_path"]], issue[f"{n}_quote"])) for n in _NAMES]
    return issue


def _result(opened, action, detail, draft=""):
    return {"open": opened, "action": action, "detail": detail, "draft": draft}
