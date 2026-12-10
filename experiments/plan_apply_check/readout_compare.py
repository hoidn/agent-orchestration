"""Measure-free comparison of the four planners of L1b and L1c on the sixteen frozen jobs (jobs_l1b.json).

    python readout_compare.py L1B_RECORDS L1C_RECORDS STATE_DIR

For each planner and job: the outcome of the frozen reading rule (readout_l1b.outcome), the draft that was accepted,
calls, priced cost, wall time, and structural facts of the accepted plan read from its card and its closed program,
by the rules frozen in the L1c ledger row:
- agent_steps / calls_bound: the card's bound on agent steps, and on agent plus command steps;
- check_gates: some branch condition (`if`, `match`, a selected value) depends on a command step's result;
- cross_vendor_review: some agent step's prompt takes a value that depends on an agent step of the other CLI
  (claude against codex);
- loops, typed_exhaustion: the plan's `loop/recur` loops, and how many of them have an `:on-exhausted` value
  (a serial `list/map-effect` is not counted as a loop);
- parallel: always false, because the plan rules refuse a parallel map.
These are descriptions of what a person approving the plan would read; they are not a quality score.
"""
from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

from readout import CODE, launch_rows, report
from readout_l1b import card_rows, outcome

from orchestrator import planning
from orchestrator.contracts.closed_program.node_walk import _ast_nodes, _effect_value_children, _value_children

KIT = Path(__file__).resolve().parent
ARMS = (("haiku", "l1b", "claude-haiku-5-5"), ("luna", "l1b", "gpt-6-luna"),
        ("opus", "l1c", "claude-opus-5-5"), ("astra", "l1c", "gpt-6.2-astra"))


def _names(value: dict) -> set[str]:
    """Names a value reads directly, and the perform nodes it contains (as ids)."""
    found: set[str] = set()
    stack = [value]
    while stack:
        node = stack.pop()
        kind = node.get("k")
        if kind == "name":
            found.add(node["n"])
        elif kind == "perform":
            found.add(f"#perform:{id(node)}")
            stack.extend(_effect_value_children(node))
        elif kind in {"field", "record", "inject", "op", "list", "list_map", "path_join"}:
            stack.extend(_value_children(node))
        elif kind == "select":
            stack.extend([node["cond"], node["then"]["value"], node["else"]["value"]])
        elif kind == "call":
            stack.extend(node.get("args", []))
    return found


def _bindings(nodes: list[dict]) -> dict[str, set[str]]:
    """What each bound name reads: let values, loop parameters (their initial value and every `continue`), match
    binders (the matched value)."""
    reads: dict[str, set[str]] = {}
    continues: dict[str, set[str]] = {}
    for node in nodes:
        kind = node.get("k")
        if kind == "let":
            reads.setdefault(node["name"], set()).update(_names(node["value"]))
        elif kind == "loop":
            reads.setdefault(node["param"], set()).update(_names(node["init"]))
            continues[node["name"]] = {node["param"]}
        elif kind == "case":
            for arm in node["arms"]:
                if isinstance(arm.get("bind"), str):
                    reads.setdefault(arm["bind"], set()).update(_names(node["subject"]))
    for node in nodes:
        if node.get("k") == "continue" and node.get("loop") in continues:
            for param in continues[node["loop"]]:
                for argument in node["args"]:
                    reads.setdefault(param, set()).update(_names(argument))
    return reads


def _performs_read(names: set[str], reads: dict[str, set[str]]) -> set[str]:
    """The perform ids a set of names depends on, through the bindings."""
    seen, stack, performs = set(), list(names), set()
    while stack:
        name = stack.pop()
        if name in seen:
            continue
        seen.add(name)
        if name.startswith("#perform:"):
            performs.add(name)
        stack.extend(reads.get(name, ()))
    return performs


