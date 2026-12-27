"""Incremental codecs for provider-session metadata transports."""

from __future__ import annotations

import os
from dataclasses import dataclass
from importlib.util import find_spec
from types import MappingProxyType
from typing import Any, Callable, Literal, Mapping, Protocol, runtime_checkable

from .adapters import owner_for_mode
from .observation import terminal_safe_line
from .types import OmpTransportExpectation, ProviderSessionMetadataMode


_TRANSPORT_ERROR_TYPE = "provider_session_transport_error"
# A tool notice's summary of the call (design V3): the first string argument under one of these keys (compared
# case-insensitively, in this order), else the first string argument; one line, at most this many characters.
_SUMMARY_KEYS = ("command", "commandline", "cmd", "file_path", "filepath", "path", "pattern", "query", "url",
                 "description")
_SUMMARY_LIMIT = 80
_ERROR_LIMIT = 120


def tool_call_summary(arguments: Any) -> str:
    """One line naming what a tool call works on (the start of a command, a file path, a search pattern), with
    newlines and control characters escaped as terminal display escapes them and the home directory written `~`,
    cut to 80 characters ending in `…` when cut; "" when `arguments` is not a mapping or has no non-empty string
    value."""
    if not isinstance(arguments, Mapping):
        return ""
    strings = {str(key).lower(): value for key, value in arguments.items() if isinstance(value, str) and value.strip()}
    chosen = next((strings[key] for key in _SUMMARY_KEYS if key in strings), next(iter(strings.values()), ""))
    summary = terminal_safe_line(chosen)
    home = os.path.expanduser("~").rstrip("/")
    if home:
        summary = summary.replace(home, "~")
    return summary if len(summary) <= _SUMMARY_LIMIT else summary[:_SUMMARY_LIMIT - 1] + "…"


def tool_started_notice(label: str, arguments: Any) -> str:
    """`→ <label> <summary>`, or `→ <label>` when the call offers no summary."""
    summary = tool_call_summary(arguments)
    return f"→ {label}" + (f" {summary}" if summary else "")


def tool_failed_notice(label: str) -> str:
    """`✗ <label> failed`; a call that succeeds gets no notice."""
    return f"✗ {label} failed"


def provider_error_notice(message: Any) -> str | None:
    """`Provider error: <message>` for a failure the transport reports, on one line and cut to 120 characters
    (design V3: the readable stream also carries a failure that may reach no other stream); None without a message."""
    if not isinstance(message, str) or not message.strip():
        return None
    return "Provider error: " + terminal_safe_line(message)[:_ERROR_LIMIT]


def _freeze_snapshot_value(value: Any) -> Any:
    """Recursively detach and freeze one snapshot-owned value."""
    if isinstance(value, Mapping):
        return MappingProxyType(
            {
                key: _freeze_snapshot_value(nested_value)
                for key, nested_value in value.items()
            }
        )
    if isinstance(value, (list, tuple)):
        return tuple(_freeze_snapshot_value(item) for item in value)
    return value


def _freeze_snapshot_error(error: Mapping[str, Any]) -> Mapping[str, Any]:
    return MappingProxyType(
        {
            key: _freeze_snapshot_value(value)
            for key, value in error.items()
        }
    )


@dataclass(frozen=True)
class SessionIdentitySnapshot:
    """Immutable in-flight view of provider-session identity readiness."""

    status: Literal["missing", "unique", "ambiguous", "invalid"]
    session_ids: tuple[str, ...]
    terminal_seen: bool
    error: Mapping[str, Any] | None = None
    resume_boundary_seen: bool = False

    def assistant_text_is_eligible(self, *, expected_session_id: str | None) -> bool:
        """Return whether assistant text may surface for this identity view."""
        return self.status not in {"ambiguous", "invalid"} and not (
            expected_session_id is not None
            and self.status == "unique"
            and self.session_ids != (expected_session_id,)
        )


@runtime_checkable
class SessionTransportAccumulator(Protocol):
    """Structural contract shared by every metadata transport codec."""

    @property
    def event_count(self) -> int: ...

    @property
    def normalized_stdout(self) -> str: ...

    def feed(self, chunk: bytes) -> None: ...

    def snapshot(self) -> SessionIdentitySnapshot: ...

    def finalize(
        self,
        *,
        expected_session_id: str | None,
        require_terminal: bool,
    ) -> tuple[Mapping[str, Any] | None, Mapping[str, Any] | None]: ...


def terminal_assistant_text(
    accumulator: SessionTransportAccumulator | None,
    metadata: Mapping[str, Any] | None,
) -> str | None:
    """Return decoded text attached to the transport's validated terminal response, if present."""
    if accumulator is None or metadata is None:
        return None
    has_final_text = hasattr(type(accumulator), "final_text")
    text = getattr(accumulator, "final_text", None)
    if not has_final_text:
        text = getattr(accumulator, "last_assistant_text", metadata.get("last_assistant_text"))
    return text if isinstance(text, str) else None


def __getattr__(name: str):
    if name in {"CodexExecJsonlAccumulator", "decode_codex_portable_context_v1",
                "extract_codex_assistant_text", "_TOOL_ITEM_LABELS"}:
        from .bundled import codec

        return getattr(codec, name)
    raise AttributeError(name)


def create_session_transport_accumulator(
    metadata_mode: str | ProviderSessionMetadataMode | None,
    *,
    assistant_text_callback: Callable[[str], None] | None = None,
    tool_activity_callback: Callable[[str], None] | None = None,
    on_progress: Callable[[str, str], None] | None = None,
    expected_session_id: str | None = None,
    expectation: OmpTransportExpectation | None = None,
    acknowledgment_callback: Callable[[tuple[str, ...] | None], None] | None = None,
) -> SessionTransportAccumulator | None:
    """Select a session codec structurally from the declared metadata mode. `acknowledgment_callback` is read by
    the Claude, `agy` and Pi RPC codecs."""
    if metadata_mode == ProviderSessionMetadataMode.OMP_JSON_STDOUT.value and expectation is None:
        raise TypeError("OMP JSON stdout transport requires a parent-derived OmpTransportExpectation")
    owner = owner_for_mode(metadata_mode)
    if owner is None:
        return None
    return owner.require().create_codec(
        metadata_mode, assistant_text_callback=assistant_text_callback, tool_activity_callback=tool_activity_callback,
        on_progress=on_progress, expected_session_id=expected_session_id, expectation=expectation,
        acknowledgment_callback=acknowledgment_callback,
    )


def transport_error_fails_call(
    metadata_mode: str | ProviderSessionMetadataMode | None,
    session_request: Any,
) -> bool:
    """Session, OMP and Pi calls need valid transport; other plain metered calls only read usage from it."""
    return (
        session_request is not None
        or metadata_mode in {ProviderSessionMetadataMode.OMP_JSON_STDOUT.value,
                             ProviderSessionMetadataMode.PI_JSON_STDOUT.value}
    )


def supports_resume_boundary_observation(
    metadata_mode: str | ProviderSessionMetadataMode | None,
) -> bool:
    """Return whether a metadata codec validates a resume-boundary marker."""
    return (
        metadata_mode
        == ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT.value
    )


__all__ = [
    "SessionIdentitySnapshot",
    "SessionTransportAccumulator",
    "create_session_transport_accumulator",
    "supports_resume_boundary_observation",
    "terminal_assistant_text",
    "tool_call_summary",
    "tool_started_notice",
    "transport_error_fails_call",
]

if find_spec(f"{__package__}.bundled") is not None:
    __all__.append("CodexExecJsonlAccumulator")
