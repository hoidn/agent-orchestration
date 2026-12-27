"""Provider type definitions for the orchestrator."""

import os
import re
from dataclasses import dataclass, field
from enum import Enum
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from orchestrator._common.safe_tree import SafeTreePathError, validate_relative_path
from orchestrator._common.validation import is_finite_positive_number

if TYPE_CHECKING:
    from orchestrator.workflow.evaluated.live_interaction import TurnKey

# Pinned OMP trust lanes (X3): ambient lanes run unconfined, profile lanes
# require the closed ABI-at-least-3 confinement attestation.
_OMP_AMBIENT_LANES = frozenset({"ambient", "ambient-unrestricted"})
_OMP_PROFILE_LANES = frozenset({"no-tools", "conf", "conf-inference"})

_ESCAPED_DOLLAR_SENTINEL = "\x00"
_ESCAPED_BRACED_DOLLAR_SENTINEL = "\x01{"
_PROVIDER_COMMAND_PLACEHOLDER_PATTERN = re.compile(r"\$\{([^}]+)\}")
_BARE_PROVIDER_PARAM_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

CALL_POLICY_OPTION_ORDER: Tuple[str, ...] = ("model", "effort")
RUNTIME_CALL_POLICY_OPTION_ORDER: Tuple[str, ...] = (
    "delivery",
    "materialization_attempts",
)
WORKFLOW_CALL_POLICY_OPTION_ORDER: Tuple[str, ...] = (
    *CALL_POLICY_OPTION_ORDER,
    *RUNTIME_CALL_POLICY_OPTION_ORDER,
)
INTERACTIVE_TERMINAL_TURN_QUEUE_SCHEMA_VERSION = (
    "interactive_terminal_turn_queue.v1"
)
INTERACTIVE_TERMINAL_SUBMIT_KEYS = frozenset({"ENTER", "TAB"})
_RESERVED_CALL_POLICY_TARGETS = frozenset(
    {
        "PROMPT",
        "SESSION_ID",
        "run",
        "context",
        "inputs",
        "steps",
        "loop",
        "item",
        "self",
        "parent",
        "root",
    }
)


def canonical_workflow_call_policy(
    policy: Mapping[str, object],
) -> Dict[str, object]:
    """Validate the closed mixed-scalar workflow policy and retain key order."""

    if not isinstance(policy, Mapping):
        raise TypeError("provider call policy must be a mapping")
    unknown = set(policy) - set(WORKFLOW_CALL_POLICY_OPTION_ORDER)
    if unknown:
        keys = ", ".join(sorted(str(key) for key in unknown))
        raise ValueError(
            f"unexpected provider call policy key(s): {keys}"
        )
    for key in CALL_POLICY_OPTION_ORDER:
        if key in policy and (
            not isinstance(policy[key], str) or not policy[key]
        ):
            raise TypeError(f"{key} must be a non-empty string")
    delivery_present = "delivery" in policy
    attempts_present = "materialization_attempts" in policy
    if not delivery_present:
        if attempts_present:
            raise ValueError(
                "materialization_attempts requires explicit phased delivery"
            )
    else:
        delivery = policy["delivery"]
        if not isinstance(delivery, str):
            raise TypeError("delivery must be a string")
        if delivery not in {"composed", "phased"}:
            raise ValueError("delivery must be composed or phased")
        if delivery == "composed" and attempts_present:
            raise ValueError(
                "composed runtime carriage forbids materialization_attempts"
            )
        if delivery == "phased" and not attempts_present:
            raise ValueError(
                "phased runtime carriage requires materialization_attempts"
            )
    if attempts_present:
        attempts = policy["materialization_attempts"]
        if (
            isinstance(attempts, bool)
            or not isinstance(attempts, int)
            or attempts not in {1, 2, 3}
        ):
            raise ValueError("materialization_attempts must be in 1..3")
    return {
        key: policy[key]
        for key in WORKFLOW_CALL_POLICY_OPTION_ORDER
        if key in policy
    }


def escape_provider_command_token(token: str) -> str:
    """Apply command-template escape processing before placeholder validation."""
    processed = token.replace("$$", _ESCAPED_DOLLAR_SENTINEL)
    return processed.replace("$${", _ESCAPED_BRACED_DOLLAR_SENTINEL)


