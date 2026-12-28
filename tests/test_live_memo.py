"""Live ownership is checked by both a cold fold and a continued memo fold."""

from dataclasses import asdict, replace

import pytest

from orchestrator.workflow.evaluated import memo_reducer
from orchestrator.workflow.evaluated.machine import site_classes, site_nodes
from orchestrator.workflow.evaluated.memo import invalidate_suffix
from orchestrator.workflow.evaluated.memo_reducer import MemoError, reduce_memo
from orchestrator.workflow.run_ref.contracts import canonical_sha256
from tests.test_workflow_evaluated_memo import _committed, _line, _row, _started
from tests.test_workflow_evaluated_memo_agent_classes import ALLOC, DIGEST, PROOF, _alloc_commit, _turn_commit
from tests.test_workflow_evaluated_memo_incremental import _fresh
from tests.test_workflow_lisp_live import compile_live


ROOT = "workflow:demo::run"
SCOPE = f"{ROOT} / parallel[*] / lead-scope:lead"
LEAD = SCOPE.replace("[*]", "[0]")
WORK = f"{SCOPE} / body / launch=helper / task"
TARGET = WORK.replace("[*]", "[0]")
REPLY = f"{LEAD} / responder[0]"
CHAT = f"{LEAD} / operator[0]"
EARLIER = f"{ROOT} / earlier"
SITES = {
    ALLOC: "agent", EARLIER: "command", SCOPE: "lead_scope", WORK: "provider",
    f"{SCOPE} / responder[*]": "agent_turn", f"{SCOPE} / operator[*]": "agent_turn",
}
TURN = {
    "run": "run", "revision": DIGEST, "site": WORK, "activation": TARGET,
    "attempt": 1, "session_generation": 1, "native_turn": "native-work",
}


def _raw(rows):
    return b"".join(map(_line, rows))


def _reservation(turn=TURN, *, anchor=None, agent=None, predecessor=None):
    key = {k: v for k, v in turn.items() if k not in {"session_generation", "native_turn"}}
    return _row("live_turn_reserved", **key, agent=agent, predecessor=predecessor, anchor=anchor)


def _bound(turn=TURN):
    return _row("live_turn_bound", turn=turn)


def _prefix():
    return [
        _started(EARLIER), _committed(EARLIER), _started(ALLOC), _alloc_commit(),
        _row("live_scope_entered", scope=LEAD, agent=ALLOC), _reservation(),
        _started(TARGET), _bound(),
        _row("live_request_opened", turn=TURN, request_id="request", questions=[{"id": "choice"}],
             evidence={"source": "allowed"}, route=[LEAD], deadline=100.0),
    ]


def _proposal(*, request="request", generation=0, scope=None, nonce="nonce", payload=None):
    kind = "steer" if request is None else "reply"
    return _row("live_proposed", turn=TURN, request_id=request, generation=generation,
                scope=scope, nonce=nonce, action=kind, payload=payload or {"choice": "yes"})


def _decision(disposition, evidence=None, nonce="nonce"):
    return _row("live_decision", turn=TURN, nonce=nonce, disposition=disposition, evidence=evidence)


def _close(rows, turn=TURN):
    snapshot = _fresh(_raw(rows), SITES)
    return _row("live_turn_closed", activation=turn["activation"], attempt=turn["attempt"],
                history_digest=snapshot.live.history_digest(turn["activation"], turn["attempt"]))


def _settle(identity):
    return _row("settled", identity, 1, by="settle")


def _agent_start(identity, predecessor=None):
    row = _started(identity)
    row["input_parts"].update(agent=canonical_sha256(_alloc_commit()["value"]),
                              predecessor=canonical_sha256(predecessor))
    return row


def _service(rows, *, operator=False, predecessor=None):
    identity, kind = (CHAT, "operator") if operator else (REPLY, "responder")
    service = replace(_key(TURN), activation=identity, site=f"{SCOPE} / {kind}[*]", native_turn="native-lead")
    key = asdict(service)
    anchor = {"scope": LEAD}
    if not operator:
        anchor.update(turn=TURN, request_id="request", generation=0)
    rows = [*rows, _reservation(key, anchor=anchor, agent=ALLOC, predecessor=predecessor),
            _agent_start(identity), _bound(key)]
    proof = {**PROOF, "position": {**PROOF["position"], "turn_id": key["native_turn"]},
             "predecessor": predecessor}
    return [*rows, _close(rows, key), _turn_commit(identity, proof=proof, input_parts=rows[-2]["input_parts"]), _settle(identity)]


