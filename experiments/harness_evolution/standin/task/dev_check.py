"""Stand-in visible check: passes when work.json says the visible behaviour holds. Writes a CheckReport."""
import json, os
from pathlib import Path

state = Path("work.json")
visible = state.exists() and json.loads(state.read_text())["visible"]
report = {"passed": visible, "failing": [] if visible else ["test_visible"],
          "excerpt": "" if visible else "CHECK-FAILED test_visible: expected 3, got 2"}
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps(report))
