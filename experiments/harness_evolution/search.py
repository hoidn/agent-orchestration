"""The search loop: propose, admit, evaluate with reuse, select with a stated error rate, record.

One loop serves every fitness function. A `Problem` supplies the candidate type (opaque here), its identity, how a
child is proposed, the free admission check (a compile, or its stand-in) and the evaluation of one candidate on one
unit (one trial of one task). The loop knows nothing else about candidates.

Selection, per generation ((1+lambda) with a race and a gate):
  1. `children` candidates are proposed from the incumbent (`mode="evolve"`) or drawn without a parent
     (`mode="random"`, the control: same race, gate, budget). A refused proposal costs nothing and is logged.
  2. Race by successive halving: every child is evaluated on the first `n0` units; the best `1/eta` by mean
     utility go on to `eta` times as many units, until one is left or `n_max` is reached. Utility is the outcome
     `y` unless the problem states another (`y - cost / V` puts a price V on a pass, so cheaper counts).
  3. Gate: the finalist replaces the incumbent only if its mean utility is higher and a one-sided paired sign-flip
     test on the units both were evaluated on rejects "the finalist is not better" at level `alpha` (alpha=1 is
     "best observed wins"). Under no true difference a promotion happens with probability at most alpha a
     generation. Outcomes that an evaluation took over from another candidate's run (`Obs.reuse`) guide the race
     only: before the gate they are replaced by whole runs of the candidate (`Problem.whole`), and the held-out
     score is made of whole runs.
Every evaluation is one ledger row; an evaluation of the same candidate identity on the same unit is never repeated
(the row says `reused`), so the incumbent's units and a re-proposed candidate are paid once. A problem may give a
parallel `pmap`; a rung's missing units are then evaluated at once. Before each new
evaluation the caps are checked; the loop stops with a named reason (`max_units`, `max_cost`, `patience`: that many
generations in a row without a promotion, `exhausted`: three generations in a row that promoted nothing and proposed
only candidates already evaluated, `generations`). The held-out units are not known to this module: the
caller scores the frozen incumbent on them once, after `search` returns, with `Ledger.holdout`, and the ledger
refuses any search row after that.

Depends on: the standard library only. Holds no state outside the `Ledger` it is given.
"""
import json
import random
from collections.abc import Callable, Hashable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from statistics import fmean
from typing import Any


@dataclass(frozen=True)
class Obs:
    """One unit's outcome: `y` in [0, 1] (1 = the verifier passed) and `cost`, what the candidate's run of the unit
    costs. `spent` is what the search paid to learn it, when that differs: 0 for an outcome taken over from another
    candidate's run (`reuse` says how), which then counts against no cap."""
    y: float
    cost: float
    spent: float | None = None
    reuse: str | None = None


@dataclass
class Problem:
    seed: Any                                              # the starting candidate
    key: Callable[[Any], str]                              # identity: equal keys share evaluations
    mutate: Callable[[Any, random.Random], Any]            # a child of a parent
    sample: Callable[[random.Random], Any]                 # a candidate drawn without a parent (the control)
    admit: Callable[[Any], str | None]                     # None, or the code of the refusal; costs nothing
    evaluate: Callable[[Any, Hashable], Obs]               # one unit
    units: Sequence[Hashable]                              # search units, in the order every candidate uses them
    utility: Callable[[Obs], float] = lambda obs: obs.y    # what is maximised; e.g. y - cost / (USD a pass is worth)
    pmap: Callable | None = None                           # a parallel `map`, when units may be evaluated at once
    whole: Callable[[Any, Hashable], Obs] | None = None    # a whole run of one unit, where `evaluate` may take over


class CapReached(Exception):
    pass