def _key(turn):
    from orchestrator.workflow.evaluated.live_interaction import TurnKey
    return TurnKey(**turn)


def _complete(*, responder=False):
    rows = _service(_prefix()) if responder else _prefix()
    rows += [_proposal(scope=LEAD if responder else None), _decision("won"),
             _decision("offered"), _decision("acknowledged", evidence={"receipt": "exact-native-request"})]
    return [*rows, _close(rows), _committed(TARGET, effect_class="provider"),
            _row("live_scope_closed", scope=LEAD), _row("terminal", outcome="completed", value="done")]


@pytest.mark.parametrize("responder", [False, True])
def test_each_prefix(monkeypatch, responder):
    rows = _complete(responder=responder)
    lines = list(map(_line, rows))
    grown = [b"".join(lines[:count]) for count in range(len(lines) + 1)]
    torn = [prefix + line[:-1] for prefix, line in zip(grown, lines)]
    replacement = _raw([*rows[:8], {**rows[8], "deadline": 90}])
    monkeypatch.setattr(memo_reducer, "_LAST", None)
    for raw in [*grown, *torn, grown[-1], replacement, *grown]:
        assert reduce_memo(raw, SITES) == _fresh(raw, SITES)
    snapshot = reduce_memo(grown[-1], SITES)
    assert snapshot.terminal.data["value"] == "done"
    assert TARGET in snapshot.active_commits
    assert (REPLY in snapshot.active_commits) is responder


@pytest.mark.parametrize(("bad_at", "bad", "expected"), [
    (6, _started(TARGET, 2), "ordinal"),
    (5, _started(TARGET), "reservation"),
    (6, _bound(), "matching started"),
    (7, _prefix()[8], "native binding"),
    (8, {**_prefix()[8], "route": []}, "route"),
    (8, {**_prefix()[8], "route": [LEAD.replace("[0]", "[1]")]}, "route"),
    (9, {**_proposal(), "turn": {**TURN, "activation": TARGET.replace("[0]", "[1]")}}, "native binding"),
    (9, _proposal(generation=True), "generation"),
    (9, _proposal(scope=LEAD), "service turn"),
    (9, _proposal(generation=1), "generation"),
    (9, _decision("won"), "proposal"),
    (9, _row("live_scope_closed", scope=LEAD), "obligation"),
    (9, _committed(TARGET, effect_class="provider"), "close"),
    (9, _row("terminal", outcome="completed", value="done"), "obligation"),
    (9, _reservation({**TURN, "activation": REPLY, "site": f"{SCOPE} / responder[*]"}, anchor=None, agent=ALLOC),
     "anchor"),
    (9, _started(REPLY), "reservation"),
    (9, _row("invalidated", from_commit=len(_line(_started(EARLIER))), time=3), "interaction"),
])
def test_bad_history(bad_at, bad, expected):
    prefix = _raw(_prefix()[:bad_at])
    reduce_memo(prefix, SITES)
    invalid = prefix + _line(bad)
    for reduce in (reduce_memo, _fresh):
        with pytest.raises(MemoError, match=expected):
            reduce(invalid, SITES)
    assert reduce_memo(prefix, SITES) == _fresh(prefix, SITES)


def test_winner_and_nonce_are_single_use():
    rows = _prefix() + [_proposal(), _decision("won")]
    for bad, reason in [
        (_decision("won"), "disposition"),
        (_proposal(payload={"choice": "no"}), "nonce"),
        (_proposal(nonce="later"), "winner"),
        (_decision("acknowledged", {"receipt": "early"}), "disposition"),
        (_decision("offered", nonce="unknown"), "proposal"),
    ]:
        with pytest.raises(MemoError, match=reason):
            reduce_memo(_raw([*rows, bad]), SITES)


