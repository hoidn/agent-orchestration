"""
Step executor module for running commands and capturing output.
Implements basic command execution with output capture.
"""

import os
import subprocess
import shlex
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Union
from dataclasses import dataclass

if TYPE_CHECKING:
    from ..workflow.workspace_files import WorkspaceFiles

from .output_capture import OutputCapture, CaptureMode, CaptureResult
from ..providers.control import ProviderExecutionControl, live_invocation
from ..fsq.wait import WaitFor, WaitForConfig
from ..security.secrets import SecretsManager


@dataclass
class ExecutionResult:
    """Result of step execution."""
    step_name: str
    exit_code: int
    capture_result: CaptureResult
    duration_ms: int
    error: Optional[Dict[str, Any]] = None

    def to_state_dict(self) -> Dict[str, Any]:
        """Convert to state format for recording."""
        result = {
            "exit_code": self.exit_code,
            "duration_ms": self.duration_ms,
            **self.capture_result.to_state_dict()
        }
        if self.error:
            result["error"] = self.error
        return result


class StepExecutor:
    """
    Executes workflow steps with output capture.
    Handles command execution, environment setup, and result processing.
    """

    def __init__(
        self,
        workspace: Path,
        logs_dir: Optional[Path] = None,
        secrets_manager: Optional[SecretsManager] = None,
        *,
        attempt_capture_files: Optional["WorkspaceFiles"] = None,
    ):
        """
        Initialize step executor.

        Args:
            workspace: Base workspace directory
            logs_dir: Directory for logs (default: workspace/logs)
            secrets_manager: Manager for secrets handling and masking
            attempt_capture_files: Pinned owner for an already-created attempt directory
        """
        self.workspace = workspace
        self.output_capture = OutputCapture(
            workspace,
            logs_dir,
            attempt_capture_files=attempt_capture_files,
        )
        self.secrets_manager = secrets_manager or SecretsManager()

    def execute_command(
        self,
        step_name: str,
        command: Union[str, List[str]],
        cwd: Optional[Path] = None,
        env: Optional[Dict[str, str]] = None,
        secrets: Optional[List[str]] = None,
        timeout_sec: Optional[int] = None,
        output_capture: CaptureMode = CaptureMode.TEXT,
        output_file: Optional[Path] = None,
        allow_parse_error: bool = False,
        workspace_files: Any | None = None,
        logical_workspace_root: Path | None = None,
    ) -> ExecutionResult:
        """
        Execute a command step with output capture.

        Args:
            step_name: Name of the step for logging
            command: Command to execute
            cwd: Working directory (default: workspace)
            env: Environment variables to add/override
            secrets: List of secret env var names to validate and mask
            timeout_sec: Timeout in seconds
            output_capture: Capture mode (text/lines/json)
            output_file: Optional file to tee output to
            allow_parse_error: For JSON mode, whether to allow parse errors

        Returns:
            ExecutionResult with captured output and metadata
        """
        if self.output_capture.attempt_capture_files is not None and output_file is not None:
            raise ValueError("output_file cannot be used with attempt capture")

        # Setup working directory
        working_dir = cwd or self.workspace
        if logical_workspace_root is not None:
            if (
                not isinstance(logical_workspace_root, Path)
                or not logical_workspace_root.is_absolute()
            ):
                raise ValueError("logical_workspace_root must be an absolute directory")
            try:
                logical_workspace_root = logical_workspace_root.resolve(strict=True)
            except (OSError, RuntimeError, ValueError) as error:
                raise ValueError(
                    "logical_workspace_root must be an absolute directory"
                ) from error
            if not logical_workspace_root.is_dir():
                raise ValueError("logical_workspace_root must be an absolute directory")

        # Resolve secrets and setup environment (AT-41,42,54,55)
        secrets_context = self.secrets_manager.resolve_secrets(
            declared_secrets=secrets,
            step_env=env
        )

        # Check for missing secrets (AT-41)
        if secrets_context.missing_secrets:
            error = {
                "type": "missing_secrets",
                "message": f"Missing required secrets: {', '.join(secrets_context.missing_secrets)}",
                "context": {"missing_secrets": secrets_context.missing_secrets}
            }
            capture_result = CaptureResult(
                mode=CaptureMode.TEXT,
                output="",
                lines=[],
                json_data=None,
                exit_code=2,
                error=error
            )
            return ExecutionResult(
                step_name=step_name,
                exit_code=2,
                capture_result=capture_result,
                duration_ms=0,
                error=error
            )

        # Use the composed environment from secrets resolution
        process_env = secrets_context.child_env
        process_env.pop("ORCHESTRATOR_WORKSPACE_ROOT", None)
        if logical_workspace_root is not None:
            process_env["ORCHESTRATOR_WORKSPACE_ROOT"] = (
                logical_workspace_root.as_posix()
            )

        # Record start time
        start_time = time.time()

        # Convert command to argv array if needed
        if isinstance(command, str):
            # Parse shell command into argv array using shlex for proper quoting/escaping
            command_argv = shlex.split(command)
        elif isinstance(command, list):
            # Already an argv array
            command_argv = command
        else:
            raise ValueError(f"Invalid command type: {type(command)}. Expected str or list.")

        self._ensure_orchestrator_module_on_pythonpath(command_argv, process_env)

        redact_token = (env or {}).get("OMP_AUTH_BROKER_TOKEN") or os.environ.get("OMP_AUTH_BROKER_TOKEN")
        live = self.output_capture.open_live(redact_token=redact_token)
        exit_code, stdout, stderr, error = _run_command(command_argv, working_dir, process_env, timeout_sec, live)

        # Calculate duration
        # Very fast commands can round down to 0ms; keep duration positive for
        # deterministic timing assertions in integration tests.
        duration_ms = max(1, int((time.time() - start_time) * 1000))

        # Process output through capture pipeline
        capture_result = self.output_capture.capture(
            stdout=stdout,
            stderr=stderr,
            step_name=step_name,
            mode=output_capture,
            output_file=output_file,
            allow_parse_error=allow_parse_error,
            exit_code=exit_code,
            redact_token=redact_token,
            workspace_files=workspace_files,
            live=live,
        )

        # Mask secrets in captured output (AT-42)
        if capture_result.output:
            capture_result.output = self.secrets_manager.mask_text(capture_result.output)
        if capture_result.lines:
            capture_result.lines = [self.secrets_manager.mask_text(line) for line in capture_result.lines]
        if capture_result.json_data:
            capture_result.json_data = self.secrets_manager.mask_dict(capture_result.json_data)

        # Override exit code if capture failed (e.g., JSON parse error)
        if capture_result.exit_code != 0:
            exit_code = capture_result.exit_code
            if capture_result.error:
                error = capture_result.error

        return ExecutionResult(
            step_name=step_name,
            exit_code=exit_code,
            capture_result=capture_result,
            duration_ms=duration_ms,
            error=error,
        )

    @staticmethod
    def _ensure_orchestrator_module_on_pythonpath(
        command_argv: List[str],
        process_env: Dict[str, str],
    ) -> None:
        if len(command_argv) < 3:
            return
        executable = Path(command_argv[0]).name
        if not executable.startswith("python"):
            return
        if command_argv[1] != "-m" or not command_argv[2].startswith("orchestrator."):
            return
        repo_root = Path(__file__).resolve().parents[2]
        existing = process_env.get("PYTHONPATH")
        root_value = repo_root.as_posix()
        if existing:
            paths = existing.split(os.pathsep)
            if root_value in paths:
                return
            process_env["PYTHONPATH"] = os.pathsep.join([root_value, existing])
        else:
            process_env["PYTHONPATH"] = root_value

    def execute_wait_for(
        self,
        step_name: str,
        wait_config: Dict[str, Any],
    ) -> ExecutionResult:
        """
        Execute a wait_for step that polls for files.

        Args:
            step_name: Name of the step for logging
            wait_config: Wait configuration dict with glob, timeout_sec, poll_ms, min_count

        Returns:
            ExecutionResult with wait operation results
        """
        # Extract wait configuration with defaults
        glob_pattern = wait_config.get('glob', '')
        timeout_sec = wait_config.get('timeout_sec', 300)
        poll_ms = wait_config.get('poll_ms', 500)
        min_count = wait_config.get('min_count', 1)

        # Create wait configuration
        config = WaitForConfig(
            glob_pattern=glob_pattern,
            timeout_sec=timeout_sec,
            poll_ms=poll_ms,
            min_count=min_count,
            workspace=str(self.workspace)
        )

        # Execute wait operation
        waiter = WaitFor(config)
        wait_result = waiter.execute()

        # Create a capture result for consistency with other step types
        # Wait steps don't have stdout/stderr, but we can record the files found
        capture_result = CaptureResult(
            mode=CaptureMode.LINES,  # Use lines mode to store file list
            output=None,
            lines=wait_result.files if wait_result.files else [],
            json_data=None,
            truncated=False,
            exit_code=wait_result.exit_code,
            error=None,
            debug=None
        )

        # Handle errors from wait_for (AT-18 for timeout, AT-61 for path safety)
        error = wait_result.error  # May be set by path safety check
        if not error and wait_result.timed_out:
            error = {
                "type": "timeout",
                "message": f"Wait timed out after {timeout_sec} seconds",
                "context": {
                    "timeout_sec": timeout_sec,
                    "files_found": len(wait_result.files),
                    "min_count_required": min_count
                }
            }

        # Create result with wait-specific state (AT-19)
        result = ExecutionResult(
            step_name=step_name,
            exit_code=wait_result.exit_code,
            capture_result=capture_result,
            duration_ms=wait_result.wait_duration_ms,
            error=error
        )

        # Add wait-specific fields to the state dict
        def to_wait_state_dict() -> Dict[str, Any]:
            state: Dict[str, Any] = {
                "exit_code": wait_result.exit_code,
                "files": wait_result.files,
                "wait_duration_ms": wait_result.wait_duration_ms,
                "poll_count": wait_result.poll_count,
                "timed_out": wait_result.timed_out
            }
            if error:
                state["error"] = error
            return state

        # Override to_state_dict for wait results
        result.to_state_dict = to_wait_state_dict

        return result


