"""Plans: a workflow an agent drafts, the compiler checks and a person approves by digest.

Design: docs/design/agent_plan_and_apply.md. The person's bindings file is the only source of roles, models and
command lines; `write_manifests` turns it into the two manifests every compile of a plan reads explicitly. Checking a
plan compiles it and reads the closed program; it never runs a step of it.

Also the module entry of two command rows (`MODULE_ENTRY`, an isolated interpreter running `main`):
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
import re
import shlex
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping

from orchestrator.contracts.closed_program.node_walk import (
    _arm_root_values, _ast_nodes, _effect_value_children, _value_children,
)
from orchestrator.workflow_lisp.build import FrontendBuildRequest
from orchestrator.workflow_lisp.closed.artifact import build_closed_program_bundle
from orchestrator.workflow_lisp.diagnostics import LispFrontendCompileError, LispFrontendDiagnostic

BINDINGS_SCHEMA = "orchestrator-plan-bindings.v1"
PLAN_SCHEMA = "orchestrator-plan.v1"
ENTRY = "plan::run"
# The command rows run this module with the interpreter running the orchestrator, isolated (`-I`: neither the working
# directory nor PYTHONPATH is on sys.path), from this package's own root. A file the planner or a step writes into the
# workspace (an `orchestrator/` package), or a PYTHONPATH entry that names the workspace, cannot replace the wrapper.
# The interpreter's and the package's paths are part of every row, so the program digest is per installation.
PACKAGE_ROOT = str(Path(__file__).resolve().parents[1])
MODULE_ENTRY = (sys.executable, "-I", "-c", f"import sys; sys.path.insert(0, {PACKAGE_ROOT!r}); "
                "from orchestrator.planning import main; sys.exit(main(sys.argv[1:]))")
EXEC_PREFIX = (*MODULE_ENTRY, "exec", "--")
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


def _require_keys(entry: str, value: dict, allowed: tuple[str, ...]) -> None:
    unknown = sorted(set(value) - set(allowed))
    _require(not unknown, entry, f"unknown key {', '.join(unknown)}; the keys are {', '.join(allowed)}")


def _check_agent(entry: str, value: Any, *, with_use: bool) -> None:
    _require(isinstance(value, dict), entry, "must be an object")
    keys = ("template", "model", "effort") + (("use",) if with_use else ())
    _require_keys(entry, value, keys)
    for key in keys:
        _require(isinstance(value.get(key), str) and value[key] != "", f"{entry}.{key}", "must be a non-empty string")
    from orchestrator.providers.registry import ProviderRegistry
    _require(ProviderRegistry().get(value["template"]) is not None, f"{entry}.template",
             f"{value['template']!r} is not a provider template")


def _check_command(entry: str, value: Any) -> None:
    _require(isinstance(value, dict), entry, "must be an object")
    _require_keys(entry, value, ("argv", "use"))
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
    _require_keys("the bindings", document, ("schema", "planner", "roles", "commands", "max_agent_steps"))
    _require(document.get("schema") == BINDINGS_SCHEMA, "schema", f"must be {BINDINGS_SCHEMA!r}")
    _check_agent("planner", document.get("planner"), with_use=False)
    roles, commands = document.get("roles"), document.get("commands")
    _require(isinstance(roles, dict) and roles, "roles", "must be a non-empty object")
    _require(isinstance(commands, dict), "commands", "must be an object")
    for name, role in roles.items():
        _check_agent(f"roles.{name}", role, with_use=True)
    for name, command in commands.items():
        _check_command(f"commands.{name}", command)
    triples = [(role["template"], role["model"], role["effort"]) for role in roles.values()]
    _require(len(set(triples)) == len(triples), "roles", "two roles have the same template, model and effort")
    steps = document.get("max_agent_steps")
    _require(isinstance(steps, int) and not isinstance(steps, bool) and steps >= 1, "max_agent_steps",
             "must be an integer of 1 or more")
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


def _render_report(diagnostic: LispFrontendDiagnostic, source: str, bindings: Bindings) -> str:
    start = diagnostic.span.start
    if diagnostic.code == "command_adapter_missing_contract":  # the compiler's advice is to edit commands.json
        granted = ", ".join(sorted(bindings.commands)) or "none"
        return (f"{start.line}:{start.column}: [{diagnostic.code}] this command is not granted; the granted commands "
                f"are {granted}. If the job needs another command, decline it and name the command row it needs")
    lines = [f"{start.line}:{start.column}: [{diagnostic.code}] {diagnostic.message}",
             *(f"note: {note}" for note in diagnostic.notes)]
    if diagnostic.code == "frontend_parse_error" and diagnostic.message in PAREN_MESSAGES:
        lines += [f"note: {note}" for note in paren_notes(source)]
    return "\n".join(lines)


NESTED_TOO_DEEP = "1:1: [plan_nested_too_deep] the forms are nested too deeply to check; flatten them with `let*`"


def check_plan(plan_dir: Path | str, bindings: Bindings, *, allow_prompt_commands: bool = False) -> CheckResult:
    """Compile `plan.orc` with the plan directory's two manifests passed explicitly and entry `plan::run`, then apply
    the plan rules to the closed program with `bindings`, the person's file read before planning, and the prompt
    tripwire (`prompt_command_flags`) unless `allow_prompt_commands`.

    Nothing of the plan runs. A refusal's report is its first diagnostic as `line:column: [code] message` and notes.
    """
    plan_dir = Path(plan_dir).resolve()
    request = FrontendBuildRequest(source_path=plan_dir / "plan.orc", entry_workflow=ENTRY,
                                   provider_externs_path=plan_dir / "providers.json",
                                   command_boundaries_path=plan_dir / "commands.json",
                                   workspace_root=Path.cwd())
    try:
        result = build_closed_program_bundle(request)
    except LispFrontendCompileError as exc:
        source = (plan_dir / "plan.orc").read_text(encoding="utf-8", errors="replace")
        return CheckResult(False, _render_report(exc.diagnostics[0], source, bindings), None, None)
    except (OSError, UnicodeError) as exc:
        return CheckResult(False, f"1:1: [plan_unreadable] {exc}", None, None)
    except RecursionError:
        return CheckResult(False, NESTED_TOO_DEEP, None, None)
    closed = result.program.tree
    try:
        refusals = plan_rule_refusals(closed, bindings)
    except RecursionError:
        return CheckResult(False, NESTED_TOO_DEEP, None, None)
    if not refusals and not allow_prompt_commands:
        refusals = [_tripwire_refusal(flag) for flag in prompt_command_flags(closed, bindings)[:1]]
    if refusals:
        return CheckResult(False, refusals[0].report(), None, None)
    return CheckResult(True, "", result.program.digest, closed)


# The parenthesis note: the compiler reports an unclosed list at 1:1; a count of the source says more.

PAREN_MESSAGES = ("unclosed list", "unexpected closing parenthesis")


def _paren_events(source: str):
    """Each `(` and `)` outside strings and `;` comments, as (char, line, index)."""
    line, in_string, escaped, comment = 1, False, False, False
    for index, char in enumerate(source):
        if char == "\n":
            line, comment = line + 1, False
        elif comment:
            continue
        elif in_string:
            escaped, in_string = (False, True) if escaped else (char == "\\", char != '"')
        elif char == '"':
            in_string = True
        elif char == ";":
            comment = True
        elif char in "()":
            yield char, line, index


NOTE_FORMS = 5  # open forms a note names; the rest are counted


def _head(source: str, index: int) -> str:
    end = source.find("\n", index, index + 200)
    tokens = re.findall(r"[^\s()]+", source[index:end if end >= 0 else index + 200])
    return " ".join(tokens[:2] if tokens and tokens[0].startswith("def") else tokens[:1])


def _end_notes(stack: list[tuple[int, str]], last_child: tuple[str, int, int] | None) -> list[str]:
    if not stack:
        return []
    named = ", ".join(f"`({head[:40]}` from line {line}" for line, head in stack[:NOTE_FORMS])
    more = f" and {len(stack) - NOTE_FORMS} more" if len(stack) > NOTE_FORMS else ""
    notes = [f"{len(stack)} more `(` than `)` at the end of the file; still open: {named}{more}"]
    if last_child:
        notes.append(f"the last form that closed inside the top form is `({last_child[0][:40]}` at lines "
                     f"{last_child[1]}-{last_child[2]}")
    return notes


def paren_notes(source: str) -> list[str]:
    """Where the parentheses of a source fail to balance, as far as a count can tell."""
    stack: list[tuple[int, str]] = []
    last_child: tuple[str, int, int] | None = None
    closed_at: int | None = None
    notes: list[str] = []
    for char, line, index in _paren_events(source):
        if char == "(":
            head = _head(source, index)
            if head.startswith("def") and len(stack) >= 2 and not notes:
                notes.append(f"`({head[:40]}` at line {line} begins inside `({stack[1][1][:40]}` from line "
                             f"{stack[1][0]}, which has not closed")
            stack.append((line, head))
        elif not stack:
            notes.append(f"the file's top form closed at line {closed_at}, before the end of the file; line {line} "
                         "has a `)` with nothing open")
            break
        else:
            start, head = stack.pop()
            last_child = (head, start, line) if len(stack) == 1 else last_child
            closed_at = line if not stack and closed_at is None else closed_at
    return notes + _end_notes(stack, last_child)


# The bound: the largest number of times an evaluation of the program starts steps of a weight.

class PlanRuleError(ValueError):
    def __init__(self, code: str, span: str, message: str) -> None:
        super().__init__(f"{span}: [{code}] {message}")
        self.refusal = Refusal(code, span, message)


@dataclass(frozen=True)
class Refusal:
    code: str
    span: str
    message: str

    def report(self) -> str:
        return f"{self.span}: [{self.code}] {self.message}"


def _span(node: Mapping[str, Any] | None) -> str:
    """`line:column` of a node's authored span, or 1:1."""
    span = ((node or {}).get("@") or {}).get("span", "")
    parts = span.rsplit(":", 2)
    return f"{parts[1]}:{parts[2]}" if len(parts) == 3 else "1:1"