def test_superseded_responder_settles_without_becoming_winner():
    rows = _prefix()
    service = _service(rows)[len(rows):]
    rows += [*service[:3], _proposal(), _decision("won"), _decision("offered"),
             _decision("acknowledged", {"receipt": "native"}), *service[3:]]
    assert REPLY in reduce_memo(_raw(rows), SITES).active_commits
    with pytest.raises(MemoError, match="winner"):
        reduce_memo(_raw([*rows, _proposal(scope=LEAD, nonce="late")]), SITES)
    assert reduce_memo(_raw([*rows, _close(rows)]), SITES).live.closes


def test_handoff_advances_the_frozen_route_and_expires_earlier_generation():
    handoff = _row("live_handoff", turn=TURN, request_id="request", generation=0, reason="busy")
    rows = [*_prefix(), handoff]
    with pytest.raises(MemoError, match="generation"):
        reduce_memo(_raw([*rows, _proposal()]), SITES)
    rows += [_proposal(generation=1), _decision("won"), _decision("offered"),
             _decision("acknowledged", {"receipt": "human"})]
    assert reduce_memo(_raw([*rows, _close(rows)]), SITES).live.closes
    with pytest.raises(MemoError, match="route"):
        reduce_memo(_raw([*_prefix(), handoff, {**handoff, "generation": 1}]), SITES)


def test_uncertainty_and_history_digest_block_completion():
    rows = [*_prefix(), _proposal(), _decision("won"), _decision("offered"), _decision("uncertain")]
    with pytest.raises(MemoError, match="obligation"):
        reduce_memo(_raw([*rows, _close(rows)]), SITES)
    with pytest.raises(MemoError, match="adapter evidence"):
        reduce_memo(_raw([*rows, _decision("acknowledged")]), SITES)
    rows += [_decision("acknowledged", {"receipt": "reconciled"})]
    close = _close(rows)
    with pytest.raises(MemoError, match="history digest"):
        reduce_memo(_raw([*rows, {**close, "history_digest": DIGEST}]), SITES)


def test_original_start_commit_inputs_still_match():
    rows = _complete()[:-3]
    assert rows[-1]["record"] == "live_turn_closed"
    with pytest.raises(MemoError, match="started reservation"):
        reduce_memo(_raw([*rows, _committed(TARGET, effect_class="provider", input_digest="sha256:" + "1" * 64)]), SITES)


def test_service_must_settle_and_receipt_must_match_native_turn():
    rows = _service(_prefix())
    with pytest.raises(MemoError, match="native binding"):
        commit = rows[-2]
        wrong_proof = {**commit["proof"], "position": {**commit["proof"]["position"], "turn_id": "another"}}
        reduce_memo(_raw([*rows[:-2], {**commit, "proof": wrong_proof}]), SITES)
    rows = [*rows[:-1], _proposal(), _decision("won"), _decision("offered"),
            _decision("acknowledged", {"receipt": "human"})]
    with pytest.raises(MemoError, match="obligation"):
        reduce_memo(_raw([*rows, _close(rows)]), SITES)


def test_operator_service_requires_committed_program_turn_scope_and_predecessor():
    rows = _prefix()[:5]
    with pytest.raises(MemoError, match="program turn"):
        _service(rows, operator=True)
    ordinary = f"{LEAD} / body / speak"
    site = f"{SCOPE} / body / speak"
    turn = {**TURN, "site": site, "activation": ordinary, "native_turn": "native-program"}
    proof = {**PROOF, "position": {**PROOF["position"], "turn_id": turn["native_turn"]}}
    sites = {**SITES, site: "agent_turn"}
    rows += [_reservation(turn, agent=ALLOC), _agent_start(ordinary), _bound(turn)]
    snapshot = _fresh(_raw(rows), sites)
    rows += [_row("live_turn_closed", activation=ordinary, attempt=1,
                  history_digest=snapshot.live.history_digest(ordinary, 1)),
             _turn_commit(ordinary, proof=proof, input_parts=rows[-2]["input_parts"]), _settle(ordinary)]
    operator = {**TURN, "site": f"{SCOPE} / operator[*]", "activation": CHAT}
    with pytest.raises(MemoError, match="predecessor"):
        reduce_memo(_raw([*rows, _reservation(operator, anchor={"scope": LEAD}, agent=ALLOC)]), sites)
    reservation = _reservation(operator, anchor={"scope": LEAD}, agent=ALLOC, predecessor=ordinary)
    assert reduce_memo(_raw([*rows, reservation]), sites).live.turns
    with pytest.raises(MemoError):
        reduce_memo(_raw([*rows, {**reservation, "profile": "codex-checker-skill.v1"}]), sites)


