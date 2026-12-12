"""Workflow commands for a single, private shadow event."""

import json
import os
from pathlib import Path
import subprocess
import sys

from followup import decide


def follow(packet, decision):
    draft = decision["draft"]
    Path("request.md").write_text(draft + "\n", encoding="utf-8")
    worker = Path("reviewer.txt")
    if worker.exists():
        request = {"role": "reviewer", "prompt": draft, "packet": packet}
        review = subprocess.run(
            [worker.read_text(encoding="utf-8")], input=json.dumps(request), text=True,
            stdout=subprocess.PIPE, check=True,
        ).stdout.strip()
        if not review:
            raise ValueError("reviewer returned no report")
        Path("review.md").write_text(review + "\n", encoding="utf-8")


def main(command):
    packet = json.loads(Path("packet.json").read_bytes())
    if command == "reconcile" and Path("cited.json").exists():
        packet["sources"] = json.loads(Path("cited.json").read_bytes())
    result = Path("decision.json")
    if command == "reconcile":
        answer = json.loads(Path("answer.json").read_bytes())
        decision = decide(packet["open"], packet, answer)
        result.write_text(json.dumps(decision), encoding="utf-8")
    elif command == "follow":
        decision = json.loads(result.read_bytes())
        follow(packet, decision)
    else:
        raise ValueError(command)
    output = Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"])
    output.write_text(json.dumps({"action": decision["action"]}), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1])
