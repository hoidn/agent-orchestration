"""Run abstract_loop.orc from this directory: python3 run.py [extra orchestrator run args, e.g. --dry-run].

Puts the local Pi launcher (bin/pi) first on PATH and the agent-orchestration checkout on PYTHONPATH;
providers.json, commands.json and inputs.json beside the source are picked up by the orchestrator.
"""
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ORC_REPO = HERE.parents[2]

env = dict(os.environ)
env["PATH"] = f"{HERE / 'bin'}:{env['PATH']}"
env["PYTHONPATH"] = f"{ORC_REPO}:{env['PYTHONPATH']}" if env.get("PYTHONPATH") else str(ORC_REPO)
if "--dry-run" not in sys.argv and "--help" not in sys.argv:
    for name in ("manuscript.pdf", "ABSTRACT-STYLE-GUIDE.md", "PROSE-EDITING.md",
                 "prompts/scientific-writing-agent.md", "TERMS.md"):
        if not (HERE / "manuscript" / name).is_file():
            sys.exit(f"Missing manuscript/{name}. See the example README for live setup.")
cmd = [sys.executable, "-m", "orchestrator", "run", "abstract_loop.orc", *sys.argv[1:]]
sys.exit(subprocess.run(cmd, cwd=HERE, env=env).returncode)
