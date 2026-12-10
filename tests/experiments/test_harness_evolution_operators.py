"""Behaviour of `experiments/harness_evolution/operators.py` on the kit's seeds: every operator yields, mutants differ
from their source, add and remove round trips restore the program's digest, crossovers compile, and the closed model
table is enforced. Compiles go through `experiments.mutants.check.compiled`, which copies the seeds to its own temporary
directory (mode 0700) and removes it; nothing is run and no provider CLI is started.
"""
import pytest

from experiments.harness_evolution.operators import OPERATORS, block, candidate_block, crossover
from experiments.harness_evolution.paths import REPO, SEEDS
from experiments.mutants.check import compiled, read_source
from experiments.mutants.operators import Mutation, apply
from orchestrator.workflow_lisp.reader import read_sexpr_text

OUTSIDE_STYLE = REPO / "experiments" / "ft1" / "programs" / "direct.orc"
SOURCES = {name: read_source(SEEDS / f"{name}.orc") for name in ("single", "plan_check_repair", "candidates_select")}
ROUND_TRIPS = (("plan", "add", "remove"), ("plan", "remove", "add"), ("review", "add", "remove"),
               ("check_repair", "add", "remove"), ("candidates", "add", "drop"))


def _mutations(operator: str, program: str) -> list[Mutation]:
    return list(OPERATORS[operator](SOURCES[program]))


def _trip(program: str, operator: str, forward: str, back: str) -> str:
    """The seed after its first `forward` mutation and then the last `back` mutation of the result (for candidates:
    the drop of the slot just added)."""
    there = apply(SOURCES[program], next(m for m in _mutations(operator, program) if m.params.startswith(forward)))
    return apply(there, [m for m in OPERATORS[operator](there) if m.params.startswith(back)][-1])


TRIPS = [(program, *trip) for program in SOURCES for trip in ROUND_TRIPS
         if any(m.params.startswith(trip[1]) for m in _mutations(trip[0], program))]
PAIRS = [(a, b) for a in SOURCES for b in SOURCES if a != b]


@pytest.fixture(scope="module")
def built() -> tuple[dict, dict]:
    """One compile batch: outcome per label of each round trip and each crossover, and each seed's digest."""
    texts = {"/".join(trip): (trip[0], _trip(*trip)) for trip in TRIPS}
    texts |= {f"{a}/x/{b}": (a, apply(SOURCES[a], crossover(SOURCES[a], SOURCES[b]))) for a, b in PAIRS}
    drawn = [(program, Mutation("test", label, ((0, len(SOURCES[program]), text),)))
             for label, (program, text) in texts.items()]
    results, seeds = compiled(SEEDS, SOURCES, drawn)
    return {result["params"]: result["outcome"] for result in results}, seeds


@pytest.mark.parametrize("operator", OPERATORS)
def test_operator_yields_a_mutation_on_some_seed(operator):
    assert any(_mutations(operator, program) for program in SOURCES)


@pytest.mark.parametrize("operator", OPERATORS)
def test_every_mutation_changes_the_text(operator):
    assert all(apply(SOURCES[program], m) != SOURCES[program] for program in SOURCES
               for m in _mutations(operator, program))


def test_rounds_changes_the_loop_bound_of_a_seed_that_names_a_codex_model():
    assert {m.params for m in OPERATORS["rounds"](SOURCES["candidates_select"])} == {"loop0=2", "loop0=3", "loop0=4"}


@pytest.mark.parametrize("trip", TRIPS, ids="/".join)
def test_round_trip_restores_the_program_digest(built, trip):
    outcomes, seeds = built
    assert outcomes["/".join(trip)] == ("compiles", seeds[trip[0]])


def test_candidates_select_is_in_generated_form():
    text = SOURCES["candidates_select"]
    start, end, values, selector = candidate_block(text)
    assert (text[start:end].split()[0], len(values), text[start:end]) == ("(base", 2, block(values, selector))


@pytest.mark.parametrize("operator", [*OPERATORS, "crossover"])
def test_a_model_outside_the_table_raises(operator):
    outside = SOURCES["single"].replace("claude-haiku-5-5", "gpt-7-sol")
    with pytest.raises(ValueError):
        crossover(outside, SOURCES["single"]) if operator == "crossover" else list(OPERATORS[operator](outside))


@pytest.mark.parametrize("pair", PAIRS, ids="/x/".join)
def test_crossover_of_two_seeds_compiles(built, pair):
    outcomes, _ = built
    assert outcomes["/x/".join(pair)][0] == "compiles"


@pytest.mark.parametrize("operator", OPERATORS)
def test_operator_outside_the_stage_style_yields_readable_changes_or_nothing(operator):
    text = read_source(OUTSIDE_STYLE)
    mutants = [apply(text, m) for m in OPERATORS[operator](text)]
    assert all(mutant != text and read_sexpr_text(mutant, source_path="<mutant>") for mutant in mutants)


def test_crossover_outside_the_stage_style_is_none():
    assert crossover(read_source(OUTSIDE_STYLE), SOURCES["single"]) is None
