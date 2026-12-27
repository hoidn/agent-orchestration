"""Deadline evidence. Derive the next wake solely from the settled predecessor."""

from hashlib import sha256
import json

from orchestrator.providers.types import ProviderSessionMetadataMode, WAIT_PROFILE
from orchestrator.workflow.run_ref.contracts import canonical_sha256

from .memo_reducer import JournalEntry, _DYNAMIC_INDEX, _inconsistent, _shape, _text
from .timing import LAST_MS, deadline, due_ms, predicate, previous


def _checked(reducer, row):
    checked = getattr(reducer.site_classes, 'authority', None)
    if not checked or not checked.timing_sites:
        raise _inconsistent('timing evidence requires a checked schedule')
    identity = _text(row['activation'], 'activation')
    if row['record'] in {'timing_reserved', 'timing_captured', 'timing_decided'}:
        match = predicate(checked, identity)
        if match is None or match[1].snapshot is None:
            raise _inconsistent('predicate is outside its checked guard')
        _, descriptor, _ = match
        site = descriptor.snapshot
    else:
        site, descriptor = deadline(checked, identity)
    if row['site'] != site or row['revision'] != checked.revision:
        raise _inconsistent('deadline site or revision differs from its checked program')
    run = _text(row['run'], 'run')
    if run != (reducer.live.run or reducer.live.journal_run or run):
        raise _inconsistent('deadline belongs to a different run')
    reducer.live.journal_run = run
    return identity, descriptor


def accept(reducer, entry: JournalEntry) -> None:
    row = entry.data
    fields = {'record', 'run', 'revision', 'site', 'activation'}
    if row['record'].startswith(('timing_timer_', 'timing_visit_')):
        from .memo_reducer_periodic import accept as accept_periodic
        return accept_periodic(reducer, entry, fields)
    if row['record'] == 'timing_settled':
        _shape(row, fields | {'boot', 'anchor_ms', 'interval_ms', 'predecessor'})
        identity, descriptor = _checked(reducer, row)
        _settled(reducer, entry, identity, descriptor)
    elif row['record'] == 'timing_woken':
        _shape(row, fields | {'at_ms', 'settlement'})
        identity, _ = _checked(reducer, row)
        _wake(reducer, entry, identity)
    else:
        if row['record'] == 'timing_reserved':
            _shape(row, fields | {'binding', 'root'})
            _reserve(reducer, entry, *_checked(reducer, row))
        elif row['record'] == 'timing_captured':
            _shape(row, fields | {'reservation', 'contents', 'digest'})
            identity, _ = _checked(reducer, row)
            _capture(reducer, entry, identity)
        else:
            _shape(row, fields | {'capture', 'digest', 'value', 'commit', 'receipt', 'deadline'})
            _decide(reducer, entry, *_checked(reducer, row))


def _settled(reducer, entry, identity, descriptor):
    if descriptor.snapshot is not None:
        raise _inconsistent('guard deadlines must be anchored by their decision')
    row = entry.data
    _text(row['boot'], 'boot')
    if (type(row['anchor_ms']) is not int or row['anchor_ms'] < 0
            or type(row['interval_ms']) is not int or row['interval_ms'] != descriptor.interval_ms
            or not 0 < row['interval_ms'] <= LAST_MS - row['anchor_ms']):
        raise _inconsistent('invalid elapsed deadline')
    predecessor, ordinal = descriptor.bind(identity)
    if identity in reducer.deadlines.settled or not 1 <= ordinal < descriptor.max_checks:
        raise _inconsistent('duplicate or out-of-budget deadline')
    commit = reducer.active.get(predecessor)
    if commit is None or type(row['predecessor']) is not int or row['predecessor'] != commit.offset:
        raise _inconsistent('deadline requires its exact committed predecessor')
    if (predecessor, commit.data['attempt']) in reducer.unsettled:
        raise _inconsistent('deadline precedes coordinator settlement')
    reducer.deadlines.settled[identity] = reducer.deadlines.pending[identity] = entry