def _literal_count(value: Mapping[str, Any], at: Mapping[str, Any] | None) -> int:
    count = value.get("v") if value.get("k") == "lit" else None
    if not isinstance(count, int) or isinstance(count, bool):
        raise PlanRuleError("plan_bound_not_literal", _span(value) if "@" in value else _span(at),
                            "a loop or `list/map-effect` bound must be an integer literal: the person approves the "
                            "largest number of steps, so it cannot depend on a result")
    if count < 1:
        raise PlanRuleError("plan_bound_below_one", _span(value) if "@" in value else _span(at),
                            f"a loop or `list/map-effect` bound must be at least 1, not {count}")
    return count


class _Bound:
    def __init__(self, weight: Callable[[dict], int], definitions: Mapping[str, Any]) -> None:
        self.weight, self.definitions, self.callees = weight, definitions, {}

    def ast(self, node: dict) -> int:
        return self._dispatch(AST_BOUND, node)

    def value(self, node: dict) -> int:
        return self._dispatch(VALUE_BOUND, node)

    def values(self, nodes) -> int:
        return sum(self.value(node) for node in nodes)

    def callee(self, name: str) -> int:
        if name not in self.callees:
            self.callees[name] = self.ast(self.definitions[name]["body"])
        return self.callees[name]

    def _dispatch(self, table, node: dict) -> int:
        rule = table.get(node.get("k"))
        if rule is None:   # fail closed: a node kind the bound does not know cannot be on a card
            raise PlanRuleError("plan_effect_unsupported", _span(node), f"`{node.get('k')}` cannot be bounded")
        return rule(self, node)