def restore_provider_command_token(token: str) -> str:
    """Restore command-template escaped literals after placeholder substitution."""
    processed = token.replace(_ESCAPED_BRACED_DOLLAR_SENTINEL, "${")
    return processed.replace(_ESCAPED_DOLLAR_SENTINEL, "$")


def extract_provider_command_placeholders(token: str) -> Tuple[str, ...]:
    """Return unescaped command placeholders without narrowing their names."""
    processed = escape_provider_command_token(token)
    return tuple(
        match.group(1)
        for match in _PROVIDER_COMMAND_PLACEHOLDER_PATTERN.finditer(processed)
    )


def is_valid_call_policy_target_param(value: object) -> bool:
    """Return whether a call-policy target is one non-reserved bare parameter."""
    return (
        isinstance(value, str)
        and _BARE_PROVIDER_PARAM_PATTERN.fullmatch(value) is not None
        and value not in _RESERVED_CALL_POLICY_TARGETS
    )


class InputMode(str, Enum):
    """Provider input mode for prompt delivery."""
    ARGV = "argv"
    STDIN = "stdin"


class ProviderSessionMode(str, Enum):
    """Supported provider-session invocation modes."""
    FRESH = "fresh"
    RESUME = "resume"


class ProviderSessionMetadataMode(str, Enum):
    """Supported provider-session metadata transport modes."""
    CODEX_EXEC_JSONL_STDOUT = "codex_exec_jsonl_stdout"
    OMP_JSON_STDOUT = "omp_json_stdout"
    CLAUDE_STREAM_JSON_STDOUT = "claude_stream_json_stdout"
    AGY_STREAM_JSON_STDOUT = "agy_stream_json_stdout"
    PI_JSON_STDOUT = "pi_json_stdout"


class RestrictedProfile(str, Enum):
    PI_JSON_V1 = "pi-restricted-json.v1"
    PI_SCOPED_LEAD_V1 = "pi-scoped-lead-json.v1"
    CODEX_MANAGED_V1 = "codex-managed-json.v1"
    CODEX_SKILL_V1 = "codex-checker-skill.v1"


# A readiness judgment receives only the tool-free Pi terminal channel.
WAIT_PROFILE = RestrictedProfile.PI_JSON_V1.value


