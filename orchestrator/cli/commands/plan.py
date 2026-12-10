"""`orchestrator plan "<job>"` and `orchestrator apply <dir> --approve <digest>` (design agent_plan_and_apply).

`plan` runs the packaged planner workflow as an ordinary run, then checks the last draft itself against manifests it
rewrites from the bindings it read before the planner started; only that check prints an `apply` line. `apply`
recompiles the plan directory and runs it only when its plan digest (job, program, bindings) equals the approved one.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import secrets
import shlex
import shutil
import sys
import tempfile
from argparse import Namespace
from datetime import datetime, timezone
from pathlib import Path

from orchestrator import planning

PLANNER = Path(planning.__file__).resolve().parent / "planning_assets" / "planner.orc"
REFERENCE = PLANNER.with_name("reference.md")
DECLINED = 3


def _run_args(args: Namespace, workflow: Path, entry: str, providers: Path, commands: Path,
              inputs: dict[str, str]) -> Namespace:
    """The parsed arguments of `orchestrator run` for one workflow with both manifests explicit."""
    from orchestrator.cli.main import create_parser
    argv = ["run", str(workflow), "--entry-workflow", entry, "--provider-externs-file", str(providers),
            "--command-boundaries-file", str(commands)]
    for name, value in inputs.items():
        argv += ["--input", f"{name}={value}"]
    run_args = create_parser().parse_args(argv)
    for name in ("max_cost_usd", "quiet", "chat", "terminal_lines"):
        setattr(run_args, name, getattr(args, name, None))
    return run_args


def _shown(path: Path) -> str:
    try:
        text = shlex.quote(os.path.relpath(path, Path.cwd())) if path.is_relative_to(Path.cwd()) else str(path)
    except ValueError:
        text = shlex.quote(str(path))
    return planning.escaped(text)


def _new_plan_dir(args: Namespace) -> Path:
    """A new plan directory, or `--out DIR`: empty, absent, or a plan directory of this command (it has plan.json),
    so a person's own manifests are never overwritten."""
    if args.out:
        plan_dir = Path(args.out).resolve()
        if plan_dir.exists() and not plan_dir.is_dir():
            raise planning.PlanBindingsError("plan_dir_not_a_plan", f"{plan_dir} is not a directory")
        if plan_dir.is_dir() and any(plan_dir.iterdir()) and not (plan_dir / "plan.json").is_file():
            raise planning.PlanBindingsError("plan_dir_not_a_plan", f"{plan_dir} is not empty and holds no plan.json")
    else:
        plan_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + secrets.token_hex(3)
        plan_dir = Path.cwd() / ".orchestrate" / "plans" / plan_id
    try:
        plan_dir.mkdir(mode=0o700, parents=True, exist_ok=bool(args.out))
    except OSError as exc:
        raise planning.PlanBindingsError("plan_dir_not_a_plan", f"{plan_dir} cannot be created: {exc}") from exc
    return plan_dir


def _write_planner_manifests(bindings: planning.Bindings, plan_dir: Path) -> tuple[Path, Path]:
    providers, commands = plan_dir / "planner.providers.json", plan_dir / "planner.commands.json"
    providers.write_text(json.dumps({"providers.planner": bindings.planner["template"]}, indent=2) + "\n")
    check = ["python", "-P", "-m", "orchestrator.planning", "check", planning.PLAN_DIR_FLAG + str(plan_dir)]
    commands.write_text(json.dumps({"plan-check": {"stable_command": check, "closure": []}}, indent=2) + "\n")
    return providers, commands


def _print_refusals(refusals, stream) -> None:
    for number, report in enumerate(refusals, start=1):
        first, *rest = [planning.escaped(line) for line in str(report).splitlines()] or [""]
        print(f"draft {number} refused  {first}", file=stream)
        for line in rest:
            print(f"                 {line}", file=stream)


def _print_plan(plan_dir: Path, job: str, result: planning.CheckResult, bindings: planning.Bindings) -> None:
    digest = planning.plan_digest(job, result.program_digest, bindings.digest)
    print(f"plan     {_shown(plan_dir / 'plan.orc')}")
    print(f"job      {planning.escaped(job)}")
    for line in planning.card_lines(result.closed_program, bindings):
        print(f"  {line}")
    print(f"digest   {digest}  (the job above, the program and the bindings file)")
    print("to run this plan:")
    print(f"orchestrator apply {_shown(plan_dir)} --approve {digest}")


