"""Plans: a workflow an agent drafts, the compiler checks and a person approves by digest.

Design: docs/design/agent_plan_and_apply.md. The person's bindings file is the only source of roles, models and
command lines; `write_manifests` turns it into the two manifests every compile of a plan reads explicitly. Checking a
plan compiles it and reads the closed program; it never runs a step of it.

Also the module entry of two command rows (`python -m orchestrator.planning ...`):
- `check --plan-dir=DIR INPUTS_JSON`: the planner workflow's check step; writes `plan.orc` from the draft's `source`,
  checks it and writes `{"accepted", "report"}` to ORCHESTRATOR_OUTPUT_BUNDLE_PATH. The directory is one
  `--plan-dir=` token because the runtime hashes every command token that names an existing workspace path as the
  command's closure, and this step writes into that directory.
- `exec -- ARGV...`: the wrapper of every plan command; runs ARGV and writes `{"passed", "exit_code", "tail"}`, so a
  failing command is a value the plan routes on.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from orchestrator.contracts.closed_program.node_walk import _ast_nodes
from orchestrator.workflow_lisp.build import FrontendBuildRequest
from orchestrator.workflow_lisp.closed.artifact import build_closed_program_bundle
from orchestrator.workflow_lisp.diagnostics import LispFrontendCompileError, LispFrontendDiagnostic

BINDINGS_SCHEMA = "orchestrator-plan-bindings.v1"
PLAN_SCHEMA = "orchestrator-plan.v1"
ENTRY = "plan::run"
EXEC_PREFIX = ("python", "-m", "orchestrator.planning", "exec", "--")
PLAN_DIR_FLAG = "--plan-dir="
TAIL_LINES = 20
REFERENCE_PLACEHOLDER = "(The tool writes this section"


class PlanBindingsError(ValueError):
    """A bindings file that cannot be used; `code` is the refusal code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"[{code}] {message}")
        self.code = code


@dataclass(frozen=True)
class Bindings:
    planner: Mapping[str, str]
    roles: Mapping[str, Mapping[str, str]]
    commands: Mapping[str, Mapping[str, Any]]
    max_agent_steps: int
    digest: str


@dataclass(frozen=True)
class CheckResult:
    accepted: bool
    report: str
    program_digest: str | None
    closed_program: Mapping[str, Any] | None


def _require(condition: bool, entry: str, problem: str) -> None:
    if not condition:
        raise PlanBindingsError("plan_bindings_invalid", f"{entry}: {problem}")


def _check_agent(entry: str, value: Any, *, with_use: bool) -> None:
    _require(isinstance(value, dict), entry, "must be an object")
    for key in ("template", "model", "effort") + (("use",) if with_use else ()):
        _require(isinstance(value.get(key), str) and value[key] != "", f"{entry}.{key}", "must be a non-empty string")


def _check_command(entry: str, value: Any) -> None:
    _require(isinstance(value, dict), entry, "must be an object")
    argv = value.get("argv")
    _require(isinstance(argv, list) and argv and all(isinstance(t, str) and t for t in argv),
             f"{entry}.argv", "must be a non-empty list of non-empty strings")
    _require(isinstance(value.get("use"), str), f"{entry}.use", "must be a string")


def load_bindings(path: Path | str) -> Bindings:
    """Read and type-check the person's bindings file; its sha256 is `digest`."""
    path = Path(path)
    if not path.is_file():
        raise PlanBindingsError("plan_bindings_missing", f"no bindings file at {path}")
    raw = path.read_bytes()
    try:
        document = json.loads(raw)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise PlanBindingsError("plan_bindings_invalid", f"{path}: not JSON: {exc}") from exc
    _require(isinstance(document, dict), str(path), "must be a JSON object")
    _require(document.get("schema") == BINDINGS_SCHEMA, "schema", f"must be {BINDINGS_SCHEMA!r}")
    _check_agent("planner", document.get("planner"), with_use=False)
    roles, commands = document.get("roles"), document.get("commands")
    _require(isinstance(roles, dict) and roles, "roles", "must be a non-empty object")
    _require(isinstance(commands, dict), "commands", "must be an object")
    for name, role in roles.items():
        _check_agent(f"roles.{name}", role, with_use=True)
    for name, command in commands.items():
        _check_command(f"commands.{name}", command)
    steps = document.get("max_agent_steps")
    _require(isinstance(steps, int) and not isinstance(steps, bool), "max_agent_steps", "must be an integer")
    return Bindings(planner=document["planner"], roles=roles, commands=commands, max_agent_steps=steps,
                    digest="sha256:" + hashlib.sha256(raw).hexdigest())


def _write_json(path: Path, document: Any) -> None:
    path.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_manifests(bindings: Bindings, plan_dir: Path | str) -> None:
    """Write the plan's `providers.json` and `commands.json` from the bindings, replacing whatever is there."""
    plan_dir = Path(plan_dir)
    _write_json(plan_dir / "providers.json",
                {f"providers.{name}": role["template"] for name, role in bindings.roles.items()})
    _write_json(plan_dir / "commands.json",
                {name: {"stable_command": [*EXEC_PREFIX, *command["argv"]], "closure": []}
                 for name, command in bindings.commands.items()})