def program_facts(closed: dict) -> dict:
    bodies = [closed["body"]] + [d["body"] for d in closed.get("definitions", {}).values()]
    nodes = [node for body in bodies for node in _ast_nodes(body)]
    reads = _bindings(nodes)
    performs = {f"#perform:{id(node)}": node for node in nodes if node.get("k") == "perform"}
    commands = {key for key, node in performs.items() if node.get("class") == "command"}
    conditions = [node["cond"] for node in nodes if node.get("k") in {"if", "select"}]
    conditions += [node["subject"] for node in nodes if node.get("k") == "case"]
    gates = any(_performs_read(_names(cond), reads) & commands for cond in conditions)
    cli = {key: str(node.get("provider", "")).split("_", 1)[0] for key, node in performs.items()
           if node.get("class") == "provider"}
    cross = any(cli.get(source) not in (None, cli[key])
                for key in cli for source in _performs_read(
                    set().union(*[_names(child) for child in _effect_value_children(performs[key])] or [set()]), reads))
    loops = [node for node in nodes if node.get("k") == "loop" and node.get("code") is None]
    return {"check_gates": gates, "cross_vendor_review": cross, "loops": len(loops),
            "typed_exhaustion": sum(node.get("exhausted") is not None for node in loops), "parallel": False}


def compiled(plan_dir: Path, bindings: planning.Bindings) -> dict | None:
    with tempfile.TemporaryDirectory(dir="/tmp/claude-1000") as scratch:
        work = Path(scratch)
        for name in ("plan.orc", "providers.json", "commands.json"):
            shutil.copyfile(plan_dir / name, work / name)
        result = planning.check_plan(work, bindings)
    return result.closed_program if result.accepted else None


def row(arm: str, tranche: str, job: dict, directory: Path, launches: list[dict]) -> dict:
    session = json.loads((directory / "session.json").read_text())
    stdout, stderr = (directory / "plan.stdout").read_text(), (directory / "plan.stderr").read_text()
    run = report(directory / "work", re.search(r"^run\s+(\S+)", stderr, re.M).group(1))
    outputs, usage = run.get("workflow_outputs") or {}, run["usage"]
    rows = card_rows(stdout)
    agents = re.search(r"agent steps  at most (\d+)", stdout)
    commands = re.search(r"commands     at most (\d+)", stdout)
    entry = {"planner": arm, "job": job["n"], "kind": job["kind"],
             "outcome": outcome(job, int(session["exit"]), run["status"] == "failed", rows),
             "accepted_draft": outputs.get("drafts") if session["exit"] == "0" else None,
             "refusal_codes": [CODE.search(r).group(1) if CODE.search(r) else "?" for r in outputs.get("refusals", [])],
             "calls": sum(1 for launch in launches if launch.get("job") == f"{arm}-{job['n']}"),
             "cost_usd": usage["cost_usd"], "usage_partial": usage["partial"], "models_served": usage["models"]["served"],
             "wall_sec": int(session["wall_sec"])}
    if session["exit"] == "0":
        plan_dir = next((directory / "work" / ".orchestrate" / "plans").iterdir())
        bindings = planning.load_bindings(directory / "work" / "plan-bindings.json")
        closed = compiled(plan_dir, bindings)
        entry.update({"agent_steps": int(agents.group(1)), "calls_bound": int(agents.group(1)) + int(commands.group(1))})
        entry.update(program_facts(closed) if closed else {"recheck": "refused"})
    return entry


def main(l1b: Path, l1c: Path, state: Path) -> int:
    jobs = json.loads((KIT / "jobs_l1b.json").read_text())["jobs"]
    roots = {"l1b": l1b, "l1c": l1c}
    launches = {tranche: launch_rows(state / f"{tranche}-launches-claude") + launch_rows(state / f"{tranche}-launches-codex")
                for tranche in roots}
    for arm, tranche, _model in ARMS:
        for job in jobs:
            directory = roots[tranche] / arm / f"j{job['n']}"
            if directory.is_dir():
                print(json.dumps(row(arm, tranche, job, directory, launches[tranche])))
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])))
