"""The stand-in world of `experiments/harness_evolution`: each seed runs end to end through `python -m orchestrator run`
against the kit's scripted stand-in CLIs on a closed PATH (`world.prepare` installs them and uses `closed_path`), and a
mutant that cannot change a finished trial is planned as neutral. No provider CLI is reached."""
import pytest

from experiments.harness_evolution import census, operators
from experiments.harness_evolution.paths import SEEDS
from experiments.harness_evolution.world import default_world, prepare, run_trial
from experiments.mutants.operators import apply


@pytest.mark.parametrize("program", ["single", "plan_check_repair", "candidates_select"])
def test_seed_runs_to_the_end_on_stand_in_agents(tmp_path, program):
    done = run_trial(tmp_path / "t", (SEEDS / f"{program}.orc").read_text(), program, default_world(), "check03", 0)
    assert done["exit"] == 0 and done["calls"] >= 1 and done["cost_usd"] > 0


def test_trial_environment_names_only_the_stand_in_clis(tmp_path):
    _, env = prepare(tmp_path / "t", (SEEDS / "single.orc").read_text(), "single", default_world(), "check03", 0)
    assert env["PATH"].split(":")[0] == str(tmp_path / "t" / "bin") and not any("KEY" in name or "TOKEN" in name for name in env)


def test_a_changed_loop_bound_is_neutral_on_a_trial_whose_first_check_passed(tmp_path):
    """Trial 0 of check03 passes its first check under `plan_check_repair`: a larger repair bound cannot change it."""
    source = (SEEDS / "plan_check_repair.orc").read_text()
    root = tmp_path / "t"
    done = run_trial(root, source, "plan_check_repair", default_world(), "check03", 0)
    assert done["exit"] == 0 and done["calls"] == 2
    (run_root,) = (root / "ws" / ".orchestrate" / "runs").iterdir()
    run = {"run_root": run_root, "workspace": root / "ws", "path": root / "src" / "plan_check_repair.orc", "calls": 2}
    bound = next(m for m in operators.OPERATORS["rounds"](source) if m.params == "loop0=3")
    assert census.planned(run, apply(source, bound), source)["neutral"] is True
