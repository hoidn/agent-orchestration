"""Timer work is admitted by its source's writer, with one permit per live visit."""

from dataclasses import asdict, replace
import json

from orchestrator.workflow.run_ref.contracts import canonical_sha256

from . import timing
from .live_interaction import Steer, TurnKey, checked_site
from .memo import MemoError
from .observer import DEFAULT_TIMEOUT_SEC, ObserverState
from .values import coerce_evaluated_value


def activation(machine, branch, frame, loops):
    return machine._identity((*frame, *machine._segments(machine._instantiate(branch['site'], loops))))


def attach(provider, snapshot, identity):
    checked = snapshot.lineage.tables[-1].authority
    site, ordinal, _ = timing.monitor(checked, identity)
    visit = snapshot.deadlines.timers[site].starts[ordinal].data
    policy = dict(provider.policy)
    policy['timeout_sec'] = min(policy.get('timeout_sec', DEFAULT_TIMEOUT_SEC), DEFAULT_TIMEOUT_SEC)
    return replace(provider, policy=policy, wait_evidence=visit['observation'],
                   input_parts={**provider.input_parts, 'visit_snapshot': visit['digest']})


def aggregate(node, period, snapshot, descriptor):
    results, dependencies = [], set()
    for ordinal, entry in period.results.items():
        results.append(dict(ordinal=ordinal, slot=period.starts[ordinal].data['slot'], outcome=entry.data['outcome']))
        for turn, _ in descriptor.monitor_turns(period.opened.data['activation'], ordinal):
            commit = snapshot.active_commits.get(turn)
            if commit:
                dependencies.update((*commit.data['depends_on'], turn))
    return coerce_evaluated_value(results, node['result'], dependencies=dependencies)