@dataclass(frozen=True)
class OmpTransportExpectation:
    """Immutable parent-derived expectation an OMP launch frame must satisfy."""

    lane: str
    persistence: str
    binary: Mapping[str, Any]
    stdout_session_id: Optional[str] = None
    visit_key: Optional[str] = None
    child_argv: Tuple[str, ...] = ()
    conf_manifest_sha256: Optional[str] = None
    confinement_policy_sha256: Optional[str] = None
    session_dir_identity: Optional[Tuple[int, int]] = None
    observed_relpaths: Tuple[str, ...] = ()
    # Internal X5 carrier: the pinned OMP worktree base under the ACTUAL child
    # HOME (~/.omp/wt) this invocation's close-time observer must re-check.
    isolated_worktree_root: Optional[str] = None

    def __post_init__(self) -> None:
        """Validate and detach the closed expectation carrier."""
        if not isinstance(self.lane, str) or self.lane not in (
            _OMP_AMBIENT_LANES | _OMP_PROFILE_LANES
        ):
            raise ValueError(
                "OMP transport expectation lane must be ambient, "
                "ambient-unrestricted, no-tools, conf, or conf-inference"
            )
        if self.lane in _OMP_AMBIENT_LANES and self.confinement_policy_sha256 is not None:
            raise ValueError(
                "OMP transport expectation ambient lanes require null "
                "confinement_policy_sha256"
            )
        if self.lane in _OMP_PROFILE_LANES and self.confinement_policy_sha256 is None:
            raise ValueError(
                "OMP transport expectation profile lanes require "
                "confinement_policy_sha256"
            )
        if self.persistence not in {"none", "fresh"}:
            raise ValueError(
                "OMP transport expectation persistence must be none or fresh"
            )
        if not isinstance(self.binary, Mapping) or not self.binary:
            raise ValueError(
                "OMP transport expectation binary must be a non-empty mapping"
            )
        if any(
            not isinstance(key, str) or not key
            for key in self.binary
        ):
            raise ValueError(
                "OMP transport expectation binary keys must be non-empty strings"
            )
        object.__setattr__(
            self, "binary", MappingProxyType(dict(self.binary))
        )
        for field_name in ("stdout_session_id", "visit_key", "conf_manifest_sha256"):
            value = getattr(self, field_name)
            if value is not None and (
                not isinstance(value, str) or not value
            ):
                raise ValueError(
                    f"OMP transport expectation {field_name} must be non-empty"
                )
        if self.confinement_policy_sha256 is not None and (
            not isinstance(self.confinement_policy_sha256, str)
            or len(self.confinement_policy_sha256) != 64
            or any(
                character not in "0123456789abcdef"
                for character in self.confinement_policy_sha256
            )
        ):
            raise ValueError(
                "OMP transport expectation confinement_policy_sha256 must be "
                "64 lowercase hex"
            )
        if self.isolated_worktree_root is not None and (
            not isinstance(self.isolated_worktree_root, str)
            or not os.path.isabs(self.isolated_worktree_root)
        ):
            raise ValueError(
                "OMP transport expectation isolated_worktree_root must be an "
                "absolute path when set"
            )
        for field_name in ("child_argv", "observed_relpaths"):
            value = getattr(self, field_name)
            if not isinstance(value, Tuple):
                object.__setattr__(self, field_name, tuple(value))
            value = getattr(self, field_name)
            if any(
                not isinstance(item, str) or not item for item in value
            ):
                raise ValueError(
                    f"OMP transport expectation {field_name} items must be "
                    "non-empty strings"
                )
        for relpath in self.observed_relpaths:
            try:
                validate_relative_path(relpath)
            except SafeTreePathError:
                raise ValueError(
                    "OMP transport expectation observed_relpaths must be "
                    "safe normalized run-relative paths"
                ) from None


@dataclass
class ProviderSessionSupport:
    """Provider template command variants for session-enabled execution."""

    metadata_mode: str
    fresh_command: List[str]
    resume_command: Optional[List[str]] = None
    turn_boundary_resume: bool = False


@dataclass(frozen=True)
class InteractiveSessionSupport:
    """Declared provider capability for queued interactive terminal turns."""

    schema_version: str
    turn_boundary_messages: bool
    command: Tuple[str, ...]
    message_submit_keys: Tuple[str, ...]
    graceful_close_text: str
    graceful_close_submit_keys: Tuple[str, ...]

    def __post_init__(self) -> None:
        """Detach ordered public list input from caller-owned mutable storage."""
        for field_name in (
            "command",
            "message_submit_keys",
            "graceful_close_submit_keys",
        ):
            value = getattr(self, field_name)
            if isinstance(value, list):
                object.__setattr__(self, field_name, tuple(value))


def validate_interactive_session_support_capability(
    support: InteractiveSessionSupport,
) -> Tuple[str, ...]:
    """Validate the closed structural interactive-session declaration."""
    errors: List[str] = []
    if support.schema_version != INTERACTIVE_TERMINAL_TURN_QUEUE_SCHEMA_VERSION:
        errors.append(
            "schema_version must be "
            f"{INTERACTIVE_TERMINAL_TURN_QUEUE_SCHEMA_VERSION!r}"
        )

    enabled = support.turn_boundary_messages
    if not isinstance(enabled, bool):
        errors.append("turn_boundary_messages must be a boolean")
    elif enabled is not True:
        errors.append("turn_boundary_messages must be true")

    command = support.command
    command_is_valid = (
        isinstance(command, tuple)
        and bool(command)
        and all(
            isinstance(token, str) and bool(token.strip())
            for token in command
        )
    )
    if not isinstance(command, tuple) or not command:
        errors.append("command must be a non-empty ordered sequence")
    elif not all(
        isinstance(token, str) and bool(token.strip())
        for token in command
    ):
        errors.append("command tokens must be non-empty strings")

    if command_is_valid:
        placeholders = tuple(
            placeholder
            for token in command
            for placeholder in extract_provider_command_placeholders(token)
        )
        if placeholders.count("PROMPT") != 1:
            errors.append(
                "command must contain exactly one unescaped ${PROMPT} placeholder"
            )
        if "SESSION_ID" in placeholders:
            errors.append(
                "command must not contain an unescaped ${SESSION_ID} placeholder"
            )

    for field_name in (
        "message_submit_keys",
        "graceful_close_submit_keys",
    ):
        key_sequence = getattr(support, field_name)
        if not isinstance(key_sequence, tuple) or not key_sequence:
            errors.append(
                f"{field_name} must be a non-empty ordered sequence"
            )
            continue
        if not all(
            isinstance(key, str) and bool(key.strip())
            for key in key_sequence
        ):
            errors.append(f"{field_name} tokens must be non-empty strings")
            continue
        for key in key_sequence:
            if key not in INTERACTIVE_TERMINAL_SUBMIT_KEYS:
                errors.append(f"{field_name} contains unsupported key {key!r}")

    close_text = support.graceful_close_text
    if not isinstance(close_text, str) or not close_text.strip():
        errors.append("graceful_close_text must be a non-empty string")

    return tuple(errors)