def _loop_bound(b: _Bound, node: dict) -> int:
    if "guard" in node:
        return _live_bound(b, node)
    budget = _literal_count(node["budget"], node)
    exhausted = b.ast(node["exhausted"]) if node.get("exhausted") is not None else 0
    return b.value(node["init"]) + budget * b.ast(node["body"]) + exhausted


def _par_map_bound(b: _Bound, node: dict) -> int:
    count = _literal_count({"k": "lit", "v": node.get("max")}, node)
    return b.value(node["source"]) + b.value(node["workspace"]) + count * b.ast(node["body"])


def _case_bound(b: _Bound, node: dict) -> int:
    roots = sum(b.values(_arm_root_values(arm)) for arm in node["arms"])
    return b.value(node["subject"]) + roots + max((b.ast(arm["body"]) for arm in node["arms"]), default=0)


def _select_bound(b: _Bound, node: dict) -> int:
    arms = [b.values(row["value"] for row in arm["prefix"]) + b.value(arm["value"])
            for arm in (node["then"], node["else"])]
    return b.value(node["cond"]) + max(arms)


def _par_group_bound(b: _Bound, node: dict) -> int:
    if node["version"] == 2:
        return _live_bound(b, node)
    raise PlanRuleError("plan_effect_unsupported", _span(node),
                        "observer groups are not supported by the plan card")


def _live_bound(b: _Bound, node: dict) -> int:
    raise PlanRuleError("plan_effect_unsupported", _span(node),
                        "scoped live interaction is unavailable in plan cards")


AST_BOUND: dict[str, Callable[[_Bound, dict], int]] = {
    "let": lambda b, n: b.value(n["value"]) + b.ast(n["body"]),
    "if": lambda b, n: b.value(n["cond"]) + max(b.ast(n["then"]), b.ast(n["else"])),
    "case": _case_bound,
    "join": lambda b, n: b.ast(n["body"]) + b.ast(n["cont"]),
    "halt": lambda b, n: b.value(n["value"]),
    "done": lambda b, n: b.value(n["value"]),
    "jump": lambda b, n: b.values(n["args"]),
    "continue": lambda b, n: b.values(n["args"]),
    "par-map": _par_map_bound,
    "par-group": _par_group_bound,
    "lead-scope": _live_bound,
    "loop": _loop_bound,
}
VALUE_BOUND: dict[str, Callable[[_Bound, dict], int]] = {
    "perform": lambda b, n: b.weight(n) + b.values(_effect_value_children(n)),
    "call": lambda b, n: b.values(n.get("args", [])) + b.callee(n["callee"]),
    "select": _select_bound,
    "block": lambda b, n: b.ast(n["body"]),
    **{kind: (lambda b, n: b.values(_value_children(n)))
       for kind in ("field", "record", "inject", "op", "list", "list_map", "path_join", "lit", "name", "context",
                    "result_path")},
}


