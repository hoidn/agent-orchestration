"""Resume evaluated workflows without mutating retired run profiles."""

import logging
import sys
from contextlib import ExitStack
from pathlib import Path
from typing import Optional
from orchestrator._common.retry_policy import DEFAULT_DELAY_MS
from orchestrator.state import DERIVED_PURE_REPLAY_PROFILE
from orchestrator.run_lock import RunAlreadyActiveError, WorkspaceAlreadyActiveError, run_writer_lock, workspace_run_lock
from orchestrator.cli.commands.run import _state_root_symlink_error

logger = logging.getLogger(__name__)


def _evaluated_resume_route(run_root: Path, workspace: Path, *, force_restart: bool, run_ref_root: str | None, run_files=None, stream_output: bool = True, quiet: bool = False, state_dir: str | None = None, terminal_lines: bool = False, max_cost_usd: float | None = None, accept_changes: bool | str = False, chat: bool = False, interactive: bool = False, retry_policy: tuple[int, int] = (0, DEFAULT_DELAY_MS), snapshots=None, provider_slots: int = 3) -> int | None:
    """Select immutable authority under the writer locks, before legacy state."""
    from orchestrator.workflow.evaluated.authority import PROFILE, SCHEMA_VERSION, RunAuthorityError, _read_header_json
    from orchestrator.cli.commands.evaluated import resume_evaluated_workflow
    header_path = run_root / "run.json"
    try:
        if not _has_authority_header(run_root, run_files):
            return None
        header = _read_header_json(header_path, run_files)
        if not isinstance(header, dict):
            raise RunAuthorityError("run header is not an object")
        profile = header.get("result_persistence_profile")
        schema = header.get("schema_version")
        if profile == PROFILE and schema == SCHEMA_VERSION:
            return resume_evaluated_workflow(run_root, workspace=workspace, force_restart=force_restart, run_ref_root=run_ref_root, run_files=run_files, stream_output=stream_output, quiet=quiet, state_dir=state_dir, terminal_lines=terminal_lines, max_cost_usd=max_cost_usd, accept_changes=accept_changes, chat=chat, interactive=interactive, max_retries=retry_policy[0], retry_delay_ms=retry_policy[1], snapshots=snapshots, provider_slots=provider_slots)
        if schema == "2.1" and profile in (None, DERIVED_PURE_REPLAY_PROFILE):
            return None
        raise RunAuthorityError("unsupported run authority profile or schema")
    except (OSError, UnicodeError, ValueError) as exc:
        logger.error("[%s] %s", getattr(exc, "code", "memo_inconsistent"), exc)
        return 2

def _has_authority_header(run_root, run_files):
    from orchestrator.workflow.evaluated.authority import PROFILE, SCHEMA_VERSION, RunAuthorityError, _read_header_json
    from orchestrator.workflow.evaluated.memo import MemoError
    exists = run_files.exists if run_files is not None else lambda path: Path(path).exists() or Path(path).is_symlink()
    if exists(run_root / "run.json"):
        header = _read_header_json(run_root / "run.json", run_files)
        if not isinstance(header, dict):
            raise RunAuthorityError("run header is not an object")
        if header.get("schema_version") == "2.1" and header.get("result_persistence_profile") in (None, DERIVED_PURE_REPLAY_PROFILE):
            raise MemoError("workflow_execution_profile_retired", "historical workflow execution is retired; use a separately retained complete release/environment qualified for this run")
        if header.get("schema_version") != SCHEMA_VERSION or header.get("result_persistence_profile") != PROFILE:
            raise RunAuthorityError("unsupported run authority profile or schema")
        return True
    if exists(run_root / "memo.jsonl") or exists(run_root / "closed_program.json"):
        raise RunAuthorityError("evaluated run authority header is missing")
    return False

def resume_workflow(
    run_id: str,
    force_restart: bool = False,
    state_dir: Optional[str] = None,
    run_ref_root: Optional[str] = None,
    **kwargs
) -> int:
    """Hold the selected run's writer lock for the complete resume command."""

    if kwargs.get("quiet", False):
        logging.basicConfig(level=logging.ERROR, format="%(message)s")
    workspace_dir = Path.cwd()
    if state_dir is None:
        from orchestrator.cli.commands.fork import ForkRefusal, refuse_fork_workspace
        try:
            refuse_fork_workspace(workspace_dir)
        except ForkRefusal as exc:
            print(f"Error: [{exc.code}] {exc}", file=sys.stderr)
            return 2
        state_root_error = _state_root_symlink_error(workspace_dir)
        if state_root_error is not None:
            logger.error(state_root_error)
            return 1
    state_dir_override = (
        Path(state_dir).expanduser().resolve()
        if state_dir
        else None
    )
    runs_root = state_dir_override or (
        workspace_dir / '.orchestrate' / 'runs'
    )
    run_root = runs_root / run_id
    if not run_root.exists():
        logger.error(f"Run directory not found: {run_root}")
        print(f"Error: No run found with ID '{run_id}'", file=sys.stderr)
        return 1
    try:
        if not _has_authority_header(run_root, None):
            from orchestrator.workflow.evaluated.memo import MemoError
            raise MemoError("workflow_execution_profile_retired", "historical workflow execution is retired; use a separately retained complete release/environment qualified for this run")
        from orchestrator.workflow.evaluated.authority import refuse_retired_run_target
        refuse_retired_run_target(run_root)      # before the locks, which create files (stage 4, R3)
        from orchestrator.planning import applied_resume_refusal
        if refusal := applied_resume_refusal(run_root, kwargs.get("max_retries"), kwargs.get("accept_changes"),
                                             force_restart):
            print(refusal, file=sys.stderr)
            return 2

        with ExitStack() as writer_locks:
            import uuid
            restart_run_id = uuid.uuid4().hex if force_restart else None
            writer_locks.enter_context(
                workspace_run_lock(workspace_dir, restart_run_id or run_id)
            )
            from orchestrator.workflow.workspace_files import WorkspaceFiles
            run_fd = writer_locks.enter_context(run_writer_lock(run_root))
            run_files = WorkspaceFiles(run_root, root_fd=run_fd)
            writer_locks.callback(run_files.close)
            from orchestrator.cli.commands.evaluated import chat_flags, retry_policy
            chat, interactive = chat_flags(kwargs.get("chat", False))
            evaluated_exit = _evaluated_resume_route(run_root, workspace_dir, force_restart=force_restart, run_ref_root=run_ref_root, run_files=run_files, stream_output=not kwargs.get("quiet", False), quiet=kwargs.get("quiet", False), state_dir=state_dir, terminal_lines=kwargs.get("terminal_lines", False), max_cost_usd=kwargs.get("max_cost_usd"), accept_changes=kwargs.get("accept_changes", False), chat=chat, interactive=interactive, retry_policy=retry_policy(kwargs.get("max_retries"), kwargs.get("retry_delay")), snapshots=kwargs.get("snapshots"), provider_slots=kwargs.get("provider_slots", 3))
            if evaluated_exit is not None:
                return evaluated_exit
            from orchestrator.workflow.evaluated.authority import RunAuthorityError
            raise RunAuthorityError("evaluated run authority header disappeared before resume")
    except (OSError, UnicodeError, ValueError) as exc:
        code = getattr(exc, "code", "memo_inconsistent")
        logger.error("[%s] %s", code, exc)
        print(f"Error: [{code}] {exc}", file=sys.stderr)
        return 2
    except (RunAlreadyActiveError, WorkspaceAlreadyActiveError) as exc:
        logger.error(str(exc))
        print(f"Error: {exc}", file=sys.stderr)
        return 2