@dataclass
class Ledger:
    """Every evaluation, once. `path` (optional) receives one JSON line per row as it happens."""
    max_units: int | None = None
    max_cost: float | None = None
    path: Path | None = None
    rows: list[dict] = field(default_factory=list)
    memo: dict[tuple[str, Hashable], Obs] = field(default_factory=dict)
    units: int = 0
    cost: float = 0.0
    sealed: bool = False

    def _write(self, row: dict) -> None:
        self.rows.append(row)
        if self.path is not None:
            with self.path.open("a", encoding="utf-8") as out:
                out.write(json.dumps(row, default=str) + "\n")

    def note(self, **row) -> None:
        self._write(row)

    def measure(self, problem: Problem, candidate: Any, unit: Hashable, generation: int) -> Obs:
        """The candidate's outcome on the unit: from the memo, or evaluated now if the caps leave room."""
        if self.sealed:
            raise RuntimeError("the ledger is sealed: the held-out set has been opened, no search row may follow")
        key = problem.key(candidate)
        if (key, unit) in self.memo:
            self._write({"row": "eval", "gen": generation, "key": key, "unit": unit, "reused": True})
            return self.memo[key, unit]
        if self.max_units is not None and self.units >= self.max_units:
            raise CapReached("max_units")
        if self.max_cost is not None and self.cost >= self.max_cost:
            raise CapReached("max_cost")
        obs = problem.evaluate(candidate, unit)
        self._record(key, unit, obs, generation)
        return obs

    def _record(self, key: str, unit: Hashable, obs: Obs, generation: int) -> None:
        self.memo[key, unit] = obs
        paid = obs.cost if obs.spent is None else obs.spent
        self.units += obs.spent is None or paid > 0
        self.cost += paid
        self._write({"row": "eval", "gen": generation, "key": key, "unit": unit, "reused": False, "y": obs.y,
                     "cost": obs.cost, "spent": paid, "reuse": obs.reuse})

    def fill(self, problem: Problem, pairs: Sequence[tuple[Any, Hashable]], generation: int) -> None:
        """With a parallel map: evaluate at once the (candidate, unit) pairs the memo lacks, as far as the unit cap
        allows; the cost cap is checked before the batch, so a batch can pass it by its own cost. Without one:
        nothing (`measure` evaluates one by one)."""
        if problem.pmap is None:
            return
        if self.sealed:
            raise RuntimeError("the ledger is sealed: the held-out set has been opened, no search row may follow")
        missing = list({(problem.key(c), u): (c, u) for c, u in pairs if (problem.key(c), u) not in self.memo}.values())
        if missing and self.max_cost is not None and self.cost >= self.max_cost:
            raise CapReached("max_cost")
        room = len(missing) if self.max_units is None else min(len(missing), self.max_units - self.units)
        for (candidate, unit), obs in zip(missing[:room], problem.pmap(lambda pair: problem.evaluate(*pair), missing[:room])):
            self._record(problem.key(candidate), unit, obs, generation)
        if room < len(missing):
            raise CapReached("max_units")

    def confirm(self, problem: Problem, candidates: Sequence[Any], units: Sequence[Hashable], generation: int) -> None:
        """Before a gate: replace every outcome that was taken over from another candidate's run by a whole run of
        the candidate itself (`problem.whole`), so a promotion rests on executed runs only. Counts against the caps."""
        if problem.whole is None:
            return
        taken = [(c, u) for c in candidates for u in units if self.memo[problem.key(c), u].reuse is not None]
        room = len(taken) if self.max_units is None else min(len(taken), self.max_units - self.units)
        if taken and self.max_cost is not None and self.cost >= self.max_cost:
            raise CapReached("max_cost")
        for (candidate, unit), obs in zip(taken[:room], (problem.pmap or map)(lambda pair: problem.whole(*pair), taken[:room])):
            self._record(problem.key(candidate), unit, obs, generation)
        if room < len(taken):
            raise CapReached("max_units")

    def holdout(self, problem: Problem, candidate: Any, units: Sequence[Hashable]) -> list[Obs]:
        """Score a frozen candidate on the held-out units and seal the ledger. Not counted against the caps."""
        self.sealed = True
        found = list((problem.pmap or map)(lambda unit: (problem.whole or problem.evaluate)(candidate, unit), units))
        self._write({"row": "holdout", "key": problem.key(candidate), "units": len(units),
                     "y": fmean(o.y for o in found), "cost": fmean(o.cost for o in found)})
        return found


def sign_flip_p(differences: Sequence[float], rng: random.Random, draws: int = 2000) -> float:
    """One-sided p-value of "the mean difference is not above zero" by flipping the sign of each paired difference.
    Units with no difference carry no evidence and are dropped; with none left the p-value is 1."""
    d = [x for x in differences if x != 0]
    if not d:
        return 1.0
    observed = sum(d)
    hits = sum(sum(x if rng.random() < 0.5 else -x for x in d) >= observed - 1e-12 for _ in range(draws))
    return (hits + 1) / (draws + 1)