def validate_turn_boundary_resume_capability(
    session_support: ProviderSessionSupport,
) -> Tuple[str, ...]:
    """Validate the explicit structural contract for turn-boundary resume."""
    enabled = session_support.turn_boundary_resume
    if not isinstance(enabled, bool):
        return ("turn_boundary_resume must be a boolean",)
    if not enabled:
        return ()

    errors: List[str] = []
    commands = (
        ("fresh_command", session_support.fresh_command),
        ("resume_command", session_support.resume_command),
    )
    for command_name, command in commands:
        if (
            not isinstance(command, list)
            or not command
            or any(not isinstance(token, str) for token in command)
        ):
            errors.append(
                "turn_boundary_resume requires "
                f"{command_name} to be a non-empty list of strings"
            )

    resume_command = session_support.resume_command
    if (
        isinstance(resume_command, list)
        and resume_command
        and all(isinstance(token, str) for token in resume_command)
    ):
        session_id_count = sum(
            placeholder == "SESSION_ID"
            for token in resume_command
            for placeholder in extract_provider_command_placeholders(token)
        )
        if session_id_count != 1:
            errors.append(
                "turn_boundary_resume resume_command must contain exactly one "
                "unescaped ${SESSION_ID} placeholder"
            )

    from .session_transport import supports_resume_boundary_observation

    if not supports_resume_boundary_observation(
        session_support.metadata_mode
    ):
        errors.append(
            "turn_boundary_resume requires a metadata codec with "
            "resume-boundary observation support"
        )

    for command_name, command in commands:
        if (
            isinstance(command, list)
            and "--ephemeral" in command
        ):
            errors.append(
                "turn_boundary_resume "
                f"{command_name} must not contain the exact --ephemeral argument"
            )
    return tuple(errors)


@dataclass
class ProviderSessionRequest:
    """Resolved session request for one provider invocation."""

    mode: ProviderSessionMode
    session_id: Optional[str] = None
    publish_artifact: Optional[str] = None
    session_id_from: Optional[str] = None
    request_key: Optional[str] = None
    skill_command: Optional[str] = None
    skill_digest: Optional[str] = None


@dataclass(frozen=True)
class CallPolicyBinding:
    """Declarative translation from one canonical option to provider argv."""

    target_param: str
    argv_fragment: Optional[Sequence[str]] = None

    def __post_init__(self) -> None:
        """Detach valid public list input from caller-owned mutable storage."""
        if isinstance(self.argv_fragment, list):
            object.__setattr__(self, "argv_fragment", tuple(self.argv_fragment))