class Periodic:
    """Only the writer mutates this state. The logical timer future settles after source closure."""

    def __init__(self, writer, token, source):
        self.writer = writer
        self.token = token
        self.item = writer.items[token]
        self.site = activation(self.item.machine, self.item.node, self.item.activation, self.item.loops)
        self.descriptor = writer.context['site_classes'].authority.timers[checked_site(self.site)]
        self.state = ObserverState(self.descriptor.maximum, source, token)
        self.entered = False
        self.closing = False
        self.ordinal = None

    def record(self, kind, **fields):
        authority = self.writer.authority
        return self.writer._append_timing(dict(record='timing_' + kind, run=authority.header['run_id'],
            revision=authority.program.digest, site=checked_site(self.site), activation=self.site, **fields))

    def period(self):
        return self.writer._snapshot().deadlines.timers[self.site]

    def enter(self):
        if self.entered:
            return
        self.entered = True
        snapshot = self.writer._snapshot()
        saved = snapshot.deadlines.timers.get(self.site)
        if not saved:
            boot, now = timing.clock()
            self.record('timer_opened', boot=boot, at_ms=now, interval_ms=self.descriptor.interval_ms,
                        maximum=self.descriptor.maximum, source=self.descriptor.bind(self.site, self.descriptor.source))
            self.schedule(now)
            return
        self.state.visits = len(saved.starts)
        prefix = saved.opened.data['source'] + ' / '
        self.state.attempts = {identity: entry.data['attempt']
                               for identity, entry in snapshot.latest_starts.items()
                               if identity.startswith(prefix)}
        self.state.recovery_gap = True
        if saved.starts:
            self.state.sequence = self.state.committed_cursor = json.loads(saved.latest.data['observation'])['cursor']
        if saved.active:
            self.recover(saved)
        if saved.closed and not saved.closed.data['failed']:
            return
        now = timing.resume_clock(saved.opened.data['boot'], saved.latest.data['at_ms'])
        if saved.closed:
            self.record('timer_resumed', closure=saved.closed.offset)
        self.schedule(now)

    def schedule(self, now):
        if self.state.visits >= self.descriptor.maximum:
            return
        anchor = self.period().opened.data
        interval = self.descriptor.interval_ms
        slot = timing.future_slot(anchor['at_ms'], interval, now)
        wake = timing.ElapsedWake(anchor['boot'], now, anchor['at_ms'] + slot * interval,
                                  self.tick, anchor['at_ms'], interval)
        self.writer.schedule_elapsed(self.site, wake)

    def target(self):
        if self.descriptor.target:
            identity = self.descriptor.bind(self.site, self.descriptor.target)
            return next((channel.key for (site, _), channel in self.writer.live.channels.items()
                         if site == identity and self.writer.live.routes._active(channel.key) is channel), None)

    def tick(self, slot, now):
        if self.closing:
            return
        target = self.target()
        if self.ordinal is None and (not self.descriptor.target or target) and self.available():
            self.start(slot, now, target)
        self.schedule(now)

    def available(self):
        if not self.descriptor.monitors:
            return True
        if self.writer._capacity_full():
            return False
        snapshot = self.writer._snapshot()
        for _, agent in self.descriptor.monitor_turns(self.site, 1):
            if self.writer._agent_busy(snapshot, snapshot.active_commits[agent].data['value']):
                return False
        return True

    def start(self, slot, now, target):
        visit = self.state.freeze(False)
        self.ordinal = visit.ordinal
        if self.descriptor.monitors:
            self.writer.provider_slots.add(self.site)
        opened = self.period().opened.data
        fields = dict(ordinal=self.ordinal, slot=slot, at_ms=now, target=asdict(target) if target else None,
                      observation=visit.evidence.decode())
        payload = {**{name: opened[name] for name in ('run', 'revision', 'site', 'activation')},
                   'record': 'timing_visit_started', **fields}
        self.record('visit_started', **fields, digest=canonical_sha256([opened, payload]))
        self.writer._submit_step(self.token)

    def evaluate(self, machine):
        from .parallel import _Parked

        if self.closing:
            raise _Parked()
        item = self.item
        return machine._body(item.node['body'], item.environment, item.owner, item.activation,
                             (*item.loops, ('visit', self.ordinal)))

    def finish(self, future):
        self.writer.provider_slots.discard(self.site)
        error = future.exception()
        if self.closing:
            if error is not None and not self.cancelled(error):
                raise error
            self.settle('CANCELLED')
            return
        if error is not None:
            if getattr(error, 'code', None) != 'provider_preparation_failed':
                raise error
            self.settle('FAILED', code=error.code)
            return
        text = future.result().json_value()
        self.record('visit_ready', ordinal=self.ordinal, text=text)
        if not self.descriptor.target:
            self.settle('COMPLETED', text=text)
            return
        period = self.period()
        target = TurnKey(**period.active.data['target'])
        result = self.writer.live.offer_steer(target, Steer(period.nonce, text, self.descriptor.command), timer=self.site)
        if result.disposition == 'invalid':
            self.settle('FAILED', code='invalid_steer')
        elif result.disposition != 'proposed':
            self.delivery(result.disposition)

    def delivery(self, disposition):
        if disposition == 'acknowledged':
            self.settle('ACKNOWLEDGED')
        elif disposition in {'expired', 'stale'}:
            self.settle('EXPIRED')
        elif disposition == 'rejected':
            self.settle('FAILED', code='rejected')
        else:
            raise MemoError('memo_inconsistent', f'periodic steering is {disposition}')

    def settle(self, variant, **fields):
        self.record('visit_settled', ordinal=self.ordinal, outcome=dict(variant=variant, **fields))
        self.ordinal = None
        if self.state.active:
            self.state.commit(self.state.active)
        if self.closing:
            self.done()

    def recover(self, period):
        self.ordinal = len(period.starts)
        snapshot = self.writer._snapshot()
        action = snapshot.live.actions.get(period.nonce)
        ready = period.ready.get(self.ordinal)
        if action:
            self.delivery(action.disposition)
        elif period.closed:
            self.settle('CANCELLED')
        elif ready and not self.descriptor.target:
            self.settle('COMPLETED', text=ready.data['text'])
        elif ready:
            self.expire(ready.data['text'])
        else:
            self.recover_turns(snapshot)

    def expire(self, payload):
        from .live_protocol import steer_argument
        if steer_argument(self.descriptor.command, payload):
            self.settle('EXPIRED')
        else:
            self.settle('FAILED', code='invalid_steer')

    def recover_turns(self, snapshot):
        from .replay import discover_prefix

        prefix = discover_prefix(self.writer.authority, snapshot)
        text = prefix.visit_text.get((self.site, self.ordinal))
        if text is not None:
            self.record('visit_ready', ordinal=self.ordinal, text=text)
            if self.descriptor.target:
                self.expire(text)
            else:
                self.settle('COMPLETED', text=text)
            return
        turns = {turn for turn, _ in self.descriptor.monitor_turns(self.site, self.ordinal)}
        failed = [entry for (turn, _), entry in snapshot.live.outcomes.items()
                  if turn in turns and entry.data['record'] == 'failed']
        self.settle('FAILED', code=failed[-1].data['code'] if failed else 'interrupted')

    def close(self, failed):
        self.closing = True
        self.writer._cancel_elapsed(self.site)
        if not self.entered:
            self.writer.steps[self.token].result.set_result(None)
            return
        if not self.period().closed:
            self.record('timer_closed', failed=failed)
        if self.ordinal is None:
            self.done()
            return
        for (identity, _), channel in self.writer.live.channels.items():
            if self.writer.active.get(identity) is self.token:
                control = self.writer.live.controls.get(channel)
                if control is not None:
                    control.request_cancel(reason='periodic_source_closed')

    def cancelled(self, error):
        from .parallel import _Parked

        return isinstance(error, _Parked) or getattr(error, 'code', None) == 'provider_preparation_failed'

    def done(self):
        snapshot = self.writer._snapshot()
        result = aggregate(self.item.node, snapshot.deadlines.timers[self.site], snapshot, self.descriptor)
        self.writer.steps[self.token].result.set_result(result)
