"""Provider executor for running provider commands."""

import json
import logging
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid
from functools import partial
from pathlib import Path
from types import ModuleType
from typing import Any, Callable, Dict, List, Literal, Mapping, Optional, Tuple
from dataclasses import dataclass, replace

from .adapters import PI, BUILTIN_OWNERS, ProviderAdapterError, owner_for_mode
from .types import (
    CALL_POLICY_OPTION_ORDER,
    InputMode,
    INTERACTIVE_TERMINAL_TURN_QUEUE_SCHEMA_VERSION,
    InteractiveSessionSupport,
    OmpTransportExpectation,
    OpenInput,
    OpenInputRefused,
    PreparedProviderPolicy,
    ProviderInvocation,
    ProviderParams,
    ProviderSessionMetadataMode,
    ProviderSessionMode,
    ProviderSessionRequest,
    ProviderTemplate,
    canonical_workflow_call_policy,
    escape_provider_command_token,
    extract_provider_command_placeholders,
    restore_provider_command_token,
    validate_interactive_session_support_capability,
    validate_turn_boundary_resume_capability,
)
from .interactive_terminal import InteractiveMemberInvocation
from .registry import (AGY_FORK_TUI, CLAUDE_SESSION_NAMES, ProviderRegistry, ProviderSessionRefusal,
                       _slash_unsupported, continues_sessions, fork_argv, fork_store, forks_in_tui, open_input_argv)
from .control import ProviderExecutionControl, live_invocation
from .host_access import HostProviderWarnings
from .observation import (
    ProviderObservationHandle,
    ProviderObservationManager,
    TerminalSafeWriter,
    terminal_safe_line,
    terminal_safe_text,
)
from .session_source import _SESSION_UUID, _ForkSource, _locate_source, _require_session_id
from .session_transport import (
    SessionIdentitySnapshot,
    SessionTransportAccumulator,
    create_session_transport_accumulator,
    terminal_assistant_text,
    transport_error_fails_call,
)
from ..security.secrets import SecretsManager
from ..variables.substitution import VariableSubstitutor


logger = logging.getLogger(__name__)

# Session ids a call from an existing session accepts (design D5): a UUID cannot be read as a flag and keeps the
# Codex lookup from globbing many rollouts; an agy conversation id is a plain token.
_AGY_CONVERSATION_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")


def _locate_agy_source(session_id: str) -> _ForkSource:
    """An agy conversation by file name only (design D9): `<id>.db` in the home `agy` uses; it opens, nothing is
    read. A refusal names the home, never the file."""
    from .agy_fork import agy_home

    home = agy_home()
    source = _ForkSource("agy", session_id, home, home / "conversations" / f"{session_id}.db")
    try:
        open(source.path, "rb").close()
    except FileNotFoundError:
        raise ProviderSessionRefusal("provider_session_not_found", f"no agy conversation {session_id} under {home}") \
            from None
    except OSError as exc:
        raise source.unreadable(exc) from None
    return source


def _pi_source(session_id: str) -> _ForkSource:
    return PI.require().checked_source(session_id)


ProviderExecutionClassification = Literal[
    "normal",
    "cancelled_provisional",
    "failed",
]


class _OpenInputWriter:
    """The standard input of an open-input call (design dashboard_chat I2, I3, I5), the stdin worker of its launch.

    It writes the prompt as the first input line, under the one-shot writer's failure rule, and keeps the pipe.
    The codec reports each `result` event's acknowledged uuids, or an unreadable stream, through `acknowledge`; for
    an input acknowledged `by_count` (`agy`), a `result` reports `k` entries, and the first `k` lines written are
    acknowledged (`k` the turns the CLI began on an input line so far). The input
    closes at once on an unreadable stream; else, once a `result` was seen, when only the
    prompt was written, when every written line is acknowledged, or after `quiet_sec` without a stream event (not
    for a `by_count` input, whose every written line ends in a `result`).
    Before closing, the message source looks once more; a line it writes then keeps the input open until that line
    is acknowledged or the stream is quiet again. The worker returns when the process ends; a process still alive
    and silent for `exit_grace_sec` after its input closed (counted from the later of the close and its last
    stream line) is ended as a timeout ends it (`not_exited`), and the call fails.
    """

    _SLICE_SEC = 0.05
    _LOOK_SEC = 0.5         # the message source is asked twice a second (design O3)

    def __init__(self, open_input: OpenInput) -> None:
        self._input = open_input
        self._condition = threading.Condition()
        self._written: list[str] = []         # in the order written
        self._acknowledged: set[str] = set()
        self._results = 0
        self._unreadable = False
        self._closing_looked = False
        self.not_exited = False

    @classmethod
    def for_invocation(cls, invocation: ProviderInvocation) -> Optional["_OpenInputWriter"]:
        return None if invocation.open_input is None else cls(invocation.open_input)

    def acknowledge(self, uuids: Optional[Tuple[str, ...]]) -> None:
        """The codec's callback: a `result` event's `user_message_uuids`, or None for an unreadable stream."""
        with self._condition:
            if uuids is None:
                self._unreadable = True
            else:
                self._results += 1
                self._acknowledged.update(self._written[:len(uuids)] if self._input.by_count else uuids)
            self._condition.notify_all()

    def run(self, process: subprocess.Popen, accumulator: Any, pipe: Any, stdin_input: bytes, *,
            stdin_outcomes: Dict[str, Tuple[bool, Optional[str]]], stdin_outcome_lock: Any,
            control: ProviderExecutionControl, tolerate_broken_pipe: bool = False) -> None:
        failure: Optional[str] = None
        try:
            self._send(pipe, stdin_input.decode("utf-8"))
            self._hold(pipe, process, accumulator)
        except BrokenPipeError as exc:
            if not (tolerate_broken_pipe or control.classify_stdin_broken_pipe(
                    failure_grace=ProviderExecutor._CONTROL_STDIN_FAILURE_GRACE_SEC)):
                failure = f"stdin writer failed (BrokenPipeError): {exc}"
        except BaseException as exc:
            failure = f"stdin writer failed ({type(exc).__name__}): {exc}"
            control.request_cancel(reason="stdin_writer_failure", grace=ProviderExecutor._CONTROL_STDIN_FAILURE_GRACE_SEC)
        finally:
            failure = self._last_look(failure)
            try:
                pipe.close()
            except OSError as exc:
                failure = failure or f"stdin writer failed while closing ({type(exc).__name__}): {exc}"
            with stdin_outcome_lock:
                stdin_outcomes["stdin"] = (failure is None, failure)
        self._await_exit(process, accumulator, control)

    def _send(self, pipe: Any, text: str) -> None:
        """Write `text` as one input line; raises `OSError` when it cannot, and the line then counts as unwritten."""
        line_id = str(uuid.uuid4())
        data = memoryview(self._input.frame(text, line_id))
        with self._condition:
            self._written.append(line_id)   # first: its `result` can arrive before the write returns
        try:
            while data:
                written = pipe.write(data)
                if not written:
                    raise OSError(f"provider stdin writer made no progress ({written!r})")
                data = data[written:]
        except BaseException:
            with self._condition:
                self._written.remove(line_id)
            raise

    def _hold(self, pipe: Any, process: subprocess.Popen, accumulator: Any) -> None:
        """Keep the input open until the close rule closes it or the process ends."""
        events, last_event, last_look, looked = -1, time.monotonic(), 0.0, False
        while process.returncode is None:
            now = time.monotonic()
            if accumulator.event_count != events:
                events, last_event = accumulator.event_count, now
            if self._closes(now - last_event):
                if looked or not self._look(pipe, closing=True):
                    return
                looked, last_event = True, now      # a line written at the last look waits for its turn
            elif not looked and now - last_look >= self._LOOK_SEC:
                last_look = now
                self._look(pipe, closing=False)
            with self._condition:
                self._condition.wait(self._SLICE_SEC)

    def _closes(self, quiet_for: float) -> bool:
        with self._condition:
            if self._unreadable:
                return True
            # A count-acknowledged input (`agy`) runs every written line as a turn of its own that ends in a
            # `result`, so the quiet close does not apply to it while a line is unacknowledged (its turn may run a
            # silent tool); the unreadable stream, `:timeout-sec` and the process's exit still bound it.
            return self._results > 0 and (len(self._written) == 1 or self._acknowledged.issuperset(self._written)
                                          or (not self._input.by_count and quiet_for >= self._input.quiet_sec))

    def _look(self, pipe: Any, *, closing: bool) -> bool:
        """Ask the message source for lines to write; whether it wrote one."""
        if self._input.messages is None:
            return False
        with self._condition:
            before, unreadable = len(self._written), self._unreadable
        self._closing_looked = self._closing_looked or closing
        self._input.messages(partial(self._refuse, "stream_unreadable") if unreadable else partial(self._send, pipe),
                             closing)
        with self._condition:
            return len(self._written) > before

    def _last_look(self, failure: Optional[str]) -> Optional[str]:
        """The closing look on a path that ended before the close rule's own (an early exit, `:timeout-sec`, a
        signal, a writer failure), so the source can mark the input closed before it closes (design O2)."""
        if self._closing_looked or self._input.messages is None:
            return failure
        self._closing_looked = True
        try:
            self._input.messages(partial(self._refuse, "input_closed"), True)
        except Exception as exc:
            return failure or f"stdin writer's closing look failed ({type(exc).__name__}): {exc}"
        return failure

    @staticmethod
    def _refuse(reason: str, text: str) -> None:
        raise OpenInputRefused(reason)

    def _await_exit(self, process: subprocess.Popen, accumulator: Any, control: ProviderExecutionControl) -> None:
        """Wait for the process; the grace counts from the later of the close and the last stream line, so a call
        whose stream goes on after its input closed is not ended while it works."""
        events, last = accumulator.event_count, time.monotonic()
        while process.returncode is None:
            now = time.monotonic()
            if accumulator.event_count != events:
                events, last = accumulator.event_count, now
            if now >= last + self._input.exit_grace_sec:
                self.not_exited = True
                control.request_cancel(reason="open_input_not_exited",
                                       grace=ProviderExecutor._CONTROL_TIMEOUT_GRACE_SEC)
                return
            time.sleep(self._SLICE_SEC)

    def outcome(self, result: "ProviderExecutionResult") -> "ProviderExecutionResult":
        """`result`, failed when the process had to be ended after its input closed."""
        if not self.not_exited:
            return result
        result.exit_code = ProviderExecutor._nonzero_controlled_exit_code(result.exit_code)
        result.classification = "failed" if result.classification is not None else None
        result.error = {"type": "provider_open_input_not_exited",
                        "message": f"Provider did not exit within {self._input.exit_grace_sec} seconds after its "
                                   "input closed and its stream went quiet",
                        "context": {"exit_grace_sec": self._input.exit_grace_sec,
                                    **({"error": result.error} if result.error else {})}}
        return result


class _ControlledOutputAdapter:
    """Keep optional controlled display failures outside the core worker."""

    def __init__(self, stream: Any) -> None:
        self._stream = stream

    @property
    def buffer(self) -> "_ControlledOutputAdapter":
        return self

    def write(self, chunk: bytes) -> None:
        try:
            output = getattr(self._stream, "buffer", self._stream)
            output.write(chunk)
            output.flush()
        except BaseException:
            pass

    def flush(self) -> None:
        pass


@dataclass
class ProviderExecutionResult:
    """Result from provider execution."""
    exit_code: int
    stdout: bytes
    stderr: bytes
    duration_ms: int
    error: Optional[Dict[str, Any]] = None
    missing_placeholders: Optional[List[str]] = None
    invalid_prompt_placeholder: bool = False
    raw_stdout: Optional[bytes] = None
    normalized_stdout: Optional[bytes] = None
    provider_session: Optional[Dict[str, Any]] = None
    classification: Optional[ProviderExecutionClassification] = None
    final_text: Optional[str] = None

    @property
    def is_promotable(self) -> bool:
        """Return the single authority for accepting provider output."""
        if self.classification is None:
            return self.exit_code == 0 and self.error is None
        return self.classification == "normal"


def verified_final_text(execution: ProviderExecutionResult) -> str:
    """Return the exact terminal assistant payload from a successful, verified provider execution."""
    if (
        not isinstance(execution, ProviderExecutionResult)
        or execution.exit_code != 0
        or execution.error is not None
        or not execution.is_promotable
        or not isinstance(execution.final_text, str)
    ):
        raise ValueError("provider execution has no verified successful final text")
    return execution.final_text


