"""Deadline evidence. Derive the next wake solely from the settled predecessor."""

from .memo_reducer import JournalEntry, _DYNAMIC_INDEX, _inconsistent, _shape, _text
from .timing import LAST_MS, deadline, due_ms


def _checked(reducer, row):
    checked = getattr(reducer.site_classes, 'authority', None)
    if not checked or not checked.timing_sites:
        raise _inconsistent('timing evidence requires a checked schedule')
    identity = _text(row['activation'], 'activation')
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
    if row['record'] == 'timing_settled':
        _shape(row, fields | {'boot', 'anchor_ms', 'interval_ms', 'predecessor'})
        identity, descriptor = _checked(reducer, row)
        _settled(reducer, entry, identity, descriptor)
    else:
        _shape(row, fields | {'at_ms', 'settlement'})
        identity, _ = _checked(reducer, row)
        _wake(reducer, entry, identity)


def _settled(reducer, entry, identity, descriptor):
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


def check_start(reducer, identity):
    checked = getattr(reducer.site_classes, 'authority', None)
    if checked is None or not checked.timing_sites:
        return
    pattern = _DYNAMIC_INDEX.sub('[*]', identity)
    for site, descriptor in checked.timing_sites.items():
        if descriptor.predecessor != pattern:
            continue
        indices = _DYNAMIC_INDEX.findall(identity)
        ordinal = int(indices[-1][1:-1])
        if not 1 <= ordinal <= descriptor.max_checks:
            raise _inconsistent('predicate start is outside the checked budget')
        if ordinal > 1:
            indices[-1] = f'[{ordinal - 1}]'
            previous = site
            for index in indices:
                previous = previous.replace('[*]', index, 1)
            if previous not in reducer.deadlines.woken:
                raise _inconsistent('predicate start precedes the required wake')


def check_cut(deadlines, anchor):
    if anchor is not None and any(entry.offset >= anchor for entry in deadlines.settled.values()):
        raise _inconsistent('cut crosses a recorded deadline')


def check_rebase(deadlines, old, new, anchor):
    check_cut(deadlines, anchor)
    if deadlines.pending:
        raise _inconsistent('rebase crosses a pending deadline')
    for entry in deadlines.settled.values():
        site = entry.data['site']
        if (getattr(new, 'authority', None) is None
                or new.authority.timing_sites.get(site) != old.authority.timing_sites[site]):
            raise _inconsistent('rebase changes a recorded deadline')
