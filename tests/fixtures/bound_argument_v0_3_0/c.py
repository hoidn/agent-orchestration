import os, sys
from pathlib import Path
with open("log.txt", "a", encoding="utf-8") as log:
    log.write(sys.argv[1] + "\n")
if sys.argv[1] == "gate" and not Path("ok").exists():
    sys.exit("gate: no ok file")
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(sys.argv[2], encoding="utf-8")