class ProviderExecutor:
    """
    Executes provider commands with proper input handling.

    Handles argv vs stdin modes, placeholder substitution, and validation
    per specs/providers.md.
    """

    _CONTROL_WAIT_SLICE_SEC = 0.01
    _CONTROL_CAPTURE_FAILURE_GRACE_SEC = 0.2
    _CONTROL_STDIN_FAILURE_GRACE_SEC = 0.2
    _CONTROL_KEYED_EOF_GRACE_SEC = 1.0
    _CONTROL_TIMEOUT_GRACE_SEC = 2.0
    _CONTROL_IO_JOIN_TIMEOUT_SEC = 0.2

    def __init__(
        self,
        workspace: Path,
        registry: ProviderRegistry,
        secrets_manager: Optional[SecretsManager] = None,
        *,
        provider_observation_enabled: bool = True,
        observation_manager: Optional[ProviderObservationManager] = None,
        no_tools_conf_root: Optional[str] = None,
        no_tools_conf_identity: Optional[Tuple[int, int]] = None,
        no_tools_conf_manifest_sha256: Optional[str] = None,
        profile_conf_fd: Optional[int] = None,
        host_provider_warnings: Optional[HostProviderWarnings] = None,
    ):
        """
        Initialize provider executor.

        Args:
            workspace: Base workspace directory
            registry: Provider registry for template lookup
            secrets_manager: Manager for secrets handling and masking
        """
        self.workspace = workspace
        self.registry = registry
        self.secrets_manager = secrets_manager or SecretsManager()
        self.provider_observation_enabled = provider_observation_enabled
        self.observation_manager = observation_manager
        self.no_tools_conf_root = no_tools_conf_root
        self.no_tools_conf_identity = no_tools_conf_identity
        self.no_tools_conf_manifest_sha256 = no_tools_conf_manifest_sha256
        self.profile_conf_fd = profile_conf_fd
        self.host_provider_warnings = host_provider_warnings or HostProviderWarnings()

    def _acquire_observation_handle(
        self,
        preopened: Optional[ProviderObservationHandle],
    ) -> Tuple[Optional[ProviderObservationHandle], bool]:
        """Return a pre-opened handle or best-effort ordinary observation."""
        if preopened is not None:
            handle = preopened
            owns_handle = False
        else:
            if (
                not self.provider_observation_enabled
                or self.observation_manager is None
            ):
                return None, False
            try:
                handle = self.observation_manager.open_observation(
                    invocation_id=self.observation_manager.next_invocation_id(),
                    member_id="ordinary",
                    turn_id="turn-1",
                )
            except Exception:
                return None, False
            owns_handle = True

        try:
            handle.check_health()
        except Exception:
            pass
        return handle, owns_handle

    @staticmethod
    def _append_observation_display(
        handle: Optional[ProviderObservationHandle],
        data: bytes,
    ) -> None:
        """Append display bytes without changing provider execution."""
        if handle is None or not data:
            return
        try:
            handle.append_display(data)
        except Exception:
            pass

    def _observation_display_callback(
        self,
        handle: Optional[ProviderObservationHandle],
    ) -> Optional[Callable[[bytes], None]]:
        if handle is None:
            return None

        def _append(data: bytes) -> None:
            self._append_observation_display(handle, data)

        return _append

    @staticmethod
    def _finalize_observation(
        handle: Optional[ProviderObservationHandle],
        *,
        owned: bool,
    ) -> None:
        """Health-check and finalize observation as evidence-only work."""
        if handle is None or not owned:
            return
        try:
            handle.check_health()
        except Exception:
            pass
        try:
            handle.finalize()
        except Exception:
            pass

    def _final_text_capability_error(
        self,
        provider_name: str,
        *,
        required: bool,
        session_request: Optional[ProviderSessionRequest],
        fork_session: Optional[str],
        open_input: Optional[OpenInput],
        on_progress: Optional[Callable[[str, str], None]],
        slash_command: Optional[str],
    ) -> Optional[Dict[str, Any]]:
        if not required or not self.registry.exists(provider_name):
            return None
        if open_input is not None:
            mode = "open_input"
        elif fork_session is not None:
            mode = "fork"
        elif session_request is None:
            mode = "plain"
        elif session_request.mode == ProviderSessionMode.RESUME:
            mode = "continuation"
        else:
            mode = "fresh_session"
        missing = ("ordinary prompt data; explicit provider slash dispatch was requested"
                   if slash_command is not None else None)
        return self.registry.final_text_capability_error(
            provider_name, mode, observation=on_progress is not None, missing=missing,
        )

    def _final_text_admission(
        self,
        provider_name: str,
        *,
        require_final_text: bool,
        session_request: Optional[ProviderSessionRequest],
        fork_session: Optional[str],
        open_input: Optional[OpenInput],
        on_progress: Optional[Callable[[str, str], None]],
        slash_command: Optional[str],
    ) -> Tuple[bool, bool, Optional[Dict[str, Any]]]:
        keyed = session_request is not None and session_request.request_key is not None
        require_final_text = require_final_text or keyed
        error = self._final_text_capability_error(
            provider_name, required=require_final_text, session_request=session_request, fork_session=fork_session,
            open_input=open_input, on_progress=on_progress, slash_command=slash_command,
        )
        return keyed, require_final_text, error

    def _reviewer_admission(
        self,
        provider_name: str,
        *,
        reviewer: bool,
        session_request: Optional[ProviderSessionRequest],
        open_input: Optional[OpenInput],
        fork_session: Optional[str],
        env: Optional[Dict[str, str]],
    ) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
        if not reviewer:
            return None, None
        try:
            self.reviewer_preflight(provider_name)
        except ProviderSessionRefusal as exc:
            return None, {"type": exc.code, "message": str(exc), "context": {"provider": provider_name}}
        if session_request is None or open_input is not None or fork_session is not None:
            return None, {"type": "observer_reviewer_unsupported", "message": "reviewer turns require closed input and their own session", "context": {"provider": provider_name}}
        result_path = (env or {}).get("ORCHESTRATOR_OUTPUT_BUNDLE_PATH")
        if not result_path or not Path(result_path).is_absolute():
            return None, {"type": "observer_reviewer_result_invalid", "message": "reviewer requires an absolute private result path", "context": {"provider": provider_name}}
        return result_path, None

    def _keyed_codex_admission(
        self,
        command: List[str],
        prepared_provider_policy: PreparedProviderPolicy,
        session_request: Optional[ProviderSessionRequest],
        *,
        keyed: bool,
        metadata_mode: Optional[str],
        open_input: Optional[OpenInput],
        fork_session: Optional[str],
        reviewer: bool,
        slash_command: Optional[str],
        input_mode: InputMode,
        prompt_content: Optional[str],
        command_variant: str,
        provider_name: str,
        env_unset: Tuple[str, ...],
    ) -> Tuple[Optional[List[str]], Tuple[str, ...], Optional[Dict[str, Any]]]:
        if not keyed:
            return command, env_unset, None
        from .bundled.live_codex import keyed_command

        try:
            if (session_request is None
                    or metadata_mode != ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT.value
                    or open_input is not None or fork_session is not None or reviewer or slash_command is not None
                    or input_mode != InputMode.STDIN or not isinstance(prompt_content, str)
                    or session_request.mode not in {ProviderSessionMode.FRESH, ProviderSessionMode.RESUME}
                    or (session_request.mode == ProviderSessionMode.FRESH and session_request.session_id is not None)):
                raise ValueError("no keyed Codex closed-input session route")
            command = keyed_command(command, prepared_provider_policy, session_request)
        except (TypeError, ValueError) as exc:
            return None, env_unset, {
                "type": "provider_keyed_turn_unsupported",
                "message": str(exc),
                "context": {"provider": provider_name, "mode": command_variant},
            }
        return command, (*env_unset, "ORCHESTRATOR_OUTPUT_BUNDLE_PATH", "OPENAI_API_KEY", "CODEX_API_KEY"), None

    def prepare_invocation(
        self,
        provider_name: str,
        params: ProviderParams,
        context: Dict[str, str],
        prompt_content: Optional[str] = None,
        session_request: Optional[ProviderSessionRequest] = None,
        env: Optional[Dict[str, str]] = None,
        secrets: Optional[List[str]] = None,
        timeout_sec: Optional[int] = None,
        provider_call_policy: Optional[Mapping[str, object]] = None,
        provider_session_dir: Optional[str] = None,
        provider_session_identity: Optional[Tuple[int, int]] = None,
        fork_session: Optional[str] = None,
        open_input: Optional[OpenInput] = None,
        on_progress: Optional[Callable[[str, str], None]] = None,
        reviewer: bool = False,
        slash_command: Optional[str] = None,
        require_final_text: bool = False,
    ) -> Tuple[Optional[ProviderInvocation], Optional[Dict[str, Any]]]:
        """
        Prepare a provider invocation.

        `fork_session` launches the call as a fork of that session (`registry.fork_argv`); the caller has
        judged it with `session_preflight` first. `open_input` launches a plain call by its open-input command
        (`registry.plain_call(..., open_input=True)`), or a fresh-session launch by its fresh command with the
        input flags (`registry.open_input_argv`), with the prompt on standard input and the input kept open; the
        caller passes it only for such a launch of a template that `opens_input`.

        Args:
            provider_name: Name of the provider to invoke
            params: Provider parameters
            context: Variable context for substitution
            prompt_content: Composed prompt content (from input_file + injection)
            env: Additional environment variables
            secrets: List of secret env var names to validate
            timeout_sec: Execution timeout
            provider_call_policy: Closed compiler-owned provider/runtime policy;
                only model and effort are translated into the invocation
            reviewer: Checked observer turn using trusted native read-only tools and final-answer result
            on_progress: Scoped public progress/tool-name sink; the coordinator stamps event identities
            slash_command: Checked native command at the start of a canonical prompt
            require_final_text: Require one verified terminal assistant reply from this invocation

        Returns:
            Tuple of (invocation, error_dict) - error_dict is None if successful
        """
        keyed, require_final_text, capability_error = self._final_text_admission(
            provider_name,
            require_final_text=require_final_text,
            session_request=session_request,
            fork_session=fork_session,
            open_input=open_input,
            on_progress=on_progress,
            slash_command=slash_command,
        )
        if capability_error is not None:
            return None, capability_error

        try:
            slash_adapter, slash_argument = self._resolve_slash_call(
                provider_name, slash_command, prompt_content, reviewer,
                (session_request, fork_session, open_input, provider_session_dir, provider_session_identity),
            )
        except ProviderSessionRefusal as exc:
            return None, {"type": exc.code, "message": str(exc), "context": {"provider": provider_name}}

        # Get provider template
        provider = self.registry.get(provider_name)
        if not provider:
            return None, {
                "type": "provider_not_found",
                "message": f"Provider '{provider_name}' not found",
                "context": {"provider": provider_name}
            }

        result_path, reviewer_error = self._reviewer_admission(
            provider_name,
            reviewer=reviewer,
            session_request=session_request,
            open_input=open_input,
            fork_session=fork_session,
            env=env,
        )
        if reviewer_error is not None:
            return None, reviewer_error

        translated_policy: Dict[str, str] = {}
        policy_fragments: Dict[str, Tuple[str, ...]] = {}
        if provider_call_policy is not None:
            try:
                normalized_policy = canonical_workflow_call_policy(
                    provider_call_policy
                )
            except (TypeError, ValueError):
                unsupported = sorted(
                    str(key)
                    for key in set(provider_call_policy)
                    - {"model", "effort", "delivery", "materialization_attempts"}
                )
                return None, self._unsupported_call_policy_error(
                    provider_name,
                    unsupported[0] if unsupported else "provider_call_policy",
                )
            for canonical_option in CALL_POLICY_OPTION_ORDER:
                if canonical_option not in normalized_policy:
                    continue
                binding = provider.call_policy_bindings.get(canonical_option)
                if binding is None:
                    return None, self._unsupported_call_policy_error(
                        provider_name,
                        canonical_option,
                    )
                translated_policy[binding.target_param] = str(
                    normalized_policy[canonical_option]
                )
                if binding.argv_fragment is not None:
                    policy_fragments[canonical_option] = tuple(binding.argv_fragment)

        # Merge parameters (step params override defaults; policy overrides both)
        merged_params = self.registry.merge_params(provider_name, params.params or {})
        merged_params.update(translated_policy)

        # Substitute variables in provider_params values (AT-51)
        substituted_params, param_errors = self._substitute_params(merged_params, context)
        if param_errors:
            return None, {
                "type": "substitution_error",
                "message": "Failed to substitute provider parameters",
                "context": {"errors": param_errors}
            }

        try:
            effort = self._prepared_canonical_policy_value(provider, substituted_params, "effort")
            if BUILTIN_OWNERS.get(provider_name) == PI and self.registry.is_builtin(provider_name):
                PI.require().validate_effort(effort)
            prepared_provider_policy = PreparedProviderPolicy(
                provider_name=provider_name,
                model=self._prepared_canonical_policy_value(
                    provider,
                    substituted_params,
                    "model",
                ),
                effort=effort,
                timeout_sec=timeout_sec,
                input_mode=provider.input_mode.value,
            )
        except (TypeError, ValueError) as exc:
            return None, {
                "type": "provider_policy_invalid",
                "message": "Prepared provider policy is invalid",
                "context": {"error": str(exc)},
            }

        plain = self.registry.plain_call(provider_name, open_input=open_input is not None)    # design M1, I1
        input_mode = provider.input_mode if open_input is None else InputMode.STDIN
        command_template = plain.command
        command_variant = "command"
        metadata_mode = plain.command_metadata_mode
        if session_request is not None:
            if provider.session_support is None:
                return None, {
                    "type": "validation_error",
                    "message": f"Provider '{provider_name}' does not support provider_session",
                    "context": {"provider": provider_name},
                }
            metadata_mode = provider.session_support.metadata_mode
            if session_request.mode == ProviderSessionMode.FRESH:
                command_template = provider.session_support.fresh_command
                if open_input is not None:      # a two-turn call's task launch (design dashboard_chat I1)
                    command_template = open_input_argv(command_template)
                command_variant = "fresh_command"
            else:
                if provider.session_support.resume_command is None:
                    return None, {
                        "type": "validation_error",
                        "message": f"Provider '{provider_name}' does not support provider_session resume",
                        "context": {"provider": provider_name},
                    }
                if not isinstance(session_request.session_id, str) or not session_request.session_id:
                    return None, {
                        "type": "validation_error",
                        "message": "provider_session resume requires a non-empty session_id",
                        "context": {"provider": provider_name},
                    }
                command_template = provider.session_support.resume_command
                command_variant = "resume_command"

        if policy_fragments:
            command_template = list(command_template)
            for canonical_option in CALL_POLICY_OPTION_ORDER:
                fragment = policy_fragments.get(canonical_option)
                if fragment is not None:
                    command_template.extend(fragment)
        if fork_session is not None:
            try:
                command_template = fork_argv(provider, list(command_template))
            except ProviderSessionRefusal as exc:
                return None, {"type": exc.code, "message": str(exc), "context": {"provider": provider_name}}

        provider_conf_root = None
        if provider_name == "omp_no_tools":
            from .omp_launch import neutral_conf_root
            provider_conf_root = self.no_tools_conf_root or neutral_conf_root()

        command_session_id = session_request.session_id if session_request is not None else fork_session
        pi_session = metadata_mode == ProviderSessionMetadataMode.PI_JSON_STDOUT.value
        pi_fork = provider.command[:1] == ["pi"] and fork_session is not None
        if command_session_id is not None and (pi_session or pi_fork):
            try:
                command_session_id = str(_pi_source(command_session_id).path.absolute())
            except ProviderSessionRefusal as exc:
                return None, {"type": exc.code, "message": str(exc), "context": {"provider": provider_name}}

        # Build command with substitution
        command, missing_placeholders, invalid_prompt = self._build_command(
            command_template=command_template,
            input_mode=input_mode,
            params=substituted_params,
            context=context,
            prompt=prompt_content if slash_adapter is None else None,
            session_id=command_session_id,
            provider_session_dir=provider_session_dir,
            provider_conf_root=provider_conf_root,
        )
        if provider_name == "omp_no_tools" and self.no_tools_conf_root is not None:
            if (
                self.no_tools_conf_identity is None
                or self.no_tools_conf_manifest_sha256 is None
            ):
                return None, {
                    "type": "provider_configuration_error",
                    "message": "frozen no-tools conf authority is incomplete",
                    "context": {"provider": provider_name},
                }
            command.extend(
                [
                    "--conf-root-device",
                    str(self.no_tools_conf_identity[0]),
                    "--conf-root-inode",
                    str(self.no_tools_conf_identity[1]),
                    "--conf-manifest-sha256",
                    self.no_tools_conf_manifest_sha256,
                ]
            )

        # Check for validation errors
        if invalid_prompt:
            return None, {
                "type": "validation_error",
                "message": "Invalid ${PROMPT} placeholder in stdin mode",
                "context": {"invalid_prompt_placeholder": True}
            }

        if missing_placeholders:
            return None, {
                "type": "validation_error",
                "message": f"Missing placeholders: {', '.join(missing_placeholders)}",
                "context": {"missing_placeholders": missing_placeholders}
            }

        command, env_unset, keyed_error = self._keyed_codex_admission(
            command,
            prepared_provider_policy,
            session_request,
            keyed=keyed,
            metadata_mode=metadata_mode,
            open_input=open_input,
            fork_session=fork_session,
            reviewer=reviewer,
            slash_command=slash_command,
            input_mode=input_mode,
            prompt_content=prompt_content,
            command_variant=command_variant,
            provider_name=provider_name,
            env_unset=tuple(provider.env_unset),
        )
        if keyed_error is not None:
            return None, keyed_error

        if reviewer:
            command = owner_for_mode(metadata_mode).require().reviewer_argv(command, result_path)

        stdin_prompt = prompt_content
        if slash_adapter is not None:
            command, stdin_prompt = slash_adapter.prepare_slash(
                metadata_mode, command, slash_command, slash_argument, prompt_content, prepared_provider_policy,
            )
        env_unset += ("ORCHESTRATOR_OUTPUT_BUNDLE_PATH",) if (
            slash_adapter is not None or (require_final_text and not keyed)
        ) else ()

        # Resolve secrets and check for missing (AT-41,42,54,55)
        secrets_context = self.secrets_manager.resolve_secrets(
            declared_secrets=secrets,
            step_env=env
        )

        if secrets_context.missing_secrets:
            return None, {
                "type": "missing_secrets",
                "message": f"Missing required secrets: {', '.join(secrets_context.missing_secrets)}",
                "context": {"missing_secrets": secrets_context.missing_secrets}
            }

        omp_transport_expectation = None
        empty_cwd = None
        attempt_authority = None
        composed_env = os.environ.copy()
        if env:
            composed_env.update(env)
        if (
            metadata_mode
            == ProviderSessionMetadataMode.OMP_JSON_STDOUT.value
        ):
            # Reject any authored internal OMP carrier at the boundary before
            # any side effect: the carriers are code-owned transport only.
            from .omp_launch_policy import CARRIER_ENV_NAMES

            authored_carriers = sorted(
                name for name in CARRIER_ENV_NAMES if name in secrets_context.child_env
            )
            if authored_carriers:
                return None, self._omp_expectation_error(
                    "authored internal OMP carrier environment is rejected: "
                    + ", ".join(authored_carriers)
                )
            omp_transport_expectation, expectation_error, empty_cwd, attempt_authority = (
                self._derive_omp_transport_expectation(
                    provider_name=provider_name,
                    command=command,
                    session_request=session_request,
                    provider_session_dir=provider_session_dir,
                    provider_session_identity=provider_session_identity,
                    env=env,
                    substituted_params=substituted_params,
                    provider_conf_root=provider_conf_root,
                )
            )
            if expectation_error is not None:
                self._remove_prepared_omp_roots(empty_cwd, attempt_authority)
                return None, expectation_error
            carrier_error = self._inject_omp_carriers(
                secrets_context.child_env,
                empty_cwd=empty_cwd,
                attempt_authority=attempt_authority,
                session_request=session_request,
                provider_session_dir=provider_session_dir,
                session_identity=(
                    omp_transport_expectation.session_dir_identity
                    if omp_transport_expectation is not None
                    else None
                ),
            )
            if carrier_error is not None:
                self._remove_prepared_omp_roots(empty_cwd, attempt_authority)
                return None, carrier_error

        try:
            invocation = ProviderInvocation(
                command=command,
                input_mode=input_mode,
                prompt=stdin_prompt if input_mode == InputMode.STDIN else None,
                output_file=params.output_file,
                env=secrets_context.child_env,  # Use composed environment
                timeout_sec=timeout_sec,
                command_variant=command_variant,
                metadata_mode=metadata_mode,
                session_request=session_request,
                turn_boundary_resume=(
                    provider.session_support is not None
                    and provider.session_support.turn_boundary_resume is True
                    and not validate_turn_boundary_resume_capability(
                        provider.session_support
                    )
                ),
                prepared_prompt=prompt_content,
                prepared_provider_policy=prepared_provider_policy,
                provider_session_dir=provider_session_dir,
                omp_transport_expectation=omp_transport_expectation,
                inherited_fds=(
                    attempt_authority.descriptors
                    if attempt_authority is not None
                    else ()
                ),
                inherited_fd_authority=attempt_authority,
                env_unset=env_unset,
                open_input=open_input,
                on_progress=on_progress,
                slash_command=slash_command,
                require_final_text=require_final_text,
            )
        except (TypeError, ValueError) as exc:
            self._remove_prepared_omp_roots(empty_cwd, attempt_authority)
            return None, self._omp_expectation_error(
                f"invalid OMP invocation: {exc}"
            )

        return invocation, None

    def _derive_omp_transport_expectation(
        self,
        *,
        provider_name: str,
        command: List[str],
        session_request: Optional[ProviderSessionRequest],
        provider_session_dir: Optional[str],
        provider_session_identity: Optional[Tuple[int, int]],
        env: Optional[Dict[str, str]],
        substituted_params: Mapping[str, Any],
        provider_conf_root: Optional[str],
    ) -> Tuple[
        Optional[OmpTransportExpectation],
        Optional[Dict[str, Any]],
        Optional[str],
        Optional[Any],
    ]:
        """Derive the frozen OMP launch expectation (Task 5).

        Derived after preparation from the actual prepared adapter argv, the
        code-owned lane policy, the concrete model, the workspace, explicit
        persistence, and the active visit. The per-invocation empty cwd is
        created here; on ANY later failure the caller removes it (single
        ownership flag returned as the third element). The observed inventory
        is child-generated and re-derived post-run by the accumulator route.
        """
        # Lazy imports: the provider package must not pre-import the `-m`
        # launch targets, or fresh subprocesses would emit the Python runpy
        # RuntimeWarning on stderr and fail the probe contract.
        composed_env = os.environ.copy()
        if env:
            composed_env.update(env)
        from .omp_conf import OmpConfError, admit_conf_tree
        from .omp_launch import (
            binary_projection,
            empty_omp_cwd,
            neutral_conf_root,
        )
        from .omp_launch_contract import LANE_POLICY, PROFILE_POLICIES
        from .omp_launch_fs import (
            LaunchFsError,
            create_empty_omp_cwd,
            open_dir_no_follow,
            session_dir_identity,
        )
        from .omp_launch_policy import (
            attempt_env_roots,
            create_profile_attempt_authority,
            empty_omp_cwd_nonce,
            profile_attempt_key,
            profile_attempt_roots,
        )
        from .omp_pin import OMP_BINARY_PIN
        from .omp_write_confinement import (
            ConfinementError,
            canonical_policy_digest,
            profile_root_sets,
        )

        lane = LANE_POLICY.get(provider_name)
        if lane is None:
            # Non-pinned OMP-metadata templates carry no expectation; the
            # accumulator factory refuses them at execution (fail-closed).
            return None, None, None, None
        persistence = (
            "fresh"
            if session_request is not None
            and session_request.mode == ProviderSessionMode.FRESH
            else "none"
        )
        visit_key = None
        if (
            persistence == "fresh"
            and isinstance(provider_session_dir, str)
            and provider_session_dir
        ):
            visit_key = os.path.basename(provider_session_dir.rstrip(os.sep))
        conf_manifest = None
        confinement_digest = None
        empty_cwd: Optional[str] = None
        attempt: Optional[Dict[str, str]] = None
        attempt_authority = None
        if lane in PROFILE_POLICIES:
            conf_root: Optional[str]
            if lane == "conf":
                candidate = substituted_params.get("omp_conf_root")
                if not isinstance(candidate, str) or not candidate:
                    return None, self._omp_expectation_error(
                        "omp_conf requires the workflow omp_conf_root input"
                    ), None, None
                conf_root = candidate
            elif lane == "no-tools":
                conf_root = provider_conf_root
            else:
                conf_root = neutral_conf_root()
            if (
                self.profile_conf_fd is not None
                and lane not in {"no-tools", "conf"}
            ):
                return None, self._omp_expectation_error(
                    "retained conf authority is invalid for this OMP lane"
                ), None, None
            try:
                conf_fd = (
                    os.dup(self.profile_conf_fd)
                    if self.profile_conf_fd is not None
                    else os.open(
                        conf_root,
                        os.O_RDONLY | os.O_DIRECTORY
                        | os.O_NOFOLLOW | os.O_CLOEXEC,
                    )
                )
            except OSError as exc:
                return None, self._omp_expectation_error(
                    f"cannot open the OMP conf root: {exc}"
                ), None, None
            try:
                conf_manifest = admit_conf_tree(conf_fd).manifest_sha256
                if lane == "no-tools" and self.no_tools_conf_root is not None:
                    observed = os.fstat(conf_fd)
                    expected_identity = self.no_tools_conf_identity
                    if expected_identity != (observed.st_dev, observed.st_ino):
                        return None, self._omp_expectation_error(
                            "frozen no-tools conf root identity disagrees"
                        ), None, None
                    if conf_manifest != self.no_tools_conf_manifest_sha256:
                        return None, self._omp_expectation_error(
                            "frozen no-tools conf manifest disagrees"
                        ), None, None
            except (OSError, TypeError, ValueError, OmpConfError) as exc:
                return None, self._omp_expectation_error(
                    f"cannot admit the OMP conf root: {exc}"
                ), None, None
            finally:
                os.close(conf_fd)
            merged_env = os.environ.copy()
            if env:
                merged_env.update(env)
            home = merged_env.get("HOME")
            roots = {
                "data": merged_env.get("XDG_DATA_HOME"),
                "state": merged_env.get("XDG_STATE_HOME"),
                "cache": merged_env.get("XDG_CACHE_HOME"),
                "temp": merged_env.get("TMPDIR"),
            }
            if not home or any(not value for value in roots.values()):
                return None, self._omp_expectation_error(
                    "OMP profile launch requires HOME, XDG_DATA_HOME, "
                    "XDG_STATE_HOME, XDG_CACHE_HOME, and TMPDIR in the "
                    "provider environment"
                ), None, None
            env_roots = dict(roots)
            workspace = (
                os.fspath(self.workspace)
                if self.workspace is not None
                else os.getcwd()
            )
            # Per-invocation nonce: a crashed-run leftover can never poison a
            # later launch (the deterministic path remains the direct-seam
            # fallback inside the adapter). The path is frozen into the
            # executed argv so the adapter opens only the parent-prepared dir.
            empty_cwd = empty_omp_cwd(
                home=home,
                lane=lane,
                workspace=workspace,
                session_dir=provider_session_dir,
                conf_root=conf_root,
                env_roots=env_roots,
                nonce=secrets.token_hex(8),
            )
            try:
                create_empty_omp_cwd(empty_cwd)
            except LaunchFsError as exc:
                return None, self._omp_expectation_error(
                    f"cannot prepare the empty OMP cwd: {exc}"
                ), None, None
            nonce = empty_omp_cwd_nonce(
                empty_cwd,
                expected_key=profile_attempt_key(
                    lane=lane, workspace=workspace,
                    session_dir=provider_session_dir, conf_root=conf_root,
                    env_roots=env_roots,
                ),
            )
            attempt = profile_attempt_roots(
                env_roots=env_roots, lane=lane, workspace=workspace,
                session_dir=provider_session_dir, conf_root=conf_root,
                nonce=nonce,
            )
            try:
                attempt_authority = create_profile_attempt_authority(attempt)
                if self.profile_conf_fd is not None:
                    descriptor = os.dup(self.profile_conf_fd)
                    attempt_authority.root_fds["__conf__"] = descriptor
                    attempt_authority.path_fds[conf_root] = descriptor
            except (LaunchFsError, OSError) as exc:
                return None, self._omp_expectation_error(
                    f"cannot prepare the OMP attempt roots: {exc}"
                ), empty_cwd, attempt_authority
            # X5: the pinned OMP worktree base under the ACTUAL child HOME the
            # adapter will use (~/.omp/wt); the parent re-validates the same
            # root at close so an in-window recreated worktree cannot pass.
            isolated_worktree_root = os.path.join(attempt["HOME"], ".omp", "wt")
            protected, write, read = profile_root_sets(
                lane=lane,
                home_omp=os.path.join(attempt["HOME"], ".omp"),
                session_dir=provider_session_dir,
                conf_root=conf_root,
                workspace=workspace,
                empty_cwd=empty_cwd,
                env_roots=attempt_env_roots(attempt),
            )
            owned_fds: list[int] = []
            try:
                digest_fds = []
                for _role, path in (*protected, *write, *read):
                    descriptor = attempt_authority.path_fds.get(path)
                    if descriptor is None:
                        descriptor = open_dir_no_follow(path)
                        owned_fds.append(descriptor)
                    digest_fds.append(descriptor)
                confinement_digest = canonical_policy_digest(
                    lane=lane,
                    home_omp=os.path.join(attempt["HOME"], ".omp"),
                    session_dir=provider_session_dir,
                    conf_root=conf_root,
                    workspace=workspace,
                    empty_cwd=empty_cwd,
                    env_roots=attempt_env_roots(attempt),
                    root_fds=tuple(digest_fds),
                )
            except (TypeError, ValueError, LaunchFsError, ConfinementError) as exc:
                return None, self._omp_expectation_error(
                    f"cannot derive the OMP confinement digest: {exc}"
                ), empty_cwd, attempt_authority
            finally:
                for descriptor in owned_fds:
                    os.close(descriptor)
        session_identity = None
        if (
            persistence == "fresh"
            and isinstance(provider_session_dir, str)
            and provider_session_dir
        ):
            try:
                observed_session_identity = session_dir_identity(
                    provider_session_dir)
                if (
                    provider_session_identity is not None
                    and observed_session_identity != provider_session_identity
                ):
                    return None, self._omp_expectation_error(
                        "OMP fresh visit directory identity changed"
                    ), empty_cwd, attempt_authority
                session_identity = (
                    provider_session_identity or observed_session_identity)
            except LaunchFsError as exc:
                return None, self._omp_expectation_error(
                    f"cannot verify the OMP fresh visit directory: {exc}"
                ), empty_cwd, attempt_authority
        # The adapter frame records post-wrapper sys.argv[1:]; freeze exactly
        # that slice, verifying the code-owned wrapper prefix first so a
        # forged command can never pass a frame-vs-expectation mismatch.
        wrapper = (sys.executable, "-m", "orchestrator.providers.omp_launch")
        if tuple(command[:3]) != wrapper:
            return None, self._omp_expectation_error(
                "OMP command must start with the code-owned launch wrapper"
            ), empty_cwd, attempt_authority
        if lane not in PROFILE_POLICIES:
            isolated_worktree_root = os.path.join(
                composed_env.get("HOME", ""), ".omp", "wt"
            )
        child_argv = tuple(command[3:])
        try:
            expectation = OmpTransportExpectation(
                lane=lane,
                persistence=persistence,
                binary=binary_projection(OMP_BINARY_PIN),
                stdout_session_id=None,
                visit_key=visit_key,
                child_argv=child_argv,
                conf_manifest_sha256=conf_manifest,
                confinement_policy_sha256=confinement_digest,
                session_dir_identity=session_identity,
                isolated_worktree_root=isolated_worktree_root,
            )
        except (TypeError, ValueError) as exc:
            return None, self._omp_expectation_error(
                f"invalid OMP transport expectation: {exc}"
            ), empty_cwd, attempt_authority
        return expectation, None, empty_cwd, attempt_authority

    @staticmethod
    def _remove_prepared_empty_cwd(empty_cwd: Optional[str]) -> None:
        """Best-effort removal of a parent-prepared empty cwd after a failure."""
        if not empty_cwd:
            return
        try:
            os.rmdir(empty_cwd)
        except OSError:
            pass

    @staticmethod
    def _remove_prepared_omp_roots(
        empty_cwd: Optional[str], attempt_authority: Optional[Any]
    ) -> None:
        """Release parent-owned profile paths after pre-spawn failure."""
        ProviderExecutor._remove_prepared_empty_cwd(empty_cwd)
        if attempt_authority is not None:
            attempt_authority.close()

    @staticmethod
    def _inject_omp_carriers(
        child_env: Dict[str, str],
        *,
        empty_cwd: Optional[str],
        attempt_authority: Optional[Any],
        session_request: Optional[ProviderSessionRequest],
        provider_session_dir: Optional[str],
        session_identity: Optional[Tuple[int, int]],
    ) -> Optional[Dict[str, Any]]:
        """Inject the code-owned internal carriers into the composed child env.

        The per-invocation empty cwd (profile lanes) and the fresh
        session-dir path/identity ride the trusted carrier names; the adapter
        reads them instead of any public flag and the confinement helper
        strips them before the exact positive child env. Authored carriers
        were rejected before derivation; this only adds code-owned values.
        """
        from .omp_launch_policy import (
            ATTEMPT_FDS_ENV,
            EMPTY_CWD_ENV,
            SESSION_DIR_ENV,
            SESSION_IDENTITY_ENV,
        )

        if empty_cwd is not None:
            child_env[EMPTY_CWD_ENV] = empty_cwd
        if attempt_authority is not None:
            child_env[ATTEMPT_FDS_ENV] = attempt_authority.carrier()
        if (
            session_request is not None
            and session_request.mode == ProviderSessionMode.FRESH
            and isinstance(provider_session_dir, str)
            and provider_session_dir
        ):
            child_env[SESSION_DIR_ENV] = provider_session_dir
            if session_identity is not None:
                child_env[SESSION_IDENTITY_ENV] = (
                    f"{session_identity[0]}:{session_identity[1]}"
                )
        return None

    @staticmethod
    def _omp_expectation_error(message: str) -> Dict[str, Any]:
        return {
            "type": "validation_error",
            "message": message,
            "context": {},
        }

    @staticmethod
    def _prepared_canonical_policy_value(
        provider: Any,
        substituted_params: Mapping[str, Any],
        canonical_option: str,
    ) -> Optional[str]:
        """Project a declared canonical value without inspecting command argv."""

        binding = provider.call_policy_bindings.get(canonical_option)
        if binding is None:
            return None
        value = substituted_params.get(binding.target_param)
        if value is None:
            return None
        if not isinstance(value, str) or not value:
            raise ValueError(
                "prepared canonical provider policy value is invalid"
            )
        return value

    def prepare_restricted_invocation(self, profile, *, provider_name, session_request, **options):
        from .live_confinement import socket_scoped_command
        from .types import RestrictedProfile

        try:
            self.restricted_preflight(self.registry, provider_name, profile)
            if session_request is None or any(options.get(key) for key in (
                    "reviewer", "slash_command", "open_input", "fork_session", "provider_session_dir",
                    "provider_session_identity")):
                raise ProviderSessionRefusal("live_profile_unsupported", "restricted turn requires closed session input")
            if options.get("on_progress") is not None and profile != RestrictedProfile.CODEX_MANAGED_V1:
                raise ProviderSessionRefusal("live_profile_unsupported", "profile has no public progress channel")
        except ProviderSessionRefusal as exc:
            return None, {"type": exc.code, "message": str(exc)}
        checker = profile == RestrictedProfile.CODEX_SKILL_V1
        codex = checker or profile == RestrictedProfile.CODEX_MANAGED_V1
        if checker != bool(session_request.skill_command) or checker != bool(session_request.skill_digest):
            return None, {"type": "live_profile_unsupported", "message": "checker mode and skill input differ"}
        if codex and options.get("timeout_sec") is None:
            options["timeout_sec"] = 300
        request = replace(session_request, skill_command=None, skill_digest=None) if checker else session_request
        invocation, error = self.prepare_invocation(provider_name=provider_name, session_request=request, **options)
        if error is not None or invocation is None:
            return invocation, error
        try:
            if codex:
                from .bundled.live_codex import managed_command
                executable = self.registry.get(provider_name).command[0]
                command = managed_command(executable, invocation.prepared_provider_policy, session_request)
            else:
                tools = (PI.require().scoped_lead_flags() if profile == RestrictedProfile.PI_SCOPED_LEAD_V1
                         else ["--no-tools"])
                command = [*invocation.command, *tools, "--no-mcp", "--no-themes", "--offline"]
            command = socket_scoped_command(command)
        except ValueError as exc:
            return None, {"type": "live_profile_unsupported", "message": str(exc)}
        drop = ("ORCHESTRATOR_OUTPUT_BUNDLE_PATH", "OPENAI_API_KEY", "CODEX_API_KEY")
        if codex:
            drop += ("CHATGPT_BASE_URL", *[name for name in os.environ if name.startswith("OPENAI_")])
        if profile == RestrictedProfile.PI_SCOPED_LEAD_V1:
            drop += ("NODE_OPTIONS", "NODE_PATH", "CHATGPT_BASE_URL",
                     *[name for name in os.environ if name.startswith("OPENAI_")])
        return replace(invocation, command=command, session_request=session_request, env_unset=(*invocation.env_unset, *drop),
                       private_stderr=profile == RestrictedProfile.PI_SCOPED_LEAD_V1), None

    @staticmethod
    def restricted_preflight(registry, name, profile):
        from .live_confinement import socket_scope_available
        from .types import RestrictedProfile

        if profile in {RestrictedProfile.CODEX_MANAGED_V1, RestrictedProfile.CODEX_SKILL_V1}:
            return ProviderExecutor._managed_codex_preflight(registry, name)
        if profile in {RestrictedProfile.PI_JSON_V1, RestrictedProfile.PI_SCOPED_LEAD_V1} and name in {"pi", "pi_metered"}:
            try:
                adapter = PI.require()
                expected = adapter.make_templates()[name]
                if profile == RestrictedProfile.PI_SCOPED_LEAD_V1:
                    adapter.scoped_lead_flags()
                if shutil.which(expected.command[0]) is None:
                    raise ValueError("the restricted Pi profile requires an installed Pi CLI")
                if registry.is_builtin(name) and registry.get(name) == expected and socket_scope_available():
                    return
            except ProviderAdapterError as exc:
                raise ProviderSessionRefusal(exc.code, str(exc)) from exc
            except ValueError as exc:
                raise ProviderSessionRefusal("live_profile_unsupported", str(exc)) from exc
        raise ProviderSessionRefusal("live_profile_unsupported",
            "restricted Pi JSON requires the built-in session template and Linux Landlock ABI 6")

    @staticmethod
    def _managed_codex_preflight(registry, name):
        from .adapters import BUNDLED
        from .live_confinement import socket_scope_available

        try:
            expected = BUNDLED.require().make_templates().get(name)
            if (expected is not None and registry.is_builtin(name) and registry.get(name) == expected
                    and expected.session_support is not None
                    and expected.session_support.metadata_mode == ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT
                    and shutil.which(expected.command[0]) is not None and socket_scope_available()):
                return
        except ProviderAdapterError as exc:
            raise ProviderSessionRefusal(exc.code, str(exc)) from exc
        raise ProviderSessionRefusal("live_profile_unsupported",
            "managed Codex JSON requires the installed Codex CLI, a built-in keyed session template and Linux Landlock ABI 6")

    def reviewer_preflight(self, provider_name: str) -> None:
        """Reject unsupported reviewers before the coordinator starts its source branch."""
        if not self.registry.supports_observer_reviewer(provider_name):
            raise ProviderSessionRefusal("observer_reviewer_unsupported", "observer reviewer requires a built-in Codex or Pi session provider")

    def _resolve_slash_call(self, provider_name: str, command: str | None, prompt: str | None,
                            reviewer: bool, session_inputs: tuple[object, ...]) -> tuple[ModuleType | None, str]:
        if command is None:
            return None, ""
        adapter = self.registry.slash_preflight(provider_name, command)
        if reviewer or any(item is not None for item in session_inputs):
            raise _slash_unsupported(provider_name, command, "native commands require one closed, non-session call")
        if prompt == command:
            return adapter, ""
        prefix = command + " "
        if isinstance(prompt, str) and prompt.startswith(prefix) and len(prompt) > len(prefix):
            return adapter, prompt[len(prefix):]
        raise _slash_unsupported(provider_name, command, "expected the bare command followed by any literal argument")

    def session_preflight(self, provider_name: str, *, fork_session: Optional[str] = None,
                          continue_session: Optional[str] = None, two_turn: bool = False) -> Optional[_ForkSource]:
        """Judge a call from an existing session before `started` (provider_call_fork_session design D5, D9).

        Resolves the template as `prepare_invocation` does. Returns a fork's located source (it opens; nothing is
        read), None otherwise; raises ProviderSessionRefusal. An agy fork needs `tmux` on the `PATH` and finds its
        source by file name in `$HOME/.gemini/antigravity-cli/conversations`; Claude, Codex and Pi forks use the
        native store and cannot deliver in two turns (`two_turn`). Pi also checks a closed native head before
        either a fork or an append, and resolves the UUID to an exact path at preparation.
        """
        from .native_store import native_store_adapter

        template = self.registry.get(provider_name)
        if template is None or (fork_session is None and continue_session is None):
            return None     # an unknown template fails at preparation (`provider_not_found`)
        if continue_session is not None:
            if not continues_sessions(template):
                raise ProviderSessionRefusal("provider_session_continue_unsupported", f"provider {provider_name!r} "
                    "cannot append to a session: only an `agy` or `pi` template with a resume command can")
            if template.command[:1] == ["pi"]:
                _pi_source(continue_session)
                return None
            _require_session_id(continue_session, _AGY_CONVERSATION_ID, "an agy conversation id")
            return None
        if forks_in_tui(template):
            if shutil.which("tmux") is None:
                raise ProviderSessionRefusal("provider_session_fork_unsupported", f"provider {provider_name!r} "
                    "forks through the agy TUI in a private tmux server, and `tmux` is not on the PATH")
            _require_session_id(fork_session, _AGY_CONVERSATION_ID, "an agy conversation id")
            return _locate_agy_source(fork_session)
        if two_turn:
            raise ProviderSessionRefusal("provider_session_fork_unsupported", f"provider {provider_name!r} cannot "
                "fork with two-turn delivery: only an `agy` fork delivers in two turns")
        mode = fork_store(template)
        if template.command[:1] == ["pi"]:
            return _pi_source(fork_session)
        adapter = native_store_adapter(mode)
        _require_session_id(fork_session, _SESSION_UUID, "a canonical session UUID")
        return _locate_source(template.command[0], adapter, fork_session)

    def session_source(self, provider_name: str, fork_session: str) -> Dict[str, Any]:
        """At launch: locate the fork's source again and record its size and SHA-256 (CLI, id, home; no path).
        A source that vanished or became unreadable since the preflight raises its ProviderSessionRefusal."""
        return self.session_preflight(provider_name, fork_session=fork_session).evidence()

    def fork_agy(self, provider_name: str, fork_session: str, *, cwd: Path, env: Dict[str, str],
                 overlay: Dict[str, str], logical_workspace_root: Optional[Path] = None,
                 transport_root: Path = Path("/tmp")) -> Dict[str, Any]:
        """At launch of an agy fork call: locate the source again, then run the fork step (`agy_fork.fork`, design
        D9) in `cwd` with the launch's environment from `_build_process_environment` (the template's `env_unset`
        applied; `env` and `overlay` as a launch's). Returns the `session_source.json` record naming the fork;
        raises ProviderSessionRefusal or `agy_fork.AgyForkFailed`."""
        from . import agy_fork

        source = self.session_preflight(provider_name, fork_session=fork_session)
        template = self.registry.get(provider_name)
        tui = ProviderInvocation(command=[fork_session if word == "${SESSION_ID}" else word for word in AGY_FORK_TUI],
                                 input_mode=InputMode.ARGV, env=dict(env), env_unset=tuple(template.env_unset))
        process_env = self._build_process_environment(tui, dict(overlay), logical_workspace_root)
        self.host_provider_warnings.before_launch(provider_name)
        return agy_fork.fork(fork_session, home=source.home, cwd=cwd, env=process_env, transport_root=transport_root)

    def prepare_interactive_invocation(
        self,
        *,
        provider_name: str,
        params: Dict[str, Any],
        context: Dict[str, Any],
        prompt_content: str,
        invocation_id: str,
        member_id: str,
        attempt_scope_key: str,
        attempt_ordinal: int,
        cwd: Optional[Path],
        env: Optional[Dict[str, str]] = None,
        secrets: Optional[List[str]] = None,
        timeout_sec: Optional[int] = None,
        provider_call_policy: Optional[Mapping[str, object]] = None,
        session_id: Optional[str] = None,
        task_turn: bool = False,
    ) -> Tuple[
        Optional[InteractiveMemberInvocation],
        Optional[Dict[str, Any]],
    ]:
        """Resolve one interactive provider invocation: the declared queued-interactive capability (phased
        delivery), or with `task_turn` the built-in's interactive launch row, with no turn queue (an interactive
        task turn, design provider_interactive_calls N3). `session_id` fills only a row that has `${SESSION_ID}`,
        and such a row without one is a `validation_error`. Either way the client's environment drops the
        template's `env_unset` and the names a surrounding Claude Code session sets (N11)."""

        provider = self.registry.get(provider_name)
        if provider is None:
            return None, {
                "type": "provider_not_found",
                "message": f"Provider '{provider_name}' not found",
                "context": {"provider": provider_name},
            }
        command_template, support, command_error = self._interactive_command(provider, provider_name, task_turn)
        if command_error is not None:
            return None, command_error

        translated_policy: Dict[str, str] = {}
        policy_fragments: Dict[str, Tuple[str, ...]] = {}
        if provider_call_policy is not None:
            try:
                normalized_policy = canonical_workflow_call_policy(
                    provider_call_policy
                )
            except (TypeError, ValueError):
                unsupported = sorted(
                    str(key)
                    for key in set(provider_call_policy)
                    - {"model", "effort", "delivery", "materialization_attempts"}
                )
                return None, self._unsupported_call_policy_error(
                    provider_name,
                    unsupported[0] if unsupported else "provider_call_policy",
                )
            for canonical_option in CALL_POLICY_OPTION_ORDER:
                if canonical_option not in normalized_policy:
                    continue
                binding = provider.call_policy_bindings.get(canonical_option)
                if binding is None:
                    return None, self._unsupported_call_policy_error(
                        provider_name,
                        canonical_option,
                    )
                translated_policy[binding.target_param] = (
                    str(normalized_policy[canonical_option])
                )
                if binding.argv_fragment is not None:
                    policy_fragments[canonical_option] = tuple(
                        binding.argv_fragment
                    )

        merged_params = self.registry.merge_params(
            provider_name,
            params or {},
        )
        merged_params.update(translated_policy)
        substituted_params, param_errors = self._substitute_params(
            merged_params,
            context,
        )
        if param_errors:
            return None, {
                "type": "substitution_error",
                "message": "Failed to substitute provider parameters",
                "context": {"errors": param_errors},
            }

        for canonical_option in CALL_POLICY_OPTION_ORDER:
            fragment = policy_fragments.get(canonical_option)
            if fragment is not None:
                command_template.extend(fragment)
        command, missing_placeholders, invalid_prompt = self._build_command(
            command_template=command_template,
            input_mode=InputMode.ARGV,
            params=substituted_params,
            context=context,
            prompt=prompt_content,
            session_id=session_id,
        )
        if invalid_prompt:
            return None, {
                "type": "validation_error",
                "message": "Interactive provider prompt binding is invalid",
                "context": {"invalid_prompt_placeholder": True},
            }
        if missing_placeholders:
            return None, {
                "type": "validation_error",
                "message": (
                    "Missing placeholders: "
                    + ", ".join(missing_placeholders)
                ),
                "context": {
                    "missing_placeholders": missing_placeholders,
                },
            }
        (
            pre_prompt_command,
            pre_prompt_missing_placeholders,
            pre_prompt_invalid_prompt,
        ) = self._build_command(
            command_template=command_template,
            input_mode=InputMode.ARGV,
            params=substituted_params,
            context=context,
            prompt="${PROMPT}",
            session_id=session_id,
        )
        if pre_prompt_invalid_prompt or pre_prompt_missing_placeholders:
            return None, {
                "type": "validation_error",
                "message": (
                    "Interactive provider pre-prompt command binding is "
                    "invalid"
                ),
                "context": {
                    "invalid_prompt_placeholder": (
                        pre_prompt_invalid_prompt
                    ),
                    "missing_placeholders": (
                        pre_prompt_missing_placeholders
                    ),
                },
            }

        secrets_context = self.secrets_manager.resolve_secrets(
            declared_secrets=secrets,
            step_env=env,
        )
        if secrets_context.missing_secrets:
            return None, {
                "type": "missing_secrets",
                "message": (
                    "Missing required secrets: "
                    + ", ".join(secrets_context.missing_secrets)
                ),
                "context": {
                    "missing_secrets": secrets_context.missing_secrets,
                },
            }
        try:
            effort = self._prepared_canonical_policy_value(provider, substituted_params, "effort")
            if BUILTIN_OWNERS.get(provider_name) == PI and self.registry.is_builtin(provider_name):
                PI.require().validate_effort(effort)
            prepared_provider_policy = PreparedProviderPolicy(
                provider_name=provider_name,
                model=self._prepared_canonical_policy_value(
                    provider,
                    substituted_params,
                    "model",
                ),
                effort=self._prepared_canonical_policy_value(
                    provider,
                    substituted_params,
                    "effort",
                ),
                timeout_sec=timeout_sec,
                input_mode=provider.input_mode.value,
            )
        except (TypeError, ValueError) as exc:
            return None, {
                "type": "provider_policy_invalid",
                "message": "Prepared provider policy is invalid",
                "context": {"error": str(exc)},
            }
        try:
            invocation = InteractiveMemberInvocation(
                invocation_id=invocation_id,
                member_id=member_id,
                attempt_scope_key=attempt_scope_key,
                attempt_ordinal=attempt_ordinal,
                resolved_command=tuple(command),
                cwd=cwd,
                env=self._interactive_env(provider, secrets_context.child_env),
                support=support,
                pre_prompt_command=tuple(pre_prompt_command),
                prepared_provider_policy=prepared_provider_policy,
            )
        except (TypeError, ValueError) as exc:
            return None, {
                "type": "interactive_invocation_invalid",
                "message": str(exc),
                "context": {"provider": provider_name},
            }
        return invocation, None

    def _interactive_command(
        self,
        provider: ProviderTemplate,
        provider_name: str,
        task_turn: bool,
    ) -> Tuple[Optional[List[str]], Optional[InteractiveSessionSupport], Optional[Dict[str, Any]]]:
        """(command template, turn queue, error): with `task_turn` the built-in's interactive launch row and no
        turn queue; otherwise the declared queued-interactive capability."""
        if task_turn:
            row = self.registry.interactive_call(provider_name)
            if row is None:
                return None, None, {
                    "type": "interactive_unsupported_template",
                    "message": "Provider has no interactive launch row",
                    "context": {"provider": provider_name},
                }
            return list(row), None, None
        support = provider.interactive_session_support
        if (
            support is None
            or support.schema_version
            != INTERACTIVE_TERMINAL_TURN_QUEUE_SCHEMA_VERSION
        ):
            return None, None, {
                "type": "interactive_session_capability_invalid",
                "message": (
                    "Provider does not declare the required queued "
                    "interactive-session capability"
                ),
                "context": {"provider": provider_name},
            }
        capability_errors = (
            validate_interactive_session_support_capability(support)
        )
        if capability_errors:
            return None, None, {
                "type": "interactive_session_capability_invalid",
                "message": "Provider interactive-session capability is invalid",
                "context": {
                    "provider": provider_name,
                    "errors": list(capability_errors),
                },
            }
        return list(support.command), support, None

    @staticmethod
    def _interactive_env(provider: ProviderTemplate, child_env: Mapping[str, str]) -> Dict[str, str]:
        """`child_env` without the template's `env_unset` and the names of a surrounding Claude Code session."""
        dropped = {*provider.env_unset, *CLAUDE_SESSION_NAMES}
        return {name: value for name, value in child_env.items() if name not in dropped}

    @staticmethod
    def _unsupported_call_policy_error(
        provider_name: str,
        canonical_option: str,
    ) -> Dict[str, Any]:
        """Build the bounded pre-invocation unsupported-policy failure."""
        return {
            "type": "provider_call_policy_unsupported",
            "message": "Provider call policy option is not supported",
            "context": {
                "provider": provider_name,
                "option": canonical_option,
            },
        }

    @staticmethod
    def _release_inherited_fds(
        invocation: ProviderInvocation, *, spawned: bool
    ) -> None:
        authority = invocation.inherited_fd_authority
        if authority is not None:
            authority.detach() if spawned else authority.close()
        else:
            for descriptor in invocation.inherited_fds:
                try:
                    os.close(descriptor)
                except OSError:
                    pass
        invocation.inherited_fds = ()
        invocation.inherited_fd_authority = None

    def _start_process(self, invocation: ProviderInvocation, **kwargs):
        try:
            policy = invocation.prepared_provider_policy
            if policy is not None:
                self.host_provider_warnings.before_launch(policy.provider_name)
            process = subprocess.Popen(
                invocation.command,
                pass_fds=invocation.inherited_fds,
                **kwargs,
            )
        except BaseException:
            self._release_inherited_fds(invocation, spawned=False)
            raise
        self._release_inherited_fds(invocation, spawned=True)
        return process


    def execute(
        self,
        invocation: ProviderInvocation,
        cwd: Optional[Path] = None,
        stream_output: bool = False,
        session_runtime: Optional[Dict[str, Any]] = None,
        control: Optional[ProviderExecutionControl] = None,
        *,
        observation_handle: Optional[ProviderObservationHandle] = None,
        execution_env_overlay: Optional[Dict[str, str]] = None,
        logical_workspace_root: Optional[Path] = None,
    ) -> ProviderExecutionResult:
        """Execute while keeping optional observation outside result semantics."""
        active_observation, owns_observation = self._acquire_observation_handle(
            observation_handle
        )
        try:
            return self._execute(
                invocation,
                cwd=cwd,
                stream_output=stream_output,
                session_runtime=session_runtime,
                control=control,
                observation_handle=active_observation,
                execution_env_overlay=execution_env_overlay,
                logical_workspace_root=logical_workspace_root,
            )
        finally:
            self._finalize_observation(
                active_observation,
                owned=owns_observation,
            )
            if invocation.inherited_fds:
                self._release_inherited_fds(invocation, spawned=False)

    def _execute(
        self,
        invocation: ProviderInvocation,
        cwd: Optional[Path] = None,
        stream_output: bool = False,
        session_runtime: Optional[Dict[str, Any]] = None,
        control: Optional[ProviderExecutionControl] = None,
        *,
        observation_handle: Optional[ProviderObservationHandle] = None,
        execution_env_overlay: Optional[Dict[str, str]] = None,
        logical_workspace_root: Optional[Path] = None,
    ) -> ProviderExecutionResult:
        """
        Execute a prepared provider invocation.

        Args:
            invocation: Provider invocation to execute
            cwd: Working directory (default: workspace)
            control: Optional cancellable process-group lifecycle

        Returns:
            Execution result with output and metadata
        """
        working_dir = cwd or self.workspace
        start_time = time.time()
        process_env = self._build_process_environment(
            invocation,
            execution_env_overlay,
            logical_workspace_root,
        )

        if (
            invocation.metadata_mode
            == ProviderSessionMetadataMode.OMP_JSON_STDOUT.value
            and invocation.omp_transport_expectation is None
        ):
            return ProviderExecutionResult(
                exit_code=2,
                stdout=b"",
                stderr=b"",
                duration_ms=0,
                error={
                    "type": "provider_pre_execution_failed",
                    "message": (
                        "OMP JSON transport requires a parent-derived "
                        "OmpTransportExpectation"
                    ),
                    "context": {},
                },
            )

        if control is not None:
            return self._execute_controlled_invocation(
                invocation=invocation,
                working_dir=working_dir,
                stream_output=stream_output,
                start_time=start_time,
                session_runtime=session_runtime,
                control=control,
                observation_handle=observation_handle,
                process_env=process_env,
            )

        try:
            logger.debug(f"Executing command: {invocation.command}")
            if invocation.input_mode == InputMode.STDIN:
                logger.debug(f"Using stdin mode, prompt size: {len(invocation.prompt or '')} bytes")

            # Every call owns its process group (plain, quiet, observed and session alike), so a timeout or a
            # run-ending signal ends its whole tree (design P1); the run forwards signals (`signals_end_calls`).
            return self._execute_controlled_invocation(
                invocation=invocation,
                working_dir=working_dir,
                stream_output=stream_output,
                start_time=start_time,
                session_runtime=session_runtime,
                control=ProviderExecutionControl(),
                observation_handle=observation_handle,
                process_env=process_env,
                controlled=False,
            )

        except Exception as e:
            # Other execution errors
            duration_ms = int((time.time() - start_time) * 1000)
            return ProviderExecutionResult(
                exit_code=1,
                stdout=b"",
                stderr=str(e).encode('utf-8'),
                duration_ms=duration_ms,
                error={
                    "type": "execution_error",
                    "message": str(e),
                    "context": {}
                }
            )

    @staticmethod
    def _build_process_environment(
        invocation: ProviderInvocation,
        execution_env_overlay: Optional[Dict[str, str]],
        logical_workspace_root: Optional[Path] = None,
    ) -> Dict[str, str]:
        """Build process env without mutating the prepared invocation."""

        if (
            execution_env_overlay is not None
            and type(execution_env_overlay) is not dict
        ):
            raise TypeError(
                "execution_env_overlay must be an exact dict or None"
            )
        if execution_env_overlay is not None:
            if any(type(key) is not str for key in execution_env_overlay):
                raise TypeError(
                    "execution_env_overlay keys must be strings"
                )
            if any(
                type(value) is not str
                for value in execution_env_overlay.values()
            ):
                raise TypeError(
                    "execution_env_overlay values must be strings"
                )
            if any(
                not key or "=" in key or "\0" in key
                for key in execution_env_overlay
            ):
                raise ValueError("execution_env_overlay key is invalid")
            if any(
                "\0" in value
                for value in execution_env_overlay.values()
            ):
                raise ValueError("execution_env_overlay value is invalid")

        process_env = os.environ.copy()
        if invocation.env:
            process_env.update(invocation.env)
        if execution_env_overlay:
            process_env.update(execution_env_overlay)
        for name in invocation.env_unset:
            process_env.pop(name, None)
        process_env.pop("ORCHESTRATOR_WORKSPACE_ROOT", None)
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
            process_env["ORCHESTRATOR_WORKSPACE_ROOT"] = (
                logical_workspace_root.as_posix()
            )
        return process_env

    def _execute_controlled_invocation(
        self,
        *,
        invocation: ProviderInvocation,
        working_dir: Path,
        stream_output: bool,
        start_time: float,
        session_runtime: Optional[Dict[str, Any]],
        control: ProviderExecutionControl,
        observation_handle: Optional[ProviderObservationHandle],
        process_env: Dict[str, str],
        controlled: bool = True,
    ) -> ProviderExecutionResult:
        """Execute one opt-in invocation inside a runtime-owned process group."""
        expected_session_id: Optional[str] = None
        accumulator: SessionTransportAccumulator | None = None
        open_writer = _OpenInputWriter.for_invocation(invocation)

        def _emit_assistant_text(assistant_text: str) -> None:
            if accumulator is None:
                return
            snapshot = accumulator.snapshot()
            if not snapshot.assistant_text_is_eligible(
                expected_session_id=expected_session_id,
            ):
                return
            if invocation.slash_command is not None and not self._can_encode_utf8(assistant_text):
                return  # Finalization reports malformed command output as a transport failure.
            self._append_activity_text(invocation, assistant_text)      # first: a failed console write skips the rest
            if stream_output:
                self._emit_session_assistant_text(assistant_text, self._console(invocation, "stdout"))
            self._append_observation_display(
                observation_handle,
                assistant_text.encode("utf-8"),
            )

        def _emit_tool_activity(activity: str) -> None:
            if accumulator is None:
                return
            if not accumulator.snapshot().assistant_text_is_eligible(
                expected_session_id=expected_session_id,
            ):
                return
            self._emit_session_tool_activity(
                activity,
                stream_output=stream_output,
                observation_handle=observation_handle,
                console=self._console(invocation, "stdout"),
                readable=getattr(invocation.live_output, "activity", None),
            )

        shown = (stream_output or observation_handle is not None
                 or getattr(invocation.live_output, "activity", None) is not None)
        try:
            control.claim_spawn()
        except Exception as exc:
            control.spawn_failed(exc)
            return self._controlled_launch_failure_result(
                error=exc,
                start_time=start_time,
            )

        try:
            stdin_input = self._provider_stdin_input(invocation)
            logger.debug(f"Executing command: {invocation.command}")
            if invocation.input_mode == InputMode.STDIN:
                logger.debug(
                    "Using stdin mode, prompt size: "
                    f"{len(invocation.prompt or '')} bytes"
                )
            expected_session_id = self._expected_session_id(invocation)
            accumulator = create_session_transport_accumulator(
                invocation.metadata_mode,
                assistant_text_callback=_emit_assistant_text if shown else None,
                tool_activity_callback=_emit_tool_activity if shown else None,
                expectation=invocation.omp_transport_expectation,
                acknowledgment_callback=getattr(open_writer, "acknowledge", None),
                on_progress=invocation.on_progress,
                expected_session_id=expected_session_id,
            )
            if accumulator is not None and controlled:
                control.publish_session_snapshot(accumulator.snapshot())
            process = self._start_process(
                invocation,
                cwd=str(working_dir),
                env=process_env,
                bufsize=0,
                stdin=(
                    subprocess.PIPE
                    if stdin_input is not None
                    else subprocess.DEVNULL
                ),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                start_new_session=True,
            )
        except BaseException as exc:
            control.spawn_failed(exc)
            if not isinstance(exc, Exception):
                raise
            return self._controlled_launch_failure_result(
                error=exc,
                start_time=start_time,
            )

        # start_new_session makes the leader pid the invocation-owned PGID.
        # Binding is deliberately the first action after successful creation.
        try:
            control.bind(process, process.pid)
        except BaseException as exc:
            failure_result = self._fail_control_bind(
                process=process,
                control=control,
                start_time=start_time,
                error=exc,
            )
            if not isinstance(exc, Exception):
                raise
            return failure_result

        stdout_buf = bytearray()
        stderr_buf = bytearray()
        capture_threads: List[threading.Thread] = []
        capture_outcomes: Dict[
            str,
            Tuple[bool, Optional[str]],
        ] = {}
        capture_outcome_lock = threading.Lock()
        stdin_threads: List[threading.Thread] = []
        stdin_outcomes: Dict[
            str,
            Tuple[bool, Optional[str]],
        ] = {}
        stdin_outcome_lock = threading.Lock()
        with live_invocation(control):   # through the cleanup too: a third signal kills every registered group
            try:
                return self._open_input_outcome(open_writer, self._run_bound_controlled_invocation(
                    invocation=invocation,
                    process=process,
                    stdin_input=stdin_input,
                    open_writer=open_writer,
                    stream_output=stream_output,
                    start_time=start_time,
                    session_runtime=session_runtime,
                    control=control,
                    accumulator=accumulator,
                    expected_session_id=expected_session_id,
                    stdout_buf=stdout_buf,
                    stderr_buf=stderr_buf,
                    capture_threads=capture_threads,
                    capture_outcomes=capture_outcomes,
                    capture_outcome_lock=capture_outcome_lock,
                    stdin_threads=stdin_threads,
                    stdin_outcomes=stdin_outcomes,
                    stdin_outcome_lock=stdin_outcome_lock,
                    observation_handle=observation_handle,
                    controlled=controlled,
                ))
            except BaseException as exc:
                failure_result = self._fail_bound_controlled_invocation(
                    invocation=invocation,
                    process=process,
                    stdin_input=stdin_input,
                    start_time=start_time,
                    control=control,
                    accumulator=accumulator,
                    expected_session_id=expected_session_id,
                    stdout_buf=stdout_buf,
                    stderr_buf=stderr_buf,
                    capture_threads=capture_threads,
                    capture_outcomes=capture_outcomes,
                    capture_outcome_lock=capture_outcome_lock,
                    stdin_threads=stdin_threads,
                    stdin_outcomes=stdin_outcomes,
                    stdin_outcome_lock=stdin_outcome_lock,
                    error=exc,
                    controlled=controlled,
                )
                if not controlled:
                    failure_result.error["type"] = "provider_process_cleanup_failed"
                    if invocation.session_request is None and invocation.metadata_mode is None:
                        failure_result.stdout = bytes(stdout_buf)
                if control.cancellation_reason == "timeout":
                    failure_result.exit_code = 124
                    failure_result.error["context"]["timeout_sec"] = invocation.timeout_sec
                if control.cancellation_reason == "timeout" and (
                    not controlled or accumulator is None
                ):
                    failure_result.error = {
                        "type": "timeout",
                        "message": f"Provider timed out after {invocation.timeout_sec} seconds",
                        "context": {
                            "timeout_sec": invocation.timeout_sec,
                            "cleanup_error": failure_result.error["message"],
                        },
                    }
                if not isinstance(exc, Exception):
                    raise
                return failure_result

    @staticmethod
    def _provider_stdin_input(invocation: ProviderInvocation) -> Optional[bytes]:
        if ProviderExecutor._keyed_codex(invocation):
            return json.dumps(invocation.prompt).encode("ascii")
        if invocation.input_mode == InputMode.STDIN and invocation.prompt:
            return invocation.prompt.encode("utf-8")
        return None

    @staticmethod
    def _controlled_launch_failure_result(
        *,
        error: BaseException,
        start_time: float,
    ) -> ProviderExecutionResult:
        return ProviderExecutionResult(
            exit_code=1,
            stdout=b"",
            stderr=str(error).encode("utf-8"),
            duration_ms=int((time.time() - start_time) * 1000),
            classification="failed",
            raw_stdout=b"",
            error={
                "type": "execution_error",
                "message": str(error),
                "context": {},
            },
        )

    def _fail_control_bind(
        self,
        *,
        process: subprocess.Popen,
        control: ProviderExecutionControl,
        start_time: float,
        error: BaseException,
    ) -> ProviderExecutionResult:
        """Clean and reap a process whose control binding was rejected."""
        pgid = process.pid
        term_sent = False
        kill_sent = False
        cleanup_errors: List[str] = []
        try:
            os.killpg(pgid, signal.SIGTERM)
            term_sent = True
        except ProcessLookupError:
            pass
        except OSError as exc:
            cleanup_errors.append(f"failed to terminate process group: {exc}")

        leader_reaped = False
        return_code: int | None = None
        kill_attempted = False

        def _bounded_wait() -> bool:
            nonlocal leader_reaped, return_code
            try:
                return_code = process.wait(timeout=0.2)
                leader_reaped = True
            except subprocess.TimeoutExpired:
                return False
            except BaseException as exc:
                cleanup_errors.append(
                    f"failed to reap process leader: {exc}"
                )
            return leader_reaped

        _bounded_wait()
        if not leader_reaped:
            kill_attempted = True
            try:
                os.killpg(pgid, signal.SIGKILL)
                kill_sent = True
            except ProcessLookupError:
                pass
            except OSError as exc:
                cleanup_errors.append(f"failed to kill process group: {exc}")
            _bounded_wait()

        if not leader_reaped:
            try:
                process.terminate()
            except BaseException as exc:
                cleanup_errors.append(
                    f"failed to terminate process leader: {exc}"
                )
            _bounded_wait()

        if not leader_reaped:
            try:
                process.kill()
            except BaseException as exc:
                cleanup_errors.append(
                    f"failed to kill process leader: {exc}"
                )
            _bounded_wait()

        if not leader_reaped:
            cleanup_errors.append(
                "provider process leader was not reaped within cleanup bounds"
            )

        if not self._wait_for_process_group_empty(pgid, timeout=0.2):
            if not kill_attempted:
                kill_attempted = True
                try:
                    os.killpg(pgid, signal.SIGKILL)
                    kill_sent = True
                except ProcessLookupError:
                    pass
                except OSError as exc:
                    cleanup_errors.append(
                        f"failed to kill residual process group: {exc}"
                    )
            if not self._wait_for_process_group_empty(pgid, timeout=0.2):
                cleanup_errors.append("provider process group remained non-empty")
        pgid_empty = self._process_group_is_empty(pgid)

        if process.stdin is not None:
            try:
                process.stdin.close()
            except BaseException:
                pass
        stdout = b""
        stderr = b""
        for pipe, is_stdout in (
            (process.stdout, True),
            (process.stderr, False),
        ):
            if pipe is None or getattr(pipe, "closed", False):
                continue
            try:
                if leader_reaped and pgid_empty:
                    os.set_blocking(pipe.fileno(), False)
                    remainder = pipe.read() or b""
                    if is_stdout:
                        stdout += remainder
                    else:
                        stderr += remainder
            except BaseException as exc:
                cleanup_errors.append(f"failed to read provider pipe: {exc}")
            finally:
                try:
                    pipe.close()
                except BaseException:
                    pass

        terminal_error = str(error)
        if cleanup_errors:
            terminal_error += "; " + "; ".join(cleanup_errors)
        terminal = control.record_bind_failure(
            process=process,
            pgid=pgid,
            return_code=return_code,
            leader_reaped=leader_reaped,
            pgid_empty=pgid_empty,
            term_sent=term_sent,
            kill_sent=kill_sent,
            error=terminal_error,
        )
        return self._controlled_boundary_failure_result(
            leader_return_code=terminal.leader_return_code,
            boundary_error=terminal.error,
            raw_stdout=stdout,
            stderr=stderr,
            duration_ms=int((time.time() - start_time) * 1000),
        )

    @staticmethod
    def _process_group_is_empty(pgid: int) -> bool:
        try:
            os.killpg(pgid, 0)
        except ProcessLookupError:
            return True
        except OSError:
            return False
        return False

    def _wait_for_process_group_empty(
        self,
        pgid: int,
        *,
        timeout: float,
    ) -> bool:
        deadline = time.monotonic() + max(timeout, 0.0)
        while True:
            if self._process_group_is_empty(pgid):
                return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.01)

    def _run_bound_controlled_invocation(
        self,
        *,
        invocation: ProviderInvocation,
        process: subprocess.Popen,
        stdin_input: Optional[bytes],
        open_writer: Optional[_OpenInputWriter],
        stream_output: bool,
        start_time: float,
        session_runtime: Optional[Dict[str, Any]],
        control: ProviderExecutionControl,
        accumulator: SessionTransportAccumulator | None,
        expected_session_id: Optional[str],
        stdout_buf: bytearray,
        stderr_buf: bytearray,
        capture_threads: List[threading.Thread],
        capture_outcomes: Dict[str, Tuple[bool, Optional[str]]],
        capture_outcome_lock: Any,
        stdin_threads: List[threading.Thread],
        stdin_outcomes: Dict[str, Tuple[bool, Optional[str]]],
        stdin_outcome_lock: Any,
        observation_handle: Optional[ProviderObservationHandle],
        controlled: bool,
    ) -> ProviderExecutionResult:
        """Run capture, wait, transport finalization, and boundary recording."""
        session_enabled = (
            invocation.session_request is not None or invocation.metadata_mode is not None
        )
        stdout_callback: Optional[Callable[[bytes], None]] = None
        keyed = self._keyed_codex(invocation)
        if session_enabled:
            stdout_callback = self._build_session_stdout_callback(
                invocation=invocation,
                stream_output=stream_output,
                session_runtime=session_runtime,
                accumulator=accumulator,
                observation_handle=observation_handle,
                identity_snapshot_callback=(
                    control.publish_session_snapshot if controlled or keyed else None
                ),
            )
        else:
            stdout_callback = self._observation_display_callback(
                observation_handle
            )
        stdout_callback = self._provider_stdout_capture(invocation, stdout_callback, control)
        managed_io = invocation.managed_io

        stdout_thread = threading.Thread(
            target=self._capture_controlled_pipe,
            args=(process.stdout, stdout_buf),
            kwargs={
                "stream_name": "stdout",
                "capture_outcomes": capture_outcomes,
                "capture_outcome_lock": capture_outcome_lock,
                "control": control,
                "session_accumulator": accumulator if controlled else None,
                "out_stream": (
                    self._console(invocation, "stdout")
                    if stream_output and not session_enabled
                    else None
                ),
                "chunk_callback": stdout_callback,
                "read_mode": "lines" if session_enabled else "chunks",
                "after_capture": getattr(managed_io, "end_capture", None),
            },
            daemon=True,
        )
        stderr_thread = threading.Thread(
            target=self._capture_controlled_pipe,
            args=(process.stderr, stderr_buf),
            kwargs={
                "stream_name": "stderr",
                "capture_outcomes": capture_outcomes,
                "capture_outcome_lock": capture_outcome_lock,
                "control": control,
                "out_stream": (
                    self._console(invocation, "stderr") if stream_output and not invocation.private_stderr else None
                ),
                "chunk_callback": self._live_output_first(invocation, "stderr", None),
            },
            daemon=True,
        )
        capture_threads.extend((stdout_thread, stderr_thread))
        stdin_thread: threading.Thread | None = None
        if stdin_input is not None:
            writer = (partial(self._write_keyed_stdin, process, expected_session_id, managed_io=managed_io) if keyed
                      else self._stdin_writer(open_writer, process, accumulator))
            stdin_thread = threading.Thread(
                target=writer,
                args=(process.stdin, stdin_input),
                kwargs={
                    "stdin_outcomes": stdin_outcomes,
                    "stdin_outcome_lock": stdin_outcome_lock,
                    "control": control,
                    "tolerate_broken_pipe": not controlled,
                },
                name=f"provider-stdin-{process.pid}",
                daemon=True,
            )
            stdin_threads.append(stdin_thread)

        stdout_thread.start()
        stderr_thread.start()
        if stdin_thread is not None:
            stdin_thread.start()

        exit_code, timed_out = self._wait_for_controlled_process(
            process=process,
            control=control,
            timeout_sec=invocation.timeout_sec,
        )

        pgid_empty = control.record_leader_reaped(exit_code)
        io_join_errors = self._join_controlled_io_workers(
            stdin_threads=stdin_threads,
            capture_threads=capture_threads,
            timeout_sec=(
                ProviderExecutionControl._FINALIZATION_TIMEOUT_SEC if pgid_empty
                else self._CONTROL_IO_JOIN_TIMEOUT_SEC
            ),
        )
        capture_threads_joined = (
            not stdout_thread.is_alive() and not stderr_thread.is_alive()
        )

        final_identity_valid = invocation.session_request is None or (
            not controlled and accumulator is None
        )
        if accumulator is not None:
            if capture_threads_joined:
                _, identity_error = accumulator.finalize(
                    expected_session_id=expected_session_id,
                    require_terminal=False,
                )
                if controlled:
                    control.publish_session_snapshot(accumulator.snapshot())
                final_identity_valid = identity_error is None
            else:
                final_identity_valid = False

        duration_ms = int((time.time() - start_time) * 1000)
        raw_stdout = bytes(stdout_buf)
        stderr = bytes(stderr_buf)
        natural_result: ProviderExecutionResult
        if session_enabled and capture_threads_joined:
            natural_result = self._finalize_session_result(
                invocation=invocation,
                exit_code=exit_code,
                raw_stdout=raw_stdout,
                stderr=stderr,
                duration_ms=duration_ms,
                stream_output=stream_output,
                accumulator=accumulator,
            )
            natural_result.classification = (
                "normal"
                if (
                    natural_result.exit_code == 0
                    and natural_result.error is None
                )
                else "failed"
            )
        elif accumulator is not None:
            natural_result = ProviderExecutionResult(
                exit_code=self._nonzero_controlled_exit_code(exit_code),
                stdout=b"",
                stderr=stderr,
                duration_ms=duration_ms,
                classification="failed",
                raw_stdout=raw_stdout,
                normalized_stdout=None,
                provider_session=None,
                error={
                    "type": "provider_session_transport_error",
                    "message": (
                        "Provider session transport capture did not finish "
                        "before the cleanup deadline"
                    ),
                    "context": {},
                },
            )
        else:
            natural_result = ProviderExecutionResult(
                exit_code=exit_code,
                stdout=raw_stdout,
                stderr=stderr,
                duration_ms=duration_ms,
                classification="normal" if exit_code == 0 else "failed",
                raw_stdout=raw_stdout,
            )

        capture_errors = self._capture_outcome_errors(
            capture_outcomes,
            capture_outcome_lock,
        )
        stdin_errors = self._stdin_outcome_errors(
            stdin_required=stdin_input is not None,
            stdin_outcomes=stdin_outcomes,
            stdin_outcome_lock=stdin_outcome_lock,
        )
        boundary_errors = [
            *stdin_errors,
            *capture_errors,
            *io_join_errors,
        ]
        boundary = control.record_execution_boundary(
            capture_threads_joined=capture_threads_joined,
            # Ordinary session normalization owns protocol validity separately.
            final_identity_valid=final_identity_valid if controlled else True,
            transport_failed=natural_result.error is not None,
            boundary_error=(
                "; ".join(boundary_errors)
                if boundary_errors
                else None
            ),
        )

        if boundary.disposition == "boundary_failed":
            result = self._controlled_boundary_failure_result(
                leader_return_code=boundary.leader_return_code,
                boundary_error=boundary.error,
                raw_stdout=raw_stdout,
                stderr=stderr,
                duration_ms=duration_ms,
            )
            if not controlled:
                result.error["type"] = "provider_process_cleanup_failed"
                if not session_enabled:
                    result.stdout = raw_stdout
            if timed_out:
                result.exit_code = 124
                result.error["context"]["timeout_sec"] = invocation.timeout_sec
            if not timed_out or (controlled and not final_identity_valid):
                return result

        if timed_out:
            return ProviderExecutionResult(
                exit_code=124,
                stdout=raw_stdout if not controlled and not session_enabled else b"",
                stderr=stderr,
                duration_ms=duration_ms,
                classification="failed",
                raw_stdout=raw_stdout,
                error={
                    "type": "timeout",
                    "message": (
                        f"Provider timed out after "
                        f"{invocation.timeout_sec} seconds"
                    ),
                    "context": {
                        "timeout_sec": invocation.timeout_sec,
                        **({"cleanup_error": boundary.error} if boundary.error else {}),
                    },
                },
            )

        if boundary.disposition == "cancelled" and controlled:
            return ProviderExecutionResult(
                exit_code=self._nonzero_controlled_exit_code(
                    boundary.leader_return_code
                ),
                stdout=b"",
                stderr=stderr,
                duration_ms=duration_ms,
                classification="cancelled_provisional",
                raw_stdout=raw_stdout,
                normalized_stdout=None,
                provider_session=None,
            )

        if not controlled:
            natural_result.classification = None
            if not session_enabled:
                natural_result.raw_stdout = None
        return natural_result

    @staticmethod
    def _keyed_codex(invocation: ProviderInvocation) -> bool:
        return invocation.session_request is not None and invocation.session_request.request_key is not None

    def _write_keyed_stdin(self, process, expected_session_id, pipe, stdin_input, *, control, managed_io=None, **options):
        refusal = None
        while process.poll() is None and not control.cancellation_requested:
            snapshot = control.session_snapshot
            if snapshot is not None and snapshot.status != "missing":
                if not snapshot.assistant_text_is_eligible(expected_session_id=expected_session_id):
                    refusal = (snapshot.error or {}).get("message") or "keyed provider session identity differs"
                    stdin_input = b""
                break
            time.sleep(0.02)
        else:
            stdin_input = b""
        if managed_io is None or not stdin_input:
            self._write_controlled_stdin(pipe, stdin_input, control=control, **options)
        else:
            managed_io.write(pipe, stdin_input, control, **options)
        if refusal is not None:
            with options["stdin_outcome_lock"]:
                options["stdin_outcomes"]["stdin"] = (False, refusal)
            self._stop_rejected_keyed_process(process, control)

    def _stop_rejected_keyed_process(self, process, control):
        # EOF lets the bridge reap its app-server before the process-group cancellation fallback.
        deadline = time.monotonic() + self._CONTROL_KEYED_EOF_GRACE_SEC
        while process.poll() is None and not control.cancellation_requested:
            if time.monotonic() >= deadline:
                control.request_cancel(reason="keyed_session_refused", grace=self._CONTROL_STDIN_FAILURE_GRACE_SEC)
                return
            time.sleep(self._CONTROL_WAIT_SLICE_SEC)

    def _stdin_writer(self, open_writer: Optional[_OpenInputWriter], process: subprocess.Popen,
                      accumulator: SessionTransportAccumulator | None) -> Callable[..., None]:
        """The stdin worker: the one-shot writer, or an open-input call's writer (`_OpenInputWriter`)."""
        if open_writer is None:
            return self._write_controlled_stdin
        return partial(open_writer.run, process, accumulator)

    @staticmethod
    def _open_input_outcome(open_writer: Optional[_OpenInputWriter],
                            result: "ProviderExecutionResult") -> "ProviderExecutionResult":
        return result if open_writer is None else open_writer.outcome(result)

    def _wait_for_controlled_process(
        self,
        *,
        process: subprocess.Popen,
        control: ProviderExecutionControl,
        timeout_sec: Optional[int],
    ) -> Tuple[int, bool]:
        """Linearize completion and cancellation on the executor thread."""
        deadline = (
            None
            if timeout_sec is None
            else time.monotonic() + timeout_sec
        )
        timed_out = False
        wait_error: Exception | None = None

        while True:
            cancellation_preceded_probe = control.cancellation_requested
            try:
                exit_code = process.wait(timeout=0)
            except subprocess.TimeoutExpired:
                pass
            except Exception as exc:
                wait_error = wait_error or exc
                control.request_cancel(
                    reason="execution_error",
                    grace=self._CONTROL_CAPTURE_FAILURE_GRACE_SEC,
                )
                try:
                    reaped = process.poll() is not None
                except Exception:
                    reaped = False
                if reaped:
                    raise wait_error
            else:
                if wait_error is not None:
                    raise wait_error
                return exit_code, timed_out

            now = time.monotonic()
            if (
                not timed_out
                and deadline is not None
                and now >= deadline
            ):
                timed_out = True
                control.request_cancel(
                    reason="timeout",
                    grace=self._CONTROL_TIMEOUT_GRACE_SEC,
                )

            if (
                not cancellation_preceded_probe
                and control.cancellation_requested
            ):
                # Only an incomplete probe begun after cancellation can
                # authorize signaling; completion observed first still wins.
                continue
            if cancellation_preceded_probe:
                control.apply_pending_cancellation_after_incomplete_probe()

            grace_deadline = control.cancellation_grace_deadline
            if (
                grace_deadline is not None
                and now >= grace_deadline + self._CONTROL_IO_JOIN_TIMEOUT_SEC
            ):
                if wait_error is not None:
                    raise wait_error
                raise TimeoutError(
                    "provider process leader was not reaped before the cleanup deadline"
                )

            wait_slice = self._CONTROL_WAIT_SLICE_SEC
            if not timed_out and deadline is not None:
                wait_slice = min(
                    wait_slice,
                    max(deadline - now, 0.0),
                )
                if wait_slice == 0:
                    continue
            try:
                exit_code = process.wait(timeout=wait_slice)
            except subprocess.TimeoutExpired:
                continue
            except Exception as exc:
                wait_error = wait_error or exc
                control.request_cancel(
                    reason="execution_error",
                    grace=self._CONTROL_CAPTURE_FAILURE_GRACE_SEC,
                )
                time.sleep(wait_slice)
            else:
                if wait_error is not None:
                    raise wait_error
                return exit_code, timed_out

    def _fail_bound_controlled_invocation(
        self,
        *,
        invocation: ProviderInvocation,
        process: subprocess.Popen,
        stdin_input: Optional[bytes],
        start_time: float,
        control: ProviderExecutionControl,
        accumulator: SessionTransportAccumulator | None,
        expected_session_id: Optional[str],
        stdout_buf: bytearray,
        stderr_buf: bytearray,
        capture_threads: List[threading.Thread],
        capture_outcomes: Dict[str, Tuple[bool, Optional[str]]],
        capture_outcome_lock: Any,
        stdin_threads: List[threading.Thread],
        stdin_outcomes: Dict[str, Tuple[bool, Optional[str]]],
        stdin_outcome_lock: Any,
        error: BaseException,
        controlled: bool,
    ) -> ProviderExecutionResult:
        """Fail closed after bind while preserving executor-owned wait."""
        control.request_cancel(
            reason="execution_error",
            grace=self._CONTROL_CAPTURE_FAILURE_GRACE_SEC,
        )
        reap_error: str | None = None
        try:
            if isinstance(error, TimeoutError):
                control.force_kill()
                control.apply_pending_cancellation_after_incomplete_probe()
                exit_code = process.wait(timeout=self._CONTROL_IO_JOIN_TIMEOUT_SEC)
            else:
                exit_code, _ = self._wait_for_controlled_process(
                    process=process,
                    control=control,
                    timeout_sec=None,
                )
        except Exception as exc:
            exit_code = process.returncode
            reap_error = f"provider process leader could not be reaped: {exc}"
        pgid_empty = (
            control.record_leader_reaped(exit_code)
            if exit_code is not None else False
        )
        io_join_errors = self._join_controlled_io_workers(
            stdin_threads=stdin_threads,
            capture_threads=capture_threads,
            timeout_sec=(
                ProviderExecutionControl._FINALIZATION_TIMEOUT_SEC if pgid_empty
                else self._CONTROL_IO_JOIN_TIMEOUT_SEC
            ),
        )
        capture_threads_joined = all(
            not thread.is_alive()
            for thread in capture_threads
        )

        stdin_close_error: str | None = None
        stdin_writer_started = any(
            thread.ident is not None
            for thread in stdin_threads
        )
        if (
            process.stdin is not None
            and not stdin_writer_started
        ):
            try:
                process.stdin.close()
            except BrokenPipeError:
                if controlled and not control.classify_stdin_broken_pipe(
                    failure_grace=self._CONTROL_STDIN_FAILURE_GRACE_SEC,
                ):
                    stdin_close_error = (
                        "stdin writer failed (BrokenPipeError) while closing"
                    )
            except BaseException as exc:
                stdin_close_error = (
                    "stdin writer failed while closing "
                    f"({type(exc).__name__}): {exc}"
                )

        for pipe, buffer, capture_thread in (
            (
                process.stdout,
                stdout_buf,
                capture_threads[0] if capture_threads else None,
            ),
            (
                process.stderr,
                stderr_buf,
                capture_threads[1] if len(capture_threads) > 1 else None,
            ),
        ):
            if pipe is None or getattr(pipe, "closed", False):
                continue
            try:
                if capture_thread is None or not capture_thread.is_alive():
                    os.set_blocking(pipe.fileno(), False)
                    remainder = pipe.read()
                    if remainder:
                        buffer.extend(remainder)
            except Exception as exc:
                io_join_errors.append(f"failed to read provider pipe during cleanup: {exc}")
            finally:
                if (
                    capture_thread is None
                    or not capture_thread.is_alive()
                ):
                    try:
                        pipe.close()
                    except Exception:
                        pass

        final_identity_valid = invocation.session_request is None
        if accumulator is not None:
            if capture_threads_joined:
                _, identity_error = accumulator.finalize(
                    expected_session_id=expected_session_id,
                    require_terminal=False,
                )
                control.publish_session_snapshot(accumulator.snapshot())
                final_identity_valid = identity_error is None
            else:
                final_identity_valid = False

        boundary_errors = [
            f"provider execution failed after bind: {error}",
            *([reap_error] if reap_error else []),
            *self._stdin_outcome_errors(
                stdin_required=stdin_input is not None,
                stdin_outcomes=stdin_outcomes,
                stdin_outcome_lock=stdin_outcome_lock,
            ),
            *self._capture_outcome_errors(
                capture_outcomes,
                capture_outcome_lock,
            ),
            *io_join_errors,
        ]
        if stdin_close_error is not None:
            boundary_errors.append(stdin_close_error)
        boundary = control.record_execution_boundary(
            capture_threads_joined=capture_threads_joined,
            final_identity_valid=final_identity_valid,
            boundary_error="; ".join(boundary_errors),
        )
        return self._controlled_boundary_failure_result(
            leader_return_code=boundary.leader_return_code,
            boundary_error=boundary.error,
            raw_stdout=bytes(stdout_buf),
            stderr=bytes(stderr_buf),
            duration_ms=int((time.time() - start_time) * 1000),
        )

    @staticmethod
    def _controlled_boundary_failure_result(
        *,
        leader_return_code: int | None,
        boundary_error: str | None,
        raw_stdout: bytes,
        stderr: bytes,
        duration_ms: int,
    ) -> ProviderExecutionResult:
        return ProviderExecutionResult(
            exit_code=ProviderExecutor._nonzero_controlled_exit_code(
                leader_return_code
            ),
            stdout=b"",
            stderr=stderr,
            duration_ms=duration_ms,
            classification="failed",
            raw_stdout=raw_stdout,
            normalized_stdout=None,
            provider_session=None,
            error={
                "type": "provider_cancellation_boundary_failed",
                "message": (
                    boundary_error
                    or "Provider cancellation boundary could not be proved"
                ),
                "context": {},
            },
        )

    def _join_controlled_io_workers(
        self,
        *,
        stdin_threads: List[threading.Thread],
        capture_threads: List[threading.Thread],
        timeout_sec: float,
    ) -> List[str]:
        """Bound settlement even when escaped descendants hold owned pipes."""
        deadline = time.monotonic() + timeout_sec
        workers = [
            *(
                (f"stdin-{index}", thread)
                for index, thread in enumerate(stdin_threads)
            ),
            *(
                (f"capture-{index}", thread)
                for index, thread in enumerate(capture_threads)
            ),
        ]
        for _, thread in workers:
            if thread.ident is None:
                continue
            thread.join(timeout=max(deadline - time.monotonic(), 0.0))

        nonjoined = [
            name
            for name, thread in workers
            if thread.is_alive()
        ]
        if not nonjoined:
            return []
        return [
            "provider I/O workers did not join before the cleanup deadline: "
            + ", ".join(nonjoined)
        ]

    @staticmethod
    def _nonzero_controlled_exit_code(exit_code: int | None) -> int:
        return 1 if exit_code in {None, 0} else exit_code

    def _write_controlled_stdin(
        self,
        pipe: Optional[Any],
        stdin_input: bytes,
        *,
        stdin_outcomes: Dict[
            str,
            Tuple[bool, Optional[str]],
        ],
        stdin_outcome_lock: Any,
        control: ProviderExecutionControl,
        tolerate_broken_pipe: bool = False,
    ) -> None:
        """Deliver controlled stdin without blocking the executor arbiter."""
        failure: str | None = None
        broken_pipe_expected: bool | None = None
        try:
            if pipe is None:
                raise RuntimeError("provider stdin pipe is unavailable")
            remaining = memoryview(stdin_input)
            while remaining:
                written = pipe.write(remaining)
                if (
                    not isinstance(written, int)
                    or written <= 0
                    or written > len(remaining)
                ):
                    raise OSError(
                        "provider stdin writer made no valid progress "
                        f"({written!r} for {len(remaining)} remaining bytes)"
                    )
                remaining = remaining[written:]
        except BrokenPipeError as exc:
            broken_pipe_expected = (
                tolerate_broken_pipe or control.classify_stdin_broken_pipe(
                    failure_grace=self._CONTROL_STDIN_FAILURE_GRACE_SEC,
                )
            )
            if not broken_pipe_expected:
                failure = (
                    "stdin writer failed "
                    f"(BrokenPipeError): {exc}"
                )
        except BaseException as exc:
            failure = (
                "stdin writer failed "
                f"({type(exc).__name__}): {exc}"
            )
            control.request_cancel(
                reason="stdin_writer_failure",
                grace=self._CONTROL_STDIN_FAILURE_GRACE_SEC,
            )
        finally:
            if pipe is not None:
                try:
                    pipe.close()
                except BrokenPipeError as exc:
                    if failure is None:
                        if broken_pipe_expected is None:
                            broken_pipe_expected = (
                                tolerate_broken_pipe
                                or control.classify_stdin_broken_pipe(
                                    failure_grace=(
                                        self._CONTROL_STDIN_FAILURE_GRACE_SEC
                                    ),
                                )
                            )
                        if not broken_pipe_expected:
                            failure = (
                                "stdin writer failed while closing "
                                f"(BrokenPipeError): {exc}"
                            )
                except BaseException as exc:
                    if failure is None:
                        failure = (
                            "stdin writer failed while closing "
                            f"({type(exc).__name__}): {exc}"
                        )
                        control.request_cancel(
                            reason="stdin_writer_failure",
                            grace=self._CONTROL_STDIN_FAILURE_GRACE_SEC,
                        )

            with stdin_outcome_lock:
                stdin_outcomes["stdin"] = (
                    failure is None,
                    failure,
                )

    def _capture_pipe(
        self,
        pipe: Optional[Any],
        buffer: bytearray,
        *,
        out_stream: Any = None,
        chunk_callback: Optional[Callable[[bytes], None]] = None,
        read_mode: str = "chunks",
    ) -> None:
        """Capture bytes from a subprocess pipe with optional streaming and per-chunk hooks."""
        if pipe is None:
            return

        output = out_stream.buffer if out_stream is not None and hasattr(out_stream, "buffer") else out_stream
        display_writer = TerminalSafeWriter(output.write) if output is not None else None
        try:
            while True:
                if read_mode == "lines":
                    chunk = pipe.readline()
                else:
                    read_available = getattr(pipe, "read1", None)
                    chunk = (
                        read_available(4096)
                        if callable(read_available)
                        else pipe.read(4096)
                    )
                if not chunk:
                    break
                buffer.extend(chunk)
                if chunk_callback is not None:
                    try:
                        chunk_callback(chunk)
                    except Exception:
                        pass
                if display_writer is not None:
                    try:
                        display_writer.write(chunk)
                        output.flush()
                    except Exception:
                        # Streaming should never break execution/capture path.
                        pass
        finally:
            if display_writer is not None:
                try:
                    display_writer.close()
                    output.flush()
                except Exception:
                    pass
            try:
                pipe.close()
            except Exception:
                pass

    def _capture_controlled_pipe(
        self,
        pipe: Optional[Any],
        buffer: bytearray,
        *,
        stream_name: str,
        capture_outcomes: Dict[
            str,
            Tuple[bool, Optional[str]],
        ],
        capture_outcome_lock: Any,
        control: ProviderExecutionControl,
        session_accumulator: SessionTransportAccumulator | None = None,
        after_capture=None,
        **capture_kwargs: Any,
    ) -> None:
        """Capture one controlled pipe and retain core worker failures."""
        chunk_callback = capture_kwargs.get("chunk_callback")
        if chunk_callback is not None:
            def _best_effort_callback(chunk: bytes) -> None:
                try:
                    chunk_callback(chunk)
                except BaseException:
                    pass

            capture_kwargs["chunk_callback"] = _best_effort_callback
        out_stream = capture_kwargs.get("out_stream")
        if out_stream is not None:
            capture_kwargs["out_stream"] = _ControlledOutputAdapter(out_stream)

        try:
            self._capture_pipe(
                pipe,
                buffer,
                **capture_kwargs,
            )
            if session_accumulator is not None:
                session_accumulator.finalize(
                    expected_session_id=None,
                    require_terminal=False,
                )
                snapshot = session_accumulator.snapshot()
                if not snapshot.terminal_seen:
                    control.record_missing_terminal_at_session_stdout_eof(
                        snapshot
                    )
                control.publish_session_snapshot(snapshot)
        except BaseException as exc:
            failure = (
                f"{stream_name} capture worker failed "
                f"({type(exc).__name__}): {exc}"
            )
            with capture_outcome_lock:
                capture_outcomes[stream_name] = (False, failure)
            control.request_cancel(
                reason=f"{stream_name}_capture_failure",
                grace=self._CONTROL_CAPTURE_FAILURE_GRACE_SEC,
            )
        else:
            with capture_outcome_lock:
                capture_outcomes[stream_name] = (True, None)
        finally:
            if after_capture is not None:
                after_capture()

    @staticmethod
    def _capture_outcome_errors(
        capture_outcomes: Dict[
            str,
            Tuple[bool, Optional[str]],
        ],
        capture_outcome_lock: Any,
    ) -> List[str]:
        """Return stable errors for failed or non-reporting core workers."""
        with capture_outcome_lock:
            outcomes = dict(capture_outcomes)

        errors: List[str] = []
        for stream_name in ("stdout", "stderr"):
            outcome = outcomes.get(stream_name)
            if outcome is None:
                errors.append(
                    f"{stream_name} capture worker did not report an outcome"
                )
                continue
            succeeded, failure = outcome
            if not succeeded:
                errors.append(
                    failure
                    or f"{stream_name} capture worker failed"
                )
        return errors

    @staticmethod
    def _stdin_outcome_errors(
        *,
        stdin_required: bool,
        stdin_outcomes: Dict[
            str,
            Tuple[bool, Optional[str]],
        ],
        stdin_outcome_lock: Any,
    ) -> List[str]:
        """Return the explicit owned-writer failure, if any."""
        if not stdin_required:
            return []
        with stdin_outcome_lock:
            outcome = stdin_outcomes.get("stdin")
        if outcome is None:
            return ["stdin writer did not report an outcome"]
        succeeded, failure = outcome
        if succeeded:
            return []
        return [failure or "stdin writer failed"]

    def _substitute_params(
        self,
        params: Dict[str, Any],
        context: Dict[str, Any]
    ) -> Tuple[Dict[str, Any], List[str]]:
        """
        Substitute variables in provider parameters (AT-44).

        Supports nested structures (dicts, lists) with full variable substitution.

        Args:
            params: Provider parameters (can be nested dict/list)
            context: Variable context with namespaces

        Returns:
            Tuple of (substituted_params, errors)
        """
        substitutor = VariableSubstitutor()
        errors = []

        try:
            missing_variables: set[str] = set()

            def substitute_value(value: Any) -> Any:
                if isinstance(value, dict):
                    return {
                        key: substitute_value(nested_value)
                        for key, nested_value in value.items()
                    }
                if isinstance(value, list):
                    return [substitute_value(item) for item in value]
                substituted_value = substitutor.substitute(
                    value,
                    context,
                    track_undefined=False,
                )
                missing_variables.update(substitutor.undefined_vars)
                return substituted_value

            # Traverse once while retaining missing variables across nested entries.
            substituted_result = substitute_value(params)
            # Ensure the result is a dict (since we passed in a dict)
            if not isinstance(substituted_result, dict):
                errors.append(f"Parameter substitution returned unexpected type: {type(substituted_result)}")
                return params, errors
            substituted = substituted_result

            # Check for undefined variables
            if missing_variables:
                for var in sorted(missing_variables):
                    errors.append(f"Undefined variable in provider_params: ${{{var}}}")

        except ValueError as e:
            # Catch any substitution errors
            errors.append(str(e))
            return params, errors  # Return original on error

        return substituted, errors

    def _build_command(
        self,
        command_template: List[str],
        input_mode: InputMode,
        params: Dict[str, str],
        context: Dict[str, str],
        prompt: Optional[str],
        session_id: Optional[str] = None,
        provider_session_dir: Optional[str] = None,
        provider_conf_root: Optional[str] = None,
    ) -> Tuple[List[str], List[str], bool]:
        """
        Build command with placeholder substitution.

        Args:
            provider: Provider template
            params: Merged and substituted parameters
            context: Variable context
            prompt: Composed prompt content

        Returns:
            Tuple of (command, missing_placeholders, invalid_prompt_placeholder)
        """
        command = []
        missing = set()
        invalid_prompt = False

        for token in command_template:
            # Apply escapes first
            processed = escape_provider_command_token(token)

            # Check for ${PROMPT} before substituting other variables
            # AT-73: Prompt content is literal and should not be scanned for variables
            has_prompt = "${PROMPT}" in processed

            if has_prompt:
                if input_mode == InputMode.STDIN:
                    # AT-49: ${PROMPT} not allowed in stdin mode
                    invalid_prompt = True
                    logger.error("${PROMPT} not allowed in stdin mode")

            # Substitute non-PROMPT placeholders first (before injecting literal prompt)
            for var in extract_provider_command_placeholders(token):
                if var == "PROMPT":
                    continue  # Handle separately to avoid scanning prompt content
                if var == "SESSION_ID":
                    if isinstance(session_id, str):
                        processed = processed.replace("${SESSION_ID}", session_id)
                    else:
                        missing.add(var)
                    continue

                # Reserved carrier wins before authored/default/step params and
                # can never be escaped or overridden by child output.
                if var == "PROVIDER_SESSION_DIR":
                    if isinstance(provider_session_dir, str) and provider_session_dir:
                        processed = processed.replace(
                            "${PROVIDER_SESSION_DIR}",
                            provider_session_dir,
                        )
                    else:
                        missing.add(var)
                    continue
                if var == "PROVIDER_CONF_ROOT":
                    if isinstance(provider_conf_root, str) and provider_conf_root:
                        processed = processed.replace(
                            "${PROVIDER_CONF_ROOT}", provider_conf_root
                        )
                    else:
                        missing.add(var)
                    continue

                # Check provider params first
                if var in params:
                    processed = processed.replace(f"${{{var}}}", params[var])
                # Then check context (run/context/loop/steps.*)
                elif var in context:
                    processed = processed.replace(f"${{{var}}}", context[var])
                else:
                    # AT-48: Missing placeholder
                    missing.add(var)

            # Now substitute ${PROMPT} with literal prompt content (AT-73)
            # This happens AFTER other substitutions to avoid scanning prompt for variables
            if has_prompt and input_mode != InputMode.STDIN and prompt:
                processed = processed.replace("${PROMPT}", prompt)

            # Restore escaped literals
            processed = restore_provider_command_token(processed)

            command.append(processed)

        return command, list(missing), invalid_prompt

    def _append_masked_transport(
        self,
        raw_stdout: bytes,
        session_runtime: Optional[Dict[str, Any]],
    ) -> None:
        """Best-effort append of masked provider transport to the stable spool path."""
        if not raw_stdout or not isinstance(session_runtime, dict):
            return
        spool_path = session_runtime.get("transport_spool_path")
        if not spool_path:
            return

        text = raw_stdout.decode("utf-8", errors="replace")
        masked_text = self.secrets_manager.mask_text(text)
        path = Path(spool_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(masked_text)
            handle.flush()
            try:
                os.fsync(handle.fileno())
            except OSError:
                pass

    def _build_session_stdout_callback(
        self,
        *,
        invocation: ProviderInvocation,
        stream_output: bool,
        session_runtime: Optional[Dict[str, Any]],
        accumulator: SessionTransportAccumulator | None = None,
        observation_handle: Optional[ProviderObservationHandle] = None,
        identity_snapshot_callback: Optional[
            Callable[[SessionIdentitySnapshot], None]
        ] = None,
    ) -> Callable[[bytes], None]:
        """Build the session stdout handler used during live pipe capture."""
        if accumulator is None:
            def _emit_tool_activity(activity: str) -> None:
                active_accumulator = accumulator
                if active_accumulator is None or not active_accumulator.snapshot().assistant_text_is_eligible(
                    expected_session_id=self._expected_session_id(invocation),
                ):
                    return
                self._emit_session_tool_activity(
                    activity,
                    stream_output=stream_output,
                    observation_handle=observation_handle,
                    console=self._console(invocation, "stdout"),
                )

            accumulator = create_session_transport_accumulator(
                invocation.metadata_mode,
                assistant_text_callback=(
                    self._emit_session_assistant_text if stream_output else None
                ),
                tool_activity_callback=(
                    _emit_tool_activity
                    if stream_output or observation_handle is not None
                    else None
                ),
                expectation=invocation.omp_transport_expectation,
                on_progress=invocation.on_progress,
                expected_session_id=self._expected_session_id(invocation),
            )
        omp_mode = (
            invocation.metadata_mode
            == ProviderSessionMetadataMode.OMP_JSON_STDOUT.value
        )

        def _handle_chunk(chunk: bytes) -> None:
            if accumulator is not None:
                accumulator.feed(chunk)
                if identity_snapshot_callback is not None:
                    identity_snapshot_callback(accumulator.snapshot())
            if not omp_mode:
                self._append_masked_transport(chunk, session_runtime)

        return _handle_chunk

    def _provider_stdout_capture(self, invocation, callback, control):
        capture = self._live_output_first(invocation, "stdout", callback)
        managed_io = invocation.managed_io
        return capture if managed_io is None else managed_io.capture_after(capture, control)

    @staticmethod
    def _live_output_first(
        invocation: ProviderInvocation,
        stream_name: str,
        callback: Optional[Callable[[bytes], None]],
    ) -> Optional[Callable[[bytes], None]]:
        """`callback` preceded by the caller's live sink of `stream_name` (design V1), when the invocation has one."""
        sink = getattr(invocation.live_output, stream_name, None)
        if sink is None or callback is None:
            return sink or callback

        def _both(chunk: bytes) -> None:
            try:
                sink(chunk)
            finally:        # a failed append (the caller appends the rest at the end) never starves the reader
                callback(chunk)

        return _both

    def _stream_codex_jsonl_chunk(
        self,
        raw_chunk: bytes,
        *,
        expected_session_id: Optional[str],
        stream_state: Dict[str, Any],
    ) -> None:
        """Compatibility wrapper around the shared incremental JSONL codec."""
        from .bundled.codec import CodexExecJsonlAccumulator

        if stream_state.get("blocked"):
            return

        accumulator = stream_state.get("accumulator")
        if not isinstance(accumulator, CodexExecJsonlAccumulator):

            def _emit_if_valid(assistant_text: str) -> None:
                active_accumulator = stream_state.get("accumulator")
                if not isinstance(active_accumulator, CodexExecJsonlAccumulator):
                    return
                snapshot = active_accumulator.snapshot()
                if not snapshot.assistant_text_is_eligible(
                    expected_session_id=expected_session_id,
                ):
                    return
                self._emit_session_assistant_text(assistant_text)

            accumulator = CodexExecJsonlAccumulator(
                assistant_text_callback=_emit_if_valid,
            )
            stream_state["accumulator"] = accumulator

        accumulator.feed(raw_chunk)
        snapshot = accumulator.snapshot()
        stream_state["session_ids"] = set(snapshot.session_ids)
        if not snapshot.assistant_text_is_eligible(
            expected_session_id=expected_session_id,
        ):
            stream_state["blocked"] = True

    def _omp_fresh_observed_accumulator(
        self,
        invocation: ProviderInvocation,
        *,
        stream_session_id: str | None,
    ) -> SessionTransportAccumulator | None:
        """Post-run OMP fresh observed re-derivation (Task 5).

        The OMP child generates its session journal at runtime, so the
        pre-run expectation cannot name the fresh observed inventory. When
        the frame fails only on the observed comparison, re-derive the
        classification through the shared close-time observer on the real
        provider session directory and re-validate the frame once against
        the strengthened expectation.
        """
        expectation = invocation.omp_transport_expectation
        if (
            expectation is None
            or expectation.persistence != "fresh"
            or not isinstance(invocation.provider_session_dir, str)
            or not invocation.provider_session_dir
        ):
            return None
        try:
            from .omp_launch_policy import open_session_dir_verified
            from .omp_observation import (
                OmpObservationError,
                observe_close,
                recognized_preset_topologies,
            )

            dir_fd = open_session_dir_verified(
                invocation.provider_session_dir,
                expectation.session_dir_identity,
            )
            try:
                report = observe_close(
                    session_root_fd=dir_fd,
                    stdout_session_id=stream_session_id,
                    conf_manifest_sha256=expectation.conf_manifest_sha256,
                    recognized_topologies=recognized_preset_topologies(),
                    isolated_worktree_root=expectation.isolated_worktree_root,
                )
            finally:
                os.close(dir_fd)
        except (OmpObservationError, OSError, ValueError):
            return None
        return create_session_transport_accumulator(
            invocation.metadata_mode,
            expectation=replace(expectation, observed_relpaths=report.child_relpaths),
        )

    def _finalize_session_result(
        self,
        *,
        invocation: ProviderInvocation,
        exit_code: int,
        raw_stdout: bytes,
        stderr: bytes,
        duration_ms: int,
        stream_output: bool,
        accumulator: SessionTransportAccumulator | None = None,
    ) -> ProviderExecutionResult:
        """Parse session transport and emit normalized assistant text."""
        normalized_stdout = b""
        provider_session: Dict[str, Any] | None = None
        error = None
        final_text: str | None = None
        if accumulator is None:
            accumulator = create_session_transport_accumulator(
                invocation.metadata_mode,
                expectation=invocation.omp_transport_expectation,
            )
            if accumulator is not None:
                accumulator.feed(raw_stdout)
        if accumulator is not None:
            parsed_session, parse_error = accumulator.finalize(
                expected_session_id=self._expected_session_id(invocation),
                require_terminal=True,
            )
            if parse_error is not None:
                stream_ids = accumulator.snapshot().session_ids
                rederived = self._omp_fresh_observed_accumulator(
                    invocation,
                    stream_session_id=stream_ids[0] if len(stream_ids) == 1 else None,
                )
                if rederived is not None:
                    rederived.feed(raw_stdout)
                    parsed_session, parse_error = rederived.finalize(
                        expected_session_id=self._expected_session_id(invocation),
                        require_terminal=True,
                    )
                    if parse_error is None:
                        accumulator = rederived
            provider_session = (
                dict(parsed_session) if parsed_session is not None else None
            )
            error = dict(parse_error) if parse_error is not None else None
            if error is None and provider_session is not None:
                normalized_stdout, error = self._normalize_session_stdout(invocation, accumulator, provider_session)
                if error is None and invocation.require_final_text:
                    final_text = self._verified_terminal_text(invocation, accumulator, provider_session, raw_stdout)

        if invocation.slash_command is not None:
            error = self._settle_slash_text(invocation.slash_command, accumulator, provider_session,
                                            error=error, exit_code=exit_code)
        elif error is not None and not invocation.require_final_text and not transport_error_fails_call(
            invocation.metadata_mode, invocation.session_request
        ):
            error = None  # a plain metered call: usage reads `unknown`, the result file decides
        error = self._missing_terminal_text_error(invocation, final_text, error)
        if error is not None and exit_code == 0:
            exit_code = 2

        return ProviderExecutionResult(
            exit_code=exit_code,
            stdout=normalized_stdout,
            stderr=stderr,
            duration_ms=duration_ms,
            raw_stdout=raw_stdout,
            normalized_stdout=normalized_stdout,
            provider_session=provider_session,
            error=error,
            final_text=final_text if exit_code == 0 and error is None else None,
        )

    def _verified_terminal_text(
        self,
        invocation: ProviderInvocation,
        accumulator: SessionTransportAccumulator,
        provider_session: Dict[str, Any],
        raw_stdout: bytes,
    ) -> Optional[str]:
        final_text = terminal_assistant_text(accumulator, provider_session)
        if final_text is None or not self._keyed_codex(invocation):
            return final_text
        from .bundled.live_codex import terminal_turn_id

        turn_id = terminal_turn_id(raw_stdout)
        if turn_id is None:
            return None
        provider_session["native_turn_id"] = turn_id
        return final_text

    @staticmethod
    def _missing_terminal_text_error(
        invocation: ProviderInvocation,
        final_text: Optional[str],
        error: Optional[Dict[str, Any]],
    ) -> Optional[Dict[str, Any]]:
        if not invocation.require_final_text or error is not None or final_text is not None:
            return error
        mode = ("continuation" if invocation.command_variant == "resume_command" else
                "fresh_session" if invocation.command_variant == "fresh_command" else "plain")
        adapter = invocation.command[0] if invocation.command else "unknown"
        missing = "one successful terminal assistant reply for the dispatched request"
        return {
            "type": "provider_final_text_missing",
            "message": f"provider adapter {adapter!r} invocation mode {mode!r} lacks {missing}",
            "context": {"adapter": adapter, "mode": mode, "missing_capability": missing},
        }

    def _normalize_session_stdout(
        self, invocation: ProviderInvocation, accumulator: SessionTransportAccumulator, session: dict[str, Any],
    ) -> tuple[bytes, dict[str, Any] | None]:
        try:
            stdout = accumulator.normalized_stdout.encode("utf-8")
        except UnicodeEncodeError:
            if invocation.slash_command is None:
                raise
            return b"", {"type": "provider_session_transport_error",
                        "message": "Native command output is not valid Unicode", "context": {}}
        return stdout, self._revalidate_fresh_session(invocation, session)

    @staticmethod
    def _can_encode_utf8(text: str) -> bool:
        try:
            text.encode("utf-8")
        except UnicodeEncodeError:
            return False
        return True

    def _settle_slash_text(self, command: str, accumulator: SessionTransportAccumulator | None,
                           session: dict[str, Any] | None, *, error: dict[str, Any] | None,
                           exit_code: int) -> dict[str, Any] | None:
        supports_command = getattr(accumulator, "supports_slash_command", None)
        if supports_command is not None and not supports_command(command):
            return {"type": "provider_slash_unsupported",
                    "message": f"Claude did not list {command!r} as a headless slash command. "
                               "Check installed skills and plugins or select a listed command.",
                    "context": {"slash_command": command}}
        if error is not None or exit_code != 0:
            return error
        if session is not None and not session.get("is_error"):
            text = getattr(accumulator, "last_assistant_text", session.get("last_assistant_text"))
            if isinstance(text, str) and self._can_encode_utf8(text):
                session["last_assistant_text"] = text
                return None
        return {"type": "provider_session_transport_error", "message": "Native command has no successful final text",
                "context": {}}

    def _revalidate_fresh_session(
        self,
        invocation: ProviderInvocation,
        provider_session: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        """Parent post-run re-validation of a fresh OMP session (T5-SEC-005/006).

        The fresh visit dir was captured (dev, ino) at preparation; the
        parent reopens it no-follow and requires the same identity, then
        re-runs the shared close-time observer and requires its recursive
        primary/advisor/child classification and the bounded primary
        re-hash to agree with the adapter's framed values. Any drift fails
        the launch closed.
        """
        expectation = invocation.omp_transport_expectation
        if (
            expectation is None
            or expectation.persistence != "fresh"
            or expectation.session_dir_identity is None
            or not isinstance(invocation.provider_session_dir, str)
            or not invocation.provider_session_dir
        ):
            return None
        frame_session = (provider_session.get("launch_frame") or {}).get("session")
        if not isinstance(frame_session, dict):
            return {
                "type": "session_revalidation_failed",
                "message": "fresh OMP frame lacks a session object",
                "context": {},
            }
        framed_id = frame_session.get("id")
        framed_relpath = frame_session.get("primary_relpath")
        framed_sha256 = frame_session.get("primary_sha256")
        if not isinstance(framed_id, str) or not framed_id:
            return {
                "type": "session_revalidation_failed",
                "message": "fresh OMP frame lacks a session id",
                "context": {},
            }
        if not isinstance(framed_relpath, str) or not framed_relpath:
            return {
                "type": "session_revalidation_failed",
                "message": "fresh OMP frame lacks a primary journal relpath",
                "context": {},
            }
        if not isinstance(framed_sha256, str) or len(framed_sha256) != 64:
            return {
                "type": "session_revalidation_failed",
                "message": "fresh OMP frame lacks a 64-hex primary sha256",
                "context": {},
            }
        framed_observed = (provider_session.get("launch_frame") or {}).get("observed")
        framed_child_relpaths = (
            framed_observed.get("child_relpaths") if isinstance(framed_observed, dict) else None
        )
        if not isinstance(framed_child_relpaths, list):
            return {
                "type": "session_revalidation_failed",
                "message": "fresh OMP frame lacks an observed child_relpaths list",
                "context": {},
            }
        if any(not isinstance(relpath, str) or not relpath for relpath in framed_child_relpaths):
            return {
                "type": "session_revalidation_failed",
                "message": "fresh OMP frame observed relpaths are invalid",
                "context": {},
            }
        framed_advisor_relpaths = (
            framed_observed.get("advisor_relpaths") if isinstance(framed_observed, dict) else None
        )
        if not isinstance(framed_advisor_relpaths, list) or any(
            not isinstance(relpath, str) or not relpath
            for relpath in framed_advisor_relpaths
        ):
            return {
                "type": "session_revalidation_failed",
                "message": "fresh OMP frame observed advisor relpaths are invalid",
                "context": {},
            }
        try:
            from .omp_launch_fs import LaunchFsError, revalidate_primary_journal_fd
            from .omp_launch_policy import open_session_dir_verified
            from .omp_observation import (
                OmpObservationError,
                observe_close,
                recognized_preset_topologies,
            )

            # ONE opened visit fd (T5-SEC-006): identity compare, the shared
            # close-time observer's recursive classification, and the
            # descriptor-relative bounded primary re-derivation share the
            # same retained no-follow directory object at the same final
            # instant, so a same-UID swap or journal mutation between
            # checks cannot redirect attribution.
            dir_fd = open_session_dir_verified(
                invocation.provider_session_dir,
                expectation.session_dir_identity,
            )
            try:
                report = observe_close(
                    session_root_fd=dir_fd,
                    stdout_session_id=framed_id,
                    conf_manifest_sha256=expectation.conf_manifest_sha256,
                    recognized_topologies=recognized_preset_topologies(),
                    isolated_worktree_root=expectation.isolated_worktree_root,
                )
                if report.primary_relpath != framed_relpath:
                    raise LaunchFsError(
                        f"primary journal relpath drifted: framed {framed_relpath!r}, observed {report.primary_relpath!r}"
                    )
                if report.primary_sha256 != framed_sha256:
                    raise LaunchFsError(
                        f"primary journal sha256 drifted: framed {framed_sha256!r}, observed {report.primary_sha256!r}"
                    )
                if list(report.advisor_relpaths) != framed_advisor_relpaths:
                    raise LaunchFsError("observed advisor inventory drifted from the adapter frame")
                if list(report.child_relpaths) != framed_child_relpaths:
                    raise LaunchFsError("observed child inventory drifted from the adapter frame")
                revalidate_primary_journal_fd(dir_fd, framed_id, framed_relpath, framed_sha256)
            finally:
                os.close(dir_fd)
        except (LaunchFsError, OmpObservationError) as exc:
            return {
                "type": "session_revalidation_failed",
                "message": str(exc),
                "context": {},
            }
        return None

    def _parse_codex_jsonl_transport(
        self,
        raw_stdout: bytes,
        *,
        expected_session_id: Optional[str] = None,
    ) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
        """Compatibility delegator for callers of the former final parser."""
        from .bundled.codec import CodexExecJsonlAccumulator

        accumulator = CodexExecJsonlAccumulator()
        accumulator.feed(raw_stdout)
        provider_session, error = accumulator.finalize(
            expected_session_id=expected_session_id,
            require_terminal=True,
        )
        return (
            dict(provider_session) if provider_session is not None else None,
            dict(error) if error is not None else None,
        )

    def _extract_assistant_text(self, event: Dict[str, Any]) -> Optional[str]:
        """Compatibility delegator for assistant-text extraction."""
        from .bundled.codec import extract_codex_assistant_text

        return extract_codex_assistant_text(event)

    @staticmethod
    def _expected_session_id(
        invocation: ProviderInvocation,
    ) -> Optional[str]:
        if (
            invocation.session_request is not None
            and invocation.session_request.mode == ProviderSessionMode.RESUME
        ):
            return invocation.session_request.session_id
        return None

    @staticmethod
    def _console(invocation: ProviderInvocation, stream_name: str) -> Any:
        """The call's console stream: the caller's labelled writer inside a parallel map (design V2), else `sys`'s."""
        return getattr(invocation.live_output, f"console_{stream_name}", None) or getattr(sys, stream_name)

    @staticmethod
    def _append_activity_text(invocation: ProviderInvocation, assistant_text: str) -> None:
        """Append assistant text to the call's readable stream (design V3), when the caller gave one."""
        readable = getattr(invocation.live_output, "activity", None)
        if readable is not None:
            readable.text(assistant_text)

    @staticmethod
    def _emit_session_assistant_text(assistant_text: str, console: Any = None) -> None:
        stream = sys.stdout if console is None else console
        output = stream.buffer if hasattr(stream, "buffer") else stream
        output.write(terminal_safe_text(assistant_text).encode("utf-8"))
        output.flush()

    def _emit_session_tool_activity(
        self,
        activity: str,
        *,
        stream_output: bool,
        observation_handle: Optional[ProviderObservationHandle],
        console: Any = None,
        readable: Any = None,
    ) -> None:
        if not isinstance(activity, str):
            return
        display = (terminal_safe_line(activity[:256]) + "\n").encode("utf-8")   # name 64 + summary 120 fit
        if stream_output:
            try:
                self._emit_session_assistant_text(display.decode("utf-8"), console)
            except Exception:
                pass
        self._append_observation_display(observation_handle, display)
        if readable is not None:
            readable.notice(display)
