"""Journal-only validation of scoped observer transitions."""
from hashlib import sha256
import json

from .memo_reducer import _shape, _text, _ordinal, _digest, _inconsistent, class_in


def digest(text):
    return 'sha256:' + sha256(text.encode('utf-8')).hexdigest()


def accept(reducer, entry):
    row = entry.data
    group = _text(row.get('group'), 'observer group')
    if row['record'] != 'observer_open' and group not in reducer.observer_opens:
        raise _inconsistent('observer transition lacks its activation')
    handlers = {'observer_open': _open, 'observer_closed': _close,
        'observer_frozen': _freeze, 'observer_input': _input}
    handlers[row['record']](reducer, entry, group)


def _open(reducer, entry, group):
    row = entry.data
    _shape(row, {'record', 'group', 'version', 'maximum', 'every_ms', 'source_sites', 'watch_site'})
    if group in reducer.observer_opens or type(row['version']) is not int or row['version'] != 1:
        raise _inconsistent('observer activation is repeated or has an unknown version')
    _ordinal(row['maximum']); _ordinal(row['every_ms'])
    sites = _source_sites(reducer, row['source_sites'])
    _text(row['watch_site'], 'observer watch site')
    if class_in(reducer.site_classes, row['watch_site']) != 'agent_turn':
        raise _inconsistent('observer watch is not a checked agent turn')
    if any(identity in reducer.latest for identity in sites):
        raise _inconsistent('observer source started before its activation')
    reducer.observer_opens[group] = entry



def _source_sites(reducer, sites):
    if not isinstance(sites, list) or not sites or any(not isinstance(site, str) for site in sites):
        raise _inconsistent('observer source sites are missing or invalid')
    if len(set(sites)) != len(sites):
        raise _inconsistent('observer source sites are repeated')
    if any(class_in(reducer.site_classes, identity) not in {'provider', 'command'} for identity in sites):
        raise _inconsistent('observer source is not a checked effect')
    return sites

def _close(reducer, entry, group):
    row = entry.data
    _shape(row, {'record', 'group', 'value', 'depends_on', 'cursor', 'events', 'recovery_gap'})
    if group in reducer.observer_closes:
        raise _inconsistent('observer close is repeated')
    reducer._dependencies(group, row['depends_on'])
    sources = reducer.observer_opens[group].data['source_sites']
    if not any(identity in row['depends_on'] for identity in sources):
        raise _inconsistent('observer close lacks a committed source dependency')
    _events(row['events'], row['cursor'], sources)
    if type(row['recovery_gap']) is not bool:
        raise _inconsistent('observer gap is not boolean')
    reducer.observer_closes[group] = entry


def _prior_visit(reducer, row, group):
    prior = [entry for entry in reducer.observer_visits.values() if entry.data['group'] == group]
    if row['ordinal'] != len(prior) + 1:
        raise _inconsistent('observer visit ordinal is not next')
    if not prior:
        return 0
    last = prior[-1].data
    commit = reducer.active.get(last['identity'])
    if last['final'] or commit is None or (last['identity'], commit.data['attempt']) not in reducer.settlements:
        raise _inconsistent('observer visits overlap or follow a final visit')
    return last['cursor']


def _freeze(reducer, entry, group):
    row = entry.data
    _shape(row, {'record', 'group', 'identity', 'ordinal', 'final', 'evidence', 'evidence_digest', 'cursor'})
    opened = reducer.observer_opens[group].data
    ordinal = _ordinal(row['ordinal'])
    if ordinal > opened['maximum'] or type(row['final']) is not bool:
        raise _inconsistent('observer ordinal or reason is invalid')
    expected = opened['watch_site'].replace('[*]', f'[{ordinal - 1}]')
    if row['identity'] != expected or row['identity'] in reducer.observer_visits:
        raise _inconsistent('observer visit differs from checked watch site')
    cursor = _prior_visit(reducer, row, group)
    if row['final'] != (group in reducer.observer_closes):
        raise _inconsistent('observer final visit disagrees with source close')
    if not row['final'] and ordinal == opened['maximum']:
        raise _inconsistent('observer final reservation was consumed')
    _evidence(row, cursor, opened['source_sites'], reducer.observer_closes.get(group))
    reducer.observer_visits[row['identity']] = entry


def _evidence(row, previous, sources, closed):
    _digest(row['evidence_digest'], 'evidence_digest')
    if not isinstance(row['evidence'], str) or len(row['evidence'].encode('utf-8')) > 16 * 1024 or digest(row['evidence']) != row['evidence_digest']:
        raise _inconsistent('observer evidence digest differs')
    try:
        evidence = json.loads(row['evidence'])
        _shape(evidence, {'events', 'final', 'cursor', 'omitted', 'recovery_gap', 'result', 'result_omitted'})
        _events(evidence['events'], row['cursor'], sources)
        _evidence_cursor(evidence, row, previous)
        if closed is not None:
            _final_evidence(evidence, closed.data, previous)
        elif evidence['result'] is not None or evidence['result_omitted']:
            raise ValueError('interim evidence contains a source result')
    except (ValueError, TypeError, KeyError) as exc:
        raise _inconsistent(f'invalid observer evidence: {exc}') from exc