def _wake(reducer, entry, identity):
    row = entry.data
    pending = reducer.deadlines.pending.get(identity)
    if pending is None or type(row['settlement']) is not int or row['settlement'] != pending.offset:
        raise _inconsistent('wake lacks its pending settlement')
    if type(row['at_ms']) is not int or not due_ms(pending.data) <= row['at_ms'] <= LAST_MS:
        raise _inconsistent('wake occurs outside its elapsed epoch')
    del reducer.deadlines.pending[identity]
    reducer.deadlines.woken[identity] = entry


def check_start(reducer, identity, row):
    checked = getattr(reducer.site_classes, 'authority', None)
    if checked is None:
        return
    if checked.timers:
        from .memo_reducer_periodic import check_start as check_monitor
        check_monitor(reducer, identity, row)
    pattern = _DYNAMIC_INDEX.sub('[*]', identity)
    for site, descriptor in checked.timing_sites.items():
        if descriptor.predecessor != pattern:
            continue
        indices = _DYNAMIC_INDEX.findall(identity)
        ordinal = int(indices[-1][1:-1])
        if not 1 <= ordinal <= descriptor.max_checks:
            raise _inconsistent('predicate start is outside the checked budget')
        if descriptor.snapshot is not None:
            _check_predicate_start(reducer, identity, row)
        if ordinal > 1:
            indices[-1] = f'[{ordinal - 1}]'
            previous = site
            for index in indices:
                previous = previous.replace('[*]', index, 1)
            if previous not in reducer.deadlines.woken:
                raise _inconsistent('predicate start precedes the required wake')


def check_cut(deadlines, anchor):
    if any(period.closed is None or period.active or period.closed.data['failed']
           or anchor is not None and period.closed.offset >= anchor
           for period in deadlines.timers.values()):
        raise _inconsistent('cut crosses a recorded timer')
    if anchor is not None and any(entry.offset >= anchor for entry in
                                  (*deadlines.settled.values(), *deadlines.reserved.values())):
        raise _inconsistent('cut crosses a recorded deadline')


def check_rebase(deadlines, old, new, anchor):
    check_cut(deadlines, anchor)
    for site in {period.opened.data['site'] for period in deadlines.timers.values()}:
        if getattr(new, 'authority', None) is None or new.authority.timers.get(site) != old.authority.timers[site]:
            raise _inconsistent('rebase changes a recorded timer')
    if deadlines.pending or deadlines.reserved.keys() - deadlines.decided.keys():
        raise _inconsistent('rebase crosses a pending deadline')
    sites = {entry.data['site'] for entry in deadlines.settled.values()}
    sites.update(_DYNAMIC_INDEX.sub('[*]', predicate(old.authority, identity)[0]) for identity in deadlines.reserved)
    for site in sites:
        if (getattr(new, 'authority', None) is None
                or new.authority.timing_sites.get(site) != old.authority.timing_sites[site]):
            raise _inconsistent('rebase changes a recorded deadline')


def _reserve(reducer, entry, identity, descriptor):
    row = entry.data
    state = reducer.deadlines
    site, _, ordinal = predicate(reducer.site_classes.authority, identity)
    if identity in state.reserved or ordinal > 1 and previous(site, ordinal) not in state.woken:
        raise _inconsistent('duplicate reservation or missing previous wake')
    binding, root = row['binding'], row['root']
    if not isinstance(binding, dict) or not isinstance(root, list) or len(root) != 2 or any(
            type(value) is not int or value < 0 for value in root):
        raise _inconsistent('invalid predicate binding or read root')
    _shape(binding, {'agent', 'profile', 'condition', 'inputs', 'paths', 'workspace', 'releases', 'dependencies'})
    if not isinstance(binding['paths'], list) or not isinstance(binding['releases'], list):
        raise _inconsistent('invalid predicate paths or releases')
    _text(binding['condition'], 'condition')
    agent = _text(binding['agent'], 'agent')
    allocation = reducer.active.get(agent)
    if (allocation is None or allocation.data['effect_class'] != 'agent'
            or _DYNAMIC_INDEX.sub('[*]', agent) != descriptor.agent
            or not isinstance(allocation.data['value'], dict)
            or allocation.data['value'].get('provider') not in ('pi', 'pi_metered') or binding['profile'] != WAIT_PROFILE):
        raise _inconsistent('predicate requires its exclusive tool-free Pi allocation')
    reducer._dependencies(identity, binding['dependencies'])
    _check_agent(reducer, identity, agent, ordinal, row)
    state.reserved[identity] = entry


