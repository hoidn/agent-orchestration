"""The pure public run slice for checked Workflow Lisp programs."""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import ExitStack, nullcontext
from dataclasses import replace
import os
import hashlib
import logging
from argparse import Namespace
from pathlib import Path, PurePosixPath
from typing import Any

from orchestrator._common.retry_policy import DEFAULT_DELAY_MS
from orchestrator.cli.progress import TerminalReporter, say
from orchestrator.state import StateManager
from orchestrator.run_lock import workspace_run_lock, reserved_run_writer_lock, ReservedRunRootError, run_root_matches_fd
from orchestrator.workflow.workspace_files import WorkspaceFiles
from orchestrator.workflow.evaluated.authority import (
    publish_run_authority, load_run_authority, load_run_header, refuse_retired_run_target,
)
from orchestrator.workflow.evaluated.closure import FrozenBaselineRefused
from orchestrator.workflow.evaluated.commands import workspace_relative_path
from orchestrator.workflow.evaluated.effect_inputs import _PreflightRefusal, require_text_routes
from orchestrator.workflow.evaluated.interpreters import check_command_interpreter
from orchestrator.workflow.run_ref.contracts import canonical_sha256
from orchestrator.workflow.evaluated.machine import _checked_sites, site_classes
from orchestrator.workflow.evaluated.memo import current_digest, read_memo, remember_tables
from orchestrator.workflow.evaluated.runtime import execute_pure_resume, execute_pure_run
from orchestrator.workflow.evaluated.spend_cap import pending_attempts
from orchestrator.workflow.evaluated.values import coerce_evaluated_value
from orchestrator.workflow.signatures import (
    WorkflowSignatureError,
    bind_workflow_inputs,
)
from orchestrator.workflow.type_descriptor import transport_schema_for_descriptor
from orchestrator.workflow_lisp.build import FrontendBuildRequest
from orchestrator.workflow_lisp.closed.artifact import (
    ConfinedRunRefUnavailable, build_closed_program_bundle, prepare_closed_program_bundle,
    refuse_confined_run_ref_sites, require_extern_targets, require_provider_adapters,
)
from orchestrator.workflow_lisp.diagnostics import LispFrontendCompileError, render_diagnostic
from orchestrator.workflow_lisp.reader import SourceReadTrace


logger = logging.getLogger(__name__)


def bind_program_inputs(
    program: Any,
    provided: Mapping[str, Any],
    *,
    workspace: Path,
) -> dict[str, Any]:
    """Validate CLI values, defaults and existence-bearing paths at the boundary."""
    params = dict(program.tree["params"])
    defaults = program.tree.get("defaults", {})
    schemas = {
        name: {
            **transport_schema_for_descriptor(
                descriptor, allow_nested_structures=True
            ),
            **({"default": defaults[name]} if name in defaults else {}),
        }
        for name, descriptor in params.items()
    }
    validated = bind_workflow_inputs(
        schemas, provided, workspace, finite_floats=True
    )
    bound: dict[str, Any] = {}
    for name, descriptor in params.items():
        try:
            bound[name] = coerce_evaluated_value(
                validated[name], descriptor, context=f"input {name}"
            ).json_value()
        except (TypeError, ValueError) as exc:
            raise WorkflowSignatureError(
                f"Workflow input binding failed: {exc}",
                context={"scope": "workflow_inputs", "input": name, "reason": "invalid_value"},
            ) from exc
    return bound


def _request(args: Any, workflow_path: Path, workspace: Path) -> FrontendBuildRequest:
    from orchestrator._common.safe_tree import resolve_path_preserving_fd

    def optional_path(name: str) -> Path | None:
        value = getattr(args, name, None)
        return resolve_path_preserving_fd(value) if value else None

    return FrontendBuildRequest(
        source_path=workflow_path,
        source_roots=tuple(
            resolve_path_preserving_fd(path)
            for path in (getattr(args, "source_root", None) or ())
        ),
        entry_workflow=getattr(args, "entry_workflow", None),
        provider_externs_path=optional_path("provider_externs_file"),
        prompt_externs_path=optional_path("prompt_externs_file"),
        imported_workflow_bundles_path=optional_path("imported_workflow_bundles_file"),
        command_boundaries_path=optional_path("command_boundaries_file"),
        workspace_root=workspace,
    )