def test_invalidation_preflight_leaves_journal_unchanged(tmp_path):
    path = tmp_path / "run" / "memo.jsonl"
    path.parent.mkdir()
    raw = _raw(_prefix())
    path.write_bytes(raw)
    with pytest.raises(MemoError, match="interaction"):
        invalidate_suffix(path, EARLIER, SITES)
    assert path.read_bytes() == raw


def test_checked_sites_follow_helper_calls(tmp_path):
    program = compile_live(tmp_path, '''
      (let* ((one (agent provider))
             (first (ask-in-scope one))
             (second (ask-in-scope one)))
        (string/concat first second))''',
        '(defproc ask-in-scope ((lead Agent)) -> String (with-lead lead (author "request")))')
    nodes = site_nodes(program)
    scopes = [identity for identity, node in nodes.items() if node["k"] == "lead-scope"]
    assert len(scopes) == 2
    classes = site_classes(program)
    assert classes.authority.operator_generation
    for scope in scopes:
        assert "ask-in-scope" in scope
        assert classes[scope] == "lead_scope"
        assert classes[f"{scope} / responder[*]"] == classes[f"{scope} / operator[*]"] == "agent_turn"
        assert any(identity.startswith(f"{scope} / body / ") and node["k"] == "perform"
                   for identity, node in nodes.items())


def test_reservation_binds_agent_input_before_launch():
    rows = _prefix()
    turn = {**TURN, "activation": REPLY, "site": f"{SCOPE} / responder[*]", "native_turn": "native-lead"}
    anchor = {"scope": LEAD, "turn": TURN, "request_id": "request", "generation": 0}
    rows += [_reservation(turn, anchor=anchor, agent=ALLOC)]
    wrong = _started(REPLY)
    with pytest.raises(MemoError, match="pinned agent"):
        reduce_memo(_raw([*rows, wrong]), SITES)
    parts = {**wrong["input_parts"], "agent": canonical_sha256(_alloc_commit()["value"]),
             "predecessor": canonical_sha256(None)}
    assert REPLY in reduce_memo(_raw([*rows, {**wrong, "input_parts": parts}]), SITES).pending_starts


def test_scope_steer_needs_exposure_and_binds_one_turn():
    from orchestrator.workflow.evaluated.live_interaction import LiveSiteClasses, SiteAuthority

    rows = _prefix()[:8]
    steer = _proposal(request=None, generation=None, scope=LEAD, payload="use the other file")
    admitted = LiveSiteClasses(SITES, SiteAuthority(
        DIGEST, frozenset({WORK}), {SCOPE: ("codex",)}, scope_allocations={SCOPE: frozenset({ALLOC})},
    ))
    refused = LiveSiteClasses(SITES, replace(admitted.authority, exposed=frozenset()))
    with pytest.raises(MemoError, match="checked exposure"):
        reduce_memo(_raw([*rows, steer]), refused)
    rows += [steer, _decision("offered"), _decision("acknowledged", {"adapter": "native"})]
    assert reduce_memo(_raw(rows), admitted).live.actions["nonce"].disposition == "acknowledged"
    with pytest.raises(MemoError, match="checked exposure"):
        reduce_memo(_raw(rows), refused)
    wrong_revision = LiveSiteClasses(SITES, replace(admitted.authority, revision="sha256:" + "1" * 64))
    with pytest.raises(MemoError, match="checked program revision"):
        reduce_memo(_raw(rows), wrong_revision)
    with pytest.raises(MemoError, match="different run"):
        reduce_memo(_raw(rows), admitted, run="different-run")


def test_pass_requires_the_current_responder_to_settle():
    handoff = _row("live_handoff", turn=TURN, request_id="request", generation=0, reason="pass")
    rows = _prefix()
    with pytest.raises(MemoError, match="settled responder"):
        reduce_memo(_raw([*rows, handoff]), SITES)
    rows = _service(rows)
    assert reduce_memo(_raw([*rows, handoff]), SITES).live.requests[(_key(TURN), "request")].generation == 1


