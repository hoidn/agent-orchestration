"""Interactive inspection for evaluated Workflow Lisp runs."""

from __future__ import annotations

import argparse
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import dataclass
from io import StringIO
import shlex
import sys
from pathlib import Path
from typing import Any

from orchestrator._common.safe_tree import resolve_path_preserving_fd
from orchestrator.providers.observation import terminal_safe_json
from orchestrator.workflow.evaluated.capture import (
    CapturedRun,
    capture_run_environment,
    load_run_for_capture,
    visible_bindings,
)
from orchestrator.workflow.evaluated.authority import RunTargetRetiredError, refuse_retired_run_target
from orchestrator.workflow.evaluated.views import has_evaluated_authority
from orchestrator.workflow.run_ref.contracts import canonical_json_bytes
from orchestrator.workflow_lisp.closed.build import _strip_provenance
from orchestrator.workflow_lisp.closed.artifact import (
    ClosedProgramBuildResult,
    build_closed_program_bundle,
    prepare_closed_program_bundle,
)
from orchestrator.workflow_lisp.diagnostics import (
    LispFrontendCompileError,
    render_diagnostic,
)
from orchestrator.workflow_lisp.reader import (
    SourceReadTrace,
    read_sexpr_file,
    read_sexpr_text,
)
from orchestrator.workflow_lisp.effects import render_effect_set, unresolved_effect_calls
from orchestrator.workflow_lisp.repl_inspect import (
    COVERAGE, EXCLUSIONS, browse_module, inspect_name, source_name,
)
from orchestrator.workflow_lisp.repl_expr import (
    LoadedModule,
    ReplRefusal,
    binding_type_refs,
    evaluate_repl_expression,
    typecheck_repl_expression,
)
from orchestrator.workflow_lisp.sexpr import SymbolAtom
from orchestrator.workflow_lisp.type_env import render_type_ref


@dataclass
class ReplSession:
    workspace: Path
    state_dir: Path | None
    module: LoadedModule | None = None
    captured: CapturedRun | None = None


def _frontend_argv(args: Any) -> tuple[str, ...]:
    argv: list[str] = []
    if args.entry_workflow:
        argv.extend(("--entry-workflow", args.entry_workflow))
    for path in args.source_root or ():
        argv.extend(("--source-root", path))
    for name, flag in (
        ("provider_externs_file", "--provider-externs-file"),
        ("prompt_externs_file", "--prompt-externs-file"),
        ("imported_workflow_bundles_file", "--imported-workflow-bundles-file"),
        ("command_boundaries_file", "--command-boundaries-file"),
    ):
        value = getattr(args, name, None)
        if value:
            argv.extend((flag, value))
    return tuple(argv)


def _request_frontend_argv(request: Any) -> tuple[str, ...]:
    argv: list[str] = []
    if request.entry_workflow:
        argv.extend(("--entry-workflow", request.entry_workflow))
    for path in request.source_roots:
        argv.extend(("--source-root", str(path)))
    for field, flag in (
        ("provider_externs_path", "--provider-externs-file"),
        ("prompt_externs_path", "--prompt-externs-file"),
        ("imported_workflow_bundles_path", "--imported-workflow-bundles-file"),
        ("command_boundaries_path", "--command-boundaries-file"),
    ):
        value = getattr(request, field)
        if value is not None:
            argv.extend((flag, str(value)))
    return tuple(argv)


def _load_parser() -> argparse.ArgumentParser:
    from orchestrator.cli.main import _add_frontend_flags

    parser = argparse.ArgumentParser(prog=":load")
    parser.add_argument("workflow", help="Workflow Lisp .orc source file")
    _add_frontend_flags(parser)
    return parser


def _show_compile_error(exc: LispFrontendCompileError) -> None:
    for diagnostic in exc.diagnostics:
        print(render_diagnostic(diagnostic), file=sys.stderr)


def _report_error(exc: BaseException, *, fallback: str = "repl_command_failed") -> None:
    code = getattr(exc, "code", None)
    if not code:
        code = "repl_io_error" if isinstance(exc, OSError) else fallback
    print(f"[{code}] {exc}", file=sys.stderr)


