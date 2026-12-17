"""
Provider management module for the orchestrator.

Provides registry, executor, and types for managing and executing provider templates.
"""

from importlib.util import find_spec

from .types import (
    CallPolicyBinding,
    InteractiveSessionSupport,
    OmpTransportExpectation,
    ProviderTemplate,
    ProviderParams,
    ProviderInvocation,
    ProviderSessionMetadataMode,
    ProviderSessionMode,
    ProviderSessionRequest,
    ProviderSessionSupport,
    InputMode,
)
from .registry import ProviderRegistry
from .session_transport import (
    SessionIdentitySnapshot,
    SessionTransportAccumulator,
    create_session_transport_accumulator,
)
from .control import ProviderCancellationResult, ProviderExecutionControl
from .observation import (
    ProviderObservationError,
    ProviderObservationHandle,
    ProviderObservationManager,
)
from .executor import (
    ProviderExecutionClassification,
    ProviderExecutor,
    ProviderExecutionResult,
)
from .isolation import (
    HistoryRetrievalPolicy,
    ProviderEnvironmentIdentity,
    ProviderIsolationIssue,
    ProviderIsolationPolicyError,
    ProviderPhaseIsolationPolicy,
    canonical_isolation_json_bytes,
    load_provider_isolation_schema,
    load_provider_phase_isolation_policy,
    validate_provider_phase_isolation_policy,
)


__all__ = [
    "CallPolicyBinding",
    "InteractiveSessionSupport",
    "OmpTransportExpectation",
    "ProviderTemplate",
    "ProviderParams",
    "ProviderInvocation",
    "ProviderSessionMetadataMode",
    "ProviderSessionMode",
    "ProviderSessionRequest",
    "ProviderSessionSupport",
    "InputMode",
    "ProviderRegistry",
    "SessionIdentitySnapshot",
    "SessionTransportAccumulator",
    "create_session_transport_accumulator",
    "ProviderCancellationResult",
    "ProviderExecutionControl",
    "ProviderObservationError",
    "ProviderObservationHandle",
    "ProviderObservationManager",
    "ProviderExecutionClassification",
    "ProviderExecutor",
    "ProviderExecutionResult",
    "HistoryRetrievalPolicy",
    "ProviderEnvironmentIdentity",
    "ProviderIsolationIssue",
    "ProviderIsolationPolicyError",
    "ProviderPhaseIsolationPolicy",
    "canonical_isolation_json_bytes",
    "load_provider_isolation_schema",
    "load_provider_phase_isolation_policy",
    "validate_provider_phase_isolation_policy",
]


if find_spec(f"{__name__}.bundled") is not None:
    __all__.extend(["CodexExecJsonlAccumulator", "OmpJsonStdoutAccumulator"])


def __getattr__(name: str):
    if name == "CodexExecJsonlAccumulator":
        from .bundled.codec import CodexExecJsonlAccumulator

        return CodexExecJsonlAccumulator
    if name == "OmpJsonStdoutAccumulator":
        from .omp_transport import OmpJsonStdoutAccumulator

        return OmpJsonStdoutAccumulator
    raise AttributeError(name)
