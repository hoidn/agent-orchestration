"""A free fitness function: composition policies over the public Terminal-Bench 4.1 trials.

A candidate here is a policy that composes leaderboard entries ("arms"): one attempt, best of two or three with a
selector, a cascade behind a failure detector, and a router on the task's public category. Its value on a task is
computed by the harness study's simulator (`tb_study/simulator.py`, imported in place and not copied; its LIMITS
apply), from each entry's five recorded trials of that task. Nothing is run and no model is called.

Genome (nested tuples, hashable):
  ("arm", row)                         one attempt by a leaderboard entry
  ("best", selector, (g, g[, g]))      run all, keep one;   selector: ("mech",) | ("cons",) | ("acc", a)
  ("casc", detector, first, second)    second runs if first is flagged;  detector: ("mech", threshold) | ("acc", a)
  ("route", ((category, g), ...))      one sub-policy per task category, only at the root
`("mech",)`, `("cons",)` and `("mech", t)` are the two model-free selectors and the detector the study measured on
the trials themselves; `("acc", a)` is a selector or detector of stated accuracy `a` that does not exist yet and is
charged 7% of the cost of what it inspects (the study's figure). A `World` says which of the two kinds a search may
use, which entries are arms, and the cost cap.

Admission (`World.admit`, the stand-in for a compile: free, with a named refusal): a measured selector over an arm
whose trials carry no measured score (`unscored_arm`); agreement of fewer than three candidates
(`consensus_needs_three`); more than three attempts on a path (`too_many_attempts`); a selector kind the world does
not allow (`selector_not_allowed`); an expected cost per task on the search tasks above the cap (`over_cost_cap`: the
analogue of a program's call bound, known before it runs).

Evaluation: `exact` gives a task's pass probability and expected cost (unit = task); `sampled` draws one outcome of
one trial (unit = (task, trial number)), which is what a paid evaluation sees.

Depends on: `tb_study/simulator.py` and its `coded/` data, read only; `search.Obs`. State: a per-World cache
of each candidate's outcome per task.
"""
from __future__ import annotations

import hashlib
import importlib
import random
import sys
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

from experiments.harness_evolution.paths import study
from experiments.harness_evolution.search import Obs

if TYPE_CHECKING:
    import simulator as sim

STUDY = study()


@cache
def simulator() -> Any:
    """Load the study-owned simulator only when a real board operation needs it."""
    study_path = str(STUDY)
    if study_path in sys.path:
        sys.path.remove(study_path)
    sys.path.insert(0, study_path)  # import in place; never copy the study module
    return importlib.import_module("simulator")

FUSION, OPUS, CARBON, ASTRA62 = "9ab09ca7", "24f711aa", "11495d14", "2ee86a5a"
# The study's pool without the leader's product: entries this project could run as arms (no Fable model).
POOL = (OPUS, CARBON, "cf669033", ASTRA62, "ecdbb97b", "aff443fe", "bc484c38", "15509703", "5492a962", "968da0aa",
        "c861c9b2")
SCORED = (OPUS, ASTRA62, CARBON)      # arms whose trials carry mechanical scores and artifact similarities
REVIEW_FRAC = 0.07
LEADER_COST = 6.02
THRESHOLDS = (0.4, 0.5, 0.6)


def load_board(with_leader: bool = False) -> sim.Board:
    return simulator().Board.load("+".join([OPUS, ASTRA62, CARBON] + ([FUSION] if with_leader else [])))


def key(genome) -> str:
    return hashlib.sha256(repr(genome).encode()).hexdigest()[:16]


def leaves(genome) -> list[str]:
    if genome[0] == "arm":
        return [genome[1]]
    if genome[0] == "best":
        return [row for child in genome[2] for row in leaves(child)]
    if genome[0] == "casc":
        return leaves(genome[2]) + leaves(genome[3])
    return [row for _, child in genome[1] for row in leaves(child)]


def build(genome, board: sim.Board):
    """The simulator policy a genome denotes."""
    sim = simulator()
    kind = genome[0]
    if kind == "arm":
        return sim.Arm(genome[1])
    if kind == "best":
        selector = {"mech": sim.Mechanical(), "cons": sim.Consensus()}.get(genome[1][0]) or sim.Symmetric(genome[1][1])
        frac = REVIEW_FRAC if genome[1][0] == "acc" else 0.0
        return sim.BestOf(tuple(build(g, board) for g in genome[2]), selector, judge_frac=frac)
    if kind == "casc":
        measured = genome[1][0] == "mech"
        detector = sim.DetMechanical(genome[1][1]) if measured else sim.DetSymmetric(genome[1][1])
        return sim.Cascade(build(genome[2], board), build(genome[3], board), detector,
                           judge_frac=0.0 if measured else REVIEW_FRAC)
    branch = {category: build(g, board) for category, g in genome[1]}
    return sim.Route(tuple((task, branch[board.category[task]]) for task in board.tasks), "category")