def _load_module(
    session: ReplSession,
    args: Any,
) -> None:
    from orchestrator.cli.commands.evaluated import _request
    from orchestrator.workflow_lisp.build_manifest_io import _resolve_request
    from orchestrator.workflow_lisp.syntax import build_syntax_module

    source_path = resolve_path_preserving_fd(args.workflow)
    request = _resolve_request(_request(args, source_path, session.workspace))
    source_path = request.source_path
    trace = SourceReadTrace()
    try:
        build_syntax_module(read_sexpr_file(source_path, source_read_trace=trace))
    except LispFrontendCompileError as exc:
        if (
            session.module is not None
            and session.module.source_path == source_path
            and any(
                diagnostic.code == "target_dsl_unsupported"
                for diagnostic in exc.diagnostics
            )
        ):
            session.module = None
            session.captured = None
        raise
    built: ClosedProgramBuildResult = build_closed_program_bundle(
        request,
        source_read_trace=trace,
    )
    module = LoadedModule(
        built, source_path, _frontend_argv(args),
        source_snapshots=trace.raw_bytes_by_path, source_revisions=trace.revision_vector,
    )
    session.module = module
    if (
        session.captured is not None
        and session.captured.authority.program.digest != built.program.digest
    ):
        session.captured = None


def _run_root(session: ReplSession, run_id: str) -> Path:
    if (
        not run_id
        or run_id in {".", ".."}
        or Path(run_id).name != run_id
        or "\x00" in run_id
    ):
        raise ReplRefusal("repl_run_not_found", "run id is not a single path component")
    runs_root = session.state_dir or session.workspace / ".orchestrate" / "runs"
    return runs_root / run_id


def _module_for_attachment(
    session: ReplSession,
    header: Any,
) -> LoadedModule:
    if session.module is not None:
        return session.module
    if "resume_request" not in header:
        raise ReplRefusal(
            "resume_request_missing", "run header has no durable rebuild request"
        )
    from orchestrator.cli.commands.evaluated import _resume_build_request

    request = _resume_build_request(header, session.workspace)
    trace = SourceReadTrace()
    built: ClosedProgramBuildResult = prepare_closed_program_bundle(
        request, source_read_trace=trace,
    )
    return LoadedModule(
        built,
        request.source_path,
        _request_frontend_argv(request),
        source_snapshots=trace.raw_bytes_by_path,
        source_revisions=trace.revision_vector,
        source_origin="reconstructed",
    )


def _attach_root(session: ReplSession, run_root: Path) -> None:
    if not run_root.exists():
        raise ReplRefusal("repl_run_not_found", f"run directory not found: {run_root}")
    if not has_evaluated_authority(run_root):
        raise ReplRefusal(
            "repl_profile_unsupported", "run does not use evaluated execution"
        )
    try:
        refuse_retired_run_target(run_root)
    except RunTargetRetiredError as exc:
        raise ReplRefusal(exc.code, str(exc)) from exc
    authority, snapshot = load_run_for_capture(run_root)
    module = _module_for_attachment(session, authority.header)
    if authority.program.digest != module.build.program.digest:     # the run's current program (C10)
        session.captured = None
        raise ReplRefusal(
            "resume_program_changed", "current program differs from the run's program in force"
        )
    captured = capture_run_environment(authority, snapshot)
    session.module = module
    session.captured = captured


def _print_value(value: Any, type_ref: Any) -> None:
    data = value.json_value()
    if sys.stdout.isatty():
        print(terminal_safe_json(data, sort_keys=True, separators=(",", ":")))
    else:
        print(canonical_json_bytes(data).decode("utf-8"))
    print(f": {render_type_ref(type_ref)}")


def _binding_lines(captured: CapturedRun, module: LoadedModule) -> list[str]:
    visible = visible_bindings(captured)
    refs = binding_type_refs(module, visible)
    frames = []
    frame = captured.environment
    owners: dict[str, Any] = {}
    while frame is not None:
        frames.append(frame)
        for name in frame.bindings:
            if not name.startswith("%"):
                owners.setdefault(name, frame)
        frame = frame.parent
    lines = []
    emitted: set[str] = set()
    for frame in reversed(frames):
        for name in frame.bindings:
            if name.startswith("%") or owners.get(name) is not frame or name in emitted:
                continue
            emitted.add(name)
            type_ref = refs.get(name)
            rendered = (
                render_type_ref(type_ref)
                if type_ref is not None
                else canonical_json_bytes(
                    _strip_provenance(visible[name].descriptor)
                ).decode("utf-8")
            )
            lines.append(f"{name} : {rendered}")
    lines.extend((f"position: {captured.position}", f"run: {captured.authority.header['run_id']}"))
    return lines


