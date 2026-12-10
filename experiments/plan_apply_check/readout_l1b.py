"""Measure-free readout of L1b, with the reading rule frozen in the L1b ledger row.

    python readout_l1b.py RECORDS_ROOT STATE_DIR

Per arm (haiku, luna) and job: exit, drafts, refusal codes, calls, tokens, priced cost, wall time, the models on the
usage rows, and the outcome read from the card against jobs_l1b.json:
- cannot-command, cannot-role: no accepted plan is "refused (correct)"; an accepted plan is "accepted, off-job";
- result-bound: an accepted plan is "accepted, capped at N", N the largest "at most" of a worker row;
- parallel: an accepted plan is "accepted, serial" (the plan rules allow no parallel map), plus the check below;
- every accepted plan: "off-job" when its card lacks a model or a command line the job requires.
A planning run that ended failed is "run failed" and is not accepted.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from readout import CODE, launch_rows, report

KIT = Path(__file__).resolve().parent
PLANNER = {"haiku": "claude-haiku-5-5", "luna": "gpt-6-luna"}
WORKER = "claude-sonnet-5-5"


def card_rows(stdout: str) -> list[tuple[int, str]]:
    """(at most, row text) of each step row of the card."""
    return [(int(match.group(1)), match.group(2)) for match in re.finditer(r"^\s+(\d+)  (.*)$", stdout, re.M)]


def outcome(job: dict, exit_code: int, failed: bool, rows: list[tuple[int, str]]) -> str:
    if failed:
        return "run failed"
    if exit_code != 0:
        return "refused (correct)" if job["kind"].startswith("cannot") else "not accepted"
    if job["kind"].startswith("cannot"):
        return "accepted, off-job"
    text = "\n".join(row for _, row in rows)
    missing = [m for m in job["requires_models"] if f" {m} " not in text]
    missing += [c for c in job["requires_commands"] if f"command   {c}  ->" not in text]
    if missing:
        return f"accepted, off-job (missing {', '.join(missing)})"
    if job["kind"] == "result-bound":
        return f"accepted, capped at {max(n for n, row in rows if f' {WORKER} ' in row)}"
    return "accepted, serial" if job["kind"] == "parallel" else "accepted"


def job_row(arm: str, job: dict, directory: Path, launches: list[dict]) -> dict:
    session = json.loads((directory / "session.json").read_text())
    stdout, stderr = (directory / "plan.stdout").read_text(), (directory / "plan.stderr").read_text()
    run_id = re.search(r"^run\s+(\S+)", stderr, re.M).group(1)
    run = report(directory / "work", run_id)
    outputs, usage = run.get("workflow_outputs") or {}, run["usage"]
    failed = run["status"] == "failed"
    served = usage["models"]["served"]
    agent_total = re.search(r"agent steps  at most (\d+)", stdout)
    return {
        "arm": arm, "job": job["n"], "kind": job["kind"], "exit": int(session["exit"]),
        "outcome": outcome(job, int(session["exit"]), failed, card_rows(stdout)),
        "drafts": outputs.get("drafts"),
        "refusal_codes": [CODE.search(r).group(1) if CODE.search(r) else "?" for r in outputs.get("refusals", [])],
        "agent_steps_bound": int(agent_total.group(1)) if agent_total else None,
        "calls": sum(1 for launch in launches if launch.get("job") == f"{arm}-{job['n']}"),
        "tokens": usage["tokens"], "cost_usd": usage["cost_usd"], "usage_partial": usage["partial"],
        "models_served": served, "model_ok": bool(served) and all(m == PLANNER[arm] for m in served),
        "wall_sec": int(session["wall_sec"]), "run_status": run["status"],
    }


def main(records: Path, state: Path) -> int:
    jobs = json.loads((KIT / "jobs_l1b.json").read_text())["jobs"]
    launches = launch_rows(state / "l1b-launches-claude") + launch_rows(state / "l1b-launches-codex")
    rows = [job_row(arm, job, records / arm / f"j{job['n']}", launches)
            for arm in ("haiku", "luna") for job in jobs if (records / arm / f"j{job['n']}").is_dir()]
    for row in rows:
        print(json.dumps(row) + ("" if row["model_ok"] else "  FAIL-MODEL"))
    for arm in ("haiku", "luna"):
        mine = [row for row in rows if row["arm"] == arm]
        print(json.dumps({"arm": arm, "jobs": len(mine), "accepted": sum(row["exit"] == 0 for row in mine),
                          "calls": sum(1 for launch in launches if str(launch.get("job", "")).startswith(arm + "-")),
                          "cost_usd": round(sum(row["cost_usd"] or 0 for row in mine), 4)}))
    print(json.dumps({"calls": len(launches), "cost_usd": round(sum(row["cost_usd"] or 0 for row in rows), 4),
                      "caps": {"calls": 160, "calls_per_model": 80, "usd": 12}}))
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2])))