@dataclass
class World:
    """What a search may use. `selectors` is "measured" or a stated accuracy (a float)."""
    board: sim.Board
    search_tasks: tuple[str, ...]
    selectors: object = "measured"
    pool: tuple[str, ...] = POOL
    scored: tuple[str, ...] = SCORED
    cost_cap: float = 30.0      # USD per task: the study's frontier limit; the leader's cost is 6.02
    routes: bool = True
    cache: dict = field(default_factory=dict)

    # ---- a candidate's outcome on a task: (pass probability, mean cost of a passing run, of a failing run)
    def outcome(self, genome, task: str) -> tuple[float, float, float]:
        if genome[0] == "route":                         # a router's outcome on a task is its branch's
            return self.outcome(dict(genome[1])[self.board.category[task.split("#")[0]]], task)
        k = (genome, task)
        if k not in self.cache:
            atoms = build(genome, self.board).atoms(self.board, task)
            p = sum(a.p for a in atoms if a.ok)
            passing = sum(a.p * a.cost for a in atoms if a.ok) / p if p > 0 else 0.0
            failing = sum(a.p * a.cost for a in atoms if not a.ok) / (1 - p) if p < 1 else 0.0
            self.cache[k] = (p, passing, failing)
        return self.cache[k]

    def exact(self, genome, task: str) -> Obs:
        p, passing, failing = self.outcome(genome, task)
        return Obs(p, p * passing + (1 - p) * failing)

    def sampled(self, genome, unit: tuple[str, int]) -> Obs:
        """One drawn trial. ponytail: the cost is the mean cost of runs with the drawn outcome, not a drawn run's;
        draw from the atoms if a study ever needs the cost's spread."""
        p, passing, failing = self.outcome(genome, unit[0])
        ok = random.Random(f"{key(genome)}|{unit}").random() < p
        return Obs(float(ok), passing if ok else failing)

    def truth(self, genome, tasks) -> tuple[float, float]:
        """Exact pass rate (percent) and cost per task of a candidate on a task set."""
        found = [self.exact(genome, task) for task in tasks]
        return 100 * sum(o.y for o in found) / len(found), sum(o.cost for o in found) / len(found)

    # ---- admission
    def admit(self, genome) -> str | None:
        return self._shape(genome, root=True) or (
            "over_cost_cap" if self.truth(genome, self.search_tasks)[1] > self.cost_cap else None)

    def _shape(self, genome, root: bool = False) -> str | None:
        kind = genome[0]
        if kind == "arm":
            return None
        if kind == "route":
            if not root or not self.routes:
                return "route_not_at_root"
            return next((code for _, g in genome[1] if (code := self._shape(g))), None)
        if len(leaves(genome)) > 3:
            return "too_many_attempts"
        measured = genome[1][0] in ("mech", "cons")
        if measured != (self.selectors == "measured"):
            return "selector_not_allowed"
        if measured and any(row not in self.scored for row in leaves(genome)):
            return "unscored_arm"
        if genome[1][0] == "cons" and len(genome[2]) < 3:
            return "consensus_needs_three"
        children = genome[2] if kind == "best" else genome[2:]
        return next((code for g in children if (code := self._shape(g))), None)

    # ---- proposals
    def _selector(self, rng: random.Random, size: int):
        if self.selectors != "measured":
            return ("acc", self.selectors)
        return ("cons",) if size >= 3 and rng.random() < 0.5 else ("mech",)

    def _detector(self, rng: random.Random):
        return ("mech", rng.choice(THRESHOLDS)) if self.selectors == "measured" else ("acc", self.selectors)

    def _arm(self, rng: random.Random):
        return ("arm", rng.choice(self.pool))

    def _edit(self, genome, rng: random.Random):
        """One structural edit of a policy without a router."""
        kind, move = genome[0], rng.random()
        if kind == "arm":
            if move < 0.4:
                return self._arm(rng)
            if move < 0.7:
                return ("best", self._selector(rng, 2), (genome, self._arm(rng)))
            pair = (genome, self._arm(rng)) if rng.random() < 0.5 else (self._arm(rng), genome)
            return ("casc", self._detector(rng), *pair)
        children = list(genome[2]) if kind == "best" else list(genome[2:])
        if move < 0.25:                                  # remove this stage: one of its children takes its place
            return rng.choice(children)
        if move < 0.4 and kind == "best" and len(children) == 2:      # one more candidate
            return ("best", self._selector(rng, 3), (*children, self._arm(rng)))
        if move < 0.55:                                  # another selector or detector, or the other order
            if kind == "best":
                return ("best", self._selector(rng, len(children)), tuple(children))
            return ("casc", self._detector(rng), *(children if rng.random() < 0.5 else reversed(children)))
        i = rng.randrange(len(children))                 # edit inside one child
        children[i] = self._edit(children[i], rng)
        return ("best", genome[1], tuple(children)) if kind == "best" else ("casc", genome[1], *children)

    def mutate(self, genome, rng: random.Random):
        categories = sorted(set(self.board.category.values()))
        if genome[0] != "route":
            if self.routes and rng.random() < 0.2:       # add a routing branch on the task's category
                chosen = rng.choice(categories)
                return ("route", tuple((c, self._edit(genome, rng) if c == chosen else genome) for c in categories))
            return self._edit(genome, rng)
        branches, move = dict(genome[1]), rng.random()
        if move < 0.15:                                  # remove the router: one branch for every task
            return rng.choice(list(branches.values()))
        a, b = rng.sample(categories, 2)
        branches[a] = branches[b] if move < 0.35 else self._edit(branches[a], rng)   # copy a branch, or edit one
        return ("route", tuple(sorted(branches.items())))

    def sample(self, rng: random.Random):
        """The control's proposal: a random arm followed by up to four edits, none of them selected."""
        genome = self._arm(rng)
        for _ in range(rng.randrange(5)):
            child = self.mutate(genome, rng)
            genome = child if self.admit(child) is None else genome
        return genome


def describe(genome, board: sim.Board) -> str:
    if genome[0] == "route":
        return "route{" + "; ".join(f"{c}: {describe(g, board)}" for c, g in genome[1]) + "}"
    return build(genome, board).name(board)