def _check_agent(reducer, identity, agent, ordinal, row):
    prior = [entry for entry in reducer.deadlines.reserved.values() if entry.data['binding']['agent'] == agent]
    if ordinal > 1:
        entry = reducer.deadlines.reserved.get(previous(identity, ordinal))
        if entry is None or entry.data['binding'] != row['binding'] or entry.data['root'] != row['root']:
            raise _inconsistent('predicate changed its frozen inputs or read root')
    if len(prior) != ordinal - 1 or any(scope.data['agent'] == agent for scope in reducer.live.scopes.values()):
        raise _inconsistent('predicate agent is shared between activations')
    allowed = {entry.data['activation'] for entry in prior}
    if any(entry.data['agent'] == agent and entry.data['activation'] not in allowed
           for entry in reducer.live.turns.values()):
        raise _inconsistent('predicate agent was used outside this guard')
    if any(entry.data['effect_class'] == 'agent_turn' and entry.data['proof']['agent'] == agent
           and entry.data['identity'] not in allowed for entry in reducer.active.values()):
        raise _inconsistent('predicate agent has prior foreign turns')


def _capture(reducer, entry, identity):
    from .wait_evidence import verify

    state = reducer.deadlines
    reserved = state.reserved.get(identity)
    row = entry.data
    if (reserved is None or identity in state.captured or type(row['reservation']) is not int
            or row['reservation'] != reserved.offset):
        raise _inconsistent('capture requires its exact reservation')
    verify(reserved.data, row['contents'])
    if row['digest'] != canonical_sha256([reserved.data, row['contents']]):
        raise _inconsistent('capture digest differs from its reservation and bytes')
    state.captured[identity] = entry


def _check_predicate_start(reducer, identity, row):
    state = reducer.deadlines
    captured = state.captured.get(identity)
    turn = reducer.live.turns.get((identity, row['attempt']))
    if (captured is None or identity in state.decided or None in captured.data['contents']
            or row['input_parts'].get('wait_snapshot') != captured.data['digest']
            or turn is None or turn.data.get('profile') != WAIT_PROFILE
            or turn.data['agent'] != state.reserved[identity].data['binding']['agent']):
        raise _inconsistent('predicate start requires a complete snapshot and its restricted turn')


def check_turn(reducer, row):
    state = reducer.deadlines
    identity = row['activation']
    if identity not in state.reserved:
        if any(entry.data['binding']['agent'] == row['agent'] for entry in state.reserved.values()):
            raise _inconsistent('ordinary turn would reuse a readiness allocation')
        return
    captured = state.captured.get(identity)
    if (captured is None or identity in state.decided or None in captured.data['contents']
            or row.get('profile') != WAIT_PROFILE or row['agent'] != state.reserved[identity].data['binding']['agent']
            or row['anchor'] is not None or 'service_input' in row):
        raise _inconsistent('predicate reservation requires the frozen tool-free turn')