def _result_file(captured: CapturedRun, name: str | None) -> Path:
    """The result file a performed binding, or the entry result, was read from."""
    if name is None:
        if captured.result is None:
            raise ReplRefusal(
                "repl_no_result", f"entry has no completed result at position {captured.position}"
            )
        value, label = captured.result, "the entry result"
    else:
        visible = visible_bindings(captured)
        if name not in visible:
            raise ReplRefusal("name_unknown", f"`{name}` is not a captured binding")
        value, label = visible[name], f"`{name}`"
    locator = value.committed_result_path
    root = captured.authority.header.get("result_root")
    if locator is None or root is None or not locator.startswith(f"{root}/"):
        raise ReplRefusal(
            "repl_no_result_file", f"{label} has no result file"
        )
    return captured.authority.run_root / locator[len(root) + 1:]


def _parse_command(parser: argparse.ArgumentParser, argv: list[str]) -> Any | None:
    stdout, stderr = StringIO(), StringIO()
    try:
        with redirect_stdout(stdout), redirect_stderr(stderr):
            parsed = parser.parse_args(argv)
    except SystemExit as exc:
        if exc.code == 0:
            print(stdout.getvalue(), end="")
            return None
        detail = stderr.getvalue().strip().splitlines()
        raise ReplRefusal(
            "repl_command_invalid", detail[-1] if detail else "invalid command arguments"
        ) from None
    return parsed


def _run(session: ReplSession, tail: list[str]) -> None:
    if session.module is None:
        raise ReplRefusal("repl_module_required", "load a workflow before :run")
    from orchestrator.cli.main import create_parser
    from orchestrator.cli.commands.run import run_workflow

    argv = ["run", str(session.module.source_path), *session.module.frontend_argv, *tail]
    if session.state_dir is not None and not any(
        token == "--state-dir" or token.startswith("--state-dir=") for token in tail
    ):
        argv.extend(("--state-dir", str(session.state_dir)))
    parsed = _parse_command(create_parser(), argv)
    if parsed is None:
        return
    parsed.terminal_lines = True  # the REPL is interactive: `:run` prints the run's terminal lines
    result = run_workflow(parsed)
    if result.run_id is not None and result.run_root is not None:
        try:
            _attach_root(session, result.run_root)
        except (OSError, UnicodeError, ValueError) as exc:
            _report_error(exc)
        print(f"run_id: {result.run_id}")
        print(f"exit_code: {result.exit_code}")
    else:
        print(f"run_id: none")
        print(f"exit_code: {result.exit_code}")


