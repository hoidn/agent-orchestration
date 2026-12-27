"""Durable periodic ownership, observation and exact-turn action proofs."""

from dataclasses import asdict
import json

from orchestrator.providers.types import RestrictedProfile, WAIT_PROFILE
from orchestrator.workflow.run_ref.contracts import canonical_sha256

from .live_interaction import checked_site
from .live_protocol import steer_argument
from .memo_reducer import _DYNAMIC_INDEX, _inconsistent, _shape, _text
from .observer import EVIDENCE_LIMIT
from .timing import LAST_MS, Period, monitor


def accept(reducer, entry, fields):
    row = entry.data
    checked = getattr(reducer.site_classes, 'authority', None)
    identity = _text(row['activation'], 'timer activation')
    site = checked_site(identity)
    descriptor = checked.timers.get(site) if checked else None
    if (descriptor is None or row['site'] != site or row['revision'] != checked.revision
            or '[*]' in identity or row['run'] != (reducer.live.run or reducer.live.journal_run or row['run'])):
        raise _inconsistent('timer lacks its checked activation, run or revision')
    reducer.live.journal_run = _text(row['run'], 'run')
    timers = reducer.deadlines.timers
    if row['record'] == 'timing_timer_opened':
        _shape(row, fields | {'boot', 'at_ms', 'interval_ms', 'maximum', 'source'})
        _open(reducer, entry, descriptor)
        return
    period = timers.get(identity)
    if period is None:
        raise _inconsistent('timer transition lacks a source entry')
    if row['record'] == 'timing_timer_closed':
        _shape(row, fields | {'failed'})
        if period.closed or type(row['failed']) is not bool:
            raise _inconsistent('invalid timer closure')
        period.closed = entry
        return
    if row['record'] == 'timing_timer_resumed':
        _shape(row, fields | {'closure'})
        if (not period.closed or not period.closed.data['failed'] or period.active
                or type(row['closure']) is not int or row['closure'] != period.closed.offset):
            raise _inconsistent('timer restart requires its failed source closure')
        period.closed = None
        return
    _visit(reducer, entry, fields, period, descriptor)


def _open(reducer, entry, descriptor):
    row = entry.data
    identity = row['activation']
    _text(row['boot'], 'boot')
    if (identity in reducer.deadlines.timers or row['source'] != descriptor.bind(identity, descriptor.source)
            or type(row['interval_ms']) is not int or row['interval_ms'] != descriptor.interval_ms
            or type(row['maximum']) is not int or row['maximum'] != descriptor.maximum
            or type(row['at_ms']) is not int or not 0 <= row['at_ms'] <= LAST_MS - descriptor.interval_ms):
        raise _inconsistent('invalid timer anchor or source')
    prefix = row['source'] + ' / '
    if any(site.startswith(prefix) for site in reducer.latest):
        raise _inconsistent('source started before its timer opened')
    for turn, agent in descriptor.monitor_turns(identity, 1):
        providers = ('codex', 'codex_metered') if checked_site(turn) == descriptor.checker else ('pi', 'pi_metered')
        allocation = reducer.active.get(agent)
        if (not allocation or allocation.data['effect_class'] != 'agent'
                or not isinstance(allocation.data['value'], dict)
                or allocation.data['value'].get('provider') not in providers
                or agent in reducer.live.profiles or any(turn.data['agent'] == agent for turn in reducer.live.turns.values())):
            raise _inconsistent('timer requires an exclusive fresh tool-free allocation')
    reducer.deadlines.timers[identity] = Period(entry)


def _visit(reducer, entry, fields, period, descriptor):
    row = entry.data
    ordinal = row.get('ordinal')
    if type(ordinal) is not int or not 1 <= ordinal <= descriptor.maximum:
        raise _inconsistent('invalid periodic visit ordinal')
    if row['record'] == 'timing_visit_started':
        _shape(row, fields | {'ordinal', 'slot', 'at_ms', 'target', 'observation', 'digest'})
        _start(reducer, entry, period, descriptor)
        return
    if not period.active or ordinal != len(period.starts):
        raise _inconsistent('visit transition is outside the active ordinal')
    if row['record'] == 'timing_visit_ready':
        _shape(row, fields | {'ordinal', 'text'})
        if period.closed or ordinal in period.ready or type(row['text']) is not str:
            raise _inconsistent('invalid visit completion')
        _check_turns(reducer, period, descriptor, complete=True)
        period.ready[ordinal] = entry
        return
    _shape(row, fields | {'ordinal', 'outcome'})
    _settle(reducer, entry, period, descriptor)


