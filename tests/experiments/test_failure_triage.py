import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from experiments.failure_triage.triage import failed_nodes, selectors_from
from tests.agent_session_shims import closed_path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "experiments/failure_triage"
NODE = "tests/test_mask.py::test_write[two words]"
SUMMARY = f"====== short test summary info ======\nFAILED {NODE}\n1 failed in 0.05s\n"


@pytest.mark.parametrize("summary", [
    SUMMARY.replace("1 failed", "2 failed"),
    SUMMARY.replace(NODE, "../tests/test_x.py::test_y"),
    SUMMARY.replace("1 failed", "1 failed, 1 error"),
    SUMMARY.replace(f"FAILED {NODE}", f"FAILED {NODE}\nFAILED {NODE}"),
])
def test_rejects_incomplete_failure_summaries(summary):
    with pytest.raises(ValueError):
        selectors_from(summary)


@pytest.mark.parametrize("changes", [
    {"when": "teardown", "outcome": "failed"},
    {"when": "call", "outcome": "skipped"},
    {"when": "call", "xfail": True},
    {"when": "call", "nodeid": NODE + "other"},
])
def test_infrastructure_and_skips_are_never_passes(changes):
    reports = [dict(when=when, nodeid=NODE, outcome="passed", xfail=False)
               for when in ("setup", "call", "teardown")]
    next(row for row in reports if row["when"] == changes["when"]).update(changes)
    with pytest.raises(ValueError):
        failed_nodes(reports, [NODE])


def test_public_run_replays_mask_and_compares_reference(tmp_path):
    repo = tmp_path / "repo"
    (repo / "tests").mkdir(parents=True)
    (repo / "tests/test_mask.py").write_text(
        "import pytest\n"
        "@pytest.mark.parametrize('label', ['two words'])\n"
        "def test_write(tmp_path, label):\n"
        "    path = tmp_path / label\n"
        "    path.touch()\n"
        "    assert path.stat().st_mode & 0o040\n"
    )
    for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t",
                                                "commit", "-qm", "fixture"]):
        subprocess.run(["git", *args], cwd=repo, check=True)
    baseline = tmp_path / "baseline"
    subprocess.run(["git", "clone", "-q", str(repo), str(baseline)], check=True)
    source = tmp_path / "original.log"
    source.write_text(SUMMARY)
    stage = tmp_path / "job"
    shutil.copytree(SOURCE, stage, ignore=shutil.ignore_patterns("__pycache__"))
    output = tmp_path / "evidence"
    inputs = dict(candidate=str(repo), base=str(baseline), log=str(source),
                  mask="0077", workers=1, output=str(output))
    (stage / "inputs.json").write_text(json.dumps(inputs))
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    env = dict(os.environ, PATH=closed_path(bin_dir), PYTHONDONTWRITEBYTECODE="1",
               PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTHONPATH=str(ROOT))
    run = subprocess.run([sys.executable, "-m", "orchestrator", "run", "--no-chat", "triage.orc"],
                         cwd=stage, env=env, capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stdout + run.stderr
    receipt = json.loads(next(output.glob("receipt-*.json")).read_text())
    case, = receipt["cases"]
    assert receipt["batch"]["selectors"] == [NODE]
    assert Path(receipt["batch"]["source"]).read_bytes() == source.read_bytes()
    assert case["ordinary"]["failed"] == []
    assert case["original"]["failed"] == case["baseline"]["failed"] == [NODE]
    assert receipt["grouped"]["report"] == ""
    phases = Path(case["original"]["report"]).with_name("phases.json")
    assert [r["outcome"] for r in json.loads(phases.read_text())["reports"]] == ["passed", "failed", "passed"]