def check_terminal_result(reducer, row, identity):
    """Check the exact terminal bytes independently of the result file and native store."""
    from .live_protocol import MAX_BYTES
    from .live_interaction import checked_site
    from .timing import monitor

    checked = getattr(reducer.site_classes, 'authority', None)
    predicate_turn = identity in reducer.deadlines.reserved
    monitor_turn = checked and monitor(checked, identity)
    if not predicate_turn and not monitor_turn:
        if 'timing_terminal' in row:
            raise _inconsistent('timing terminal evidence is outside a checked role')
        return
    expected = bool if predicate_turn else str
    value = row['value']
    if type(value) is not expected:
        raise _inconsistent('timing terminal value differs from its checked type')
    if monitor_turn and checked.timers[checked_site(monitor_turn[0])].checker == checked_site(identity):
        proof = row.get("proof")
        if ('timing_terminal' in row or not isinstance(proof, dict) or 'request_key' not in proof
                or proof.get('adapter') != ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT.value
                or row['result_digest'] != canonical_sha256(value)):
            raise _inconsistent('checker lacks its keyed native text proof')
        return
    if 'timing_terminal' not in row and predicate_turn and row['result_digest'] == canonical_sha256(value):
        return  # Previously admitted canonical predicates have only the original result digest.
    terminal = row.get('timing_terminal')
    if type(terminal) is not str:
        raise _inconsistent('timing terminal evidence is missing')
    try:
        raw = terminal.encode('utf-8')
        decoded = json.loads(terminal) if len(raw) <= MAX_BYTES else None
    except (ValueError, RecursionError) as exc:
        raise _inconsistent('invalid timing terminal JSON') from exc
    if (type(decoded) is not expected or decoded != value
            or row['result_digest'] != 'sha256:' + sha256(raw).hexdigest()):
        raise _inconsistent('timing terminal bytes differ from the validated value or digest')


def _check_outcome(reducer, row, identity, captured):
    if None in captured.data['contents']:
        if (row['value'] is not None or row['commit'] is not None or row['receipt'] is not None
                or any(key[0] == identity for key in reducer.live.turns)):
            raise _inconsistent('missing evidence must settle without a turn')
        return
    commit = reducer.active.get(identity)
    if commit is None or type(row['commit']) is not int or row['commit'] != commit.offset:
        raise _inconsistent('predicate decision requires its exact commit')
    key = identity, commit.data['attempt']
    if (type(row['value']) is not bool or row['value'] is not commit.data['value']
            or commit.data['proof']['adapter'] != ProviderSessionMetadataMode.PI_JSON_STDOUT.value
            or commit.data['input_digest'] != canonical_sha256(commit.data['input_parts'])
            or row['receipt'] != canonical_sha256(commit.data['proof'])
            or key not in reducer.settlements or key not in reducer.live.closes
            or reducer.live.outcomes.get(key) != commit or key not in reducer.live.bindings):
        raise _inconsistent('decision differs from its validated and settled turn')


def _decide(reducer, entry, identity, descriptor):
    state = reducer.deadlines
    captured = state.captured.get(identity)
    row = entry.data
    if (identity in state.decided or captured is None or type(row['capture']) is not int
            or row['capture'] != captured.offset or row['digest'] != captured.data['digest']):
        raise _inconsistent('decision requires its exact immutable capture')
    _check_outcome(reducer, row, identity, captured)
    site, _, ordinal = predicate(reducer.site_classes.authority, identity)
    if row['value'] is not True and ordinal < descriptor.max_checks:
        _schedule(state, site, descriptor, entry)
    elif row['deadline'] is not None:
        raise _inconsistent('completed or exhausted guard cannot schedule a wake')
    state.decided[identity] = entry


def _schedule(state, site, descriptor, entry):
    deadline = entry.data['deadline']
    if not isinstance(deadline, dict):
        raise _inconsistent('negative decision needs an elapsed deadline')
    _shape(deadline, {'boot', 'anchor_ms', 'interval_ms'})
    _text(deadline['boot'], 'boot')
    if (type(deadline['anchor_ms']) is not int or type(deadline['interval_ms']) is not int
            or descriptor.interval_ms != deadline['interval_ms']
            or not 0 <= deadline['anchor_ms'] <= LAST_MS - descriptor.interval_ms):
        raise _inconsistent('invalid elapsed deadline')
    row = {**deadline, 'activation': site, 'site': _DYNAMIC_INDEX.sub('[*]', site),
           'revision': entry.data['revision'], 'run': entry.data['run']}
    state.settled[site] = state.pending[site] = JournalEntry(entry.offset, entry.end, row)
