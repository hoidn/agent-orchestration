"""Public CLI checks for automatic post-batch consistency routing."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from orchestrator.host_input import pending
from tests.agent_session_shims import closed_path
from tests.workflow_evaluated_host_input_helpers import snapshot


ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "experiments" / "claim_check" / "batch"
DETAIL = 'Claim "all paired cases" conflicts with case-a.\nCheck the scoped assertion.'


def _workspace(root: Path, action: str) -> Path:
    workspace = root / "workspace"
    workspace.mkdir()
    for name in ("batch.orc", "commands.json"):
        shutil.copy2(EXAMPLE / name, workspace / name)
    (workspace / "inspect_claim.py").write_text(f"DETAIL = {DETAIL!r}\n", encoding="utf-8")
    (workspace / "consistency.py").write_text(f"ACTION = {action!r}\n", encoding="utf-8")
    (workspace / "post_batch.py").write_text(
        "import json, os, sys\n"
        "from pathlib import Path\n"
        "from inspect_claim import DETAIL\n"
        "from consistency import ACTION\n"
        "with Path('dispatches.jsonl').open('a', encoding='utf-8') as log:\n"
        "    log.write(json.dumps(sys.argv[1:]) + '\\n')\n"
        "if sys.argv[1:] == ['observe']:\n"
        "    result = {'action': ACTION, 'detail': DETAIL}\n"
        "elif sys.argv[1:] == ['prepare', DETAIL] and ACTION == 'REVIEW':\n"
        "    Path('skill-brief.md').write_text(DETAIL, encoding='utf-8')\n"
        "    result = {'action': 'REVIEW', 'detail': 'Prepared: ' + DETAIL}\n"
        "else:\n"
        "    raise SystemExit('unexpected operation or arguments')\n"
        "Path(os.environ['ORCHESTRATOR_OUTPUT_BUNDLE_PATH']).write_text(json.dumps(result))\n",
        encoding="utf-8",
    )
    return workspace


def _cli(workspace: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", "-m", "orchestrator", *arguments],
        cwd=workspace,
        env={**os.environ, "PYTHONPATH": os.pathsep.join((str(workspace), str(ROOT))),
             "PATH": closed_path()},
        capture_output=True, text=True, check=False, timeout=30,
    )


@pytest.mark.parametrize("action", ["QUIET", "REVIEW", "PENDING", "CLOSED", "INCOMPLETE"])
def test_batch_prepares_only_new_review_and_replays_without_dispatch(tmp_path, action):
    workspace = _workspace(tmp_path, action)
    started = _cli(
        workspace, "run", str(workspace / "batch.orc"),
        "--source-root", str(workspace), "--entry-workflow", "batch::run",
        "--state-dir", str(workspace / "runs"), "--quiet",
    )
    assert started.returncode == 0, started.stderr
    run_root, = (workspace / "runs").iterdir()
    assert pending(run_root) is None
    expected_detail = "Prepared: " + DETAIL if action == "REVIEW" else DETAIL
    assert snapshot(run_root).terminal.data["value"] == {"action": action, "detail": expected_detail}
    expected_dispatches = [["observe"]]
    brief = workspace / "skill-brief.md"
    if action == "REVIEW":
        expected_dispatches.append(["prepare", DETAIL])
        assert brief.read_text(encoding="utf-8") == DETAIL
    else:
        assert not brief.exists()
    memo = (run_root / "memo.jsonl").read_bytes()

    for _ in range(2):
        resumed = _cli(workspace, "resume", run_root.name, "--state-dir", str(run_root.parent))
        assert resumed.returncode == 0, resumed.stderr
        assert (run_root / "memo.jsonl").read_bytes() == memo
        dispatches = [json.loads(line) for line in (workspace / "dispatches.jsonl").read_text().splitlines()]
        assert dispatches == expected_dispatches
