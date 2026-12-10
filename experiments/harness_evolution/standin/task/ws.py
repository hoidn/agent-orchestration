"""Save the working tree under a name, or put a saved tree back (candidates that take turns in one repository).

ws.py save NAME | ws.py restore NAME | ws.py signal. A tree is every entry of the current directory except the
runtime's state (.orchestrate), the saved trees (.snap) and the two command scripts. The typed result of save and
restore is the saved tree's path. `signal` changes nothing and returns {"files": N}, the number of files in the tree:
a signal a harness can route on before any agent has run.
"""
import json, os, shutil, sys
from pathlib import Path

SKIP = {".orchestrate", ".snap", "ws.py", "dev_check.py"}


def entries(root: Path) -> list[Path]:
    return [entry for entry in root.iterdir() if entry.name not in SKIP]


def copy_tree(source: Path, target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    for entry in entries(source):
        (shutil.copytree if entry.is_dir() else shutil.copy2)(entry, target / entry.name)


op = sys.argv[1]
if op == "signal":
    files = sum(1 for entry in entries(Path(".")) for path in ([entry] if entry.is_file() else entry.rglob("*")) if path.is_file())
    Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps({"files": files}))
    sys.exit(0)
saved = Path(".snap") / sys.argv[2]
if op == "save":
    shutil.rmtree(saved, ignore_errors=True)
    copy_tree(Path("."), saved)
elif op == "restore":
    if not saved.is_dir():
        sys.exit(f"ws.py: no saved tree {saved}")
    for entry in entries(Path(".")):
        shutil.rmtree(entry) if entry.is_dir() else entry.unlink()
    copy_tree(saved, Path("."))
else:
    sys.exit(f"ws.py: unknown operation {op}")
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps(str(saved)))
