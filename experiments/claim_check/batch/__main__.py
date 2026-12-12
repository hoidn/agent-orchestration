"""Run the standing count check on one batch and queue only a new discrepancy."""

import argparse
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from orchestrator._common.io_atomic import durable_atomic_write


HERE = Path(__file__).resolve().parent


def stage(work, args):
    for name in ("batch.orc", "commands.json", "post_batch.py"):
        shutil.copyfile(HERE / name, work / name)
    for name in ("inspect_claim.py", "consistency.py"):
        shutil.copyfile(HERE.parent / name, work / name)
    binding = dict(document=str(args.document.resolve()), anchor=args.anchor, claim=args.claim)
    try:
        shutil.copyfile(args.evidence, work / "evidence.json")
        doc = args.document.read_text(encoding="utf-8")
        (work / "document.md").write_text(doc, encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        binding["error"] = str(exc)
    (work / "binding.json").write_text(json.dumps(binding), encoding="utf-8")


def run_once(args):
    queue = args.queue.resolve()
    checkpoint = queue / "state.json"
    if checkpoint.resolve() in (args.document.resolve(), args.evidence.resolve()):
        raise ValueError("keep the queue separate from input files")
    work = Path(tempfile.mkdtemp(prefix="event-", dir=queue))
    stage(work, args)
    if checkpoint.exists():
        shutil.copyfile(checkpoint, work / "state.json")
    subprocess.run(
        [sys.executable, "-B", "-m", "orchestrator", "run", "batch.orc",
         "--entry-workflow", "batch::run", "--state-dir", "runs", "--quiet"],
        env={**os.environ, "PYTHONPATH": str(HERE.parents[2])}, cwd=work,
        stdout=sys.stderr, check=True,
    )
    result = json.loads((work / "observation.json").read_text(encoding="utf-8"))
    if result["action"] == "REVIEW":
        brief = work / "skill-brief.md"
        if brief.read_text(encoding="utf-8") != result["brief"] + "\n":
            raise ValueError("missing or changed review request")
        result["request"] = str(brief)
    # A failed prepare cannot suppress the next try. Old events remain audit material.
    if result["action"] != "INCOMPLETE":
        durable_atomic_write(checkpoint, (work / "state.json").read_bytes())
    return dict(result, event=str(work))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--document", required=True, type=Path)
    parser.add_argument("--anchor", required=True)
    parser.add_argument("--claim", required=True, choices=("left", "right", "both"))
    parser.add_argument("--queue", required=True, type=Path)
    args = parser.parse_args()
    args.queue.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (args.queue / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        result = run_once(args)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result.get("clearance") else 2


if __name__ == "__main__":
    raise SystemExit(main())