def bound(closed_program: Mapping[str, Any], weight: Callable[[dict], int]) -> int:
    """The largest total weight of the effect steps one unresumed evaluation of the program can start.

    `weight` maps a `perform` node to 0 or 1. Raises PlanRuleError `plan_bound_not_literal` on a loop or map whose
    bound is not an integer literal, `plan_bound_below_one` on one below 1 (so every term of the sum is non-negative),
    and `plan_effect_unsupported` on a node kind it does not know.
    """
    return _Bound(weight, closed_program.get("definitions", {})).ast(closed_program["body"])


# The plan rules: a narrower set of programs than the compiler accepts (design, "The plan rules").

# Model-chosen text reaches a terminal. A character that does not print (`not str.isprintable()`: controls, format
# characters such as bidirectional overrides, zero-width and tag characters, line and paragraph separators), other than
# tab and line break, is refused in names, flags a prompt, and is written as an escape wherever such text is printed.
MAX_NAME = 80


def hidden_chars(text: str) -> list[str]:
    """The characters of `text` that do not print, but tab and line break."""
    return [char for char in text if not char.isprintable() and char not in "\n\t"]


def _escape(char: str) -> str:
    code = ord(char)
    return f"\\x{code:02x}" if code < 0x100 else f"\\u{code:04x}" if code < 0x10000 else f"\\U{code:08x}"


def escaped(text: str) -> str:
    """`text` with each character that does not print, but tab and line break, written as an escape."""
    return "".join(_escape(char) if not char.isprintable() and char not in "\n\t" else char for char in text)


def _type_names(value: Any):
    if isinstance(value, dict):
        if isinstance(value.get("name"), str):
            yield value["name"]
        for child in value.values():
            yield from _type_names(child)
    elif isinstance(value, list):
        for child in value:
            yield from _type_names(child)


def _import_problem(closed_program: Mapping[str, Any]) -> Refusal | None:
    """A definition or type from a module other than `plan`, the packaged `std/` library and the compiler's own
    `workflow_lisp/` types: `apply` copies
    `plan.orc` alone, so such a module would be missing when the plan runs."""
    names = [*(name.split(":", 1)[-1] for name in closed_program.get("definitions", {})),
             *closed_program.get("types", {})]
    for module in sorted({name.split("::", 1)[0] for name in names if "::" in name}):
        if module != "plan" and not module.startswith(("std/", "workflow_lisp/")):  # the library; compiler-made
            return Refusal("plan_import_unsupported", "1:1", f"a plan is one file: it may import only `std/` modules, "
                           f"not `{escaped(module)}`")
    return None


def _name_problem(closed_program: Mapping[str, Any]) -> Refusal | None:
    """The first site label part, type or field name the card would print with an unsafe character or over
    MAX_NAME characters."""
    for label, node in _performs(closed_program):
        for name in [*label.split(" / "), *_type_names(node.get("result"))]:
            if not name.isprintable() or len(name) > MAX_NAME:
                return Refusal("plan_name_invalid", _span(node),
                               f"the name {escaped(name[:40])!s}{'...' if len(name) > 40 else ''} must have at most "
                               f"{MAX_NAME} characters, all of which print (no control, format or tag character)")
    return None

PROVIDER_KEYS = {"@", "class", "contract", "dependencies", "inputs", "k", "policy", "provider", "prompt", "repeat",
                 "result", "result_mode", "site"}
COMMAND_KEYS = {"@", "argv", "argv_transport", "boundary", "class", "closure", "command", "contract", "k", "repeat",
                "result", "site"}


def _all_nodes(closed_program: Mapping[str, Any]) -> list[dict]:
    bodies = [closed_program["body"]] + [d["body"] for d in closed_program.get("definitions", {}).values()]
    return [node for body in bodies for node in _ast_nodes(body)]


def is_agent_step(node: Mapping[str, Any]) -> int:
    return int(node.get("k") == "perform" and node.get("class") == "provider")


def is_command_step(node: Mapping[str, Any]) -> int:
    return int(node.get("k") == "perform" and node.get("class") == "command")