@dataclass
class ProviderTemplate:
    """
    Provider template definition.

    Attributes:
        name: Provider identifier (e.g., 'claude', 'gemini')
        command: Command template array with placeholders
        defaults: Default parameter values (supports nested for AT-44)
        input_mode: How to deliver the prompt (argv or stdin)
        session_support: Optional session-capable command variants
        interactive_session_support: Optional queued interactive-session
            capability
        env_unset: Environment variable names removed from the child's
            environment on every executor launch of this template (plain,
            metered, session fresh and resume); interactive-terminal launches
            do not apply it, and no template with interactive support sets it
    """
    name: str
    command: List[str]
    defaults: Dict[str, Any] = field(default_factory=dict)
    input_mode: InputMode = InputMode.ARGV
    session_support: Optional[ProviderSessionSupport] = None
    call_policy_bindings: Mapping[str, CallPolicyBinding] = field(default_factory=dict)
    interactive_session_support: Optional[InteractiveSessionSupport] = None
    command_metadata_mode: Optional[str] = None
    env_unset: Tuple[str, ...] = ()

    def _env_unset_errors(self) -> List[str]:
        if isinstance(self.env_unset, tuple) and all(
            isinstance(name, str) and name for name in self.env_unset
        ):
            return []
        return [f"Provider '{self.name}': env_unset must be a tuple of non-empty strings"]

    def validate(self) -> List[str]:
        """
        Validate provider template configuration.

        Returns:
            List of validation error messages (empty if valid)
        """
        errors = []

        # Command must not be empty
        if not self.command:
            errors.append(f"Provider '{self.name}': command cannot be empty")

        if self.command_metadata_mode is not None:
            if not isinstance(self.command_metadata_mode, str):
                errors.append(
                    f"Provider '{self.name}': command_metadata_mode must "
                    "be None or a metadata-mode string"
                )
            elif self.command_metadata_mode not in {
                mode.value for mode in ProviderSessionMetadataMode
            }:
                errors.append(
                    f"Provider '{self.name}': command_metadata_mode must be "
                    "one of the pinned metadata modes"
                )
        errors.extend(self._env_unset_errors())

        is_omp_transport = (
            self.command_metadata_mode
            == ProviderSessionMetadataMode.OMP_JSON_STDOUT.value
            or (
                self.session_support is not None
                and self.session_support.metadata_mode
                == ProviderSessionMetadataMode.OMP_JSON_STDOUT.value
            )
        )
        errors.extend(
            self._validate_command_tokens(
                self.command,
                command_label="command",
                allow_session_id=False,
                require_session_id=False,
                allow_provider_session_dir=False,
                require_provider_session_dir=False,
            )
        )

        if self.session_support is not None:
            if not self.session_support.fresh_command:
                errors.append(
                    f"Provider '{self.name}': session_support.fresh_command cannot be empty"
                )
            errors.extend(
                self._validate_command_tokens(
                    self.session_support.fresh_command,
                    command_label="session_support.fresh_command",
                    allow_session_id=False,
                    require_session_id=False,
                    allow_provider_session_dir=is_omp_transport,
                    require_provider_session_dir=is_omp_transport,
                )
            )

            resume_command = self.session_support.resume_command
            if resume_command is not None:
                errors.extend(
                    self._validate_command_tokens(
                        resume_command,
                        command_label="session_support.resume_command",
                        allow_session_id=True,
                        require_session_id=True,
                        allow_provider_session_dir=False,
                        require_provider_session_dir=False,
                    )
                )

            errors.extend(
                f"Provider '{self.name}': session_support.{error}"
                for error in validate_turn_boundary_resume_capability(
                    self.session_support
                )
            )

        if self.interactive_session_support is not None:
            if not isinstance(
                self.interactive_session_support,
                InteractiveSessionSupport,
            ):
                errors.append(
                    f"Provider '{self.name}': interactive_session_support "
                    "must be an InteractiveSessionSupport"
                )
            else:
                errors.extend(
                    f"Provider '{self.name}': interactive_session_support.{error}"
                    for error in validate_interactive_session_support_capability(
                        self.interactive_session_support
                    )
                )

        errors.extend(self._validate_call_policy_bindings())

        return errors

    def _validate_call_policy_bindings(self) -> List[str]:
        """Validate canonical bindings and exact placeholder consumption."""
        errors: List[str] = []
        if not isinstance(self.call_policy_bindings, Mapping):
            return [
                f"Provider '{self.name}': call_policy_bindings must be a mapping"
            ]

        targets: set[str] = set()
        variants = [("command", self.command)]
        if self.session_support is not None:
            variants.append(
                ("session_support.fresh_command", self.session_support.fresh_command)
            )
            if self.session_support.resume_command is not None:
                variants.append(
                    (
                        "session_support.resume_command",
                        self.session_support.resume_command,
                    )
                )
        if isinstance(
            self.interactive_session_support,
            InteractiveSessionSupport,
        ):
            variants.append(
                (
                    "interactive_session_support.command",
                    self.interactive_session_support.command,
                )
            )

        for canonical_option, binding in self.call_policy_bindings.items():
            context = f"Provider '{self.name}': call_policy_bindings[{canonical_option!r}]"
            if canonical_option not in CALL_POLICY_OPTION_ORDER:
                errors.append(
                    f"{context}: canonical option must be one of "
                    f"{', '.join(CALL_POLICY_OPTION_ORDER)}"
                )
                continue
            if not isinstance(binding, CallPolicyBinding):
                errors.append(f"{context} must be a CallPolicyBinding")
                continue
            if not is_valid_call_policy_target_param(binding.target_param):
                errors.append(
                    f"{context}.target_param must be a non-reserved bare identifier"
                )
                continue
            if binding.target_param in targets:
                errors.append(
                    f"{context}.target_param must be unique across call-policy bindings"
                )
                continue
            targets.add(binding.target_param)

            target = binding.target_param
            fragment = binding.argv_fragment
            if fragment is None:
                for variant_name, command in variants:
                    if not self._is_valid_command_container(command):
                        continue
                    target_count = self._placeholder_count(command, target)
                    if target_count != 1:
                        errors.append(
                            f"{context}: {variant_name} must contain exactly one "
                            f"unescaped ${{{target}}} placeholder"
                        )
                continue

            if not isinstance(fragment, tuple) or any(
                not isinstance(token, str) for token in fragment
            ):
                errors.append(
                    f"{context}.argv_fragment must be an ordered sequence of strings"
                )
                continue

            fragment_placeholders = tuple(
                placeholder
                for token in fragment
                for placeholder in extract_provider_command_placeholders(token)
            )
            if fragment_placeholders != (target,):
                errors.append(
                    f"{context}.argv_fragment must contain exactly one dynamic "
                    f"placeholder, ${{{target}}}"
            )
            for variant_name, command in variants:
                if not self._is_valid_command_container(command):
                    continue
                if self._placeholder_count(command, target):
                    errors.append(
                        f"{context}: {variant_name} must not contain an unescaped "
                        f"${{{target}}} placeholder when argv_fragment is declared"
                    )

        return errors

    @staticmethod
    def _is_valid_command_container(command: object) -> bool:
        """Return whether structural command validation permits consumption checks."""
        return (
            isinstance(command, (list, tuple))
            and bool(command)
            and all(isinstance(token, str) for token in command)
        )

    @staticmethod
    def _placeholder_count(command: object, target: str) -> int:
        """Count one target across a command after template escape processing."""
        if not isinstance(command, (list, tuple)):
            return 0
        return sum(
            placeholder == target
            for token in command
            if isinstance(token, str)
            for placeholder in extract_provider_command_placeholders(token)
        )

    def _validate_command_tokens(
        self,
        command: List[str],
        *,
        command_label: str,
        allow_session_id: bool,
        require_session_id: bool,
        allow_provider_session_dir: bool = False,
        require_provider_session_dir: bool = False,
    ) -> List[str]:
        """Validate placeholder usage within one provider command template."""
        errors: List[str] = []
        if not isinstance(command, list) or not command:
            errors.append(f"Provider '{self.name}': {command_label} cannot be empty")
            return errors

        session_id_count = 0
        provider_session_dir_count = 0
        for token in command:
            if not isinstance(token, str):
                errors.append(
                    f"Provider '{self.name}': {command_label} tokens must be strings"
                )
                continue
            placeholders = extract_provider_command_placeholders(token)
            if self.input_mode == InputMode.STDIN and "PROMPT" in placeholders:
                errors.append(
                    f"Provider '{self.name}': ${{PROMPT}} not allowed in stdin mode"
                )
            token_session_ids = placeholders.count("SESSION_ID")
            session_id_count += token_session_ids
            if token_session_ids and not allow_session_id:
                errors.append(
                    f"Provider '{self.name}': ${{SESSION_ID}} is only allowed in session_support.resume_command"
                )
            token_session_dirs = placeholders.count("PROVIDER_SESSION_DIR")
            provider_session_dir_count += token_session_dirs
            if token_session_dirs and not allow_provider_session_dir:
                errors.append(
                    f"Provider '{self.name}': ${{PROVIDER_SESSION_DIR}} is reserved "
                    f"for an OMP session_support.fresh_command (found in {command_label})"
                )

        if require_session_id and session_id_count != 1:
            errors.append(
                f"Provider '{self.name}': {command_label} must contain exactly one ${{SESSION_ID}} placeholder"
            )
        if not require_session_id and session_id_count:
            errors.append(
                f"Provider '{self.name}': {command_label} must not contain ${{SESSION_ID}}"
            )
        if require_provider_session_dir and provider_session_dir_count != 1:
            errors.append(
                f"Provider '{self.name}': {command_label} must contain exactly one "
                "${{PROVIDER_SESSION_DIR}} placeholder"
            )
        if not require_provider_session_dir and provider_session_dir_count:
            errors.append(
                f"Provider '{self.name}': {command_label} must not contain "
                "${{PROVIDER_SESSION_DIR}}"
            )
        return errors