_TIMEOUT_GRACE_SEC = 2.0        # SIGTERM to SIGKILL after a timeout, as for a provider call
_WAIT_SLICE_SEC = 0.05


def _run_command(argv, cwd, env, timeout_sec, live) -> tuple[int, bytes, bytes, Optional[Dict[str, Any]]]:
    """Run one command; return `(exit_code, stdout, stderr, error)`.

    The command runs in a process group of its own that the run's call registry ends on SIGINT, SIGTERM and
    SIGHUP (design P1); a timeout ends the group (exit 124). Two pump threads read its pipes and append each chunk
    to the `live` attempt streams as it arrives (design V1; `live` maps `stdout`/`stderr` to an `AttemptStream`,
    or is empty). A command that exits on its own leaves its descendants alone: the pumps read on until the pipes
    close, with no bound but the timeout (`_drain`), so every byte a descendant writes while it holds them is kept.
    A run-ending signal raised on this thread ends the group, closes the streams and propagates; one latched by
    the registry for this call on another thread ends the group, before or after the leader's exit.
    """
    try:
        process = subprocess.Popen(argv, cwd=str(cwd), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   start_new_session=True)
    except Exception as exc:
        return 1, b"", str(exc).encode("utf-8"), {"type": "execution_error", "message": str(exc), "context": {}}
    control = ProviderExecutionControl()
    control.bind(process, process.pid)
    buffers = {"stdout": bytearray(), "stderr": bytearray()}
    pumps = [threading.Thread(target=_pump, args=(getattr(process, name), buffers[name], live.get(name)),
                              name=f"command-{name}-{process.pid}", daemon=True) for name in buffers]
    for pump in pumps:
        pump.start()
    deadline = None if timeout_sec is None else time.monotonic() + timeout_sec
    with live_invocation(control):
        try:
            exit_code, timed_out = _wait(process, control, deadline)
            timed_out = _drain(pumps, control, deadline) or timed_out
            if control.cancellation_requested:      # a timeout or a run-ending signal on another thread
                control.record_leader_reaped(exit_code)
        except BaseException:
            control.request_cancel(reason="interrupted")
            control.record_leader_reaped(_reap_interrupted(process, control))
            raise
        finally:
            for pump in pumps:      # the group has ended (or the pipes closed): its pipes close at once
                pump.join(timeout=ProviderExecutionControl._FINALIZATION_TIMEOUT_SEC)
            for name, stream in live.items():      # an interrupt included; `capture` closes them otherwise
                stream.close(bytes(buffers[name]))
    if timed_out:
        return 124, bytes(buffers["stdout"]), bytes(buffers["stderr"]), {
            "type": "timeout", "message": f"Command timed out after {timeout_sec} seconds",
            "context": {"timeout_sec": timeout_sec}}
    return exit_code, bytes(buffers["stdout"]), bytes(buffers["stderr"]), None