def _locator(path: Path, workspace: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(workspace.resolve()).as_posix()
    except ValueError:
        return resolved.as_posix()


def capture_resume_request(args: Any, request: FrontendBuildRequest, workspace: Path, *, logical: bool = False) -> dict[str, Any]:
    """Capture the effective request and explicit inputs before applying defaults."""
    from orchestrator.cli.commands.run import parse_inputs
    locator = _durable_locator if logical else _locator
    recipe = {
        field: locator(getattr(request, field), workspace) if getattr(request, field) is not None else None
        for field in ("provider_externs_path", "prompt_externs_path", "imported_workflow_bundles_path", "command_boundaries_path")
    }
    input_file = getattr(args, "logical_input_file", None) if logical else getattr(args, "input_file", None)
    recipe.update(
        source_roots=[locator(path, workspace) for path in request.source_roots],
        entry_workflow=request.entry_workflow,
        input_file=locator(Path(input_file), workspace) if input_file else None,
        input_overrides=parse_inputs(Namespace(input=getattr(args, "input", None))),
    )
    return recipe


def _recipe_path(locator: str | None, workspace: Path) -> Path | None:
    return workspace / locator if locator is not None else None


def _bind_recipe(program: Any, recipe: Mapping[str, Any], workspace: Path, run_files=None) -> dict[str, Any]:
    input_path = _recipe_path(recipe["input_file"], workspace)
    return _bind_with_input_file(program, _resume_physical_path(input_path, run_files), input_path,
                                 recipe["input_overrides"], workspace)


def _bind_with_input_file(program, physical: Path | None, named: Path | None, overrides, workspace):
    """Bind the input file's values with `overrides` over them; a binding failure caused by a value from the file
    (an undeclared name, a value that fails its contract) names the file, as `named` (design E1)."""
    from orchestrator.cli.commands.run import parse_inputs
    from_file = parse_inputs(Namespace(input_file=str(physical) if physical is not None else None))
    try:
        return bind_program_inputs(program, {**from_file, **overrides}, workspace=workspace)
    except WorkflowSignatureError as exc:
        context = exc.error["context"]
        culprits = context.get("inputs") or [context.get("input")]
        if not any(name in from_file and name not in overrides for name in culprits):
            raise
        raise WorkflowSignatureError(f"{exc} (from the input file {named})", context=context) from exc


def _resume_build_request(header: Mapping[str, Any], workspace: Path, run_files=None) -> FrontendBuildRequest:
    recipe = header["resume_request"]
    return FrontendBuildRequest(
        source_path=_resume_physical_path(_recipe_path(header["workflow_file"], workspace), run_files),
        source_roots=tuple(_resume_physical_path(_recipe_path(root, workspace), run_files) for root in recipe["source_roots"]),
        entry_workflow=recipe["entry_workflow"],
        workspace_root=workspace,
        **{field: _resume_physical_path(_recipe_path(recipe[field], workspace), run_files) for field in (
            "provider_externs_path", "prompt_externs_path", "imported_workflow_bundles_path", "command_boundaries_path")},
    )


class _ResumeRefusal(ValueError):
    def __init__(self, code: str, message: str, **details: Any):
        self.code = code
        self.__dict__.update(details)
        super().__init__(message)


def _require_matching_result_root(header: Mapping[str, Any], run_root: Path, workspace: Path) -> None:
    if "result_root" not in header:
        return
    current = workspace_relative_path(Path(workspace).resolve(), Path(run_root))
    if current != header["result_root"]:
        raise _ResumeRefusal(
            "resume_result_root_changed",
            f"run root {current!r} differs from the run header result_root {header['result_root']!r}",
            recorded_workspace=_recorded_workspace(run_root, header["result_root"]),
        )


def _recorded_workspace(run_root: Path, result_root: str) -> str | None:
    """The workspace a run was recorded in, when the run root ends with its recorded relative path (no `..`)."""
    parts = PurePosixPath(result_root).parts
    root = Path(os.path.abspath(run_root))
    if ".." in parts or root.parts[-len(parts):] != parts:
        return None
    return str(root.parents[len(parts) - 1])


def prepare_evaluated_resume(run_root: Path, *, workspace: Path, force_restart=False,
                             run_ref_root=None, run_files=None):
    """Read-only ordinary rebuild and input preflight, shared by resume and host writes."""
    if run_files is not None:
        from orchestrator.workflow.evaluated.authority import _require_retained_root
        _require_retained_root(run_files)
    refuse_retired_run_target(run_root, run_files)
    header = load_run_header(run_root, run_files=run_files)
    if "resume_request" not in header:
        raise _ResumeRefusal("resume_request_missing", "run header has no durable rebuild request")
    if force_restart:
        raise _ResumeRefusal("evaluated_execution_unavailable", "force restart is unavailable for evaluated execution")
    if run_ref_root is not None:
        from orchestrator.cli.run_ref_root import resolve_run_ref_root
        selected_root = resolve_run_ref_root(run_ref_root).as_posix()
        if selected_root != header.get("run_ref_root", selected_root):
            raise _ResumeRefusal(
                "resume_run_ref_root_changed",
                "explicit run-reference root differs from the run header",
            )
    _require_matching_result_root(header, run_root, workspace)
    request = _resume_build_request(header, workspace, run_files)
    if "source_revision" in header:
        return _prepare_editable_resume(run_root, header, request, workspace, run_files)
    fresh = prepare_closed_program_bundle(request, source_read_trace=SourceReadTrace())
    refuse_confined_run_ref_sites(fresh.program)
    if fresh.program.digest != current_digest(run_root, header["program_digest"], run_files=run_files):
        raise _ResumeRefusal("resume_program_changed", "current program differs from the run's program in force",
                             fresh_program=fresh.program, fresh_provider_io=fresh.provider_io)
    inputs = _checked_inputs(fresh.program, header, workspace, run_files)
    authority = load_run_authority(run_root, header=header, run_files=run_files)
    remember_tables(authority)           # read_memo, at every effect start, parses no artifact again
    provider_io = fresh.provider_io.bind(authority.program)
    return authority, inputs, provider_io


def _prepare_editable_resume(run_root, header, request, workspace, run_files):
    from orchestrator.workflow.evaluated.live_source import rebuild

    authority = load_run_authority(run_root, header=header, run_files=run_files)
    fresh = rebuild(request, authority.source_bundle)
    refuse_confined_run_ref_sites(fresh.program)
    if fresh.program.digest != authority.program.digest:
        raise _ResumeRefusal("resume_pinned_program_changed", "pinned build differs from the program in force")
    inputs = _checked_inputs(fresh.program, header, workspace, run_files)
    remember_tables(authority)
    return authority, inputs, fresh.provider_io.bind(authority.program)


def _checked_inputs(program, header, workspace, run_files):
    """Resume step 8: the recipe's inputs bound against `program`, equal to the header's digest."""
    inputs = _bind_recipe(program, header["resume_request"], workspace, run_files)
    if canonical_sha256(inputs) != header["input_digest"]:
        recorded = header.get("bound_inputs", {})
        raise _ResumeRefusal("resume_inputs_changed", "current bound inputs differ from the run header",
                             changed_inputs=sorted(name for name in {*recorded, *inputs} if recorded.get(name) != inputs.get(name)))
    return inputs


def candidate_preflight(refusal, run_root: Path, workspace: Path, run_files=None):
    """Resume steps 8 and 9 for the fresh program a `resume_program_changed` refusal carries, read-only and only
    after that refusal is decided: (authority, candidate, inputs, provider_io) for planning (rebase.py)."""
    header = load_run_header(run_root, run_files=run_files)
    inputs = _checked_inputs(refusal.fresh_program, header, workspace, run_files)
    authority = load_run_authority(run_root, header=header, run_files=run_files)
    remember_tables(authority)
    return authority, refusal.fresh_program, inputs, refusal.fresh_provider_io.bind(refusal.fresh_program)


def _plan_or_reason(compute):
    """The plan printed with a refusal, or the error that is the reason none can be shown: a coded one, or an
    `OSError` or `ValueError`, which the preflight reports as `resume_preflight_failed`. That refusal's own code and
    exit status do not change. Any other error is a defect, not a reason, and propagates."""
    try:
        return compute()
    except Exception as failure:
        if not (getattr(failure, "code", None) or isinstance(failure, (OSError, ValueError))):
            raise
        return failure


def _edit_plan(exc, run_root, workspace, run_files):
    """Steps 8 to 10 on the fresh program, for the text of a `resume_program_changed` refusal (design §6, step 7)."""
    from orchestrator.workflow.evaluated.rebase import compute_plan
    if getattr(exc, "code", None) != "resume_program_changed" or not hasattr(exc, "fresh_program"):
        return None

    def compute():
        authority, candidate, inputs, provider_io = candidate_preflight(exc, run_root, workspace, run_files)
        return compute_plan(authority, candidate, inputs, workspace=workspace, provider_io=provider_io)
    return _plan_or_reason(compute)


def _divergence_plan(exc, authority, inputs, workspace, provider_io):
    """The plan printed beside `invalidate` when a committed step's input changed under the run's program."""
    from orchestrator.workflow.evaluated.rebase import compute_plan
    if getattr(exc, "code", None) != "effect_input_diverged":
        return None
    snapshot = _memo_or_none(authority)
    if snapshot is None or getattr(exc, "identity", None) not in snapshot.active_commits:
        return None
    return _plan_or_reason(lambda: compute_plan(authority, authority.program, inputs, workspace=workspace,
                                                provider_io=provider_io, diverged=exc))


def chat_flags(flag) -> tuple[bool, bool]:
    """(open input, interactive task turns) of the parsed `--chat` value: None (neither flag given) opens input and
    keeps calls headless, True (`--chat`) also asks for interactive task turns, and False (`--no-chat`, or a caller
    that sets nothing) asks for neither (design dashboard_chat I1)."""
    return flag is not False, flag is True


def resume_evaluated_workflow(run_root: Path, *, workspace: Path, force_restart: bool = False, run_ref_root: str | None = None, run_files: WorkspaceFiles | None = None, stream_output: bool = True, quiet: bool = False, state_dir: str | None = None, terminal_lines: bool = False, max_cost_usd: float | None = None, accept_changes: bool | str = False, chat: bool = False, interactive: bool = False, max_retries: int = 0, retry_delay_ms: int = DEFAULT_DELAY_MS, snapshots: Path | None = None, provider_slots: int = 3) -> int:
    """Rebuild and compare before loading the stored program, pins or memo.

    `terminal_lines` (the command line sets it) prints progress, recovery lines and the result;
    `max_cost_usd` is this invocation's spend cap, `max_retries` and `retry_delay_ms` its retry policy (retry.py),
    `chat` its open-input launch, `interactive` its request for interactive task turns (`chat_flags`) and
    `snapshots` its `--snapshots DIR`, none stored. `accept_changes` is the bare flag (True) or a plan token
    (`--accept-changes=TOKEN`): the plan it names is accepted before anything is evaluated (C10).
    """
    reporter = TerminalReporter(run_root.name, run_root, workspace=workspace, quiet=quiet, state_dir=state_dir,
                                enabled=terminal_lines)
    token = accept_changes if isinstance(accept_changes, str) else None
    try:
        if accept_changes and "source_revision" in load_run_header(run_root, run_files=run_files):
            raise _ResumeRefusal("resume_editable_acceptance", "editable runs require live source confirmation")
        authority, inputs, provider_io = _prepared(run_root, workspace, token, reporter, force_restart=force_restart,
                                                   run_ref_root=run_ref_root, run_files=run_files)
        authority = replace(authority, accept_changes=bool(accept_changes), plan_accepted=token is not None)
        _warn_changed_interpreters(authority)
        from orchestrator.workflow.evaluated.observer import launch_notices
        for notice in launch_notices(authority.program):
            say(notice)
        reporter.announce(lazy=True)
        planned = authority
        exit_code, _ = _execute_reported(
            reporter, execute_pure_resume, authority, inputs, stored_program=authority.program,
            plan_for=lambda exc: _divergence_plan(exc, planned, inputs, workspace, provider_io),
            spend_cap_usd=max_cost_usd, retry_policy=(max_retries, retry_delay_ms), snapshot_root=snapshots,
            run_id=run_root.name, workspace=workspace, provider_io=provider_io, stream_output=stream_output,
            chat=chat, interactive=interactive, provider_slots=provider_slots)
        return exit_code
    except LispFrontendCompileError as exc:
        for diagnostic in exc.diagnostics:
            logger.error(render_diagnostic(diagnostic))
        if getattr(exc, "pinned_configuration_changed", False):
            reporter.error(exc, **_stored_context(exc, run_root, run_files))
        return 2
    except (OSError, UnicodeError, ValueError, ReservedRunRootError, _PreflightRefusal) as exc:
        # a coded preflight refusal also comes from the strict pass of an acceptance (rebase.accept_plan)
        logger.error("[%s] %s", getattr(exc, "code", "resume_preflight_failed"), exc)
        plan = getattr(exc, "plan", None) or _edit_plan(exc, run_root, workspace, run_files)
        reporter.error(exc, plan=plan, snapshot=getattr(exc, "snapshot", None), authority=getattr(exc, "authority", None),
                       **_stored_context(exc, run_root, run_files))
        return 2


def _prepared(run_root, workspace, token, reporter, *, run_files, **options):
    """Steps 1 to 10 of resume preflight; with a token, the plan it names accepted first (steps 10 and 11).

    Without a token an edited program refuses at step 7, as before. With one the fresh program is the candidate:
    `rebase.accept_plan` recomputes the plan, compares the token and writes; the bare flag never reaches it."""
    from orchestrator.workflow.evaluated.rebase import accept_plan
    try:
        authority, inputs, provider_io = prepare_evaluated_resume(run_root, workspace=workspace, run_files=run_files,
                                                                  **options)
        candidate = authority.program
    except ValueError as exc:
        if token is None or getattr(exc, "code", None) != "resume_program_changed" or not hasattr(exc, "fresh_program"):
            raise
        authority, candidate, inputs, provider_io = candidate_preflight(exc, run_root, workspace, run_files)
    require_provider_adapters(candidate)
    if token is None:
        return authority, inputs, provider_io
    try:
        current = accept_plan(authority, candidate, inputs, token, workspace=workspace, provider_io=provider_io,
                              report=reporter.accepted)
    except ValueError as exc:
        exc.program_edited = candidate is not authority.program     # the recovery lines restore the source first
        raise
    return current, inputs, provider_io.bind(current.program)


def _preflight_managed_launch(program, interactive, workspace):
    from orchestrator.workflow.evaluated.live_interaction import preflight_managed
    from orchestrator.workflow.evaluated.live_profiles import IntegratedManagedAdapter
    from orchestrator.workflow.evaluated.parallel import has_managed

    if has_managed(program):
        preflight_managed(program, checked_classes=site_classes(program),
                          adapter=IntegratedManagedAdapter(), interactive=interactive, workspace=workspace)


def _build_for_launch(request, source_read_trace, *, reserved, editable):
    builder = prepare_closed_program_bundle if reserved else build_closed_program_bundle
    with source_read_trace.scoped() if editable else nullcontext():
        built = builder(request, source_read_trace=source_read_trace)
    source_bundle = None
    if editable:
        from orchestrator.workflow.evaluated.live_source import capture

        source_bundle = capture(request, built, source_read_trace)
    return built, source_bundle


def run_evaluated_workflow(
    args: Any,
    *,
    workspace: Path,
    workflow_path: Path,
    logical_workflow_path: Path | None,
    run_id: str | None,
    source_read_trace: SourceReadTrace,
    expected_run_identity: tuple[int, int] | None = None,
    reserved_run_fd: int | None = None,
    published=None,
) -> tuple[int, str | None, Path | None, Mapping[str, Any]]:
    """Build and run an evaluated target without entering legacy run state."""
    reserved = expected_run_identity is not None or reserved_run_fd is not None
    request, logical, resume_request = _capture_run_request(args, workflow_path, workspace, reserved)
    try:
        editable = getattr(args, "editable", False)
        source_read_trace = source_read_trace or SourceReadTrace()
        built, source_bundle = _build_for_launch(request, source_read_trace, reserved=reserved, editable=editable)
        refuse_confined_run_ref_sites(built.program)
    except LispFrontendCompileError as exc:
        for diagnostic in exc.diagnostics:
            logger.error(render_diagnostic(diagnostic))
        return 2, None, None, {}
    except ConfinedRunRefUnavailable as exc:
        logger.error("[%s] %s", exc.code, exc)
        return 2, None, None, {}
    _show_compile_warnings(built, args)
    bound_inputs = _bind_launch_inputs(built.program, args, resume_request, workspace, reserved)
    if _externs_unresolved(built, request):
        return 2, None, None, {}
    from orchestrator.workflow.evaluated.observer import require_enabled, launch_notices
    try:
        interactive = getattr(args, 'chat', False) is True
        require_enabled(built.program, interactive=interactive)
        require_text_routes(built.program, chat=chat_flags(getattr(args, "chat", False))[0])
        _preflight_managed_launch(built.program, interactive, workspace)
    except (ValueError, _PreflightRefusal) as exc:
        logger.error("[%s] %s", getattr(exc, 'code', 'observer_preflight_failed'), exc)
        return 2, None, None, {}
    for notice in launch_notices(built.program):
        say(notice)
    if getattr(args, "dry_run", False):
        _describe_dry_run_access(built.program)
        if getattr(args, "terminal_lines", False):
            say(f"checked {built.program.tree['entry']}  {len(built.program.sites)} effect sites")
        return 0, None, None, {}

    state_manager = StateManager(
        workspace=workspace,
        state_dir=Path(args.state_dir).expanduser().resolve()
        if getattr(args, "state_dir", None) else None,
        run_id=run_id,
    )
    source_bytes = source_read_trace.raw_bytes_by_path[workflow_path]
    workflow_file = _run_source_locator(logical, workspace, reserved, logical_workflow_path)
    try:
        with ExitStack() as locks:
            locks.enter_context(workspace_run_lock(workspace, state_manager.run_id))
            run_files = _reserved_files(locks, state_manager.run_root, expected_run_identity, reserved_run_fd) if reserved else None
            with publish_run_authority(
                state_manager.run_root,
                built.program,
                run_id=state_manager.run_id,
                workflow_file=workflow_file,
                workflow_checksum="sha256:" + hashlib.sha256(source_bytes).hexdigest(),
                bound_inputs=bound_inputs,
                resume_request=resume_request,
                run_ref_root=getattr(args, "run_ref_root", None),
                run_files=run_files,
                result_root=workspace_relative_path(state_manager.workspace, state_manager.run_root),
                workspace=workspace,
                published=published,
                source_bundle=source_bundle,
                source_build=built if editable else None,
            ) as authority:
                reporter = TerminalReporter(state_manager.run_id, state_manager.run_root, workspace=workspace,
                                            quiet=getattr(args, "quiet", False), state_dir=getattr(args, "state_dir", None),
                                            enabled=getattr(args, "terminal_lines", False))
                reporter.announce()
                _notice_earlier_run(reporter, args, state_manager, workflow_file, resume_request, built.program.digest)
                chat, interactive = chat_flags(getattr(args, "chat", False))
                exit_code, value = _execute_reported(
                    reporter, execute_pure_run, authority, bound_inputs,
                    spend_cap_usd=getattr(args, "max_cost_usd", None),
                    retry_policy=retry_policy(getattr(args, "max_retries", None), getattr(args, "retry_delay", None)),
                    snapshot_root=getattr(args, "snapshots", None),
                    provider_slots=getattr(args, "provider_slots", 3),
                    run_id=state_manager.run_id, workspace=workspace, provider_io=built.provider_io,
                    stream_output=not getattr(args, "quiet", False), chat=chat, interactive=interactive)
                return exit_code, state_manager.run_id, state_manager.run_root, _run_outputs(exit_code, value)
    except FrozenBaselineRefused as exc:
        logger.error("[%s] %s", exc.code, exc)
        return 2, None, None, {}
    finally:
        state_manager.close()


def _describe_dry_run_access(program) -> None:
    nodes, _, timing = _checked_sites(program)
    sites = nodes.values()
    for identity, node in nodes.items():
        if "result_mode" in node:
            say(f"[provider_result_mode] {identity} | {node['result_mode']}")
    for site, (node, activation) in timing.items():
        prefix = " / ".join(activation)
        if "guard" in node:
            guard = node["guard"]
            cap = node["budget"]["v"]
            predicate = node["body"]["value"]["site"]
            say(f"[timing] {site} | {prefix} / {predicate} | {prefix} / {guard['deadline_site']} | "
                f"per activation {cap} checks, {cap - 1} deadlines, 1 body entry at most, "
                f"{guard['interval_ms']} ms between checks")
        else:
            timer = node["timer"]
            targets = [f"{prefix} / {timer['source_site']}"]
            if "source_turn" in timer:
                targets.append(f"{prefix} / {timer['source_turn']}")
            targets += [key for key in nodes if key.startswith(f"{prefix} / {timer['visit_site']} / ")]
            say(f"[timing] {site} | {' | '.join(targets)} | {prefix} / {timer['visit_site']} | "
                f"{prefix} / {timer['action_site']} | at most {timer['max_visits']} visits per activation, "
                f"every {timer['interval_ms']} ms")
    if timing:
        _describe_timing_profiles(sites, timing)
        say("[timing] Physical retries are separate.")
    providers = {node['provider'] for node in sites if node['class'] in {'provider', 'provider_phased'}}
    providers.update(name for node in sites if node['class'] == 'agent_turn' for name in node['origins'])
    if providers:
        say("[provider_dry_run_access] Host access for provider templates " +
            ", ".join(repr(name) for name in sorted(providers)))
    if any(node['class'] == 'command' for node in sites):
        say("[command_dry_run_access] Ordinary commands retain host access.")


def _describe_timing_profiles(sites, timing) -> None:
    turns = [node for node in sites if node.get("timing_role") in {"predicate", "monitor"}]
    if any("slash_command" not in node["prompt"] for node in turns):
        say("[timing] Guard predicates and prompt monitors require restricted Pi.")
    if any("slash_command" in node["prompt"] for node in turns):
        say("[timing] Native checker turns require restricted Codex.")
    if any(node.get("timer", {}).get("action") == "steer" for node, _ in timing.values()):
        say("[timing] Steering requires managed Codex.")


def _notice_earlier_run(reporter, args, state_manager, workflow_file, resume_request, program_digest) -> None:
    """The lines naming a stopped run of this workflow that `resume` could continue (`earlier_run_lines`); none for
    a library caller, under `--quiet` or under `--log-level error`, where the workspace is not read for them."""
    from orchestrator.cli.earlier_run import earlier_run_lines
    if not getattr(args, "terminal_lines", False) or getattr(args, "quiet", False) or getattr(args, "log_level", None) == "error":
        return
    reporter.notice(*earlier_run_lines(
        state_manager.runs_root, run_id=state_manager.run_id, workflow_file=workflow_file,
        entry_workflow=resume_request["entry_workflow"], program_digest=program_digest,
        workspace=reporter.workspace, state_dir=getattr(args, "state_dir", None), launcher=reporter.launcher))


def _durable_locator(path: Path, workspace: Path) -> str:
    resolved = Path(os.path.abspath(path))
    try:
        return resolved.relative_to(workspace).as_posix()
    except ValueError:
        return resolved.as_posix()


def _bind_launch_inputs(program, args, recipe, workspace, reserved):
    if reserved:
        return _bind_initial_inputs(program, args, recipe, workspace)
    return _bind_recipe(program, recipe, workspace)


def _externs_unresolved(built, request) -> bool:
    """Design E2, after binding and before any run state or call: log one diagnostic per missing prompt file or
    unknown template that the program's provider sites use; True when there was one."""
    try:
        require_extern_targets(built, request)
    except LispFrontendCompileError as exc:
        for diagnostic in exc.diagnostics:
            logger.error(render_diagnostic(diagnostic))
        return True
    return False


def _bind_initial_inputs(program, args, recipe, workspace):
    input_file = getattr(args, "input_file", None)
    named = getattr(args, "logical_input_file", None) or input_file
    return _bind_with_input_file(program, Path(input_file) if input_file else None, named,
                                 recipe["input_overrides"], workspace)


def _reserved_files(stack, root, identity, fd):
    if identity is None:
        raise ReservedRunRootError(root, "has no reserved identity")
    if fd is None:
        fd = stack.enter_context(reserved_run_writer_lock(root, identity))
    info = os.fstat(fd)
    if (info.st_dev, info.st_ino) != identity or not run_root_matches_fd(root, fd):
        raise ReservedRunRootError(root, "changed before publication")
    owner = WorkspaceFiles(root, root_fd=fd)
    stack.callback(owner.close)
    return owner


def _validate_reserved_pair(args, physical, logical, source, workspace):
    if not isinstance(physical, FrontendBuildRequest) or not isinstance(logical, FrontendBuildRequest):
        raise ValueError("reserved entry requires a complete physical/logical build request pair")
    if physical != _request(args, source, workspace):
        raise ValueError("physical request differs from the effective invocation")
    if not hasattr(args, "logical_input_file"):
        raise ValueError("reserved input-file requires an explicit logical counterpart")
    for name in ("entry_workflow", "boundary_admission_profile", "lint_profile", "workspace_root"):
        if getattr(physical, name) != getattr(logical, name):
            raise ValueError(f"reserved request option differs: {name}")
    if len(physical.source_roots) != len(logical.source_roots):
        raise ValueError("reserved source root multiplicity differs")
    pairs = [(physical.source_path, logical.source_path), *zip(physical.source_roots, logical.source_roots)]
    pairs.extend((getattr(physical, name), getattr(logical, name)) for name in ("provider_externs_path", "prompt_externs_path", "imported_workflow_bundles_path", "command_boundaries_path"))
    pairs.append((getattr(args, "input_file", None), args.logical_input_file))
    anchors = {}
    for physical_path, logical_path in pairs:
        _validate_locator_pair(physical_path, logical_path, workspace, anchors)


def _validate_locator_pair(physical, logical, workspace, anchors):
    from orchestrator.workflow.evaluated.authority import _validate_locator
    if physical is None or logical is None:
        if physical is not None or logical is not None:
            raise ValueError("reserved locator has no counterpart")
        return
    logical = Path(os.path.abspath(logical))
    _validate_locator(_durable_locator(logical, workspace))
    physical = Path(physical)
    parts = physical.parts
    if parts[:4] == ("/", "proc", "self", "fd") and len(parts) >= 5:
        _bind_fd_locator(parts, logical, anchors)
    elif Path(os.path.abspath(physical)) != logical:
        raise ValueError("reserved physical/logical locator differs")


def _resume_physical_path(path: Path | None, run_files: WorkspaceFiles | None) -> Path | None:
    if path is None or run_files is None:
        return path
    try:
        relative = path.relative_to(run_files.workspace)
    except ValueError:
        return path
    return Path(f"/proc/self/fd/{run_files.root_fd}") / relative


def _bind_fd_locator(parts, logical, anchors):
    tail = parts[5:]
    if tail and logical.parts[-len(tail):] != tail:
        raise ValueError("reserved locator leaves differ")
    base = logical.parents[len(tail)-1] if tail else logical
    anchor = parts[:5]
    if anchor in anchors and anchors[anchor] != base:
        raise ValueError("reserved locator order or root differs")
    anchors[anchor] = base


def _capture_run_request(args, source, workspace, reserved):
    request = _request(args, source, workspace)
    logical = request
    if reserved:
        request = getattr(args, "physical_build_request", None)
        logical = getattr(args, "logical_build_request", None)
        _validate_reserved_pair(args, request, logical, source, workspace)
    return request, logical, capture_resume_request(args, logical, workspace, logical=reserved)


def _run_source_locator(request, workspace, reserved, logical_workflow_path):
    from orchestrator.cli.commands.run import _workflow_path_for_state
    if reserved:
        return _durable_locator(request.source_path, workspace)
    return _workflow_path_for_state(workspace, logical_workflow_path or request.source_path)


def _run_outputs(exit_code, value):
    if exit_code != 0:
        return {}
    return dict(value) if isinstance(value, Mapping) else {"__result__": value}


def retry_policy(max_retries: int | None, retry_delay: int | None) -> tuple[int, int]:
    """(max retries, delay in ms) of the parsed `--max-retries` and `--retry-delay`; None (a library caller that sets
    neither) is no retry and the default delay."""
    return max_retries or 0, DEFAULT_DELAY_MS if retry_delay is None else retry_delay


def _execute_reported(reporter: TerminalReporter, execute, authority, inputs, *, stored_program=None,
                      spend_cap_usd=None, retry_policy=(0, DEFAULT_DELAY_MS), snapshot_root=None, plan_for=None,
                      **kwargs):
    """Run `execute` with the reporter as memo observer and error sink; Ctrl-C also prints the resume line.
    `retry_policy` is (`max_retries`, `retry_delay_ms`); `plan_for(exc)` gives the plan printed with a refusal
    (resume only)."""
    def on_error(exc: Exception) -> None:
        reporter.error(exc, header=authority.header, stored_program=stored_program, snapshot=_memo_or_none(authority),
                       plan=None if plan_for is None else plan_for(exc), authority=authority)

    try:
        cut_off = None if spend_cap_usd is None else _pending_at_start(authority)
        exit_code, value = execute(replace(authority, observer=reporter.record, spend_cap_usd=spend_cap_usd,
                                           cut_off_attempts=cut_off, max_retries=retry_policy[0],
                                           retry_delay_ms=retry_policy[1], snapshot_root=snapshot_root),
                                   inputs, on_error=on_error, public_live=True, **kwargs)
    except KeyboardInterrupt:
        reporter.run_failed()
        reporter.ended("interrupted")
        raise
    outcome = _report_outcome(reporter, authority, exit_code, value)
    if outcome is not None:
        reporter.ended(outcome)
    return exit_code, value


def _pending_at_start(authority) -> frozenset[str] | None:
    """The attempts a capped invocation finds pending before it runs (cut off); None when the memo cannot be read."""
    if not os.path.lexists(authority.memo_path):
        return frozenset()
    snapshot = _memo_or_none(authority)
    return None if snapshot is None else pending_attempts(snapshot)


def _memo_or_none(authority):
    """A read-only memo snapshot for recovery text, after the outcome is decided; None when it cannot be read."""
    try:
        if authority.source_bundle is not None:
            authority = load_run_authority(authority.run_root, run_files=authority.run_files)
        return read_memo(authority.memo_path, site_classes(authority.program), run_files=authority.run_files,
                         authority=authority)
    except Exception:
        return None


def _report_outcome(reporter: TerminalReporter, authority, exit_code: int, value: Any) -> str | None:
    """The resume line after a failure; the result, or the waiting line of a suspended run. Returns the outcome,
    None for a resume preflight refusal (exit 2 with a reported error and no row appended by this invocation),
    which leaves the run as it was."""
    if exit_code != 0:
        if reporter.resumable(exit_code):
            reporter.run_failed()
        refused = exit_code == 2 and reporter.error_code is not None and not reporter.appended
        return None if refused else "failed"
    snapshot = _memo_or_none(authority)
    if snapshot is not None and snapshot.terminal is None:
        reporter.waiting(snapshot.suspensions)
        return "waiting"
    reporter.result(value)
    return "completed"


def _stored_context(exc, run_root, run_files) -> dict[str, Any]:
    """The recorded header, and for a program change the run's current program, for the recovery lines.

    Read only after the refusal is decided, and never as authority: an unreadable header drops the
    commands that need it. The current program is the one step 7 compared with (the last `rebased` record's,
    else the header's), verified to its digest by the loader's check; any failure drops the diff.
    """
    from orchestrator.workflow.evaluated.authority import PROGRAM_FILENAME, _read_file, verified_program

    try:
        header = load_run_header(run_root, run_files=run_files)
    except Exception:  # any failure, a RecursionError included, only drops the commands that need the header
        return {}
    if getattr(exc, "code", None) != "resume_program_changed":
        return {"header": header}
    try:
        digest = current_digest(run_root, header["program_digest"], run_files=run_files)
        name = PROGRAM_FILENAME if digest == header["program_digest"] else None
        stored = verified_program(lambda file: _read_file(run_root / file, run_files), digest, name)
    except Exception:  # a hostile or missing artifact (deep nesting included) only drops the diff
        return {"header": header}
    return {"header": header, "stored_program": stored}


def _show_compile_warnings(built, args) -> None:
    """`py run` shows its warnings at Python locations before it gets here."""
    if not getattr(args, "compile_warnings_shown", False):
        from orchestrator.cli.commands.python import _show_run_compile_warnings
        _show_run_compile_warnings(built.compile_diagnostics or (), args)


def _warn_changed_interpreters(authority):
    for pin in authority.header["interpreters"].values():
        diagnostic = check_command_interpreter(pin)
        if diagnostic:
            logger.warning("[%s] recorded interpreter bytes changed: %s", diagnostic, pin["path"])
