"""Bound commands for batch.orc. Each batch has an isolated working directory."""

import json
import os
import sys
from pathlib import Path

from consistency import check_consistency


def observe():
    binding = json.loads(Path("binding.json").read_text(encoding="utf-8"))
    if binding.get("error"):
        result = {"action": "INCOMPLETE", "clearance": False, "reason": binding["error"]}
    else:
        result = check_consistency(
            "evidence.json", binding["document"], binding["anchor"], "state.json",
            binding["claim"], document_text=Path("document.md").read_text(encoding="utf-8"),
        )
    Path("observation.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return dict(action=result["action"], detail=result.get("brief", result.get("reason", "")))


def prepare(brief):
    if not brief.strip():
        raise ValueError("cannot issue a review without evidence")
    Path("skill-brief.md").write_text(brief + "\n", encoding="utf-8")
    return dict(action="REVIEW", detail="skill-brief.md")


if __name__ == "__main__":
    if sys.argv[1:] == ["observe"]:
        output = observe()
    elif len(sys.argv) == 3 and sys.argv[1] == "prepare":
        output = prepare(sys.argv[2])
    else:
        raise SystemExit("unrecognized batch operation")
    Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps(output), encoding="utf-8")