def _unsupported(node: Mapping[str, Any]) -> str | None:
    """Why the card cannot describe this node, or None."""
    if "guard" in node or node.get("k") == "lead-scope" or node.get("k") == "par-group" and node.get("version") == 2:
        return "scoped live interaction is unavailable in plan cards"
    if node.get("k") == "par-map":
        return "a parallel `list/map-effect` is not allowed in a plan; drop `:parallel` and `:workspace`"
    if node.get("k") != "perform":
        return None
    if node.get("class") not in {"provider", "command"}:
        return f"a `{node.get('class')}` step is not allowed in a plan: use `provider-result` or `command-result`"
    if "slash_command" in (node.get("prompt") or {}):
        return "a plan cannot use a native provider slash command"
    extra = sorted(set(node) - PROVIDER_KEYS) if node["class"] == "provider" else []
    extra += sorted(set(node.get("policy") or {}) - {"model", "effort"}) if node["class"] == "provider" else []
    if extra or node.get("inputs") or node.get("dependencies"):
        return f"a plan's agent step takes only `:model`, `:effort` and `:prompt`, not {', '.join(extra) or ':inputs'}"
    return None


def _role_problem(node: Mapping[str, Any], bindings: Bindings) -> str | None:
    policy = node.get("policy") or {}
    model, effort = policy.get("model") or {}, policy.get("effort") or {}
    if model.get("k") != "lit" or effort.get("k") != "lit":
        return "an agent step needs `:model` and `:effort` as string literals of one role"
    triple = (node.get("provider"), model.get("v"), effort.get("v"))
    if triple in {(r["template"], r["model"], r["effort"]) for r in bindings.roles.values()}:
        return None
    roles = "; ".join(f"providers.{name} :model \"{r['model']}\" :effort \"{r['effort']}\""
                      for name, r in bindings.roles.items())
    return f"no role runs {triple[0]} with model {triple[1]!r} and effort {triple[2]!r}; the roles are: {roles}"


def _command_unknown(node: Mapping[str, Any], bindings: Bindings) -> str | None:
    """A command step must be a row of the person's commands, run through the wrapper exactly as that row grants it
    (the compiler also resolves built-in adapters and other manifests' rows)."""
    row = bindings.commands.get(node.get("boundary"))
    if row is None:
        return (f"`{node.get('boundary')}` is not a command of the bindings; the commands are: "
                f"{', '.join(sorted(bindings.commands)) or 'none'}")
    if list(node.get("command") or []) != [*EXEC_PREFIX, *row["argv"]] or node.get("closure"):
        return f"`{node.get('boundary')}` must run exactly the command line the bindings grant"
    return None


def _command_problem(node: Mapping[str, Any]) -> str | None:
    if node.get("argv") or node.get("argv_transport") or "document" in node or set(node) - COMMAND_KEYS:
        return "a command step takes no `:argv` and no `:inputs`: it runs exactly the command line the person granted"
    return None


def _first(nodes, problem, code) -> list[Refusal]:
    for node in nodes:
        message = problem(node)
        if message:
            return [Refusal(code, _span(node), message)]
    return []


def plan_rule_refusals(closed_program: Mapping[str, Any], bindings: Bindings) -> list[Refusal]:
    """The first violation of each plan rule, in the order of the design's rule table."""
    refusals = []
    if (closed_program["entry"], closed_program["params"]) != (f"workflow:{ENTRY}",
                                                              [["job", {"kind": "primitive", "name": "String"}]]):
        refusals.append(Refusal("plan_entry_signature", "1:1", "the entry is `run` with exactly `((job String))`"))
    nodes = _all_nodes(closed_program)
    refusals += [problem] if (problem := _import_problem(closed_program)) else []
    refusals += [problem] if (problem := _name_problem(closed_program)) else []
    refusals += _first(nodes, _unsupported, "plan_effect_unsupported")
    try:
        agent_steps = bound(closed_program, is_agent_step)
    except PlanRuleError as exc:
        refusals.append(exc.refusal)
        agent_steps = 0
    agents = [node for node in nodes if is_agent_step(node)]
    refusals += _first(agents, lambda node: _role_problem(node, bindings), "plan_role_unknown")
    commands = [node for node in nodes if is_command_step(node)]
    refusals += _first(commands, lambda node: _command_unknown(node, bindings), "plan_command_unknown")
    refusals += _first(commands, _command_problem, "plan_command_arguments")
    if agent_steps > bindings.max_agent_steps:
        refusals.append(Refusal("plan_too_many_steps", "1:1",
                                f"the plan can start {agent_steps} agent steps in one run; the limit is "
                                f"{bindings.max_agent_steps}"))
    return refusals


def _type_text(result: Mapping[str, Any]) -> str:
    if result.get("kind") != "record":
        return str(result.get("name", result.get("kind")))
    name = result["name"].rsplit("::", 1)[-1]
    return f"{name} {{{', '.join(field['name'] for field in result['fields'])}}}"