def test_service_settlement_enters_parent_close_digest():
    rows = _service(_prefix())
    prior = reduce_memo(_raw(rows[:-1]), SITES).live.history_digest(TARGET, 1)
    settled = reduce_memo(_raw(rows), SITES).live.history_digest(TARGET, 1)
    assert settled != prior


def test_checked_append_rejects_bad_live_row_before_write(tmp_path):
    from orchestrator.workflow.evaluated.memo import append_record
    from tests.test_workflow_evaluated_command_lifecycle import _publish

    program = compile_live(tmp_path)
    with _publish(tmp_path, program) as authority:
        row = _row("live_scope_entered", scope="unchecked", agent=ALLOC)
        with pytest.raises(MemoError, match="does not resolve to a checked site"):
            append_record(authority.memo_path, row, run_files=authority.run_files, checked_authority=authority)
        assert authority.memo_path.read_bytes() == b""


def test_scope_rejects_an_allocation_from_another_item():
    local_site = f"{ROOT} / parallel[*] / local"
    other_item = local_site.replace("[*]", "[1]")
    descriptor = {**_alloc_commit()["value"], "identity": other_item}
    rows = [_started(other_item), _committed(other_item, value=descriptor, effect_class="agent"),
            _row("live_scope_entered", scope=LEAD, agent=other_item)]
    sites = {**SITES, local_site: "agent"}
    with pytest.raises(MemoError, match="allocation activation"):
        reduce_memo(_raw(rows), sites)


def test_retry_cannot_replace_a_managed_attempt_without_an_outcome():
    turn = {**TURN, "site": EARLIER, "activation": EARLIER}
    sites = {EARLIER: "provider"}
    rows = [_reservation(turn), _started(EARLIER), _bound(turn)]
    snapshot = _fresh(_raw(rows), sites)
    rows.append(_row("live_turn_closed", activation=EARLIER, attempt=1,
                     history_digest=snapshot.live.history_digest(EARLIER, 1)))
    with pytest.raises(MemoError, match="managed attempt.*outcome"):
        reduce_memo(_raw([*rows, _started(EARLIER, 2)]), sites)
    rows.append(_row("failed", EARLIER, 1, code="failed", exit_info={}))
    retry = {**turn, "attempt": 2, "native_turn": "retry"}
    rows += [_reservation(retry), _started(EARLIER, 2), _bound(retry)]
    snapshot = _fresh(_raw(rows), sites)
    rows += [_row("live_turn_closed", activation=EARLIER, attempt=2,
                  history_digest=snapshot.live.history_digest(EARLIER, 2)),
             _committed(EARLIER, 2, effect_class="provider"),
             _row("terminal", outcome="completed", value="done")]
    assert reduce_memo(_raw(rows), sites).terminal


def test_named_branch_reservation_follows_only_managed_helper_call(tmp_path):
    program = compile_live(tmp_path, '''
      (let* ((outside (work "one"))
             (inside (parallel ((draft (work "two"))) draft)))
        (string/concat outside inside))''',
        '(defproc work ((text String)) -> String (author (write-change :brief text)))')
    sites = site_classes(program)
    inside = next(site for site in sites if "branch:draft" in site)
    outside = next(site for site in sites if "outside=" in site)
    rows = [_started(outside), _committed(outside, effect_class="provider")]
    with pytest.raises(MemoError, match="reservation"):
        reduce_memo(_raw([*rows, _started(inside)]), sites)
    turn = {**TURN, "site": inside, "activation": inside, "revision": program.digest}
    assert reduce_memo(_raw([*rows, _reservation(turn), _started(inside)]), sites).pending_starts


@pytest.mark.parametrize("via_helper", [False, True])
def test_scope_binds_exact_checked_operand(tmp_path, via_helper):
    declarations = '(defproc work ((text String) (lead Agent)) -> String (with-lead lead (author (write-change :brief text))))'
    body = '(work "hello" a)' if via_helper else '(let* ((alias a)) (with-lead alias (author "hello")))'
    program = compile_live(tmp_path, f'(let* ((a (agent provider)) (b (agent provider))) {body})',
                           declarations if via_helper else "")
    sites = site_classes(program)
    scope, = [identity for identity, kind in sites.items() if kind == "lead_scope"]
    a, b = [site for site, kind in sites.items() if kind == "agent"]
    rows = []
    for identity in (a, b):
        descriptor = {**_alloc_commit()["value"], "identity": identity, "provider": "probe-provider"}
        rows += [_started(identity), _committed(identity, value=descriptor, effect_class="agent")]
    entered = _row("live_scope_entered", scope=scope, agent=a)
    reduce_memo(_raw([*rows, entered]), sites)
    with pytest.raises(MemoError):
        reduce_memo(_raw([*rows, {**entered, "profile": "codex-checker-skill.v1"}]), sites)
    with pytest.raises(MemoError, match="checked lexical allocation"):
        reduce_memo(_raw([*rows, _row("live_scope_entered", scope=scope, agent=b)]), sites)