def plan_workflow(args: Namespace) -> int:
    """Draft, check and repair a plan for one job; exit 0 with an `apply` line, 1 without a plan, 2 before planning,
    3 when the planner declines the job (its reason and what is missing printed, no plan written)."""
    if not args.job.strip():
        print("[plan_job_empty] the job is empty: state it in one sentence", file=sys.stderr)
        return 2
    try:
        bindings = planning.load_bindings(args.bindings or "plan-bindings.json")
        plan_dir = _new_plan_dir(args)
    except planning.PlanBindingsError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    planning.write_manifests(bindings, plan_dir)
    bindings_path = Path(args.bindings or "plan-bindings.json").resolve()
    plan_json = {"schema": planning.PLAN_SCHEMA, "job": args.job, "bindings": str(bindings_path),
                 "bindings_sha256": bindings.digest}
    (plan_dir / "plan.json").write_text(json.dumps(plan_json, indent=2) + "\n", encoding="utf-8")
    providers, commands = _write_planner_manifests(bindings, plan_dir)
    reference = planning.reference_text(REFERENCE.read_text(encoding="utf-8"), bindings)
    print(f"planning with {bindings.planner['template']} {bindings.planner['model']} {bindings.planner['effort']}, "
          "at most 5 drafts; the planner runs unconfined, with your permissions, and may read and write outside "
          "this directory", file=sys.stderr)
    from orchestrator.cli.commands.run import run_workflow
    with contextlib.redirect_stdout(io.StringIO()):  # the planning run's result line is the planner's own text
        outcome = run_workflow(_run_args(args, PLANNER, "planner::run", providers, commands, {
            "job": args.job, "reference": reference,
            "model": bindings.planner["model"], "effort": bindings.planner["effort"]})).workflow_outputs
    planned, declined = outcome.get("planned") is True, outcome.get("declined") is True
    _print_refusals(outcome.get("refusals", ()), sys.stdout if planned or declined else sys.stderr)
    if declined:
        (plan_dir / "plan.orc").unlink(missing_ok=True)
        print(f"declined  {planning.escaped(str(outcome.get('reason')))}")
        for item in outcome.get("missing", ()):
            print(f"missing   {planning.escaped(str(item))}")
        print(f"no plan to approve in {plan_dir}")
        return DECLINED
    if not planned:
        print(f"could not plan: no accepted draft in {plan_dir}", file=sys.stderr)
        return 1
    if _bindings_digest(bindings_path) != bindings.digest:
        print(f"[plan_bindings_changed] {bindings_path} changed while the planner ran; no plan to approve",
              file=sys.stderr)
        return 2
    (plan_dir / "plan.json").write_text(json.dumps(plan_json, indent=2) + "\n", encoding="utf-8")
    planning.write_manifests(bindings, plan_dir)
    result = planning.check_plan(plan_dir, bindings, allow_prompt_commands=True)
    if not result.accepted:
        print(f"could not plan: the last draft is refused: {planning.escaped(result.report)}", file=sys.stderr)
        return 1
    print(f"draft {outcome.get('drafts')} accepted")
    _print_plan(plan_dir, args.job, result, bindings)
    return 0


def _bindings_digest(path: Path) -> str | None:
    try:
        return planning.load_bindings(path).digest
    except planning.PlanBindingsError:
        return None


APPROVED_FILES = ("plan.orc", "providers.json", "commands.json", "plan.json")


def _approved_copy(plan_dir: Path) -> Path | None:
    """A fresh private directory under the plan directory holding the plan's files as read now, once.

    `apply` checks and runs this copy, so a write to the plan directory after the check does not reach the run. Its
    path stays recorded by the run for `resume`. None when one of the files cannot be read.
    """
    try:
        contents = {name: (plan_dir / name).read_bytes() for name in APPROVED_FILES}
    except OSError:
        return None
    (plan_dir / "approved").mkdir(mode=0o700, exist_ok=True)
    copy = Path(tempfile.mkdtemp(dir=plan_dir / "approved"))
    for name, data in contents.items():
        (copy / name).write_bytes(data)
    return copy


def _apply_refusal(copy: Path, args: Namespace) -> tuple[str | None, str]:
    """(why the approved copy may not run, or None; the recorded job)."""
    try:
        plan = planning.read_plan_json(copy)
        bindings = planning.load_bindings(plan["bindings"])
    except planning.PlanBindingsError as exc:
        return str(exc), ""
    if bindings.digest != plan["bindings_sha256"]:
        return f"[plan_not_approved] the bindings file {plan['bindings']} changed after the card", plan["job"]
    result = planning.check_plan(copy, bindings, allow_prompt_commands=args.allow_prompt_commands)
    if not result.accepted:
        return f"[plan_not_approved] the plan is refused: {result.report}", plan["job"]
    digest = planning.plan_digest(plan["job"], result.program_digest, bindings.digest)
    if args.approve != digest:
        return f"[plan_not_approved] approved {args.approve}, the plan is now {digest}", plan["job"]
    return None, plan["job"]


def apply_workflow(args: Namespace) -> int:
    """Run the plan in a plan directory when its plan digest equals `--approve`; exit 2 and no run otherwise."""
    plan_dir = Path(args.plan_dir).resolve()
    if not (plan_dir / "plan.json").is_file():
        print(f"[plan_dir_not_a_plan] {plan_dir} has no plan.json", file=sys.stderr)
        return 2
    copy = _approved_copy(plan_dir)
    if copy is None:
        print(f"[plan_dir_not_a_plan] {plan_dir} lacks one of {', '.join(APPROVED_FILES)}", file=sys.stderr)
        return 2
    refusal, job = _apply_refusal(copy, args)
    if refusal:
        shutil.rmtree(copy)
        print(planning.escaped(refusal), file=sys.stderr)
        return 2
    from orchestrator.cli.commands.run import run_workflow
    return run_workflow(_run_args(args, copy / "plan.orc", planning.ENTRY, copy / "providers.json",
                                  copy / "commands.json", {"job": job})).exit_code
