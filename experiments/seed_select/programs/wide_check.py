"""wide-check command boundary: the task's visible check plus the existing tests the hidden set also checks.

Runs in the clone (the working directory). Reads `dev-check.json` (the package's visible check) and `wide-check.json`
(`{"nodes": [...]}`, written by the seed selection runner and excluded from the patch: existing-test nodes whose test
function is byte-identical in the base tree, so naming them reveals nothing hidden), appends those nodes to the
visible check's argv, and runs it through `dev_check.py`'s own check, which places and removes a check-withheld
package's test files. The extended config is placed over `dev-check.json` for the check and the file is restored
afterwards, in every case but a SIGKILL. Writes `dev_check.py`'s CheckReport to `$ORCHESTRATOR_OUTPUT_BUNDLE_PATH`.
"""

import json
import os
from pathlib import Path
import signal
import sys
import tempfile

import dev_check


def check(tree=Path("."), withheld=None) -> dict:
    config = json.loads((tree / "dev-check.json").read_text())
    nodes = json.loads((tree / "wide-check.json").read_text())["nodes"]
    config["argv"] = config["argv"] + [node for node in nodes if node not in config["argv"]]
    with tempfile.TemporaryDirectory(prefix="wide-check-") as box:
        (Path(box) / "dev-check.json").write_text(json.dumps(config))
        with dev_check.placed(tree, Path(box)):
            return dev_check.check(tree, withheld)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))  # unwinds `placed`, so the tree is restored
    Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps(check()))