def _evidence_cursor(evidence, row, previous):
    if evidence['cursor'] != row['cursor'] or evidence['final'] is not row['final'] or row['cursor'] < previous:
        raise ValueError('evidence cursor or reason differs')
    events = evidence['events']
    if events and events[0]['sequence'] <= previous:
        raise ValueError('evidence repeats delivered events')
    if type(evidence['omitted']) is not int or evidence['omitted'] != row['cursor'] - previous - len(events):
        raise ValueError('evidence omissions differ from its cursor')
    if type(evidence['recovery_gap']) is not bool or type(evidence['result_omitted']) is not bool:
        raise ValueError('evidence gap or result omission is not boolean')


def _final_evidence(evidence, closed, previous):
    expected = [event for event in closed['events'] if event['sequence'] > previous]
    if evidence['events'] != expected or evidence['cursor'] != closed['cursor'] or evidence['recovery_gap'] != closed['recovery_gap']:
        raise ValueError('final evidence differs from the durable residual batch')
    expected_result = None if evidence['result_omitted'] else closed['value']
    if evidence['result'] != expected_result:
        raise ValueError('final evidence differs from the durable source result')


def _input(reducer, entry, group):
    row = entry.data
    _shape(row, {'record', 'group', 'identity', 'result_path', 'prompt', 'canonical_prompt', 'input_digest', 'input_parts', 'predecessor'})
    identity = _text(row['identity'], 'observer turn')
    visit = reducer.observer_visits.get(identity)
    if visit is None or visit.data['group'] != group:
        raise _inconsistent('observer rendered input lacks its frozen visit')
    _text(row['result_path'], 'result_path'); _digest(row['input_digest'], 'input_digest')
    reducer._parts(row['input_parts'])
    from orchestrator.workflow.run_ref.contracts import canonical_sha256
    if canonical_sha256(row['input_parts']) != row['input_digest'] or row['input_parts'].get('observation') != visit.data['evidence_digest']:
        raise _inconsistent('observer input digest differs from frozen evidence')
    if not isinstance(row['prompt'], str) or not isinstance(row['canonical_prompt'], (str, type(None))):
        raise _inconsistent('observer prompt must be text')
    if digest(row['canonical_prompt'] or row['prompt']) != row['input_parts'].get('prompt'):
        raise _inconsistent('observer canonical prompt digest differs')
    if digest(row['prompt']) != row['input_parts'].get('observation_prompt'):
        raise _inconsistent('observer delivered prompt digest differs')
    _predecessor(reducer, row)
    key = identity, row['result_path']
    previous = reducer.observer_inputs.get(key)
    if previous is not None and previous.data != row:
        raise _inconsistent('observer rendered input changed before start')
    reducer.observer_inputs[key] = entry



def _predecessor(reducer, row):
    from orchestrator.workflow.run_ref.contracts import canonical_sha256
    previous = row['predecessor']
    commit = reducer.active.get(previous) if isinstance(previous, str) else None
    if previous is not None and (commit is None or commit.data['effect_class'] != 'agent_turn'):
        raise _inconsistent('observer predecessor has no active agent turn')
    continuation = None if commit is None else {'turn': previous, 'proof': commit.data['proof']}
    if row['input_parts'].get('predecessor') != canonical_sha256(continuation):
        raise _inconsistent('observer input differs from its predecessor')

def _events(events, cursor, sources):
    if type(cursor) is not int or cursor < 0 or not isinstance(events, list):
        raise _inconsistent('observer event cursor is invalid')
    last = 0
    for event in events:
        if not isinstance(event, dict) or set(event) != {'sequence', 'effect', 'attempt', 'kind', 'text'}:
            raise _inconsistent('observer event is malformed')
        sequence = event['sequence']
        if type(sequence) is not int or not last < sequence <= cursor or event['effect'] not in sources:
            raise _inconsistent('observer event sequence or source is invalid')
        _ordinal(event['attempt']); _text(event['kind'], 'event kind')
        if not isinstance(event['text'], str):
            raise _inconsistent('observer event text is invalid')
        last = sequence


def check_start(reducer, row):
    identity = row['identity']
    visit = reducer.observer_visits.get(identity)
    if visit is None:
        from .memo_reducer import _DYNAMIC_INDEX
        if any(_DYNAMIC_INDEX.sub('[*]', identity) == opened.data['watch_site'] for opened in reducer.observer_opens.values()):
            raise _inconsistent('observer start lacks a frozen visit')
        return
    rendered = reducer.observer_inputs.get((identity, row['result_path']))
    if rendered is None or any(rendered.data[name] != row[name] for name in ('input_digest', 'input_parts')):
        raise _inconsistent('observer start lacks matching rendered input')


def check_cut(reducer, cut):
    if any(entry.offset >= cut for rows in (reducer.observer_visits, reducer.observer_closes)
           for entry in rows.values()):
        raise _inconsistent('suffix cut would orphan frozen observer evidence or a closed scope')


def check_terminal(reducer):
    for group in reducer.observer_opens:
        visits = [entry.data for entry in reducer.observer_visits.values() if entry.data['group'] == group]
        if group not in reducer.observer_closes or not visits or not visits[-1]['final'] or visits[-1]['identity'] not in reducer.active:
            raise _inconsistent('completed terminal leaves observer completion owed')


def check_snapshot_cut(snapshot, cut):
    if any(entry.offset >= cut and entry.data['record'] in {'observer_frozen', 'observer_closed'}
           for entry in snapshot.entries):
        raise _inconsistent('suffix cut would orphan frozen observer evidence or a closed scope')
