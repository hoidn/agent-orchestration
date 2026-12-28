"""The long-horizon seeds (`experiments/long_horizon_seed/`) against a scripted `claude` on a closed `PATH`.

Each scenario of `demo.py` is one run of a seed through the command line: it must end with the declared result,
committed steps and provider calls; a killed run, once resumed, must start no step it had committed; every step after
the setup must be given the guide path the setup reported; and no run may leave a socket directory outside its world
(the Agent Sessions seed must name one, so that the check has something to look at). The seeds are frozen: the last
test recomputes every entry of `seeds.json`.
"""

import json

import pytest

from experiments.long_horizon_seed import demo, freeze
from tests.source_edits import replace_exact
from tests.workflow_lisp_closed_program_helpers import for_240_pin

SCENARIOS = [(program, scenario) for program, scenarios in demo.PROGRAMS.items() for scenario in scenarios]


@pytest.fixture(scope="module", autouse=True)
def current_seed_graph(tmp_path_factory):
    """Verify the complete frozen kit before compiling disposable source copies."""
    record = json.loads(freeze.RECORD.read_text())
    files = {name: freeze.sha256(name) for name in freeze.FILES}
    sources = {name: freeze.sha256(f"{name}.orc") for name in freeze.SEEDS}
    assert record["files"] == files
    assert record["seeds"] == {
        name: {"source_sha256": digest, "target": "2.40", "program_digest": record["seeds"][name]["program_digest"]}
        for name, digest in sources.items()
    }
    graph = tmp_path_factory.mktemp("seeds")
    for name in (*files, *(f"{seed}.orc" for seed in sources)):
        data = (freeze.HERE / name).read_bytes()
        if name.endswith(".orc"):
            data = replace_exact(data.decode(), '(:target-dsl "2.40")', '(:target-dsl "2.41")').encode()
        (graph / name).write_bytes(data)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(demo, "HERE", graph)
        yield record


@pytest.fixture(scope="module")
def compiled_seeds(tmp_path_factory, current_seed_graph):
    root = tmp_path_factory.mktemp("seed-builds")
    return {name: (demo.build(root, name, "0"), demo.build(root, name, "1")) for name in freeze.SEEDS}


@pytest.mark.parametrize(("program", "scenario"), SCENARIOS, ids=lambda value: value)
def test_scenario_ends_as_declared(tmp_path, program, scenario):
    assert demo.run(tmp_path, program, scenario) == demo.expected(program, scenario)


@pytest.mark.parametrize("program", demo.PROGRAMS)
def test_digest_ignores_the_hash_seed_inputs_are_task_and_intent_and_each_step_has_its_own_last_label(
        program, current_seed_graph, compiled_seeds):
    first, second = compiled_seeds[program]
    labels = [key.split(" / ")[-1] for key in demo.site_classes(first)]
    assert (first.digest, [name for name, _ in first.tree["params"]], sorted(labels)) == (
        second.digest, ["task", "intent"], sorted(set(labels)))
    assert for_240_pin(first).digest == current_seed_graph["seeds"][program]["program_digest"]


def test_the_seeds_are_as_frozen(current_seed_graph, compiled_seeds):
    seeds = {}
    for name, (first, second) in compiled_seeds.items():
        assert first.digest == second.digest
        old = for_240_pin(first)
        seeds[name] = {"source_sha256": freeze.sha256(f"{name}.orc"), "target": old.tree["target"],
                       "program_digest": old.digest}
    assert {"seeds": seeds, "files": {name: freeze.sha256(name) for name in freeze.FILES}} == current_seed_graph