def _policy_text(node: Mapping[str, Any] | None) -> str:
    if node is None:
        return "(none)"
    return str(node["v"]) if node.get("k") == "lit" else f"({node.get('k')})"


def _who(node: Mapping[str, Any]) -> str:
    if node.get("class") == "command":
        return f"command   {shlex.join(node['command'][len(EXEC_PREFIX):])}"
    policy = node.get("policy") or {}
    return f"agent     {node['provider']} {_policy_text(policy.get('model'))} {_policy_text(policy.get('effort'))}"


def _performs(closed_program: Mapping[str, Any]) -> list[tuple[str, dict]]:
    """Each effect site's (label, perform node), in the program's site order."""
    bodies = [(closed_program["entry"], closed_program["body"])]
    bodies += [(name, definition["body"]) for name, definition in closed_program.get("definitions", {}).items()]
    performs = {(workflow, node["site"]): node for workflow, body in bodies
                for node in _ast_nodes(body) if node.get("k") == "perform"}
    return [(site if workflow == f"workflow:{ENTRY}" else f"{workflow} / {site}", performs[(workflow, site)])
            for workflow, site in closed_program["sites"]]


# The prompt tripwire. A command line in a prompt is a backticked span of two or more words, a line that starts with
# `$ `, or a word (or a path), an optional second word and then an option (`-x`, `--xx`); its program is the basename
# of its first word. The
# granted command lines are removed from the prompt first. It catches a plan that honestly tells an agent to run an
# ungranted program; it is not containment: an agent step is unconfined and can run anything whatever its prompt says.
TRIPWIRE = "plan_prompt_command_ungranted"
BACKTICKED = re.compile(r"`([^`\n]+)`")
LINE_LEADING = re.compile(r"^[ \t]*\$[ \t]+(\S+)", re.M)
BEFORE_OPTION = re.compile(r"(?<![\w./-])((?:\.{0,2}/)?(?:[\w.+-]+/)*[a-z][\w.+-]*)\s+(?:[a-z][\w.-]*\s+)?"
                           r"--?[a-z][\w-]*")
WORD = re.compile(r"[A-Za-z][\w.+-]*")


def prompt_programs(template: str, granted_lines: list[str]) -> set[str]:
    """The programs of the command lines `template` names, after removing each granted command line from it."""
    for line in granted_lines:
        template = template.replace(line, " ")
    found = {span.split()[0] for span in BACKTICKED.findall(template) if len(span.split()) > 1}
    found |= set(LINE_LEADING.findall(template)) | set(BEFORE_OPTION.findall(template))
    return {name for name in (path.rsplit("/", 1)[-1] for path in found) if WORD.fullmatch(name)}


# What a prompt's fills can receive. A fill whose value is a string literal, a name a `let` binds to one, or a
# `string/concat` of such values is resolved to its text; any other fill (the job, a step's result, a loop's state)
# is computed at run time. The card shows each resolved text and every other string literal of the program.

def _dicts(value: Any, skip: str = "policy"):
    """Every mapping inside `value`, not descending into `skip` keys (a step's model and effort literals)."""
    if isinstance(value, dict):
        yield value
        for key, child in value.items():
            if key != skip:
                yield from _dicts(child, skip)
    elif isinstance(value, list):
        for child in value:
            yield from _dicts(child, skip)


def _lets(closed_program: Mapping[str, Any]) -> dict[str, list[dict]]:
    found: dict[str, list[dict]] = {}
    for node in _dicts(closed_program):
        if node.get("k") == "let" and isinstance(node.get("name"), str):
            found.setdefault(node["name"], []).append(node["value"])
    return found


def literal_text(value: Mapping[str, Any], lets: Mapping[str, list[dict]], depth: int = 0) -> str | None:
    """The text a value always has, when the program fixes it; None when it is computed at run time."""
    kind = value.get("k")
    if kind == "lit":
        return value["v"] if isinstance(value.get("v"), str) else None
    if kind == "name" and depth < 32 and len(lets.get(value.get("n"), ())) == 1:
        return literal_text(lets[value["n"]][0], lets, depth + 1)
    expr = (value.get("payload") or {}).get("expr") or {}
    if kind == "op" and expr.get("operator") == "string/concat":
        names = [arg.get("name") for arg in expr.get("args", ())]
        if not all(isinstance(name, str) and name.startswith("a") and name[1:].isdigit() for name in names):
            return None
        parts = [literal_text(value["args"][int(name[1:])], lets, depth + 1) for name in names]
        return None if None in parts else "".join(parts)
    return None


def fill_texts(node: Mapping[str, Any], lets: Mapping[str, list[dict]]) -> list[tuple[str, str | None]]:
    """(fill name, its fixed text or None) for each fill of an agent step's prompt."""
    return [(fill["name"], literal_text(fill["value"], lets)) for fill in node["prompt"].get("fills", ())]


