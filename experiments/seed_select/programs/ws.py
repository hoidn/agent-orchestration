"""ws command boundary: keep attempts apart in one clone.

  python ws.py save NAME      the tree's change against the compare seed (tracked and untracked files, ignored ones left out)
                              written to .git/ws/NAME.patch; the tree is not touched
  python ws.py restore NAME   the tree reset to the harness's "compare seed" commit (reset_clone.py's rule), then
                              .git/ws/NAME.patch applied

Runs in the clone (the working directory) and writes NAME, as JSON, to `$ORCHESTRATOR_OUTPUT_BUNDLE_PATH`. The
patches live under `.git`, so neither a reset nor `git clean` removes them and no patch includes them. A temporary
index is used for `save`, so the clone's own index is unchanged. Fails on any git error.
"""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def git(*args, env=None):
    return subprocess.run(["git", *args], check=True, capture_output=True, env=env).stdout


def patch_path(name):
    if not name.isidentifier():
        raise SystemExit(f"ws: a patch name is a plain identifier, not {name!r}")
    return Path(git("rev-parse", "--git-dir").decode().strip()) / "ws" / f"{name}.patch"


def compare_seed():
    seed = git("log", "-1", "--format=%H", "--grep=^compare seed$", "HEAD").decode().strip()
    if not seed:
        raise SystemExit("ws: no 'compare seed' commit")
    return seed


def save(name):
    path = patch_path(name)
    path.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="ws-index-") as box:
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(box) / "index")}
        git("read-tree", "HEAD", env=env)
        git("add", "-A", env=env)
        path.write_bytes(git("diff", "--cached", "--binary", compare_seed(), env=env))


def restore(name):
    path = patch_path(name)
    if not path.is_file():
        raise SystemExit(f"ws: no saved patch {path}")
    git("reset", "-q", "--hard", compare_seed())
    git("clean", "-q", "-fd")
    if path.stat().st_size:
        git("apply", "--binary", str(path))


if __name__ == "__main__":
    action, name = sys.argv[1:3]
    {"save": save, "restore": restore}[action](name)
    Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps(name))