@pytest.mark.parametrize("kind", ["ordinary", "responder"])
def test_checker_profile_only_on_checked_skill_turn(kind):
    rows = _prefix()
    sites = SITES
    if kind == "ordinary":
        site = f"{ROOT} / ordinary"
        sites = {**SITES, site: "agent_turn"}
        turn = {**TURN, "site": site, "activation": site}
        rows = rows[:4]
        reservation = _reservation(turn, agent=ALLOC)
    else:
        reservation = _service(rows)[len(rows)]
    reduce_memo(_raw([*rows, reservation]), sites)
    with pytest.raises(MemoError):
        reduce_memo(_raw([*rows, {**reservation, "profile": "codex-checker-skill.v1"}]), sites)


@pytest.mark.parametrize("operator", [False, True])
def test_scope_aliases_share_one_agent_request_queue(operator):
    ordinary = f"{LEAD} / body / speak"
    ordinary_site = f"{SCOPE} / body / speak"
    prog = {**TURN, "site": ordinary_site, "activation": ordinary, "native_turn": "program"}
    inner_site = f"{SCOPE} / body / lead-scope:nested"
    inner = inner_site.replace("[*]", "[0]")
    second_site = f"{inner_site} / body / work"
    second = {**TURN, "site": second_site, "activation": second_site.replace("[*]", "[0]")}
    sites = {**SITES, ordinary_site: "agent_turn", inner_site: "lead_scope", second_site: "provider",
             f"{inner_site} / responder[*]": "agent_turn", f"{inner_site} / operator[*]": "agent_turn"}
    rows = _prefix()
    rows += [_row("live_scope_entered", scope=inner, agent=ALLOC), _reservation(prog, agent=ALLOC),
             _agent_start(ordinary), _bound(prog)]
    snapshot = _fresh(_raw(rows), sites)
    rows += [_row("live_turn_closed", activation=ordinary, attempt=1,
                  history_digest=snapshot.live.history_digest(ordinary, 1)),
             _turn_commit(ordinary, input_parts=rows[-2]["input_parts"],
                          proof={**PROOF, "position": {**PROOF["position"], "turn_id": "program"}}),
             _settle(ordinary)]
    kind = "operator" if operator else "responder"
    service = {**TURN, "site": f"{inner_site} / {kind}[*]", "activation": f"{inner} / {kind}[0]"}
    anchor = {"scope": inner}
    if not operator:
        rows += [_reservation(second), _started(second["activation"]), _bound(second),
                 _row("live_request_opened", turn=second, request_id="second", questions=[{"id": "choice"}],
                      evidence={}, deadline=100, route=[inner])]
        anchor.update(turn=second, request_id="second", generation=0)
    with pytest.raises(MemoError, match="bypasses|bypass"):
        reduce_memo(_raw([*rows, _reservation(service, agent=ALLOC, predecessor=ordinary, anchor=anchor)]), sites)


def test_checked_append_rejects_a_managed_commit_without_close_before_write(tmp_path):
    from orchestrator.workflow.evaluated.memo import append_record
    from tests.test_workflow_evaluated_command_lifecycle import _publish

    program = compile_live(tmp_path, '(parallel ((draft (author "work"))) draft)')
    site, = site_classes(program)
    with _publish(tmp_path, program) as authority:
        turn = {**TURN, "activation": site, "site": site,
                "revision": program.digest, "run": authority.run_root.name}
        prefix = _raw([_reservation(turn), _started(site), _bound(turn)])
        authority.memo_path.write_bytes(prefix)
        with pytest.raises(MemoError, match="interaction close"):
            append_record(authority.memo_path, _committed(site, effect_class="provider"),
                          run_files=authority.run_files, checked_authority=authority)
        assert authority.memo_path.read_bytes() == prefix