@dataclass
class ProviderParams:
    """
    Parameters for provider invocation.

    Attributes:
        params: Parameter mapping (supports nested structures for AT-44)
        input_file: Optional file containing the prompt
        output_file: Optional file to capture stdout
    """
    params: Dict[str, Any] = field(default_factory=dict)
    input_file: Optional[str] = None
    output_file: Optional[str] = None


@dataclass(frozen=True, slots=True)
class PreparedProviderPolicy:
    """Closed canonical policy selected for one prepared invocation."""

    provider_name: str
    model: Optional[str]
    effort: Optional[str]
    timeout_sec: Optional[float]
    input_mode: str

    def __post_init__(self) -> None:
        if not isinstance(self.provider_name, str) or not self.provider_name:
            raise ValueError("prepared provider name must be non-empty")
        for field_name in ("model", "effort"):
            value = getattr(self, field_name)
            if value is not None and (
                not isinstance(value, str) or not value
            ):
                raise ValueError(
                    f"prepared provider {field_name} must be non-empty text"
                )
        if self.timeout_sec is not None:
            timeout_sec = self.timeout_sec
            timeout_is_valid = (
                type(timeout_sec) is int and timeout_sec > 0
            ) or (
                type(timeout_sec) is float
                and is_finite_positive_number(timeout_sec)
            )
            if not timeout_is_valid:
                raise ValueError(
                    "prepared provider timeout must be finite positive seconds"
                )
        if self.input_mode not in {InputMode.ARGV.value, InputMode.STDIN.value}:
            raise ValueError("prepared provider input mode is invalid")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "provider_name": self.provider_name,
            "model": self.model,
            "effort": self.effort,
            "timeout_sec": self.timeout_sec,
            "input_mode": self.input_mode,
        }