def reference_text(reference: str, bindings: Bindings) -> str:
    """The planner reference with its last section written from the bindings."""
    lines = [f"- role `providers.{name}`: {role['use']}; `:model \"{role['model']}\"`, `:effort \"{role['effort']}\"`"
             for name, role in bindings.roles.items()]
    lines += [f"- command `{name}`: {command['use']}; runs `{' '.join(command['argv'])}`"
              for name, command in bindings.commands.items()]
    if not bindings.commands:
        lines.append("- no commands")
    lines.append(f"- at most {bindings.max_agent_steps} agent steps in one run")
    head = reference[:reference.index(REFERENCE_PLACEHOLDER)]
    return head + "\n".join(lines) + "\n"


def _render_report(diagnostic: LispFrontendDiagnostic) -> str:
    start = diagnostic.span.start
    return "\n".join([f"{start.line}:{start.column}: [{diagnostic.code}] {diagnostic.message}",
                      *(f"note: {note}" for note in diagnostic.notes)])


def check_plan(plan_dir: Path | str, bindings: Bindings) -> CheckResult:
    """Compile `plan.orc` with the plan directory's two manifests passed explicitly and entry `plan::run`.

    Nothing of the plan runs. A refusal's report is its first diagnostic as `line:column: [code] message` and notes.
    `bindings` is the person's file read before planning; the plan rules that use it are not built yet.
    """
    plan_dir = Path(plan_dir).resolve()
    request = FrontendBuildRequest(source_path=plan_dir / "plan.orc", entry_workflow=ENTRY,
                                   provider_externs_path=plan_dir / "providers.json",
                                   command_boundaries_path=plan_dir / "commands.json",
                                   workspace_root=Path.cwd())
    try:
        result = build_closed_program_bundle(request)
    except LispFrontendCompileError as exc:
        return CheckResult(False, _render_report(exc.diagnostics[0]), None, None)
    except (OSError, UnicodeError) as exc:
        return CheckResult(False, f"1:1: [plan_unreadable] {exc}", None, None)
    closed = json.loads(Path(result.artifact_path).read_text(encoding="utf-8"))
    return CheckResult(True, "", result.program.digest, closed)


def _type_text(result: Mapping[str, Any]) -> str:
    if result.get("kind") != "record":
        return str(result.get("name", result.get("kind")))
    name = result["name"].rsplit("::", 1)[-1]
    return f"{name} {{{', '.join(field['name'] for field in result['fields'])}}}"


def _policy_text(node: Mapping[str, Any] | None) -> str:
    if node is None:
        return "(none)"
    return str(node["v"]) if node.get("k") == "lit" else f"({node.get('k')})"


def _site_line(workflow: str, node: Mapping[str, Any]) -> str:
    where = node["site"] if workflow == f"workflow:{ENTRY}" else f"{workflow} / {node['site']}"
    if node.get("class") == "command":
        who = f"command   {' '.join(node['command'][len(EXEC_PREFIX):])}"
    else:
        policy = node.get("policy") or {}
        who = f"agent     {node['provider']} {_policy_text(policy.get('model'))} {_policy_text(policy.get('effort'))}"
    return f"{where:<28} {who}  -> {_type_text(node['result'])}"


def site_lines(closed_program: Mapping[str, Any]) -> list[str]:
    """One line per effect site of the closed program, in the program's site order."""
    bodies = [(closed_program["entry"], closed_program["body"])]
    bodies += [(name, definition["body"]) for name, definition in closed_program.get("definitions", {}).items()]
    performs = {(workflow, node["site"]): node for workflow, body in bodies
                for node in _ast_nodes(body) if node.get("k") == "perform"}
    return [_site_line(workflow, performs[(workflow, site)]) for workflow, site in closed_program["sites"]]


def _strip_fence(source: str) -> str:
    lines = source.strip().splitlines()
    if len(lines) >= 2 and lines[0].startswith("```") and lines[-1].strip() == "```":
        lines = lines[1:-1]
    return "\n".join(lines) + "\n"


def _write_result(document: Mapping[str, Any]) -> None:
    Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps(document), encoding="utf-8")


def recorded_bindings(plan_dir: Path | str) -> Bindings:
    """The bindings file `plan.json` of a plan directory names."""
    plan = json.loads((Path(plan_dir) / "plan.json").read_text(encoding="utf-8"))
    return load_bindings(plan["bindings"])


def _check_entry(plan_dir: Path, inputs_path: Path) -> int:
    document = json.loads(inputs_path.read_text(encoding="utf-8"))
    (plan_dir / "plan.orc").write_text(_strip_fence(document["source"]), encoding="utf-8")
    result = check_plan(plan_dir, recorded_bindings(plan_dir))
    _write_result({"accepted": result.accepted, "report": result.report})
    return 0


def _exec_entry(argv: list[str]) -> int:
    try:
        completed = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        exit_code, output = completed.returncode, completed.stdout
    except OSError as exc:
        exit_code, output = 127, f"{argv[0]}: {exc}"
    tail = "\n".join(output.splitlines()[-TAIL_LINES:])
    _write_result({"passed": exit_code == 0, "exit_code": exit_code, "tail": tail})
    return 0


def main(argv: list[str]) -> int:
    if len(argv) == 3 and argv[0] == "check" and argv[1].startswith(PLAN_DIR_FLAG):
        return _check_entry(Path(argv[1][len(PLAN_DIR_FLAG):]), Path(argv[2]))
    if len(argv) >= 3 and argv[:2] == ["exec", "--"]:
        return _exec_entry(argv[2:])
    sys.stderr.write("usage: python -m orchestrator.planning check --plan-dir=DIR INPUTS_JSON | exec -- ARGV...\n")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
