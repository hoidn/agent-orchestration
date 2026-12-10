"""Seed selection (docs/plans/2026-12-10-seed-selection-plan.md): the stages' cells on the frozen family, every run
scored by its package's hidden set. Nothing here spends without the plan's approval row for the stage.
"""

import shutil
from pathlib import Path

KIT = Path(__file__).resolve().parent
PROGRAMS, SEED_SET = KIT / "programs", KIT.parent / "seed_set"
H, L, S = "claude-haiku-5-5", "gpt-6-luna", "claude-sonnet-5-5"
EFFORT = "medium"
CALLS = {  # the plan's run table: provider calls at most per model; models are literals in each program
    "direct_haiku": {H: 1}, "direct_luna": {L: 1}, "plan_implement": {H: 2}, "check_repair": {H: 3},
    "review_fix": {H: 2, L: 1}, "retry": {H: 3}, "best_of_2": {H: 2, L: 1}, "test_first": {H: 3},
    "direct_sonnet": {S: 1}, "check_repair_luna": {L: 3},  # the reference arm and a Luna placement point
}
CANDIDATES = tuple(CALLS)[:8]  # the search arms (the plan's section 4)
BOUNDARIES = {"dev_check.py": SEED_SET / "programs", "reset_clone.py": SEED_SET / "programs",
              "wide_check.py": PROGRAMS, "ws.py": PROGRAMS}  # copied into each clone, excluded from its patch
WIDE = "wide-check.json"
if any("fable" in model.lower() for calls in CALLS.values() for model in calls):
    raise SystemExit("a program of the table names a Fable model")


def install_boundaries(clone, nodes):
    """Copy the four boundaries into `clone`, write `wide-check.json` naming `nodes`, and exclude all five from the
    clone's patch."""
    clone = Path(clone)
    for name, source in BOUNDARIES.items():
        shutil.copyfile(source / name, clone / name)
    (clone / WIDE).write_text(__import__("json").dumps({"nodes": list(nodes)}))
    with (clone / ".git" / "info" / "exclude").open("a") as exclude:
        exclude.write("".join(f"/{name}\n" for name in (*BOUNDARIES, WIDE)))