def _scores(problem: Problem, ledger: Ledger, candidate: Any, n: int, generation: int) -> list[Obs]:
    return [ledger.measure(problem, candidate, unit, generation) for unit in problem.units[:n]]


def _propose(problem: Problem, ledger: Ledger, parent: Any, mode: str, rng: random.Random, want: int,
             generation: int, tries: int = 20) -> list[Any]:
    """Up to `want` admitted candidates with distinct identities, other than the parent's."""
    found, seen = [], {problem.key(parent)}
    for _ in range(want * tries):
        if len(found) == want:
            break
        child = problem.mutate(parent, rng) if mode == "evolve" else problem.sample(rng)
        refusal = None if child is None else problem.admit(child)
        if child is None or refusal is not None:
            ledger.note(row="refused", gen=generation, code=refusal or "no_mutation")
            continue
        if problem.key(child) not in seen:
            seen.add(problem.key(child))
            found.append(child)
    return found


def _mean(problem: Problem, ledger: Ledger, candidate: Any, n: int, generation: int) -> float:
    return fmean(problem.utility(o) for o in _scores(problem, ledger, candidate, n, generation))


def _race(problem: Problem, ledger: Ledger, children: list[Any], n0: int, eta: int, n_max: int,
          generation: int) -> tuple[Any, int]:
    """Successive halving on mean utility. Returns the finalist and the number of units it was evaluated on."""
    top = min(n_max, len(problem.units))
    alive, n = children, min(n0, top)
    while True:
        ledger.fill(problem, [(c, unit) for c in alive for unit in problem.units[:n]], generation)
        ranked = sorted(alive, key=lambda c: -_mean(problem, ledger, c, n, generation))
        if len(ranked) == 1 or n >= top:
            return ranked[0], n
        alive, n = ranked[:max(1, len(ranked) // eta)], min(n * eta, top)


def search(problem: Problem, ledger: Ledger, rng: random.Random, *, mode: str = "evolve", generations: int = 10,
           children: int = 8, n0: int = 8, eta: int = 2, n_max: int = 64, alpha: float = 0.1,
           patience: int | None = None) -> dict:
    """Run the loop; return `{incumbent, promotions, generations, stopped}`. `mode` is "evolve" or "random"."""
    if mode not in ("evolve", "random"):
        raise ValueError(f"mode must be evolve or random, not {mode!r}")
    refusal = problem.admit(problem.seed)
    if refusal is not None:
        raise ValueError(f"the seed is refused: {refusal}")
    incumbent, promotions, idle, free, generation, stopped = problem.seed, 0, 0, 0, 0, "generations"
    try:
        for generation in range(1, generations + 1):
            before = ledger.units
            kids = _propose(problem, ledger, incumbent, mode, rng, children, generation)
            if not kids:
                stopped = "no_admissible_child"
                break
            finalist, n = _race(problem, ledger, kids, n0, eta, n_max, generation)
            ledger.fill(problem, [(incumbent, unit) for unit in problem.units[:n]], generation)
            _scores(problem, ledger, incumbent, n, generation)
            ledger.confirm(problem, [finalist, incumbent], problem.units[:n], generation)
            mine = [problem.utility(o) for o in _scores(problem, ledger, incumbent, n, generation)]
            theirs = [problem.utility(o) for o in _scores(problem, ledger, finalist, n, generation)]
            p = sign_flip_p([b - a for a, b in zip(mine, theirs)], rng) if alpha < 1 else 0.0
            promoted = fmean(theirs) > fmean(mine) and p < alpha
            ledger.note(row="gate", gen=generation, incumbent=problem.key(incumbent), finalist=problem.key(finalist),
                        units=n, incumbent_u=fmean(mine), finalist_u=fmean(theirs), p=p, promoted=promoted,
                        spent=ledger.units)
            if promoted:
                incumbent, promotions, idle, free = finalist, promotions + 1, 0, 0
                continue
            idle += 1
            free = free + 1 if ledger.units == before else 0
            if patience is not None and idle >= patience:
                stopped = "patience"
                break
            if free >= 3:                    # every child proposed has been evaluated before, three times running
                stopped = "exhausted"
                break
    except CapReached as cap:
        stopped = str(cap)
    ledger.note(row="stop", gen=generation, reason=stopped, units=ledger.units, cost=ledger.cost,
                incumbent=problem.key(incumbent), promotions=promotions)
    return {"incumbent": incumbent, "promotions": promotions, "generations": generation, "stopped": stopped}
