"""Check the test examples in one committed capability matrix, offline."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from .discovery import _git


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def stage(revision, output):
    commit = (
        _git(ROOT, "rev-parse", "--verify", "--end-of-options", f"{revision}^{{commit}}").decode().strip()
    )
    work = Path(tempfile.mkdtemp(prefix="matrix-", dir=output)).resolve()
    shutil.copyfile(HERE / "references.py", work / "respond.py")
    binding = {"repo": str(ROOT), "revision": commit}
    (work / "binding.json").write_text(json.dumps(binding), encoding="utf-8")
    return work


def run_orc(work):
    shutil.copyfile(HERE / "discovery.orc", work / "discovery.orc")
    manifest = json.loads((HERE / "discovery_commands.json").read_bytes())
    manifest["shared_closure"] = ["respond.py"]
    (work / "commands.json").write_text(json.dumps(manifest), encoding="utf-8")
    subprocess.run(
        [
            sys.executable,
            "-B",
            "-m",
            "orchestrator",
            "run",
            "discovery.orc",
            "--entry-workflow",
            "discovery::run",
            "--state-dir",
            "runs",
            "--quiet",
            "--no-chat",
        ],
        check=True,
        cwd=work,
        stdout=sys.stderr,
        env={**os.environ, "PYTHONPATH": str(ROOT)},
    )


def run_script(work):
    def call(operation):
        result = subprocess.check_output([sys.executable, "respond.py", operation], cwd=work)
        return json.loads(result)["action"]

    action = call("reconcile")
    if action == "REVIEW":
        action = call("follow")
    print(json.dumps({"action": action}), file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("revision", nargs="?", default="HEAD")
    parser.add_argument("--out", type=Path, help="existing directory for a new private event")
    parser.add_argument("--orc", action="store_true", help="run the same check through discovery.orc")
    args = parser.parse_args()
    work = stage(args.revision, args.out)
    print(work, flush=True)
    if args.orc:
        run_orc(work)
    else:
        run_script(work)


if __name__ == "__main__":
    main()