def test_raw_reducer_refuses_two_active_lexical_candidates(tmp_path):
    from tests.test_workflow_lisp_live import PROVIDERS, source
    from tests.workflow_lisp_closed_program_helpers import build

    text = source('''
      (let* ((a (agent provider))
             (b (agent provider))
             (lead (if choose a b)))
        (with-lead lead (author "work")))''')
    program = build(tmp_path, text.replace("(defworkflow run ()", "(defworkflow run ((choose Bool))"),
                    providers=PROVIDERS)
    sites = site_classes(program)
    scope, = [identity for identity, kind in sites.items() if kind == "lead_scope"]
    a, b = [identity for identity, kind in sites.items() if kind == "agent"]
    rows = []
    for identity in (a, b):
        descriptor = {**_alloc_commit()["value"], "identity": identity, "provider": "probe-provider"}
        rows += [_started(identity), _committed(identity, value=descriptor, effect_class="agent")]
    for identity in (a, b):
        with pytest.raises(MemoError, match="exactly one checked lexical allocation"):
            reduce_memo(_raw([*rows, _row("live_scope_entered", scope=scope, agent=identity)]), sites)


def test_checked_helper_scope_resolves_each_items_own_allocation(tmp_path):
    declaration = '(defproc use ((lead Agent)) -> String (with-lead lead (lead (scope-change))))'
    body = """(list/map-effect ((repo (list "a" "b"))) :max 2 :parallel 2 :workspace repo
        (let* ((local (agent provider))) (use local)))"""
    sites = site_classes(compile_live(tmp_path, body, declaration, result="List[String]"))
    scope, = [identity for identity, kind in sites.items() if kind == "lead_scope"]
    allocation, = [identity for identity, kind in sites.items() if kind == "agent"]
    rows = []
    for index in range(2):
        identity = allocation.replace("[*]", f"[{index}]")
        descriptor = {**_alloc_commit()["value"], "identity": identity, "provider": "probe-provider"}
        rows += [_started(identity), _committed(identity, value=descriptor, effect_class="agent")]
    for index in range(2):
        activation = scope.replace("[*]", f"[{index}]")
        agent = allocation.replace("[*]", f"[{index}]")
        rows.append(_row("live_scope_entered", scope=activation, agent=agent))
    assert len(reduce_memo(_raw(rows), sites).live.scopes) == 2


def _choice_answer(value):
    return {"variant": "Answer", "answers": [{"id": "choice", "value": value}]}


@pytest.mark.parametrize(("service_value", "command", "accepted"), [
    ({"variant": "Pass"}, "reply", False),
    (_choice_answer("no"), "reply", False),
    (_choice_answer("yes"), "reply", True),
    ({"variant": "Pass"}, "pass", True),
    ({"variant": "Pass"}, "invalid", False),
    (_choice_answer("other"), "pass", False),
    (_choice_answer("other"), "invalid", True),
    (_choice_answer("yes"), "invalid", False),
])
def test_versioned_response_decisions_require_exact_settled_value(service_value, command, accepted):
    rows = _prefix()
    rows[-1] = {**rows[-1], "version": 1, "questions": [
        {"id": "choice", "prompt": "Choose", "options": ["yes", "no"], "free_text": False}]}
    rows = _service(rows)
    rows[-2] = {**rows[-2], "value": service_value}
    before = _raw(rows)
    if command == "reply":
        next_row = {**_proposal(scope=LEAD, payload=_choice_answer("yes")), "version": 1}
    else:
        next_row = _row("live_handoff", turn=TURN, request_id="request", generation=0, reason=command)

    assert reduce_memo(before, SITES).active_commits[REPLY].data["value"] == service_value
    after = before + _line(next_row)
    for fold in (reduce_memo, _fresh):
        if not accepted:
            with pytest.raises(MemoError, match="settled responder"):
                fold(after, SITES)
            continue
        snapshot = fold(after, SITES)
        if command == "reply":
            assert snapshot.live.actions["nonce"].proposed.data["payload"] == service_value
        else:
            assert snapshot.live.requests[(_key(TURN), "request")].generation == 1