@dataclass(frozen=True)
class LiveOutput:
    """Where a call's output also goes while it runs, set by the caller on its invocation (design V1).

    `stdout` and `stderr` receive each chunk of the pipe as it arrives, before any other reader of the chunk.
    `console_stdout` and `console_stderr`, when set, replace `sys.stdout` and `sys.stderr` for the call's console
    output (a labelling writer inside a parallel map, design V2); the caller closes them. `activity`, when set,
    receives the call's readable stream (an `ActivityStream`: assistant text and tool notices, design V3) whether
    or not the console shows it.
    """

    stdout: Optional[Callable[[bytes], None]] = None
    stderr: Optional[Callable[[bytes], None]] = None
    console_stdout: Any = None
    console_stderr: Any = None
    activity: Any = None


@dataclass(frozen=True)
class OpenInput:
    """A call whose standard input stays open after its prompt (design dashboard_chat I2, I3, I5).

    `frame(text, uuid)` is one input line carrying `text` (the prompt first). With `by_count`, the CLI's lines carry
    no id and each runs a turn of its own: a `result` reporting `k` entries acknowledges the first `k` lines written
    (`agy`, whose codec counts `user_input` steps; Pi counts consumed prompts at `agent_settled`); otherwise a `result` names the uuids it acknowledges
    (Claude). `messages(send, closing)`, when set,
    is the source of further messages: the writer calls it while the input is open and once more, with `closing`
    true, before it closes the input; it calls `send(text)` for each message, which writes one line and raises
    `OSError` when it cannot: `OpenInputRefused` when the input takes no more lines (an unreadable stream, a call
    that ended before the close rule), another `OSError` when the write failed. An exception the source raises
    cancels the call. The input closes after `quiet_sec` without a stream event once a `result` was seen;
    a process still alive and silent `exit_grace_sec` after its input closed (counted from the later of the close
    and its last stream line) is ended and the call fails.
    """

    frame: Callable[[str, str], bytes]
    messages: Optional[Callable[[Callable[[str], None], bool], None]] = None
    by_count: bool = False
    quiet_sec: float = 30.0
    exit_grace_sec: float = 10.0