def _start(reducer, entry, period, descriptor):
    row = entry.data
    anchor = period.opened.data['at_ms']
    slot, at = row['slot'], row['at_ms']
    if (period.closed or period.active or row['ordinal'] != len(period.starts) + 1
            or type(slot) is not int or slot <= period.latest.data.get('slot', 0)
            or type(at) is not int or not anchor <= at <= LAST_MS or (at - anchor) // descriptor.interval_ms != slot):
        raise _inconsistent('periodic slot is missed, repeated or outside its schedule')
    target = descriptor.bind(row['activation'], descriptor.target) if descriptor.target else None
    bound = next((asdict(turn) for key, turn in reducer.live.bindings.items()
                  if key[0] == target and key not in reducer.live.closes), None)
    if canonical_sha256(row['target']) != canonical_sha256(bound) or (target is not None and bound is None):
        raise _inconsistent('visit does not pin its exact open target')
    if target is not None and reducer.live.turns[(target, bound['attempt'])].data.get('profile') != RestrictedProfile.CODEX_MANAGED_V1:
        raise _inconsistent('timer target requires a managed steering profile')
    if _text(row['digest'], 'visit digest') in reducer.live.actions:
        raise _inconsistent('visit nonce already belongs to a live action')
    _observation(reducer, row['observation'], period)
    payload = {name: value for name, value in row.items() if name != 'digest'}
    if row['digest'] != canonical_sha256([period.opened.data, payload]):
        raise _inconsistent('frozen visit digest differs from its source and bytes')
    period.starts[row['ordinal']] = entry


def _observation(reducer, value, period):
    if type(value) is not str or len(value.encode()) > EVIDENCE_LIMIT:
        raise _inconsistent('invalid bounded observation')
    data = json.loads(value)
    if not isinstance(data, dict):
        raise _inconsistent('expected structured visit evidence')
    _shape(data, {'events', 'cursor', 'omitted', 'recovery_gap', 'final', 'result', 'result_omitted'})
    if (type(data['events']) is not list or type(data['recovery_gap']) is not bool or data['final'] is not False
            or data['result'] is not None or data['result_omitted'] is not False):
        raise _inconsistent('invalid periodic observation')
    prior = json.loads(period.latest.data['observation'])['cursor'] if period.starts else 0
    cursor = data['cursor']
    if (type(cursor) is not int or type(data['omitted']) is not int
            or data['omitted'] != cursor - prior - len(data['events']) or data['omitted'] < 0):
        raise _inconsistent('observation cursor differs from omitted evidence')
    for event in data['events']:
        if not isinstance(event, dict):
            raise _inconsistent('expected a structured source event')
        _shape(event, {'effect', 'attempt', 'sequence', 'kind', 'text'})
        sequence = event['sequence']
        if (type(sequence) is not int or not prior < sequence <= cursor or type(event['attempt']) is not int
                or event['attempt'] < 1 or not all(type(event[k]) is str for k in ('effect', 'kind', 'text'))):
            raise _inconsistent('invalid observation event')
        source = period.opened.data['source']
        start = reducer.latest.get(event['effect'])
        if (not event['effect'].startswith(source + ' / ') or not start
                or event['attempt'] > start.data['attempt'] or start.offset < period.opened.offset):
            raise _inconsistent('observation is outside the recorded sibling source')
        prior = sequence


def _check_turns(reducer, period, descriptor, *, complete):
    for turn, _ in descriptor.monitor_turns(period.opened.data['activation'], len(period.starts)):
        commit = reducer.active.get(turn)
        if complete and (not commit or (turn, commit.data['attempt']) not in reducer.settlements):
            raise _inconsistent('visit completion lacks its settled monitor receipt')
        if commit and (turn, commit.data['attempt']) not in reducer.settlements:
            raise _inconsistent('visit leaves an unsettled monitor')
        if turn in reducer.pending or any(key[0] == turn and key not in reducer.live.outcomes for key in reducer.live.turns):
            raise _inconsistent('visit leaves a pending monitor')


def _settle(reducer, entry, period, descriptor):
    row = entry.data
    _check_turns(reducer, period, descriptor, complete=False)
    action = reducer.live.actions.get(period.nonce)
    ready = period.ready.get(row['ordinal'])
    outcome = row['outcome']
    if action:
        if action.proposed.data.get('timer') != row['activation']:
            raise _inconsistent('visit action lacks checked timer authority')
        expected = {'acknowledged': 'ACKNOWLEDGED', 'expired': 'EXPIRED', 'rejected': 'FAILED'}.get(action.disposition)
        if expected == 'FAILED':
            expected = dict(variant='FAILED', code='rejected')
        elif expected:
            expected = dict(variant=expected)
    elif period.closed:
        _failure(reducer, period, descriptor, cancelled=True)
        expected = dict(variant='CANCELLED')
    elif ready and not descriptor.target:
        expected = dict(variant='COMPLETED', text=ready.data['text'])
    elif descriptor.target and ready:
        expected = (dict(variant='EXPIRED') if steer_argument(descriptor.command, ready.data['text'])
                    else dict(variant='FAILED', code='invalid_steer'))
    else:
        expected = _failure(reducer, period, descriptor)
    if expected is None or outcome != expected:
        raise _inconsistent('visit outcome lacks matching action, closure or failure evidence')
    period.results[row['ordinal']] = entry


def _failure(reducer, period, descriptor, *, cancelled=False):
    turns = {turn for turn, _ in descriptor.monitor_turns(period.opened.data['activation'], len(period.starts))}
    failed = [entry for (turn, _), entry in reducer.live.outcomes.items()
              if turn in turns and entry.data['record'] == 'failed']
    if failed and failed[-1].data['code'] == 'provider_preparation_failed':
        return dict(variant='FAILED', code=failed[-1].data['code'])
    if not failed and (cancelled or not turns or not turns <= reducer.active.keys()):
        return dict(variant='FAILED', code='interrupted')
    raise _inconsistent('monitor failure lacks proof of intact session history')


def check_turn(reducer, row):
    checked = reducer.site_classes.authority
    match = monitor(checked, row['activation'])
    if not match:
        if row.get("profile") == RestrictedProfile.CODEX_SKILL_V1:
            raise _inconsistent("checker profile requires the final checked skill turn")
        for identity, period in reducer.deadlines.timers.items():
            timer = checked.timers[period.opened.data['site']]
            if any(agent == row['agent'] for _, agent in timer.monitor_turns(identity, 1)):
                raise _inconsistent('ordinary turn would reuse a timer allocation')
        return
    identity, ordinal, agent = match
    period = reducer.deadlines.timers.get(identity)
    descriptor = checked.timers[checked_site(identity)]
    profile = RestrictedProfile.CODEX_SKILL_V1 if checked_site(row['activation']) == descriptor.checker else WAIT_PROFILE
    if (not period or not period.active or period.closed or ordinal != len(period.starts)
            or ordinal in period.ready or row['agent'] != agent or row.get('profile') != profile
            or row['anchor'] is not None or 'service_input' in row):
        raise _inconsistent('monitor lacks the active visit and its dedicated tool-free allocation')


def check_start(reducer, identity, row):
    checked = reducer.site_classes.authority
    for site, descriptor in checked.timers.items():
        if checked_site(identity).startswith(descriptor.source + ' / '):
            count = site.count('[*]')
            for index in _DYNAMIC_INDEX.findall(identity)[:count]:
                site = site.replace('[*]', index, 1)
            period = reducer.deadlines.timers.get(site)
            if not period or period.closed:
                raise _inconsistent('source effects require an open timer activation')
    match = monitor(checked, identity)
    if not match:
        return
    timer, ordinal, agent = match
    period = reducer.deadlines.timers.get(timer)
    reservation = reducer.live.turns.get((identity, row['attempt']))
    descriptor = checked.timers[checked_site(timer)]
    if (checked_site(identity) == descriptor.checker) != ('live_skill' in row['input_parts']):
        raise _inconsistent('monitor start lacks its checked skill binding')
    if descriptor.checker == checked_site(identity):
        _check_skill_start(reducer, row, reservation)
    if (not period or not period.active or period.closed or ordinal != len(period.starts)
            or not reservation or reservation.data['agent'] != agent
            or row['input_parts'].get('visit_snapshot') != period.nonce):
        raise _inconsistent('monitor start requires its exact frozen visit')


def _check_skill_start(reducer, row, reservation):
    parts = row["input_parts"]
    if canonical_sha256(parts) != row["input_digest"]:
        raise _inconsistent("checker input does not bind the skill digest")
    predecessor = reservation.data["predecessor"] if reservation else None
    if predecessor is not None and reducer.active[predecessor].data["input_parts"].get("live_skill") != parts["live_skill"]:
        raise _inconsistent("checker skill changed within its native session")


def check_proposal(reducer, turn, row):
    identity = _text(row['timer'], 'timer activation')
    period = reducer.deadlines.timers.get(identity)
    descriptor = reducer.site_classes.authority.timers.get(checked_site(identity))
    if (not period or not period.active or period.closed or row['scope'] is not None
            or descriptor is None or row.get('command') != descriptor.command
            or ('command' in row) != (descriptor.command is not None)
            or row.get('version') != 1 or row['nonce'] != period.nonce or period.active.data['target'] != asdict(turn)
            or len(period.starts) not in period.ready or row['payload'] != period.ready[len(period.starts)].data['text']):
        raise _inconsistent('timer steer differs from the ready visit and pinned native target')