def _text_problems(text: str, granted_lines: list[str], granted: set[str]) -> list[str]:
    problems = [f"names {name}" for name in sorted(prompt_programs(text, granted_lines) - granted)]
    if hidden := hidden_chars(text):
        shown = ", ".join(f"U+{ord(char):04X}" for char in hidden[:5])
        problems.append(f"holds {len(hidden)} characters that do not show on a terminal ({shown}"
                        f"{', ...' if len(hidden) > 5 else ''})")
    return problems


def prompt_command_flags(closed_program: Mapping[str, Any], bindings: Bindings) -> list[tuple[str, dict, list[str]]]:
    """Each agent step whose prompt names a program no granted command row runs, or holds characters that do not
    print: (label, node, problems)."""
    granted_lines = [" ".join(row["argv"]) for row in bindings.commands.values()]
    granted = {row["argv"][0].rsplit("/", 1)[-1] for row in bindings.commands.values()}
    flags, lets = [], _lets(closed_program)
    for label, node in _performs(closed_program):
        if not is_agent_step(node):
            continue
        texts = [node["prompt"]["template"], *(text for _, text in fill_texts(node, lets) if text)]
        problems = [problem for text in texts for problem in _text_problems(text, granted_lines, granted)]
        if problems:
            flags.append((label, node, list(dict.fromkeys(problems))))
    hidden = [node for node in _dicts(closed_program) if node.get("k") == "lit" and isinstance(node.get("v"), str)
              and hidden_chars(node["v"])]
    if hidden:
        flags.append(("a string literal", hidden[0], _text_problems(hidden[0]["v"], granted_lines, granted)))
    return flags


def _granted_text(bindings: Bindings) -> str:
    return ", ".join(sorted({row["argv"][0] for row in bindings.commands.values()})) or "nothing"


def _tripwire_refusal(flag: tuple[str, dict, list[str]]) -> Refusal:
    label, node, problems = flag
    return Refusal(TRIPWIRE, _span(node), f"the prompt of `{label}` {'; '.join(problems)}; apply runs this plan only "
                   "with --allow-prompt-commands")


NOT_LIMITED = ("what an agent step reads, writes or runs, in this directory or outside it (the planner too: it ran "
               "unconfined); how long a step takes; its tokens (apply --max-cost-usd stops between steps); a resume "
               "starts an unfinished step again")


def card_lines(closed_program: Mapping[str, Any], bindings: Bindings) -> list[str]:
    """The card of an accepted plan: one row per effect site with the most times one run can start it, then the
    agent-step bound per model against the person's limit, the commands, the tripwire's flags, what the plan does not
    limit, and every agent step's prompt in full."""
    performs = _performs(closed_program)
    lines = [f"at most  {'step':<28} who or what"]
    for label, node in performs:
        count = bound(closed_program, lambda candidate, target=node: int(candidate is target))
        result = _type_text(node["result"])
        if result == "String" and node.get("result_mode") in {"text", "checked"}:
            result += f" [{node['result_mode']}]"
        lines.append(f"{count:>7}  {label:<28} {_who(node)}  -> {result}")
    models = sorted({_policy_text((node.get("policy") or {}).get("model")) for _, node in performs
                     if is_agent_step(node)})
    per_model = ", ".join(
        f"{model} {bound(closed_program, lambda n, m=model: is_agent_step(n) and _policy_text(n['policy'].get('model')) == m)}"
        for model in models)
    commands = sorted({shlex.join(node["command"][len(EXEC_PREFIX):]) for _, node in performs if is_command_step(node)})
    lines.append(f"agent steps  at most {bound(closed_program, is_agent_step)} in one run "
                 f"(limit {bindings.max_agent_steps}){': ' + per_model if per_model else ''}")
    lines.append(f"commands     at most {bound(closed_program, is_command_step)} in one run"
                 f"{': ' + '; '.join(commands) if commands else ''}")
    for label, _, problems in prompt_command_flags(closed_program, bindings):
        lines.append(f"flagged      [{TRIPWIRE}] the prompt of `{label}` {'; '.join(problems)}; the granted "
                     f"commands run {_granted_text(bindings)}. A tripwire for an honest plan, not containment: apply "
                     "refuses this plan unless given --allow-prompt-commands")
    lines.append(f"not limited  {NOT_LIMITED}")
    lines += _prompt_lines(closed_program, performs)
    return [escaped(line) for line in lines]