class OpenInputRefused(OSError):
    """An open-input call's `send` refusing a line it was not given the chance to write: `reason` is
    `stream_unreadable` or `input_closed` (design dashboard_chat O3)."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(f"the call's input takes no more lines ({reason})")


@dataclass
class ProviderInvocation:
    """
    Resolved provider invocation ready for execution.

    Attributes:
        command: Fully resolved command array
        input_mode: How to deliver prompt
        prompt: The composed prompt (if any)
        output_file: File to capture stdout (if any)
        env: Additional environment variables
        timeout_sec: Execution timeout
        command_variant: Selected provider command template
        metadata_mode: Session metadata transport mode for session-enabled invocations
        session_request: Resolved provider-session request, if any
        turn_boundary_resume: Validated structural live-resume capability
        env_unset: Names removed from the child environment after every overlay
        live_output: Where the call's output also goes while it runs (None: only the result)
        open_input: Keep standard input open after the prompt, closed by its rule (None: the one-shot prompt)
        on_progress: Optional scoped public observer evidence sink, separate from readable activity
        slash_command: Native command whose final text requires successful structured output
    """
    command: List[str]
    input_mode: InputMode
    prompt: Optional[str] = None
    output_file: Optional[str] = None
    env: Dict[str, str] = field(default_factory=dict)
    timeout_sec: Optional[int] = None
    command_variant: str = "command"
    metadata_mode: Optional[str] = None
    session_request: Optional[ProviderSessionRequest] = None
    terminate_process_tree: bool = False
    metadata: Dict[str, Any] = field(default_factory=dict)
    turn_boundary_resume: bool = False
    prepared_prompt: Optional[str] = None
    prepared_provider_policy: Optional[PreparedProviderPolicy] = None
    provider_session_dir: Optional[str] = None
    omp_transport_expectation: Optional[OmpTransportExpectation] = None
    inherited_fds: Tuple[int, ...] = ()
    inherited_fd_authority: Any = None
    env_unset: Tuple[str, ...] = ()
    live_output: Optional[LiveOutput] = None
    open_input: Optional[OpenInput] = None
    on_progress: Optional[Callable[[str, str], None]] = None
    slash_command: Optional[str] = None
    require_final_text: bool = False
    managed_io: Any = None  # trusted closed-input app-server control, never template data
    private_stderr: bool = False  # retain diagnostics without streaming a private adapter receipt


@dataclass(frozen=True, slots=True)
class QuestionItem:
    """One delegable choice, with stable option IDs and optional free text."""

    id: str
    prompt: str
    options: tuple[str, ...] = ()
    free_text: bool = False


@dataclass(frozen=True, slots=True)
class Question:
    """Adapter-verified question on an authenticated turn, using monotonic time."""

    target: "TurnKey"
    id: str
    questions: tuple[QuestionItem, ...]
    evidence: Mapping[str, Any]
    deadline: float


@dataclass(frozen=True, slots=True)
class Answer:
    """All question IDs, exactly once, with a choice ID or allowed free text."""

    answers: tuple[tuple[str, str], ...]


@dataclass(frozen=True, slots=True)
class Pass:
    """Decline to answer this question."""
