"""Validated, atomic persistence for consistency-decision replay state."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path, PurePosixPath
from typing import Any, Mapping

from orchestrator._common import io_atomic


STATE_VERSION = 1
ACTIONS = {
    "INACTIVE",
    "CLOSED",
    "CORRECTION_READY",
    "NEEDS_DECISION",
    "PENDING",
    "REUSED",
    "WAITING",
    "INCOMPLETE",
    "RECONSTRUCTION_REQUIRED",
}
FINDINGS = {"AGREES", "DRIFT", "CONFLICT", "UNCHECKED"}
_CONTEXT_FIELDS = (
    "schema_version",
    "status",
    "event_id",
    "base_commit",
    "first_parent",
    "parent_commits",
    "head_commit",
    "scope",
    "question_id",
    "question",
    "governing_choice",
    "reader_routes",
    "source_paths",
    "follow_up",
    "dependencies",
    "evidence",
)
_RECEIPT_FIELDS = ("status", "commit", "path", "blob_id", "command")


def load_question(packet_path: Path, state_path: Path) -> dict[str, Any]:
    """Return candidate-safe evidence and reuse/follow-up facts for ORC."""
    try:
        packet = _read_json(packet_path)
        _require(isinstance(packet, Mapping), "Prepared packet must be a JSON object.")
    except (OSError, ValueError) as exc:
        return _load_result(
            {},
            status="INCOMPLETE",
            reason=f"Prepared packet could not be read: {exc}",
            reopening_condition="Regenerate the prepared packet from pinned Git evidence.",
        )

    saved = _read_state(state_path)
    event_id = packet.get("event_id")
    prior_event = saved["events"].get(event_id) if isinstance(event_id, str) else None
    if prior_event:
        _require(prior_event["input_fingerprint"] == _digest(packet), "event_id was reused with different packet inputs")
    status = packet.get("status", "INCOMPLETE")
    if status not in {"READY", "INCOMPLETE", "RECONSTRUCTION_REQUIRED"}:
        status = "INCOMPLETE"
    error = _packet_error(packet) if status == "READY" else None
    result_status = "INCOMPLETE" if error else status
    if result_status != "READY":
        return _load_result(
            packet,
            status=result_status,
            reason=_packet_reason(packet, error),
            reopening_condition=_packet_reopening_condition(packet, result_status),
        )

    if prior_event:
        prior_disposition = prior_event["disposition"]
        return _load_result(
            packet,
            status="READY",
            reusable=True,
            reason=prior_disposition["reason"] or "This event already has a durable disposition.",
            reopening_condition=prior_disposition["reopening_condition"],
        )

    question = saved["questions"].get(packet["question_id"])
    follow_up = packet.get("follow_up")
    waiting = _is_waiting(follow_up)
    if waiting:
        owner = follow_up["owner"]
        identifier = follow_up.get("id", "the named follow-up")
        risk = follow_up.get("risk")
        reason = f"Follow-up {identifier} remains in progress with owner {owner}."
        if risk:
            reason += f" Material risk: {risk}"
        return _load_result(
            packet,
            status="READY",
            waiting=True,
            reason=reason,
            reopening_condition=f"Recheck when follow-up {identifier} resolves or loses its owner.",
        )

    if question and _can_reuse(question, packet):
        old = question["disposition"]
        return _load_result(
            packet,
            status="READY",
            reusable=True,
            reason=old["reason"] or "Declared evidence matches the retained receipt.",
            reopening_condition=old["reopening_condition"],
        )

    return _load_result(
        packet,
        status="READY",
        reason="Declared evidence or follow-up changed.",
        reopening_condition=_packet_reopening_condition(packet, "READY"),
    )


def validate_finding(packet_path: Path, finding: dict[str, Any]) -> dict[str, Any]:
    """Validate citation identity and successful receipts, not semantic entailment."""
    try:
        packet = _read_json(packet_path)
        _check_packet(packet)
        _check_decision(finding, "variant", FINDINGS)
        variant = finding["variant"]
        if variant == "AGREES":
            _require(isinstance(finding.get("inactive"), bool), "AGREES requires an inactive boolean.")
        _check_evidence(packet, finding["evidence"], required=variant != "UNCHECKED")
        return {"valid": True, "reason": ""}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return {"valid": False, "reason": f"Finding evidence is incomplete: {exc}"}


def save_disposition(state_path: Path, event: dict[str, Any], disposition: dict[str, Any]) -> dict[str, Any]:
    """Atomically save a selected outcome; retries return its original receipt."""
    _require(isinstance(event, Mapping), "Event packet must be a JSON object.")
    _require(isinstance(event.get("event_id"), str) and bool(event["event_id"]), "Event is missing event_id.")
    _validate_disposition(event, disposition)
    saved = _read_state(state_path)
    event_id = event["event_id"]
    fingerprint = _digest(event)
    prior_event = saved["events"].get(event_id)
    if prior_event:
        _require(prior_event["input_fingerprint"] == fingerprint, f"event_id {event_id!r} was reused with different packet inputs")
        previous = prior_event["disposition"]
        _require(disposition["action"] == "REUSED" or dict(disposition) == previous,
                 f"event_id {event_id!r} already has a different durable disposition")
        return previous

    selected = dict(disposition)
    question = saved["questions"].get(event.get("question_id"))
    if selected["action"] == "REUSED":
        _require(question is not None and _can_reuse(question, event), "REUSED requires a still-valid retained disposition.")
    saved["events"][event_id] = {
        "input_fingerprint": fingerprint,
        "disposition_fingerprint": _digest(selected),
        "disposition": selected,
        **{key: event.get(key) for key in ("question_id", "scope", "base_commit", "head_commit")},
    }
    before = {group["group_id"] for group in saved["correction_groups"]}
    _apply_disposition(saved, event, selected, question)
    saved["events"][event_id]["new_correction_groups"] = [
        group["group_id"] for group in saved["correction_groups"] if group["group_id"] not in before
    ]
    payload = json.dumps(saved, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    io_atomic.durable_atomic_write(state_path, payload.encode("utf-8"))
    return selected


def _apply_disposition(saved: dict, event: Mapping, selected: dict, prior: dict | None) -> None:
    action = selected["action"]
    if action == "RECONSTRUCTION_REQUIRED":
        return
    if action != "REUSED":
        if action != "INCOMPLETE" or prior is None:
            _store_question(saved, event, selected, prior)
        if action == "CORRECTION_READY":
            _record_correction(saved, event, selected)
        elif action in {"CLOSED", "INACTIVE", "PENDING", "WAITING", "NEEDS_DECISION"}:
            _close_correction_groups(saved, event["question_id"])
    _account_range(saved, event["event_id"], event)


def command(name: str, inputs: dict[str, Any]) -> dict[str, Any]:
    """Dispatch the three Workflow Lisp command boundaries."""
    if name == "load-question":
        return load_question(Path(inputs["packet"]), Path(inputs["state"]))
    if name == "validate-finding":
        return validate_finding(Path(inputs["packet"]), inputs["finding"])
    if name == "save-disposition":
        packet = _read_json(inputs["packet"])
        return save_disposition(Path(inputs["state"]), packet, inputs["disposition"])
    raise ValueError(f"unknown consistency-decisions command: {name}")


def _load_result(
    packet: Mapping[str, Any],
    *,
    status: str,
    reason: str,
    reopening_condition: str,
    reusable: bool = False,
    waiting: bool = False,
) -> dict[str, Any]:
    return {
        "status": status,
        "question_id": packet.get("question_id", ""),
        "question": packet.get("question", ""),
        "context": _safe_context(packet),
        "evidence": _safe_evidence(packet),
        "reusable": reusable,
        "waiting": waiting,
        "reason": reason,
        "reopening_condition": reopening_condition,
    }


def _safe_context(packet: Mapping[str, Any]) -> dict[str, Any]:
    context = {key: packet[key] for key in _CONTEXT_FIELDS if key in packet}
    context["receipts"] = [_receipt_summary(receipt) for receipt in _receipts(packet)]
    return context


def _receipts(packet: Mapping) -> list[Mapping]:
    receipts = packet.get("receipts")
    return [receipt for receipt in receipts if isinstance(receipt, Mapping)] if isinstance(receipts, list) else []


def _safe_evidence(packet: Mapping[str, Any]) -> list[str]:
    evidence = packet.get("evidence", [])
    return [item for item in evidence if isinstance(item, str)] if isinstance(evidence, list) else []


def _packet_reason(packet: Mapping[str, Any], error: str | None) -> str:
    if error:
        return error
    if isinstance(packet.get("reason"), str) and packet["reason"].strip():
        return packet["reason"]
    return f"Evidence preparation status is {packet.get('status', 'INCOMPLETE')}."


def _packet_reopening_condition(packet: Mapping[str, Any], status: str) -> str:
    if isinstance(packet.get("reopening_condition"), str) and packet["reopening_condition"].strip():
        return packet["reopening_condition"]
    if status == "RECONSTRUCTION_REQUIRED":
        return "Choose an ancestor base and prepare the range again."
    if status == "INCOMPLETE":
        return "Supply valid pinned receipts and prepare the event again."
    return "A declared source or follow-up changes."


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _packet_error(packet: Mapping[str, Any]) -> str | None:
    try:
        _check_packet(packet)
    except (ValueError, KeyError, TypeError) as exc:
        return str(exc)
    return None


def _check_packet(packet: Mapping[str, Any]) -> None:
    _require(isinstance(packet, Mapping), "Prepared packet must be a JSON object.")
    _require(packet.get("schema_version") == 1 and packet.get("status") == "READY", "Prepared packet is not READY schema version 1.")
    for key in ("event_id", "question_id", "question", "governing_choice"):
        _require(isinstance(packet.get(key), str) and bool(packet[key].strip()), f"Prepared packet has invalid {key}.")
    for key in ("base_commit", "head_commit"):
        _require(isinstance(packet.get(key), str) and bool(re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", packet[key])), f"Prepared packet has invalid {key}.")
    _require(isinstance(packet.get("scope"), (str, list, dict)), "Prepared packet has invalid scope.")
    _check_routes(packet)
    receipts = packet.get("receipts")
    _require(isinstance(receipts, list) and bool(receipts), "Prepared packet has no source receipts.")
    for receipt in receipts:
        _check_receipt(receipt, packet["head_commit"])
    _require(set(packet["source_paths"]) <= {r["path"] for r in receipts}, "Declared source is missing a receipt.")
    refs = [c["ref"] for r in receipts for c in r["citations"]]
    _require(len(set(refs)) == len(refs), "Prepared packet repeats a citation identifier.")
    _require(isinstance(packet.get("evidence"), list) and all(isinstance(ref, str) for ref in packet["evidence"]), "Prepared packet evidence must be a list of strings.")
    _require(sorted(packet["evidence"]) == sorted(refs), "Prepared packet evidence identifiers do not match its receipts.")
    _require(packet.get("follow_up") is None or isinstance(packet["follow_up"], Mapping), "Prepared packet follow_up must be an object or null.")
    _require(isinstance(packet.get("dependencies", []), list), "Prepared packet dependencies must be a list.")


def _check_routes(packet: Mapping) -> None:
    paths = packet.get("source_paths")
    _require(isinstance(paths, list) and bool(paths), "Prepared packet source_paths must be a nonempty list.")
    _require(all(_safe_relative_path(path) for path in paths), "Prepared packet has an unsafe source path.")
    routes = packet.get("reader_routes")
    _require(isinstance(routes, list) and bool(routes), "Prepared packet reader_routes must be a nonempty list.")
    for route in routes:
        _require(isinstance(route, Mapping) and isinstance(route.get("id"), str) and bool(route["id"].strip()), "Prepared packet has an invalid reader route.")
        _require(isinstance(route.get("paths"), list) and bool(route["paths"]), "Reader route paths must be a nonempty list.")
        _require(all(_safe_relative_path(path) for path in route["paths"]), "Reader route contains an unsafe path.")


def _check_command(command: Any) -> None:
    _require(isinstance(command, Mapping), "Receipt has no command outcome.")
    _require(isinstance(command.get("argv"), list) and bool(command["argv"]), "Receipt command has no argv.")
    _require(all(isinstance(arg, str) for arg in command["argv"]), "Receipt command argv is malformed.")
    _require(type(command.get("returncode")) is int and command["returncode"] == 0, "Receipt command did not succeed.")


def _check_receipt(receipt: Any, head: str) -> None:
    _require(isinstance(receipt, Mapping), "Prepared packet contains a malformed receipt.")
    _require(receipt.get("status") == "READY" and receipt.get("commit") == head, "Receipt is not READY at the packet head.")
    _require(_safe_relative_path(receipt.get("path")), "Receipt path is unsafe.")
    content, blob_id = receipt.get("content"), receipt.get("blob_id")
    _require(isinstance(content, str), "Receipt content is malformed.")
    _require(isinstance(blob_id, str) and bool(re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", blob_id)), "Receipt blob_id is malformed.")
    payload = content.encode("utf-8")
    algorithm = "sha1" if len(blob_id) == 40 else "sha256"
    _require(hashlib.new(algorithm, f"blob {len(payload)}\0".encode() + payload).hexdigest() == blob_id, "Receipt blob identity does not match its content.")
    _check_command(receipt.get("command"))
    commands = receipt.get("commands", [])
    _require(isinstance(commands, list), "Receipt commands are malformed.")
    for command in commands:
        _check_command(command)
    _require(isinstance(receipt.get("citations"), list), "Receipt citations are malformed.")
    for citation in receipt["citations"]:
        _check_citation(receipt["path"], content, citation)


def _check_citation(path: str, content: str, citation: Any) -> None:
    _require(isinstance(citation, Mapping), "Receipt citation is malformed.")
    start, end = citation.get("line_start"), citation.get("line_end")
    _require(type(start) is int and type(end) is int and 1 <= start <= end, "Receipt line range is malformed.")
    lines = content.splitlines()
    _require(end <= len(lines) and "\n".join(lines[start - 1:end]) == citation.get("text"), "Receipt excerpt does not match pinned content.")
    _require(citation.get("ref") == f"{path}:{start}-{end}", "Receipt identifier does not match its pinned lines.")


def _check_decision(value: Mapping, selector: str, variants: set[str]) -> None:
    _require(isinstance(value, Mapping), "Decision must be a JSON object.")
    _require(isinstance(value.get(selector), str) and value[selector] in variants, f"Unsupported decision {selector}.")
    for key in ("reason", "reopening_condition"):
        _require(isinstance(value.get(key), str) and bool(value[key].strip()), f"Decision {key} is missing.")
    evidence = value.get("evidence")
    _require(isinstance(evidence, list) and all(isinstance(ref, str) for ref in evidence), "Decision evidence must be a list of receipt identifiers.")


def _check_evidence(packet: Mapping, evidence: list, *, required: bool) -> None:
    _require(not required or bool(evidence), "Decision requires at least one citation receipt.")
    _require(set(evidence) <= set(_citation_receipts(packet)), "Decision cites a missing or unsupported receipt.")


def _citation_receipts(packet: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    return {
        citation["ref"]: receipt
        for receipt in packet["receipts"]
        for citation in receipt["citations"]
    }


def _receipt_summary(receipt: Mapping[str, Any]) -> dict[str, Any]:
    summary = {key: receipt[key] for key in _RECEIPT_FIELDS if key in receipt}
    citations = receipt.get("citations")
    summary["citations"] = ([{key: citation[key] for key in ("ref", "line_start", "line_end", "text") if key in citation}
                             for citation in citations if isinstance(citation, Mapping)]
                            if isinstance(citations, list) else [])
    return summary


def _safe_relative_path(value: Any) -> bool:
    if not isinstance(value, str) or not value or "\\" in value:
        return False
    path = PurePosixPath(value)
    return "\0" not in value and not path.is_absolute() and ".." not in path.parts and path.as_posix() == value


def _validate_disposition(packet: Mapping[str, Any], disposition: Mapping[str, Any]) -> None:
    _check_decision(disposition, "action", ACTIONS)
    _require(isinstance(disposition.get("question_id"), str) and disposition["question_id"] == packet.get("question_id"), "Disposition question_id does not match its event.")
    action = disposition["action"]
    if action in {"INCOMPLETE", "RECONSTRUCTION_REQUIRED"}:
        _require(set(disposition["evidence"]) <= set(_safe_evidence(packet)), "Disposition cites unsupported evidence.")
        if action == "RECONSTRUCTION_REQUIRED":
            _require(packet.get("status") == action, "Reconstruction disposition requires a diverged packet.")
        return
    _check_packet(packet)
    _check_evidence(packet, disposition["evidence"], required=action in {"CLOSED", "INACTIVE", "CORRECTION_READY", "NEEDS_DECISION"})


def _read_state(path: Path) -> dict[str, Any]:
    state_path = Path(path)
    if not state_path.exists():
        return _empty_state()
    try:
        state = _read_json(state_path)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        raise ValueError(f"Durable state could not be read: {exc}") from exc
    if not isinstance(state, dict) or state.get("schema_version") != STATE_VERSION:
        raise ValueError("Durable state has an unsupported schema_version")
    for key, expected in (("questions", dict), ("events", dict), ("accounted_ranges", list), ("correction_groups", list), ("rejected_corrections", list)):
        if not isinstance(state.get(key), expected):
            raise ValueError(f"Durable state field {key} is malformed")
    return state


def _empty_state() -> dict[str, Any]:
    return {
        "schema_version": STATE_VERSION,
        "questions": {},
        "events": {},
        "accounted_ranges": [],
        "correction_groups": [],
        "rejected_corrections": [],
    }


def _store_question(saved: dict[str, Any], packet: Mapping[str, Any], disposition: dict[str, Any], prior: dict[str, Any] | None) -> None:
    qid = packet["question_id"]
    history = list(prior.get("history", [])) if prior else []
    if prior and prior["disposition"] != disposition:
        history.append(prior["disposition"])
    receipt_summaries = [_receipt_summary(receipt) for receipt in _receipts(packet)]
    saved["questions"][qid] = {
        "disposition": disposition,
        "evidence": list(disposition["evidence"]),
        "receipts": receipt_summaries,
        "source_fingerprint": _evidence_fingerprint(packet),
        "reuse_fingerprint": _reuse_fingerprint(packet),
        "follow_up": packet.get("follow_up"),
        "dependencies": packet.get("dependencies", []),
        "governing_choice": packet.get("governing_choice"),
        "reader_routes": packet.get("reader_routes", []),
        "last_event_id": packet.get("event_id"),
        "reason": disposition["reason"],
        "reopening_condition": disposition["reopening_condition"],
        "history": history,
    }


def _can_reuse(question: Mapping[str, Any], packet: Mapping[str, Any]) -> bool:
    if question.get("reuse_fingerprint") != _reuse_fingerprint(packet):
        return False
    action = question.get("disposition", {}).get("action")
    if action in {"INCOMPLETE", "RECONSTRUCTION_REQUIRED"}:
        return False
    if _has_unresolved_dependencies(packet.get("dependencies", question.get("dependencies", []))):
        return False
    return True


def _has_unresolved_dependencies(dependencies: Any) -> bool:
    if not isinstance(dependencies, list):
        return True
    for dependency in dependencies:
        if isinstance(dependency, Mapping):
            status = str(dependency.get("status", "unresolved")).lower()
            if status in {"open", "pending", "unresolved", "in_progress", "unknown"}:
                return True
        elif dependency:
            return True
    return False


def _is_waiting(follow_up: Any) -> bool:
    return (isinstance(follow_up, Mapping)
            and str(follow_up.get("status")) in {"open", "pending", "in_progress", "active"}
            and bool(follow_up.get("owner")))


def _evidence_fingerprint(packet: Mapping[str, Any]) -> str:
    receipts = [
        {
            "path": receipt.get("path"),
            "blob_id": receipt.get("blob_id"),
            "citations": receipt.get("citations"),
        }
        for receipt in _receipts(packet)
    ]
    return _digest(
        {
            "question_id": packet.get("question_id"),
            "question": packet.get("question"),
            "governing_choice": packet.get("governing_choice"),
            "reader_routes": packet.get("reader_routes"),
            "source_paths": packet.get("source_paths"),
            "receipts": receipts,
            "dependencies": packet.get("dependencies", []),
        }
    )


def _reuse_fingerprint(packet: Mapping[str, Any]) -> str:
    return _digest({"evidence": _evidence_fingerprint(packet), "follow_up": packet.get("follow_up")})


def _account_range(saved: dict[str, Any], event_id: str, packet: Mapping[str, Any]) -> None:
    scope = packet.get("scope")
    base = packet.get("base_commit")
    head = packet.get("head_commit")
    for row in saved["accounted_ranges"]:
        if row.get("scope") == scope and row.get("base_commit") == base and row.get("head_commit") == head:
            if event_id not in row["event_ids"]:
                row["event_ids"].append(event_id)
            return
    saved["accounted_ranges"].append({"scope": scope, "base_commit": base, "head_commit": head, "event_ids": [event_id]})


def _record_correction(saved: dict[str, Any], packet: Mapping[str, Any], disposition: Mapping[str, Any]) -> None:
    question_id = packet["question_id"]
    choice = packet["governing_choice"]
    routes = packet["reader_routes"]
    route_ids = sorted({route["id"] for route in routes})
    source_fingerprint = _evidence_fingerprint(packet)
    follow_up = packet.get("follow_up")
    rejected = _follow_up_rejected(follow_up)
    prior_rejection = next(
        (
            item
            for item in saved["rejected_corrections"]
            if item["question_id"] == question_id
            and item["governing_choice"] == choice
            and item["reader_route_ids"] == route_ids
            and item["source_fingerprint"] == source_fingerprint
        ),
        None,
    )
    if rejected or prior_rejection:
        if not prior_rejection:
            saved["rejected_corrections"].append(
                {
                    "question_id": question_id,
                    "governing_choice": choice,
                    "reader_route_ids": route_ids,
                    "source_fingerprint": source_fingerprint,
                    "event_id": packet["event_id"],
                    "follow_up": follow_up,
                    "disposition": dict(disposition),
                }
            )
        _close_correction_groups(saved, question_id)
        return

    route_paths = sorted({path for route in routes for path in route["paths"]})
    matching = [
        group
        for group in saved["correction_groups"]
        if group["status"] == "OPEN"
        and group["governing_choice"] == choice
        and set(group["reader_route_ids"]).intersection(route_ids)
    ]
    if not matching:
        saved["correction_groups"].append(
            {
                "group_id": f"correction-{packet['event_id']}",
                "status": "OPEN",
                "governing_choice": choice,
                "reader_route_ids": route_ids,
                "reader_route_paths": route_paths,
                "question_ids": [question_id],
                "event_ids": [packet["event_id"]],
                "reason": disposition["reason"],
            }
        )
        return
    primary = matching[0]
    primary["reader_route_ids"] = sorted(set(primary["reader_route_ids"]) | set(route_ids))
    primary["reader_route_paths"] = sorted(set(primary["reader_route_paths"]) | set(route_paths))
    primary["question_ids"] = sorted(set(primary["question_ids"]) | {question_id})
    primary["event_ids"] = list(dict.fromkeys(primary["event_ids"] + [packet["event_id"]]))
    for other in matching[1:]:
        primary["reader_route_ids"] = sorted(set(primary["reader_route_ids"]) | set(other["reader_route_ids"]))
        primary["reader_route_paths"] = sorted(set(primary["reader_route_paths"]) | set(other["reader_route_paths"]))
        primary["question_ids"] = sorted(set(primary["question_ids"]) | set(other["question_ids"]))
        primary["event_ids"] = list(dict.fromkeys(primary["event_ids"] + other["event_ids"]))
        saved["correction_groups"].remove(other)


def _follow_up_rejected(follow_up: Any) -> bool:
    return isinstance(follow_up, Mapping) and str(follow_up.get("status", "")).lower() in {"rejected", "declined"}


def _correction_active(saved: Mapping, question_id: str) -> bool:
    question = saved["questions"][question_id]
    rejected = any(item["question_id"] == question_id
                   and item["source_fingerprint"] == question["source_fingerprint"]
                   for item in saved["rejected_corrections"])
    return question["disposition"]["action"] == "CORRECTION_READY" and not rejected


def _close_correction_groups(saved: dict[str, Any], question_id: str) -> None:
    for group in saved["correction_groups"]:
        if group["status"] == "OPEN" and question_id in group["question_ids"]:
            active = [qid for qid in group["question_ids"] if _correction_active(saved, qid)]
            group["status"] = "OPEN" if active else "CLOSED"


def _read_json(path: Path) -> Any:
    with Path(path).open(encoding="utf-8") as stream:
        return json.load(stream)


def _digest(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
