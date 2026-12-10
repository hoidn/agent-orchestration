"""Where the kit's code, its untracked records and the public data it reads are.

`KIT` and `REPO` are this checkout's. Records, readouts and downloaded data are never tracked: they live under the
work root, by default `.tmp/pitch-2026-12-09/harness-evolution/` of the MAIN checkout (also when this module runs
from a worktree), or wherever `HEVO_WORK` says. The harness study's simulator and its coded public trials are read
from `HEVO_STUDY`, by default `tb_study/` beside the work root.
"""
import os
from pathlib import Path

from experiments.compare.repos import main_checkout

KIT = Path(__file__).resolve().parent
REPO = KIT.parents[1]
SEEDS = KIT / "seeds"


def work() -> Path:
    return Path(os.environ.get("HEVO_WORK") or main_checkout(REPO) / ".tmp" / "pitch-2026-12-09" / "harness-evolution")


def results() -> Path:
    return work() / "results"


def study() -> Path:
    return Path(os.environ.get("HEVO_STUDY") or work().parent / "tb_study")