def _reap_interrupted(process: subprocess.Popen, control: ProviderExecutionControl) -> int:
    """An interrupt can strand Popen's wait lock. Only this executor waits for the command."""
    while process.returncode is None:
        try:
            pid, status = os.waitpid(process.pid, os.WNOHANG)
        except ChildProcessError:
            # The interrupted wait already reaped it. Match Popen's ECHILD convention.
            process.returncode = 0
            break
        if pid:
            process.returncode = os.waitstatus_to_exitcode(status)
            break
        control.apply_pending_cancellation_after_incomplete_probe()
        time.sleep(_WAIT_SLICE_SEC)
    return process.returncode


def _wait(process, control: ProviderExecutionControl, deadline) -> tuple[int, bool]:
    """Wait for the leader, applying a requested cancellation (SIGTERM, then SIGKILL after its grace); `deadline`
    (a monotonic time, or None) requests the timeout's cancellation."""
    timed_out = False
    while True:
        try:
            return process.wait(timeout=_WAIT_SLICE_SEC), timed_out
        except subprocess.TimeoutExpired:
            pass
        if not timed_out and deadline is not None and time.monotonic() >= deadline:
            timed_out = True
            control.request_cancel(reason="timeout", grace=_TIMEOUT_GRACE_SEC)
        control.apply_pending_cancellation_after_incomplete_probe()


def _drain(pumps, control: ProviderExecutionControl, deadline) -> bool:
    """After the leader's exit, wait with no bound for the pumps to reach end of file, as `communicate` did (a
    descendant may hold the pipes); stop at a requested cancellation, or at `deadline`, which requests the timeout's
    cancellation and returns True."""
    while any(pump.is_alive() for pump in pumps) and not control.cancellation_requested:
        if deadline is not None and time.monotonic() >= deadline:
            control.request_cancel(reason="timeout", grace=_TIMEOUT_GRACE_SEC)
            return True
        for pump in pumps:
            pump.join(timeout=_WAIT_SLICE_SEC)
    return False


def _pump(pipe, buffer: bytearray, stream) -> None:
    """Read `pipe` to EOF into `buffer`, appending each chunk to `stream`; after a failed append the stream gets the
    rest when it is closed (it appends what it lacks), so the pipe is always drained."""
    with pipe:
        for chunk in iter(lambda: pipe.read1(65536), b""):
            buffer.extend(chunk)
            if stream is None:
                continue
            try:
                stream.append(chunk)
            except OSError:
                stream = None