def _dispatch(session: ReplSession, line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return True
    if not stripped.startswith(":"):
        if session.captured is None:
            raise ReplRefusal("repl_not_attached", "attach to an evaluated run first")
        if session.module is None:
            raise ReplRefusal("repl_module_required", "load a workflow before entering expressions")
        value, typed = evaluate_repl_expression(stripped, session.module, session.captured)
        _print_value(value, typed.type_ref)
        return True

    parts = stripped.split(maxsplit=1)
    command = parts[0]
    remainder = parts[1] if len(parts) == 2 else ""
    if command in {":browse", ":info", ":source", ":type"}:
        if session.module is None:
            raise ReplRefusal("repl_module_required", "load a workflow before module inspection")
        if command == ":browse":
            if remainder:
                raise ReplRefusal("repl_command_invalid", ":browse takes no arguments")
            print(browse_module(session.module))
        elif command == ":type":
            typed, _, _ = typecheck_repl_expression(remainder, session.module, session.captured)
            print(f"type: {render_type_ref(typed.type_ref)}")
            pending = unresolved_effect_calls(typed.effect_summary, session.module.typed_program.procedures)
            if pending:
                print(f"effects: incomplete ({', '.join(pending)}); known {render_effect_set(typed.effect_summary.transitive_effects)}")
            else:
                print(f"effects: {render_effect_set(typed.effect_summary.transitive_effects)}")
        else:
            try:
                parsed = read_sexpr_text(remainder, source_path="<repl-command>")
            except LispFrontendCompileError:
                raise ReplRefusal("repl_command_invalid", f"{command} requires exactly one symbol") from None
            if len(parsed.items) != 1 or not isinstance(parsed.items[0], SymbolAtom):
                raise ReplRefusal("repl_command_invalid", f"{command} requires exactly one symbol")
            inspect = inspect_name if command == ":info" else source_name
            print(inspect(session.module, parsed.items[0].value))
        return True
    words = shlex.split(remainder)
    if command == ":quit":
        if words:
            raise ReplRefusal("repl_command_invalid", ":quit takes no arguments")
        return False
    if command == ":help":
        if words:
            raise ReplRefusal("repl_command_invalid", ":help takes no arguments")
        print(
            ":load PATH [frontend flags]   load or replace a Workflow Lisp module\n"
            ":run [--input NAME=VALUE] [--input-file JSON] [run flags]\n"
            ":attach RUN_ID               attach to a checked evaluated run\n"
            ":bindings                    list captured lexical bindings and types\n"
            ":result                      show the completed entry result\n"
            ":where [NAME]                result file of a performed binding, or of the entry result\n"
            ":browse                      list visible module declarations\n"
            ":info NAME                   inspect every matching declaration contract\n"
            ":source NAME                 show the retained authored declaration\n"
            ":type EXPR                   analyze expression type and effects\n"
            ":help                        show this help\n"
            ":quit                        exit the REPL\n"
            "Any other nonempty line is one pure Workflow Lisp expression.\n"
            f"Inspection coverage: {COVERAGE}.\n"
            f"Excluded: {EXCLUSIONS}."
        )
        return True
    if command == ":load":
        args = _parse_command(_load_parser(), words)
        if args is not None:
            _load_module(session, args)
        return True
    if command == ":run":
        _run(session, words)
        return True
    if command == ":attach":
        if len(words) != 1:
            raise ReplRefusal("repl_command_invalid", ":attach requires one run id")
        _attach_root(session, _run_root(session, words[0]))
        return True
    if command == ":bindings":
        if words:
            raise ReplRefusal("repl_command_invalid", ":bindings takes no arguments")
        if session.captured is None or session.module is None:
            raise ReplRefusal("repl_not_attached", "attach to an evaluated run first")
        print("\n".join(_binding_lines(session.captured, session.module)))
        return True
    if command == ":result":
        if words:
            raise ReplRefusal("repl_command_invalid", ":result takes no arguments")
        if session.captured is None or session.module is None:
            raise ReplRefusal("repl_not_attached", "attach to an evaluated run first")
        if session.captured.result is None:
            raise ReplRefusal(
                "repl_no_result",
                f"entry has no completed result at position {session.captured.position}",
            )
        signature = session.module.typed_program.entry.signature
        _print_value(session.captured.result, signature.return_type_ref)
        return True
    if command == ":where":
        if len(words) > 1:
            raise ReplRefusal("repl_command_invalid", ":where takes at most one binding name")
        if session.captured is None or session.module is None:
            raise ReplRefusal("repl_not_attached", "attach to an evaluated run first")
        print(_result_file(session.captured, words[0] if words else None))
        return True
    raise ReplRefusal("repl_command_unknown", f"unknown command {command}")


def _start_session(session: ReplSession, args: Any) -> None:
    run_root = _run_root(session, args.run_id) if args.run_id else None
    if args.workflow:
        if run_root is not None:
            refuse_retired_run_target(run_root)
        _load_module(session, args)
    if run_root is not None:
        _attach_root(session, run_root)


def repl_workflow(args: Any) -> int:
    """Load and inspect an evaluated Workflow Lisp module interactively."""
    session = ReplSession(
        workspace=Path.cwd(),
        state_dir=Path(args.state_dir).expanduser().resolve() if args.state_dir else None,
    )
    try:
        _start_session(session, args)
    except LispFrontendCompileError as exc:
        _show_compile_error(exc)
        return 2
    except (OSError, UnicodeError, ValueError) as exc:
        _report_error(exc, fallback="repl_startup_failed")
        return 2
    except Exception as exc:
        _report_error(exc, fallback="repl_internal_error")
        return 1

    tty = sys.stdin.isatty()
    if tty:
        try:
            import readline  # noqa: F401
        except ImportError:
            pass
    while True:
        try:
            line = input("orc> " if tty else "")
        except EOFError:
            return 0
        try:
            if not _dispatch(session, line):
                return 0
        except LispFrontendCompileError as exc:
            _show_compile_error(exc)
        except (OSError, UnicodeError, ValueError) as exc:
            _report_error(exc)
        except Exception as exc:
            _report_error(exc, fallback="repl_internal_error")
            return 1