def _prompt_lines(closed_program: Mapping[str, Any], performs: list[tuple[str, dict]]) -> list[str]:
    """Each agent step's prompt in full with what each fill receives, then every other string literal."""
    lets, shown = _lets(closed_program), set()
    lines = ["prompts      each agent step's prompt in full, then what each {name} receives"]
    for label, node in [(label, node) for label, node in performs if is_agent_step(node)]:
        lines.append(f"  {label}")
        lines += [f"    {line}".rstrip() for line in node["prompt"]["template"].split("\n")]
        for name, text in fill_texts(node, lets):
            if text is None:
                lines.append(f"    {{{name}}}: computed at run time (the job, or a step's result or state)")
                continue
            shown.add(text)
            first, *rest = text.split("\n")
            lines += [f"    {{{name}}} = {first}", *(f"      {line}" for line in rest)]
    others = sorted({node["v"] for node in _dicts(closed_program) if node.get("k") == "lit"
                     and isinstance(node.get("v"), str) and node["v"] not in shown and node["v"].strip()})
    lines += ["other text   string literals of the program not shown above"] if others else []
    lines += [f"    {line}" for text in others for line in text.split("\n")]
    return lines


def _strip_fence(source: str) -> str:
    lines = source.strip().splitlines()
    if len(lines) >= 2 and lines[0].startswith("```") and lines[-1].strip() == "```":
        lines = lines[1:-1]
    return "\n".join(lines) + "\n"


def _write_result(document: Mapping[str, Any]) -> None:
    Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps(document), encoding="utf-8")


def plan_digest(job: str, program_digest: str, bindings_digest: str) -> str:
    """The digest a person approves: the sha256 of the canonical JSON of the job, the program digest (the source, the
    provider bindings and every command row) and the bindings file's sha256."""
    document = json.dumps({"bindings_sha256": bindings_digest, "job": job, "program": program_digest},
                          sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(document.encode("utf-8")).hexdigest()


def read_plan_json(plan_dir: Path | str) -> dict:
    """A plan directory's `plan.json`, refused (`plan_json_invalid`) unless it is an object of `PLAN_SCHEMA` whose
    `job`, `bindings` and `bindings_sha256` are non-empty strings."""
    path = Path(plan_dir) / "plan.json"
    try:
        plan = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise PlanBindingsError("plan_json_invalid", f"{path}: {exc}") from exc
    if not isinstance(plan, dict) or plan.get("schema") != PLAN_SCHEMA:
        raise PlanBindingsError("plan_json_invalid", f"{path}: `schema` must be {PLAN_SCHEMA!r}")
    for key in ("job", "bindings", "bindings_sha256"):
        if not isinstance(plan.get(key), str) or not plan[key]:
            raise PlanBindingsError("plan_json_invalid", f"{path}: `{key}` must be a non-empty string")
    return plan


def is_applied_plan(run_root: Path) -> bool:
    """Whether a run is an applied plan, read from its closed program, which the approved digest covers: the entry is
    `plan::run` with exactly `((job String))`, as the plan rules require (a workflow of a person's own with that entry
    and signature is treated the same)."""
    try:
        program = json.loads((Path(run_root) / "closed_program.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(program, dict) and (program.get("entry"), program.get("params")) == (
        f"workflow:{ENTRY}", [["job", {"kind": "primitive", "name": "String"}]])


def applied_run_refusal(run_root: Path, what: str) -> str | None:
    """The refusal message (without its code `plan_applied_run_refused`) when `what` would start an applied plan's
    steps again or with other settings than its card, without the digest check; None for any other run."""
    if not is_applied_plan(run_root):
        return None
    return (f"this run is an applied plan: {what} would start its steps beyond the approved card or with other "
            "settings, without the digest check; run `orchestrator apply` again instead")


def applied_resume_refusal(run_root: Path, max_retries: int | None, accept_changes, force_restart: bool) -> str | None:
    """Why `resume` may not continue an applied plan's run with these options, or None."""
    options = [name for name, given in (("--max-retries", max_retries), ("--accept-changes", accept_changes),
                                        ("--force-restart", force_restart)) if given]
    why = applied_run_refusal(run_root, f"resume with {' and '.join(options)}") if options else None
    return f"[plan_applied_run_refused] {why}" if why else None


def recorded_bindings(plan_dir: Path | str) -> Bindings:
    """The bindings file `plan.json` of a plan directory names."""
    return load_bindings(read_plan_json(plan_dir)["bindings"])


def _check_entry(plan_dir: Path, inputs_path: Path) -> int:
    document = json.loads(inputs_path.read_text(encoding="utf-8"))
    (plan_dir / "plan.orc").write_text(_strip_fence(document["source"]), encoding="utf-8")
    result = check_plan(plan_dir, recorded_bindings(plan_dir), allow_prompt_commands=True)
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
    sys.stderr.write("usage: python -P -m orchestrator.planning check --plan-dir=DIR INPUTS_JSON | exec -- ARGV...\n")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
