"""Explicit mutable state owned by one Workflow Lisp compile."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, TypeAlias

if TYPE_CHECKING:
    from .expressions import ExprNode
    from .functions import FunctionCatalog
    from .loop_state import LoopStateCarrierMetadata
    from .parametric_constraints import SharedUnionFieldCapability
    from .procedure_refs import ResolvedProcRefValue
    from .procedure_typecheck import PendingParametricProcedureSpecialization
    from .procedures import ProcedureSignature, TypedProcedureDef
    from .prompts import PromptCatalog
    from .typecheck_run_ref import RunRefSiteMetadata
    from .spans import SourceSpan
    from .typecheck_context import LoopTypecheckContext
    from .workflows import WorkflowSignature


NameResolver: TypeAlias = Callable[
    [str, "SourceSpan", tuple[str, ...]],
    str,
]
LoopCarrierSourceKey: TypeAlias = tuple[
    str, int, int, tuple[str, ...], tuple[str, ...]
]
LoopCarrierExprKey: TypeAlias = (
    LoopCarrierSourceKey
    | tuple[str, int, int, tuple[str, ...], tuple[str, ...], str]
)
LoopCarrierFieldSignature: TypeAlias = tuple[tuple[str, str], ...]
LoopCarrierMetadataKey: TypeAlias = (
    LoopCarrierFieldSignature
    | tuple[LoopCarrierFieldSignature, str]
)
RunRefExprKey: TypeAlias = str
RunRefTypeSignature: TypeAlias = str


@dataclass
class ElaborationSessionState:
    """Lexically scoped expression-elaboration inputs."""

    procedure_name_resolver: NameResolver | None = None
    function_name_resolver: NameResolver | None = None
    workflow_name_resolver: NameResolver | None = None
    function_names: frozenset[str] = frozenset()
    extern_names: frozenset[str] = frozenset()
    local_proc_names: frozenset[str] = frozenset()
    # The `let-proc` local whose body is being elaborated: locals do not see
    # each other or themselves (surface coherence, rule 3).
    local_proc_body: str | None = None
    # Canonical workflow names, so `(w n)` on a workflow names `call`.
    workflow_names: frozenset[str] = frozenset()
    loop_body_depth: int = 0
    let_proc_depth: int = 0
    guidance_example: bool = False
    target_dsl_version: str | None = None
    prompt_catalog: PromptCatalog | None = None


@dataclass
class TypecheckSessionState:
    """Mutable typing and generated-carrier state for one compile."""

    function_catalog: FunctionCatalog | None = None
    proc_ref_value_env: Mapping[str, ResolvedProcRefValue] = field(
        default_factory=dict
    )
    value_expr_env: Mapping[str, ExprNode] = field(default_factory=dict)
    loop_context: list[LoopTypecheckContext] = field(default_factory=list)
    generated_local_procedures: dict[str, TypedProcedureDef] = field(
        default_factory=dict
    )
    # id(the let-proc node as authored) -> (that node, its replacement); the node is held so the id stays its own.
    let_proc_rewrite_results: dict[int, tuple[ExprNode, ExprNode]] = field(default_factory=dict)
    pending_local_hook_preparer: Callable[..., object] | None = field(
        default=None, repr=False,
        metadata={"json_omit_always": True, "semantic_identity_omit": True},
    )
    workflow_signature: WorkflowSignature | None = None
    procedure_hidden_context_signature: ProcedureSignature | None = None
    # The `Prompt[T]` and `Provider` parameters of the procedure being typed: each one's argument in a
    # specialization, None in the definition itself (`prompt_values.compile_time_arguments`).
    compile_time_arguments: Mapping[str, object] = field(default_factory=dict)
    # While a `let-proc` local's body is typed: the procedure references in scope where the local is written whose
    # provider the local receives as a capture, by name (`prompt_values.references_captured_with_a_provider`); a
    # call through one keeps the base's refusal (`prompt_values.generic_reference_call`).
    captured_references: Mapping[str, ResolvedProcRefValue] = field(default_factory=dict)
    shared_union_field_capabilities: tuple[
        SharedUnionFieldCapability, ...
    ] = ()
    loop_carrier_metadata_by_name: dict[
        str, LoopStateCarrierMetadata
    ] = field(default_factory=dict)
    loop_carrier_metadata_by_expr_key: dict[
        LoopCarrierExprKey,
        dict[LoopCarrierMetadataKey, LoopStateCarrierMetadata],
    ] = field(
        default_factory=dict
    )
    loop_carrier_families_by_expr_key: dict[
        LoopCarrierExprKey, tuple[object, int]
    ] = field(
        default_factory=dict,
        repr=False,
        metadata={"json_omit_always": True},
    )
    run_ref_origins_by_source_key: dict[
        tuple[str | None, str], object
    ] = field(
        default_factory=dict,
        repr=False,
        compare=False,
        metadata={
            "json_omit_always": True,
            "semantic_identity_omit": True,
        },
    )
    # id(let BindingIdentity) -> (that identity, provider-extern origins of its Agent value);
    # written and read only by `typecheck_agents`.
    agent_origins_by_binding: dict[int, tuple[object, frozenset[str]]] = field(
        default_factory=dict,
        repr=False,
        compare=False,
        metadata={"json_omit_always": True, "semantic_identity_omit": True},
    )
    # The rows `TypedExpr.expression_types` of the running `typecheck_expression`; None outside one.
    expression_types: list | None = field(
        default=None, repr=False, compare=False,
        metadata={"json_omit_always": True, "semantic_identity_omit": True},
    )
    run_ref_metadata_by_name: dict[str, RunRefSiteMetadata] = field(
        default_factory=dict
    )
    run_ref_metadata_by_expr_key: dict[
        RunRefExprKey,
        dict[RunRefTypeSignature, RunRefSiteMetadata],
    ] = field(default_factory=dict)
    parametric_specialization_requests: dict[
        str, PendingParametricProcedureSpecialization
    ] = field(default_factory=dict)
    # The specializations the calls of a serial map were renamed to, while the map's own loop is typed again
    # (`procedure_typecheck.retyping_serial_map`); empty elsewhere.
    retyped_specializations: frozenset[str] = field(
        default=frozenset(), compare=False,
        metadata={"json_omit_always": True, "semantic_identity_omit": True},
    )


@dataclass
class CompilerSession:
    """All mutable state for exactly one public compile attempt."""


    elaboration: ElaborationSessionState = field(
        default_factory=ElaborationSessionState
    )
    typecheck: TypecheckSessionState = field(default_factory=TypecheckSessionState)
