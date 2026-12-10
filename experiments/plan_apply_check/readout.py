"""Measure-free readout of L1: per job, accepted or not, drafts, refusal codes, calls, tokens, priced cost, wall time.

    python readout.py RECORDS_ROOT LAUNCH_LEDGER

RECORDS_ROOT holds the j<n> directories run_l1.sh moved there; LAUNCH_LEDGER is the launches directory the claude
wrapper counted in. Priced cost and tokens are the planning run's own `orchestrator report` figures. A job whose
usage names a model other than claude-haiku-5-5 is marked FAIL-MODEL.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

MODEL = "claude-haiku-5-5"
CODE = re.compile(r"\[([a-z_]+)\]")


def report(work: Path, run_id: str) -> dict:
    done = subprocess.run([sys.executable, "-m", "orchestrator", "report", "--runs-root",
                           str(work / ".orchestrate" / "runs"), "--run-id", run_id, "--format", "json"],
                          cwd=work, capture_output=True, text=True, check=True)
    return json.loads(done.stdout)["run"]


def job_row(directory: Path, launches: list[dict]) -> dict:
    session = json.loads((directory / "session.json").read_text())
    stdout = (directory / "plan.stdout").read_text()
    stderr = (directory / "plan.stderr").read_text()
    run_id = re.search(r"^run\s+(\S+)", stderr, re.M).group(1)
    run = report(directory / "work", run_id)
    outputs = run.get("workflow_outputs") or {}
    usage = run["usage"]
    served = usage["models"]["served"]
    return {
        "job": int(session["job"]), "exit": int(session["exit"]), "accepted": session["exit"] == "0",
        "drafts": outputs.get("drafts"), "run_status": run["status"], "run_error": (run.get("error") or {}).get("code")
        if isinstance(run.get("error"), dict) else run.get("error"),
        "refusal_codes": [CODE.search(r).group(1) if CODE.search(r) else "?" for r in outputs.get("refusals", [])],
        "calls": sum(1 for launch in launches if launch.get("job") == session["job"]),
        "tokens": usage["tokens"], "cost_usd": usage["cost_usd"], "usage_partial": usage["partial"],
        "models_served": served, "model_ok": all(model == MODEL for model in served),
        "wall_sec": int(session["wall_sec"]), "usage_limit": "usage limit" in (stdout + stderr).lower(),
    }


def launch_rows(ledger: Path) -> list[dict]:
    rows = []
    for launch in sorted(ledger.glob("launch-*")):
        meta = dict(line.split("=", 1) for line in (launch / "meta").read_text().splitlines() if "=" in line)
        rows.append(meta)
    return rows


def main(records: Path, ledger: Path) -> int:
    launches = launch_rows(ledger)
    rows = [job_row(directory, launches) for directory in sorted(records.glob("j*"), key=lambda p: int(p.name[1:]))]
    for row in rows:
        flag = "" if row["model_ok"] else "  FAIL-MODEL"
        print(json.dumps(row) + flag)
    cost = sum(row["cost_usd"] or 0 for row in rows)
    accepted = sum(row["accepted"] for row in rows)
    print(json.dumps({"jobs": len(rows), "accepted": accepted, "calls": len(launches), "cost_usd": round(cost, 4),
                      "pass_rule": "at least 6 of 8 accepted", "passed": accepted >= 6 and len(rows) == 8}))
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2])))
