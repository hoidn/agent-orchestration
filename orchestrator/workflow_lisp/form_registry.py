"""Frontend-owned inventory of compiler-known Workflow Lisp heads."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from orchestrator.workflow.pure_expr import PURE_EXPR_OPERATOR_CATALOG


_LIST_TRAVERSAL_SPECIAL_FORM_NAMES = frozenset(
    {"list", "list/map", "list/map-effect", "path/join-under"}
)
_LIST_TRAVERSAL_AUTHORED_HEADS = (
    _LIST_TRAVERSAL_SPECIAL_FORM_NAMES
    | frozenset(
        name
        for name, spec in PURE_EXPR_OPERATOR_CATALOG.items()
        if spec.min_schema_version >= 2
    )
)


class FormKind(Enum):
    """Classification for compiler-known authored heads."""

    TOP_LEVEL_DEFINITION = "top_level_definition"
    CORE_SPECIAL = "core_special"
    CORE_EFFECT = "core_effect"
    STDLIB_EXTENSION = "stdlib_extension"
    TEMP_COMPILER_INTRINSIC = "temp_compiler_intrinsic"


@dataclass(frozen=True)
class FormSpec:
    """One compiler-known form with ownership and routing metadata."""

    name: str
    kind: FormKind
    owner_module: str
    introduced_in: str
    remove_by: str | None
    macro_bindable: bool
    admitted_top_level: bool
    elaboration_route: str | None
    feature_tags: frozenset[str]
    stdlib_owner_module: str | None
    compatibility_route: str | None
    rationale: str


def _spec(
    name: str,
    *,
    kind: FormKind,
    owner_module: str,
    introduced_in: str,
    remove_by: str | None,
    macro_bindable: bool,
    admitted_top_level: bool,
    elaboration_route: str | None,
    feature_tags: tuple[str, ...] = (),
    stdlib_owner_module: str | None = None,
    compatibility_route: str | None = None,
    rationale: str,
) -> FormSpec:
    return FormSpec(
        name=name,
        kind=kind,
        owner_module=owner_module,
        introduced_in=introduced_in,
        remove_by=remove_by,
        macro_bindable=macro_bindable,
        admitted_top_level=admitted_top_level,
        elaboration_route=elaboration_route,
        feature_tags=frozenset(feature_tags),
        stdlib_owner_module=stdlib_owner_module,
        compatibility_route=compatibility_route,
        rationale=rationale,
    )


_FORM_SPECS = (
    *(
        _spec(name, kind=FormKind.CORE_SPECIAL, owner_module="live",
              introduced_in="workflow_lisp_live", remove_by=None, macro_bindable=True,
              admitted_top_level=False, elaboration_route="live",
              rationale="Lexical callables retain precedence over live interaction syntax.")
        for name in ("with-lead", "expose")
    ),
    *(
        _spec(name, kind=FormKind.CORE_SPECIAL, owner_module="observer",
              introduced_in="workflow_lisp_observer", remove_by=None, macro_bindable=True,
              admitted_top_level=False, elaboration_route="observer",
              rationale="Lexical procedures retain precedence over the bounded observation syntax.")
        for name in ("with-observer", "parallel", "watch")
    ),
    _spec(
        "workflow-lisp",
        kind=FormKind.TOP_LEVEL_DEFINITION,
        owner_module="syntax",
        introduced_in="workflow_lisp_frontend_mvp",
        remove_by=None,
        macro_bindable=False,
        admitted_top_level=False,
        elaboration_route=None,
        rationale="Module header stays reserved and never elaborates as an expression.",
    ),
    _spec(
        "defenum",
        kind=FormKind.TOP_LEVEL_DEFINITION,
        owner_module="definitions",
        introduced_in="workflow_lisp_frontend_mvp",
        remove_by=None,
        macro_bindable=False,
        admitted_top_level=True,
        elaboration_route=None,
        rationale="Enum definitions are admitted only at top level.",
    ),
    _spec(
        "defpath",
        kind=FormKind.TOP_LEVEL_DEFINITION,
        owner_module="definitions",
        introduced_in="workflow_lisp_frontend_mvp",
        remove_by=None,
        macro_bindable=False,
        admitted_top_level=True,
        elaboration_route=None,
        rationale="Path definitions are admitted only at top level.",
    ),
    _spec(
        "defschema",
        kind=FormKind.TOP_LEVEL_DEFINITION,
        owner_module="definitions",
        introduced_in="workflow_lisp_frontend_mvp",
        remove_by=None,
        macro_bindable=False,
        admitted_top_level=True,
        elaboration_route=None,
        rationale="Schema definitions are admitted only at top level.",
    ),
    _spec(
        "defrecord",
        kind=FormKind.TOP_LEVEL_DEFINITION,
        owner_module="definitions",
        introduced_in="workflow_lisp_frontend_mvp",
        remove_by=None,
        macro_bindable=False,
        admitted_top_level=True,
        elaboration_route=None,
        rationale="Record definitions are admitted only at top level.",
    ),
    _spec(
        "defunion",
        kind=FormKind.TOP_LEVEL_DEFINITION,
        owner_module="definitions",
        introduced_in="workflow_lisp_frontend_mvp",
        remove_by=None,
        macro_bindable=False,
        admitted_top_level=True,
        elaboration_route=None,
        rationale="Union definitions are admitted only at top level.",
    ),
    _spec(
        "defworkflow",
        kind=FormKind.TOP_LEVEL_DEFINITION,
        owner_module="workflows",
        introduced_in="workflow_lisp_frontend_mvp",
        remove_by=None,
        macro_bindable=False,
        admitted_top_level=True,
        elaboration_route=None,
        rationale="Workflow definitions are admitted only at top level.",
    ),
    _spec(
        "defun",
        kind=FormKind.TOP_LEVEL_DEFINITION,
        owner_module="functions",
        introduced_in="workflow_lisp_frontend_refactor",
        remove_by=None,
        macro_bindable=False,
        admitted_top_level=True,
        elaboration_route=None,
        rationale="Helper functions remain top-level-only compiler definitions.",
    ),
    _spec(
        "defproc",
        kind=FormKind.TOP_LEVEL_DEFINITION,
        owner_module="procedures",
        introduced_in="workflow_lisp_frontend_refactor",
        remove_by=None,
        macro_bindable=False,
        admitted_top_level=True,
        elaboration_route=None,
        rationale="Procedure definitions remain top-level-only compiler definitions.",
    ),
    _spec(
        "defprompt",
        kind=FormKind.TOP_LEVEL_DEFINITION,
        owner_module="prompts",
        introduced_in="workflow_lisp_prompt_core",
        remove_by=None,
        macro_bindable=False,
        admitted_top_level=True,
        elaboration_route=None,
        rationale=(
            "Prompt declarations are target-2.20 compile-time definitions in "
            "their own namespace."
        ),
    ),
    _spec(
        "defmodule",
        kind=FormKind.TOP_LEVEL_DEFINITION,
        owner_module="modules",
        introduced_in="workflow_lisp_frontend_future_surface",
        remove_by=None,
        macro_bindable=False,
        admitted_top_level=False,
        elaboration_route=None,
        rationale="Module declarations stay reserved while the authored module surface is partial.",
    ),
    _spec(
        "import",
        kind=FormKind.TOP_LEVEL_DEFINITION,
        owner_module="modules",
        introduced_in="workflow_lisp_frontend_refactor",
        remove_by=None,
        macro_bindable=False,
        admitted_top_level=False,
        elaboration_route=None,
        rationale="Import forms remain compiler-owned top-level entries.",
    ),
    _spec(
        "export",
        kind=FormKind.TOP_LEVEL_DEFINITION,
        owner_module="modules",
        introduced_in="workflow_lisp_frontend_refactor",
        remove_by=None,
        macro_bindable=False,
        admitted_top_level=False,
        elaboration_route=None,
        rationale="Export forms remain compiler-owned top-level entries.",
    ),
    _spec(
        "defmacro",
        kind=FormKind.TOP_LEVEL_DEFINITION,
        owner_module="macros",
        introduced_in="workflow_lisp_frontend_refactor",
        remove_by=None,
        macro_bindable=False,
        admitted_top_level=False,
        elaboration_route=None,
        rationale="Macro definitions remain reserved compiler-owned top-level entries.",
    ),
    _spec(
        "record",
        kind=FormKind.CORE_SPECIAL,
        owner_module="expressions",
        introduced_in="workflow_lisp_frontend_mvp",
        remove_by=None,
        macro_bindable=False,
        admitted_top_level=False,
        elaboration_route="record",
        rationale="Record construction elaborates through the core expression elaborator.",
    ),
    *(
        _spec(
            operator_name,
            kind=FormKind.CORE_SPECIAL,
            owner_module="expressions",
            introduced_in="workflow_lisp_generic_core_expression_surface",
            remove_by=None,
            macro_bindable=False,
            admitted_top_level=False,
            elaboration_route="record_update" if operator_name == "record-update" else "pure_op",
            feature_tags=("pure_expression_core",),
            rationale=(
                "Closed pure operator heads elaborate through the shared pure-expression route."
            ),
        )
        for operator_name, operator_spec in PURE_EXPR_OPERATOR_CATALOG.items()
    ),
    _spec(
        "list",
        kind=FormKind.CORE_SPECIAL,
        owner_module="expressions",
        introduced_in="workflow_lisp_pure_list_traversal",
        remove_by=None,
        macro_bindable=False,
        admitted_top_level=False,
        elaboration_route="list",
        feature_tags=("pure_expression_core", "list_traversal"),
        rationale="Target-2.18 list construction elaborates as a typed pure value.",
    ),
    _spec(
        "list/map",
        kind=FormKind.CORE_SPECIAL,
        owner_module="expressions",
        introduced_in="workflow_lisp_pure_list_traversal",
        remove_by=None,
        macro_bindable=False,
        admitted_top_level=False,
        elaboration_route="list_map",
        feature_tags=("pure_expression_core", "list_traversal"),
        rationale="Target-2.18 pure mapping remains a lexical binder, not a function value.",
    ),
    _spec(
        "list/map-effect",
        kind=FormKind.CORE_EFFECT,
        owner_module="expressions",
        introduced_in="workflow_lisp_pure_list_traversal",
        remove_by=None,
        macro_bindable=False,
        admitted_top_level=False,
        elaboration_route="list_map_effect",
        feature_tags=("list_traversal",),
        rationale="Target-2.18 bounded effectful mapping remains a lexical binder, not a function value.",
    ),
    _spec(
        "path/join-under",
        kind=FormKind.CORE_SPECIAL,
        owner_module="expressions",
        introduced_in="workflow_lisp_pure_list_traversal",
        remove_by=None,
        macro_bindable=False,
        admitted_top_level=False,
        elaboration_route="path_join_under",
        feature_tags=("pure_expression_core", "list_traversal"),
        rationale="Target-2.18 rooted path construction selects one explicit load-bearing path family.",
    ),
    _spec(
        "loop-state",
        kind=FormKind.CORE_SPECIAL,
        owner_module="loop_state",
        introduced_in="workflow_lisp_frontend_parametric_loop_state",
        remove_by=None,
        macro_bindable=False,
        admitted_top_level=False,
        elaboration_route="loop_state",
        rationale="Loop-frame carrier authoring elaborates through the dedicated loop-state route.",
    ),
    _spec(
        "variant",
        kind=FormKind.CORE_SPECIAL,
        owner_module="expressions",
        introduced_in="workflow_lisp_frontend_refactor",
        remove_by=None,
        macro_bindable=True,
        admitted_top_level=False,
        elaboration_route="variant",
        rationale="Variant construction remains macro-bindable while elaborating through the core expression path.",
    ),
    _spec(
        "let*",
        kind=FormKind.CORE_SPECIAL,
        owner_module="expressions",
        introduced_in="workflow_lisp_frontend_mvp",
        remove_by=None,
        macro_bindable=False,
        admitted_top_level=False,
        elaboration_route="let_star",
        rationale="Sequential lexical bindings elaborate through the core expression path.",
    ),
    _spec(
        "if",
        kind=FormKind.CORE_SPECIAL,
        owner_module="expressions",
        introduced_in="workflow_lisp_frontend_refactor",
        remove_by=None,
        macro_bindable=True,
        admitted_top_level=False,
        elaboration_route="if",
        rationale="Conditionals remain macro-bindable while elaborating through the core expression path.",
    ),
    _spec(
        "cond",
        kind=FormKind.CORE_SPECIAL,
        owner_module="expressions",
        introduced_in="workflow_lisp_strict_boolean_control_flow",
        remove_by=None,
        macro_bindable=False,
        admitted_top_level=False,
        elaboration_route="cond",
        rationale="Target-2.26 cond is a reserved frontend form erased into nested if before WCC.",
    ),
    _spec(
        "match",
        kind=FormKind.CORE_SPECIAL,
        owner_module="expressions",
        introduced_in="workflow_lisp_frontend_mvp",
        remove_by=None,
        macro_bindable=False,
        admitted_top_level=False,
        elaboration_route="match",
        rationale="Variant-proof matching elaborates through the core expression path.",
    ),
    _spec(
        "loop/recur",
        kind=FormKind.CORE_SPECIAL,
        owner_module="expressions",
        introduced_in="workflow_lisp_frontend_refactor",
        remove_by=None,
        macro_bindable=True,
        admitted_top_level=False,
        elaboration_route="loop_recur",
        rationale="Loop/recur stays macro-bindable while elaborating through the guarded expression path.",
    ),
    _spec(
        "fn",
        kind=FormKind.CORE_SPECIAL,
        owner_module="expressions",
        introduced_in="workflow_lisp_frontend_refactor",
        remove_by=None,
        macro_bindable=True,
        admitted_top_level=False,
        elaboration_route="loop_fn_guard",
        rationale="Loop body functions stay macro-bindable but preserve the loop-only guard.",
    ),
    _spec(
        "continue",
        kind=FormKind.CORE_SPECIAL,
        owner_module="expressions",
        introduced_in="workflow_lisp_frontend_refactor",
        remove_by=None,
        macro_bindable=True,
        admitted_top_level=False,
        elaboration_route="continue_guard",
        rationale="Loop continue stays macro-bindable but preserves the loop-only guard.",
    ),
    _spec(
        "done",
        kind=FormKind.CORE_SPECIAL,
        owner_module="expressions",
        introduced_in="workflow_lisp_frontend_refactor",
        remove_by=None,
        macro_bindable=True,
        admitted_top_level=False,
        elaboration_route="done_guard",
        rationale="Loop termination stays macro-bindable but preserves the loop-only guard.",
    ),
    _spec(
        "call",
        kind=FormKind.CORE_SPECIAL,
        owner_module="expressions",
        introduced_in="workflow_lisp_frontend_mvp",
        remove_by=None,
        macro_bindable=False,
        admitted_top_level=False,
        elaboration_route="call",
        rationale="Workflow calls elaborate through the core expression path.",
    ),
    _spec(
        "workflow-ref",
        kind=FormKind.CORE_SPECIAL,
        owner_module="expressions",
        introduced_in="workflow_lisp_frontend_refactor",
        remove_by=None,
        macro_bindable=True,
        admitted_top_level=False,
        elaboration_route="workflow_ref",
        rationale="Workflow refs stay macro-bindable while elaborating through the core expression path.",
    ),
    _spec(
        "proc-ref",
        kind=FormKind.CORE_SPECIAL,
        owner_module="expressions",
        introduced_in="workflow_lisp_proc_refs_partial_application",
        remove_by=None,
        macro_bindable=True,
        admitted_top_level=False,
        elaboration_route="proc_ref",
        rationale="Proc refs stay macro-bindable while elaborating through the core expression path.",
    ),
    _spec(
        "bind-proc",
        kind=FormKind.CORE_SPECIAL,
        owner_module="expressions",
        introduced_in="workflow_lisp_proc_refs_partial_application",
        remove_by=None,
        macro_bindable=True,
        admitted_top_level=False,
        elaboration_route="bind_proc",
        rationale="Partial application stays macro-bindable while elaborating through the core expression path.",
    ),
    _spec(
        "let-proc",
        kind=FormKind.CORE_SPECIAL,
        owner_module="expressions",
        introduced_in="workflow_lisp_let_proc_local_proc_refs",
        remove_by=None,
        macro_bindable=True,
        admitted_top_level=False,
        elaboration_route="let_proc_guard",
        rationale="Local ProcRef bindings stay macro-bindable while preserving the V1 nesting guard.",
    ),
    _spec(
        "provider-result",
        kind=FormKind.CORE_EFFECT,
        owner_module="expressions",
        introduced_in="workflow_lisp_frontend_mvp",
        remove_by=None,
        macro_bindable=False,
        admitted_top_level=False,
        elaboration_route="provider_result",
        rationale="Provider effects elaborate through a fixed compiler path.",
    ),
    _spec(
        "agent",
        kind=FormKind.CORE_EFFECT,
        owner_module="expressions",
        introduced_in="workflow_lisp_agent_sessions",
        remove_by=None,
        macro_bindable=False,
        admitted_top_level=False,
        elaboration_route="agent",
        feature_tags=("agent_sessions",),
        rationale="Run-local agent allocation elaborates through one fixed compiler path.",
    ),
    _spec(
        "with-live-providers",
        kind=FormKind.CORE_EFFECT,
        owner_module="expressions",
        introduced_in="workflow_lisp_provider_live_binding",
        remove_by=None,
        macro_bindable=False,
        admitted_top_level=False,
        elaboration_route="with_live_providers",
        feature_tags=("provider_supervision",),
        rationale="Bounded live-provider supervision elaborates through one fixed compiler path.",
    ),
    _spec(
        "with-live-provider-peers",
        kind=FormKind.CORE_EFFECT,
        owner_module="expressions",
        introduced_in="workflow_lisp_provider_peer_messaging",
        remove_by=None,
        macro_bindable=False,
        admitted_top_level=False,
        elaboration_route="with_live_provider_peers",
        feature_tags=("provider_peer_messaging",),
        rationale="Static provider peer groups elaborate through one fixed compiler path.",
    ),
    _spec(
        "provider-bundle-path",
        kind=FormKind.CORE_SPECIAL,
        owner_module="expressions",
        introduced_in="workflow_lisp_post_foundation_typed_projection",
        remove_by=None,
        macro_bindable=False,
        admitted_top_level=False,
        elaboration_route="provider_bundle_path",
        rationale="Provider bundle-path projection stays a narrow compiler-owned expression surface.",
    ),
    _spec(
        "command-result",
        kind=FormKind.CORE_EFFECT,
        owner_module="expressions",
        introduced_in="workflow_lisp_frontend_mvp",
        remove_by=None,
        macro_bindable=False,
        admitted_top_level=False,
        elaboration_route="command_result",
        rationale="Command effects elaborate through a fixed compiler path.",
    ),
    _spec(
        "request-input",
        kind=FormKind.CORE_EFFECT,
        owner_module="expressions",
        introduced_in="workflow_lisp_human_input",
        remove_by=None,
        macro_bindable=False,
        admitted_top_level=False,
        elaboration_route="request_input",
        rationale="Host input elaborates through one fixed compiler path.",
    ),
    _spec(
        "run-ref",
        kind=FormKind.CORE_EFFECT,
        owner_module="expressions",
        introduced_in="workflow_lisp_trial_runs_e1",
        remove_by=None,
        macro_bindable=False,
        admitted_top_level=False,
        elaboration_route="run_ref",
        feature_tags=("workspace_pinned_child_run",),
        rationale="Pinned child-run effects elaborate through one closed compiler path.",
    ),
    _spec(
        "review-revise-loop",
        kind=FormKind.STDLIB_EXTENSION,
        owner_module="stdlib_modules/std/phase.orc",
        introduced_in="workflow_lisp_review_revise_stdlib_parametric_integration",
        remove_by=None,
        macro_bindable=True,
        admitted_top_level=False,
        elaboration_route=None,
        feature_tags=("review_loop_public_surface",),
        rationale="The public stdlib review loop stays macro-bindable and must reach the compiler via imported stdlib expansion.",
    ),
    _spec(
        "__when-ready__",
        kind=FormKind.TEMP_COMPILER_INTRINSIC,
        owner_module="stdlib_modules/std/timing.orc",
        introduced_in="workflow_lisp_timing",
        remove_by=None,
        macro_bindable=False,
        admitted_top_level=False,
        elaboration_route="when_ready",
        rationale="Only the packaged timing macro can introduce a guarded body.",
    ),
    _spec(
        "__with-phase__",
        kind=FormKind.TEMP_COMPILER_INTRINSIC,
        owner_module="stdlib_modules/std/phase.orc",
        introduced_in="workflow_lisp_frontend_mvp",
        remove_by="ordinary stdlib/runtime phase composition",
        macro_bindable=False,
        admitted_top_level=False,
        elaboration_route="with_phase",
        rationale="Imported std/phase macros currently lower through one private compiler-owned phase wrapper.",
    ),
    _spec(
        "phase-target",
        kind=FormKind.TEMP_COMPILER_INTRINSIC,
        owner_module="expressions",
        introduced_in="workflow_lisp_frontend_mvp",
        remove_by="ordinary stdlib/runtime phase composition",
        macro_bindable=False,
        admitted_top_level=False,
        elaboration_route="phase_target",
        rationale="Phase target lookup remains a temporary compiler intrinsic pending broader composition work.",
    ),
    _spec(
        "__generated-relpath-seed__",
        kind=FormKind.TEMP_COMPILER_INTRINSIC,
        owner_module="expressions",
        introduced_in="workflow_lisp_review_revise_stdlib_parametric_integration",
        remove_by="ordinary imported stdlib seed ownership",
        macro_bindable=False,
        admitted_top_level=False,
        elaboration_route="generated_relpath_seed",
        rationale="Compiler-private relpath seeds remain hidden while ordinary stdlib code still needs typed placeholder paths.",
    ),
)


def _requires_elaboration_route(spec: FormSpec) -> bool:
    if spec.kind in {FormKind.TOP_LEVEL_DEFINITION, FormKind.STDLIB_EXTENSION}:
        return False
    if "nested_producer_only" in spec.feature_tags:
        return False
    return True


def _validate_form_specs(specs: tuple[FormSpec, ...]) -> None:
    seen: set[str] = set()
    for spec in specs:
        if spec.name in seen:
            raise ValueError(f"duplicate form registry entry for `{spec.name}`")
        seen.add(spec.name)
        if spec.admitted_top_level and spec.kind is not FormKind.TOP_LEVEL_DEFINITION:
            raise ValueError(
                f"non-definition form `{spec.name}` cannot be admitted at top level"
            )
        if _requires_elaboration_route(spec) and not spec.elaboration_route:
            raise ValueError(f"form `{spec.name}` requires an elaboration route")
    review_loop = next(spec for spec in specs if spec.name == "review-revise-loop")
    if not review_loop.macro_bindable:
        raise ValueError("`review-revise-loop` must remain macro-bindable")


def _build_registry(specs: tuple[FormSpec, ...]) -> dict[str, FormSpec]:
    _validate_form_specs(specs)
    return {spec.name: spec for spec in specs}


_FORM_REGISTRY = _build_registry(_FORM_SPECS)
_RESERVED_MACRO_NAMES = frozenset(
    spec.name for spec in _FORM_REGISTRY.values() if not spec.macro_bindable
)
_ADMITTED_TOP_LEVEL_HEADS = frozenset(
    spec.name for spec in _FORM_REGISTRY.values() if spec.admitted_top_level
)


@dataclass(frozen=True)
class FormText:
    """What editor hover shows for one public registered head; tooling only, read by no compile step.

    `keywords` are those written in the form's own list or in a sub-list headed by a keyword or a list
    (`(:fills ...)`); `nested_keywords` are those written in a sub-list headed by a name the author
    chose (a prompt slot `(topic :text)`, a parameter `(x Int :default 1)`, `(result T :description ...)`).
    Each keyword maps to one line: what its value is, and its default when it has one.
    """

    syntax: str
    summary: str
    keywords: dict[str, str] = field(default_factory=dict)
    nested_keywords: dict[str, str] = field(default_factory=dict)


_RESULT_GUIDANCE = {
    ":description": "Inside `(result TYPE ...)` after `->`: a non-empty string describing the result.",
    ":format-hint": "Inside `(result TYPE ...)` after `->`: a non-empty string describing the result's format.",
    ":example": "Inside `(result TYPE ...)` after `->`: an effect-free constant of the result type.",
}
_FIELD_GUIDANCE = {
    ":description": "After a field's type: a non-empty string describing the field.",
    ":format-hint": "After a field's type: a non-empty string describing the field's expected format.",
    ":example": "After a field's type: an effect-free constant of the field's type.",
}
_INCLUDE = "`(:include SCHEMA)` copies that schema's fields in here; a field name that appears twice is refused."
_NUMERIC = "all Int or all Float, with the same type as the operands"
_ORDERING = "both Int or both Float; the result is Bool"

# Hover text of each public registered head (language-server plan 2026-11-30, H4). Meanings come from the
# frontend specification, drafting guide and library reference; syntax and keywords from each form's parser.
FORM_TEXT: dict[str, FormText] = {
    "with-observer": FormText(
        '(with-observer (AGENT :every "5m" :max N) PROMPT SOURCE)',
        "Observes direct sequential Codex or Pi calls and commands with a continuing Codex or Pi agent and returns value and reviews.",
        nested_keywords={":every": "Positive literal duration (ms, s, m or h).",
                         ":max": "Positive literal visit cap, including completion."},
    ),
    "parallel": FormText(
        '(parallel ((NAME [:workspace PATH] BODY) ...) JOIN)',
        "Evaluates named branches and binds their results for a pure join. Also admits a source and watch branch.",
        nested_keywords={":workspace": "Pure String or path evaluated in the enclosing environment."},
    ),
    "with-lead": FormText(
        '(with-lead AGENT BODY)',
        "Routes questions to the lexically bound Agent while evaluating BODY.",
    ),
    "expose": FormText(
        '(expose CALL)',
        "Grants the nearest enclosing lead steering authority over this direct call in a named branch.",
    ),
    "watch": FormText(
        '(watch (CTX WORK) :every "5m" :max N (AGENT PROMPT :context CTX))',
        "The observer branch of parallel; CTX is lexical evidence, not a portable value.",
        {":every": "Positive literal duration.", ":max": "Visit cap including completion."},
        {":context": "The lexical CTX of this watch."},
    ),
    # module structure and definitions
    "workflow-lisp": FormText(
        '(workflow-lisp (:language "0.1") (:target-dsl STRING) [(defmodule NAME)] [(import ...) ...] [(export ...)] FORM ...)',
        "The single top-level form of an `.orc` file: two header clauses, then the module directives, then the definitions.",
        {":language": 'Required string, the language version; `"0.1"` is the accepted value.',
         ":target-dsl": "Required string, the target DSL version; a target the compiler does not support is refused."},
    ),
    "defmodule": FormText(
        "(defmodule NAME)",
        "Names the module; `a/b` must match the file `a/b.orc` under a source root, and the form comes before imports, exports and definitions.",
    ),
    "import": FormText(
        "(import MODULE [:as ALIAS] [:only (NAME ...)])",
        "Makes another module's exported names visible as `ALIAS.name`, and with `:only` also by their bare names.",
        {":as": "The alias for qualified references `ALIAS.name`; defaults to the last segment of the module name.",
         ":only": "A list of exported names to bring in unqualified; a name the module does not export is refused."},
    ),
    "export": FormText(
        "(export NAME ...)",
        "Names the definitions that importing modules may see; it comes after imports and before definitions.",
    ),
    "defenum": FormText(
        "(defenum NAME VALUE ...)",
        "Defines an enum type whose values are the listed symbols, at least one.",
    ),
    "defpath": FormText(
        "(defpath NAME :kind relpath :under STRING :must-exist BOOL)",
        "Defines a path type: a relative path that must lie under a fixed root directory, and may be required to exist.",
        {":kind": "Required path kind; must be `relpath`.",
         ":under": "Required string naming the root directory the path must lie under.",
         ":must-exist": "Required boolean; `true` requires the path to exist."},
    ),
    "defschema": FormText(
        "(defschema NAME (FIELD TYPE [:description STRING] [:format-hint STRING] [:example EXPR]) ... [(:include SCHEMA) ...])",
        "Defines a reusable group of fields that records, union variants and other schemas copy in with `(:include NAME)`.",
        {":include": _INCLUDE},
        _FIELD_GUIDANCE,
    ),
    "defrecord": FormText(
        "(defrecord NAME (FIELD TYPE [:description STRING] [:format-hint STRING] [:example EXPR]) ... [(:include SCHEMA) ...])",
        "Defines a record type, a fixed set of named and typed fields, whose values are built with `(record NAME :FIELD VALUE ...)`.",
        {":include": _INCLUDE},
        _FIELD_GUIDANCE,
    ),
    "defunion": FormText(
        "(defunion NAME [:forall (TYPEPARAM ...)] (VARIANT (FIELD TYPE) ... [(:include SCHEMA) ...]) ...)",
        "Defines a tagged union type whose variants carry their own fields; values are built with `variant` and read with `match`.",
        {":forall": "A list of type-parameter names that makes the union generic, written `NAME[T ...]`."},
        {":include": "Inside a variant, `(:include SCHEMA)` copies that schema's fields into the variant."},
    ),
    "defworkflow": FormText(
        "(defworkflow NAME ((PARAM TYPE [:default LITERAL]) ...) -> RETURN [(:publish ((VARIANT :as ROLE [:renderer ID]) ...))] BODY)",
        "Defines a workflow: a durable public boundary that can be run, resumed and called, with typed inputs, a typed result and one body expression.",
        {":publish": "Publication rows for the entry workflow: which variants of its union result are published, and under which role."},
        {":default": "A literal used when the caller leaves this input out: a string, integer, float, boolean or enum member of TYPE.",
         ":as": "In a `:publish` row, the publication role the variant is published under.",
         ":renderer": "In a `:publish` row, a renderer id that replaces the role's default renderer.",
         **_RESULT_GUIDANCE},
    ),
    "defun": FormText(
        "(defun NAME ((PARAM TYPE) ...) -> RETURN BODY)",
        "Defines a pure helper function with one body expression; it may not read or write files, call providers or workflows, or run commands.",
        {},
        _RESULT_GUIDANCE,
    ),
    "defproc": FormText(
        "(defproc NAME [:forall (TYPEPARAM ...)] ((PARAM TYPE) ...) [:where ((TYPEPARAM CONSTRAINT ...) ...)] -> RETURN [:effects (EFFECT ...)] BODY)",
        "Defines a reusable procedure that is inlined into each caller; use it for reuse inside a program rather than a workflow.",
        {":forall": "A list of type-parameter names that makes the procedure generic; it is specialized at each call.",
         ":where": "A list of structural constraints on the `:forall` parameters, such as `(T is-record)` or `(T has-field f Type)`.",
         ":effects": "An upper bound on the procedure's effects; `()` requires it to stay effect-free; when omitted, the effects are inferred."},
        _RESULT_GUIDANCE,
    ),
    "defprompt": FormText(
        "(defprompt NAME (:fills (SLOT :KIND [TYPE]) ...) [-> RETURN] TEMPLATE)",
        "Declares a typed prompt whose `{slot}` placeholders are filled when it is applied as `(NAME :SLOT VALUE ...)`, for example in `provider-result`. An ordinary call without `->` returns the final text as `String` on supported bindings. Declare `-> String` for a checked string or `-> Value` for checked JSON.",
        {":fills": "Required list of the prompt's slots, in declaration order."},
        {":doc": "Slot kind: the fill is a relative path to a document that must exist; it is given as a document, not written into the template.",
         ":text": "Slot kind: the fill is a `String` written into the template verbatim; it takes no type.",
         ":value": "Slot kind: the fill is written into the template as canonical JSON.",
         ":path": "Slot kind: the fill is a path value, written as one path line.",
         ":out": "After `:path`, marks an output. Requires a checked result declaration and one UTF-8 file at the supplied path.",
         **_RESULT_GUIDANCE},
    ),
    "defmacro": FormText(
        "(defmacro NAME (PARAM ... [&rest NAME | &body NAME]) TEMPLATE)",
        "Defines a compile-time template: before type checking, each call `(NAME ARG ...)` is replaced by TEMPLATE with the arguments put in place of the parameters.",
    ),
    # values and binding
    "record": FormText(
        "(record TYPE :FIELD VALUE ...)",
        "Builds a value of the record type TYPE, giving each declared field once with a value of that field's type.",
    ),
    "record-update": FormText(
        "(record-update RECORD :FIELD VALUE ...)",
        "A copy of RECORD with the named fields replaced; each field must exist and appear once, and each VALUE must have that field's type.",
    ),
    "variant": FormText(
        "(variant UNION VARIANT :FIELD VALUE ...)",
        "Builds the named variant of the union UNION from its field values; the value has the union's type, and its fields are read after `match`.",
    ),
    "list": FormText(
        "(list [:of TYPE] ITEM ...)",
        "Builds a `List[T]` from its elements in the order written; every element has the first element's type, and an empty `(list)` needs `:of` or a place whose type is stated.",
        {":of": "The element type, written first; without it the type is the first element's (an empty list takes the place's stated type)."},
    ),
    "let*": FormText(
        "(let* ((NAME EXPR) ...) BODY)",
        "Binds each name in order, each value seeing the names bound before it, then evaluates BODY with all of them in scope.",
    ),
    "let-proc": FormText(
        "(let-proc ((NAME ((PARAM TYPE) ...) [-> TYPE] [:captures (NAME ...)] BODY) ...) EXPR)",
        "Defines procedures local to one expression, which EXPR calls by name or passes as `(proc-ref NAME)`; a local without `-> TYPE` can only be passed with `proc-ref`, and its body reads the names in scope where the `let-proc` stands.",
        {},
        {":captures": "Optional list of the outer names the local's body reads; when given, it must name every one of them."},
    ),
    # control
    "if": FormText(
        "(if CONDITION THEN ELSE)",
        "Evaluates CONDITION, which must be exactly `Bool`, then only the selected branch; both branches have one type, the type of the `if`.",
    ),
    "cond": FormText(
        "(cond (CONDITION RESULT) ... [(else RESULT)])",
        "Gives the result of the first clause whose `Bool` condition is true, testing clauses in order; a final `(else RESULT)` is required unless the clauses are provably exhaustive.",
    ),
    "match": FormText(
        "(match SUBJECT ((VARIANT NAME) BODY) ...)",
        "Branches on a union value's variant with exactly one arm per variant; inside an arm, NAME is that variant's payload, whose fields are read on it.",
    ),
    "loop/recur": FormText(
        "(loop/recur ((NAME INIT)) :max N [:on-exhausted EXPR] BODY)",
        "Runs BODY with the state bound to NAME at most `:max` times, each iteration ending in `(continue NEW-STATE)` or `(done RESULT)`; `(loop/recur :max N :state INIT [:on-exhausted EXPR] (fn (NAME) BODY))` is the same loop.",
        {":max": "Required: the most iterations, an `Int` expression.",
         ":state": "The initial state, required in the `fn` form and refused in the binder form.",
         ":on-exhausted": "The loop's value when it reaches `:max` without `done`, with NAME holding the last state; without it, reaching `:max` fails the run."},
    ),
    "fn": FormText(
        "(fn (STATE) BODY)",
        "The loop body in the `fn` form of `loop/recur`, binding the current state to STATE; it is refused anywhere else.",
    ),
    "continue": FormText(
        "(continue STATE)",
        "Ends the current `loop/recur` iteration and starts the next with STATE as the new state; it stands in tail position of the loop body.",
    ),
    "done": FormText(
        "(done RESULT)",
        "Ends the `loop/recur` loop with RESULT as its value; it stands in tail position of the loop body.",
    ),
    "loop-state": FormText(
        "(loop-state (FIELD TYPE VALUE) ...)",
        "Builds a typed loop-state record, read as `state.FIELD`; `(loop-state :like STATE :FIELD VALUE ...)` copies one with some fields replaced.",
        {":like": "The loop-state record to copy, written first; the field/value pairs after it replace its named fields."},
    ),
    "list/map": FormText(
        "(list/map ((NAME LIST)) BODY)",
        "The list of BODY's values, one per element of LIST in order, with NAME bound to the element; BODY must be pure and NAME a new name.",
    ),
    "list/map-effect": FormText(
        "(list/map-effect ((NAME LIST)) :max N [:parallel K :workspace DIR] BODY)",
        "Evaluates BODY, which may have effects, once per element of LIST with NAME bound to the element, and gives the results in the source's order; a list longer than `:max` fails the run.",
        {":max": "Required: the most elements; with `:parallel` a positive integer literal, otherwise also an `Int` expression.",
         ":parallel": "How many elements run at a time, a positive integer literal; it requires `:workspace`.",
         ":workspace": "Only with `:parallel`, where it is required: a pure `String` or path expression, which may read NAME, naming an existing directory different for each element."},
    ),
    # calls and references
    "call": FormText(
        "(call WORKFLOW :INPUT VALUE ...)",
        "Calls a workflow, or a `WorkflowRef` parameter, with named inputs, binding every input that has no default; the call has the workflow's return type.",
    ),
    "workflow-ref": FormText(
        "(workflow-ref WORKFLOW)",
        "A compile-time reference to a `defworkflow`, passed to a `WorkflowRef[...]` parameter of a `defproc` whose type the workflow's signature must match.",
    ),
    "proc-ref": FormText(
        "(proc-ref PROC)",
        "A compile-time reference to a `defproc` or a `let-proc` local, passed to a `ProcRef` parameter, bound with `let*`, specialized with `bind-proc` or called; on its own it runs nothing.",
    ),
    "bind-proc": FormText(
        "(bind-proc PROCREF :PARAM VALUE ...)",
        "Fixes some parameters of a procedure reference by name and gives a reference taking the rest, in declared order; each bound value is evaluated once, where the `bind-proc` is.",
    ),
    # effects
    "provider-result": FormText(
        "(provider-result PROVIDER :prompt PROMPT [:model STRING] [:effort STRING] [:timeout-sec INT] [:delivery MODE] ...)",
        "Runs one provider call, or one turn of an `agent`, and returns final text or a checked value. PROVIDER is a provider extern, a `Provider` parameter or an `Agent`. A provider or agent can also be called as `(CALLABLE PROMPT)`; a string literal requests final text on supported bindings.",
        {":prompt": "Required: a `defprompt` application `(NAME :SLOT VALUE ...)`, a `Prompt[T]` parameter, or a prompt extern (which also needs `:inputs` and `:returns`).",
         ":inputs": "List of values rendered into a prompt extern; refused with a `defprompt` application.",
         ":returns": "Required checked result type for a prompt extern. A `defprompt` application already determines delivery and refuses this option.",
         ":model": "Model name, a `String`; omitted means the provider's default; refused on an agent turn.",
         ":effort": "Reasoning effort, a `String`; omitted means the provider's default; refused on an agent turn.",
         ":timeout-sec": "Deadline in seconds, a positive `Int`; omitted means no deadline.",
         ":fork-session": "Id of an existing Claude Code or Codex session to fork the call from, which is left unchanged; not with `:continue-session`; refused on an agent turn.",
         ":continue-session": "Id of an `agy` conversation to append this call to; not with `:fork-session`; refused on an agent turn.",
         ":delivery": "Defaults to `:composed`. Only checked provider calls can use `:phased` (needs a `defprompt` and `:timeout-sec`) or `:two-turn`. Agent turns use `:composed`.",
         ":composed": "Value of `:delivery`: ordinary one-turn delivery.",
         ":phased": "For checked provider results, sends the task and then the contract in an interactive client.",
         ":two-turn": "For checked provider results, sends the contract in a second turn of the same session.",
         ":materialization-attempts": "Integer literal 1 to 3, the total result submissions allowed; only with `:delivery :phased`, so not on an agent turn; default 2.",
         ":prompt-dependencies": "`(:required (PATH ...) :optional (PATH ...) :position prepend|append :instruction TEXT)`: files whose contents enter the prompt; refused with a `defprompt` application.",
         ":required": "Inside `:prompt-dependencies`: relpath values whose files must exist and are included.",
         ":optional": "Inside `:prompt-dependencies`: relpath values whose files are included when they exist.",
         ":position": "Inside `:prompt-dependencies`: `prepend` (the default) or `append` the files block.",
         ":instruction": "Inside `:prompt-dependencies`: a literal string introducing the files; omitted uses the default.",
         ":session-artifact": "Accepted by the parser and refused by the build (`closed_program_gap`).",
         ":context": "A `Context` value; refused by the build (`closed_program_gap`).",
         ":capture-context": "Accepted by the parser (its value is `:portable`) and refused by the build (`closed_program_gap`).",
         ":portable": "The only value of `:capture-context`, which the build refuses."},
    ),
    "agent": FormText(
        "(agent PROVIDER [:model STRING] [:effort STRING])",
        "Allocates one run-local agent session on a provider without starting it; each `provider-result` on the agent is a turn of the same conversation.",
        {":model": "Model name, a `String`, fixed for every turn; omitted means the provider's default.",
         ":effort": "Reasoning effort, a `String`, fixed for every turn; omitted means the provider's default."},
    ),
    "with-live-providers": FormText(
        "(with-live-providers ((NAME EXPR) (NAME EXPR :observes PEER)) BODY)",
        "Live supervision of exactly two provider bindings, one observing the other and returning `ProviderSteeringDirective`; the parser accepts it and the build refuses it (`closed_program_gap`).",
        {},
        {":observes": "The sibling binding this one observes; exactly one binding carries it."},
    ),
    "with-live-provider-peers": FormText(
        "(with-live-provider-peers ((NAME EXPR) (NAME EXPR) ...) BODY)",
        "A group of 2 to 8 provider peers; the parser accepts it and the build refuses it (`closed_program_gap`).",
    ),
    "provider-bundle-path": FormText(
        "(provider-bundle-path RESULT :as PATH-TYPE)",
        "Returns the committed bundle path for a checked `provider-result` binding as PATH-TYPE. A final text reply has no bundle.",
        {":as": 'Required: a relpath type declared with `:under ".orchestrate/runs"`.'},
    ),
    "command-result": FormText(
        "(command-result NAME [:argv (ARG ...)] [:adapter ADAPTER] [:inputs ((FIELD EXPR) ...)] :returns TYPE)",
        "Runs the command bound to NAME in `commands.json` and returns its validated typed result.",
        {":returns": "Required: the result type, which must be transportable.",
         ":argv": "A non-empty list that starts with the binding's own command; omitted means that command; not with `:adapter`.",
         ":adapter": "A certified adapter's name; requires `:inputs`; not with `:argv`.",
         ":inputs": "`((FIELD EXPR) ...)`: the adapter's inputs, or without `:adapter` the input document sent to the command (`()` sends `{}`)."},
    ),
    "request-input": FormText(
        "(request-input QUESTION [:returns TYPE] [:timeout-sec INT] [:show (PATH ...)])",
        "Asks the host a typed question (QUESTION a `String` or a `defprompt` application; needs `(import std/host :only (HostReply))`): the run stops suspended, and `resume` after `orchestrator input answer` or `input cancel` gives a `HostReply[T]`.",
        {":returns": "The answer type (`String`, an enum or a closed union); optional when QUESTION is a `defprompt` that declares its result.",
         ":timeout-sec": "Deadline in seconds, a positive `Int`; omitted means no deadline.",
         ":show": "List of relpaths to readable files shown to the host as evidence."},
    ),
    "run-ref": FormText(
        '(run-ref :source (:repo URL :commit COMMIT) :program (:path "FILE.orc" :entry NAME | :workflow NAME) :inputs (:NAME EXPR ...) [:returns TYPE] :policy (...))',
        "Runs a workflow from a pinned Git commit as a child run: with `:path` it gives a record of `value` (the child's result), `workspace_delta` and `accounting`; with `:workflow` a union `COMPLETED (result)` or `FAILED (code, detail, accounting)`.",
        {":source": "Required: `(:repo URL :commit COMMIT)`.",
         ":repo": "Literal repository locator: an absolute path, `file://`, `https://` or `ssh://`.",
         ":commit": "A 40-character lowercase commit id: a literal with `:path`, a `String` expression allowed with `:workflow`.",
         ":program": '`(:path "FILE.orc" :entry NAME)` or `(:workflow NAME)`; required.',
         ":path": "A relative `.orc` file in the pinned checkout, compiled as the child.",
         ":entry": "The workflow in the `:path` file to run.",
         ":workflow": "A workflow of this program, run as a confined child.",
         ":bundle": "Accepted by the parser and refused by the build (`closed_program_gap`).",
         ":inputs": "Required: `(:NAME EXPR ...)`, one value per child input.",
         ":returns": "With `:path` only: the type of the result's `value` field; default `Value`.",
         ":policy": "Required: with `:path`, `(:environment :deterministic-effect-free :setup (...))`; with `:workflow`, `(:environment :confined :image ... :network ... :limits (...))`.",
         ":environment": "`:deterministic-effect-free` with `:path`, `:confined` with `:workflow`.",
         ":deterministic-effect-free": "Environment of a `:path` child: it may have no effects.",
         ":confined": "Environment of a `:workflow` child: it runs in a confined clone.",
         ":setup": '`((:argv ("..." ...) [:env (:NAME "...")]) ...)`: literal commands run in the clone; `()` for none.',
         ":argv": "Inside `:setup`: a non-empty list of literal strings.",
         ":env": 'Inside `:setup`: literal `:NAME "value"` pairs.',
         ":image": "With `:workflow`: a literal OCI image `REPOSITORY@sha256:DIGEST`.",
         ":network": "With `:workflow`: `:none` or `:model-only`.",
         ":none": "Value of `:network`: no network.",
         ":model-only": "Value of `:network`: model access only.",
         ":limits": "With `:workflow`: `(:wall-seconds N :memory-mib N :cpus N :pids N :workspace-mib N :output-mib N)`, all positive integer literals, all required.",
         ":wall-seconds": "Wall-clock limit in seconds.",
         ":memory-mib": "Memory limit in MiB; at least `:workspace-mib` plus 960.",
         ":cpus": "CPU limit.",
         ":pids": "Process-count limit.",
         ":workspace-mib": "Workspace size limit in MiB.",
         ":output-mib": "Output size limit in MiB."},
    ),
    "review-revise-loop": FormText(
        "(review-revise-loop NAME :ctx CTX :completed COMPLETED :inputs INPUTS :review REVIEW :fix FIX :max INT)",
        "The `std/phase` loop that calls REVIEW and, on `REVISE`, FIX and reviews again, ending `APPROVED`, `BLOCKED` or `EXHAUSTED`; its arguments are read by position, so write them in this order.",
        {":ctx": "The context record.",
         ":completed": "The completed-work record, reviewed and replaced by each fix.",
         ":inputs": "The inputs record, passed to review and fix.",
         ":review": "`ProcRef[(CompletedT InputsT) -> ReviewDecision]`.",
         ":fix": "`ProcRef[(CompletedT InputsT ReviewFindings) -> CompletedT]`.",
         ":max": "The most iterations, an `Int`; reaching it gives `EXHAUSTED`."},
    ),
    "phase-target": FormText(
        "(phase-target TARGET)",
        "Inside `with-phase`, the typed relpath of one phase output: `execution-report`, `progress-report`, `checks-report`, `review-report` or `last-review-report`.",
    ),
    "path/join-under": FormText(
        "(path/join-under PATH-TYPE CHILD)",
        "A value of the named path type: its root joined with the `String` CHILD, which must be relative, non-empty and free of `.` and `..` segments.",
    ),
    # pure operators
    "=": FormText("(= A B)", "True when A and B are equal; both have one type: String, Int, Bool, Symbol or one enum (Float is refused)."),
    "!=": FormText("(!= A B)", "True when A and B differ; it takes the operands `=` takes."),
    "<": FormText("(< A B)", f"True when A is less than B; {_ORDERING}."),
    "<=": FormText("(<= A B)", f"True when A is less than or equal to B; {_ORDERING}."),
    ">": FormText("(> A B)", f"True when A is greater than B; {_ORDERING}."),
    ">=": FormText("(>= A B)", f"True when A is greater than or equal to B; {_ORDERING}."),
    "and": FormText("(and A B ...)", "True when every Bool operand is true; operands are evaluated left to right, stopping at the first false one."),
    "or": FormText("(or A B ...)", "True when some Bool operand is true; operands are evaluated left to right, stopping at the first true one."),
    "not": FormText("(not B)", "The negation of one Bool operand."),
    "+": FormText("(+ A B ...)", f"The sum of two or more operands, {_NUMERIC}."),
    "-": FormText("(- A B)", f"A minus B, {_NUMERIC}; it takes exactly two operands."),
    "*": FormText("(* A B ...)", f"The product of two or more operands, {_NUMERIC}."),
    "/": FormText("(/ A B)", "A divided by B, both Float, as a Float; Int operands are refused (use `int/div`), and a zero divisor fails."),
    "min": FormText("(min A B ...)", f"The least of two or more operands, {_NUMERIC}."),
    "max": FormText("(max A B ...)", f"The greatest of two or more operands, {_NUMERIC}."),
    "float/abs": FormText("(float/abs X)", "The absolute value of a Float, as a Float."),
    "float/floor": FormText("(float/floor X)", "A Float rounded down to an Int."),
    "float/log": FormText("(float/log X)", "The natural logarithm of a Float, as a Float; zero or a negative operand fails."),
    "float/round": FormText("(float/round X)", "A Float rounded to the nearest Int, halves to the even integer."),
    "float/sqrt": FormText("(float/sqrt X)", "The square root of a Float, as a Float; a negative operand fails."),
    "int/div": FormText("(int/div A B)", "Integer division of two Int operands, rounding toward negative infinity; a zero divisor fails."),
    "int/mod": FormText("(int/mod A B)", "The remainder of `int/div` for two Int operands, with the sign of the divisor; a zero divisor fails."),
    "int/to-float": FormText("(int/to-float N)", "An Int converted to the nearest Float."),
    "list/all": FormText("(list/all LIST)", "True when every element of a `List[Bool]` is true, and for the empty list."),
    "list/any": FormText("(list/any LIST)", "True when some element of a `List[Bool]` is true; false for the empty list."),
    "list/append": FormText("(list/append LIST ITEM)", "A new list with ITEM, of the element type, added at the end."),
    "list/empty?": FormText("(list/empty? LIST)", "True when the list has no element."),
    "list/head": FormText("(list/head LIST)", "A `List[T]`'s first element as an `Optional[T]`, absent for the empty list."),
    "list/length": FormText("(list/length LIST)", "The number of elements in the list, as an Int."),
    "list/rest": FormText("(list/rest LIST)", "A new list without the first element; the empty list stays empty."),
    "list/take": FormText("(list/take LIST N)", "The first N elements of the list, N an Int: the whole list when N exceeds its length, the empty list when N is below 1."),
    "or-else": FormText("(or-else OPTIONAL FALLBACK)", "The value held by an `Optional[T]`, or FALLBACK, of type T, when it is absent."),
    "some?": FormText("(some? OPTIONAL)", "True when an Optional operand holds a value."),
    "print": FormText("(print VALUE)", "Writes VALUE as compact JSON and a newline to the run's stdout and gives VALUE back; it is not an effect, so `resume` prints again whatever it evaluates again."),
    "string/concat": FormText("(string/concat S1 S2 ...)", "Joins two or more String operands, in order, into one String; a path value is not a String."),
    "string/empty?": FormText("(string/empty? S)", "True when a String is empty."),
    "symbol/name": FormText("(symbol/name SYM)", "A Symbol's name as a String."),
}

# Hover text of each built-in type name: its written form and what a value of it is.
BUILTIN_TYPE_TEXT: dict[str, tuple[str, str]] = {
    "String": ("String", "a text value."),
    "Int": ("Int", "an integer."),
    "Float": ("Float", "a finite floating-point number."),
    "Bool": ("Bool", "`true` or `false`; `if` and `cond` require exactly `Bool`."),
    "Json": ("Json", "the internal JSON type; it is not transportable, so a workflow parameter or boundary result of `Json` is refused (use `Value`)."),
    "Value": ("Value", "any strict JSON value as an opaque transport type, with no field or operator access; no other type converts to or from it."),
    "Symbol": ("Symbol", "a symbol value, given as an input or a field; it has no literal (`'name` is refused) and a string is not one; compared with `=`, converted with `symbol/name`."),
    "PathRel": ("PathRel", "a prelude scalar for a relative path; a value comes from an input or a field, a string literal is not one, and it is not a `defpath` type."),
    "RunId": ("RunId", "the id of a run (a phase context's `run-id`, a child run's `child_run_id`); carried as a string but not a `String`."),
    "Provider": ("Provider", "a `defproc` parameter type taking a provider extern or another `Provider` parameter, used as the provider of `provider-result`."),
    "Prompt": ("Prompt[T]", "a `defproc` parameter passed to `:prompt` or another prompt parameter. Passing it preserves the caller's delivery choice even when both results have type `String`."),
    "Agent": ("Agent", "a run-local agent session made by `agent`; it never crosses a workflow boundary."),
    "Optional": ("Optional[T]", "a T or nothing; tested with `some?`, read with `or-else`."),
    "List": ("List[T]", "an ordered list of values of one type T."),
    "Map": ("Map[String, V]", "a map from `String` keys to values of type V."),
    "Contextual": ("Contextual[T]", "a record `{result: T, context: Context}` from a context-capturing `provider-result`, which the build refuses (`closed_program_gap`)."),
    "WorkflowRef": ("WorkflowRef[(A ...) -> R]", "a compile-time reference to a `defworkflow` whose result R is a record or union type, as the type of a `defproc` parameter."),
    "ProcRef": ("ProcRef[(A ...) -> R]", "a compile-time reference to a `defproc` or `let-proc` local, as the type of a `defproc` parameter."),
}


# Forms removed from the language: head -> (what it was, the git tag of the last version with it).
# Elaboration refuses them with `form_retired`.
_ONE_TARGET_TAG = "archive/pre-one-target-2026-11-12"
RETIRED_FORMS = {
    "trial": ("blinded trials", "archive/dead-executors-2026-11-11"),
    "defresource": ("resource declarations", _ONE_TARGET_TAG),
    "deftransition": ("resource transition declarations", _ONE_TARGET_TAG),
    "resource-transition": ("resource transitions", _ONE_TARGET_TAG),
    "materialize-view": ("materialized value views", _ONE_TARGET_TAG),
    "finalize-selected-item": ("selected-item fan-in", _ONE_TARGET_TAG),
    "backlog-drain": ("the std/drain backlog drain", _ONE_TARGET_TAG),
    "resume-or-start": ("reusable phase state", _ONE_TARGET_TAG),
    "run-provider-phase": ("provider phases", _ONE_TARGET_TAG),
    "produce-one-of": ("produced-outcome selection", _ONE_TARGET_TAG),
    "provider": ("the producer section of `produce-one-of`", _ONE_TARGET_TAG),
}


# Library modules removed with those forms: module -> the git tag of the last version with it.
RETIRED_LIBRARY_MODULES = {"std/drain": _ONE_TARGET_TAG, "std/resource": _ONE_TARGET_TAG}


def retired_form_message(name: str, display_name: str) -> str | None:
    """The `form_retired` message for a removed head, or None when the head was never removed."""

    retired = RETIRED_FORMS.get(name)
    if retired is None:
        return None
    what, tag = retired
    return f"`{display_name}` was removed ({what}); the last version with it is git tag {tag}"


# The accessors keep their `target_dsl_version` keyword for their callers; since the one-target cut (lane D
# stage 4) no head depends on the target, so it selects nothing.
def get_form_spec(
    name: str,
    *,
    target_dsl_version: str | None = None,
) -> FormSpec | None:
    """Return one compiler-known form spec by authored head name."""

    return _FORM_REGISTRY.get(name)


def registered_form_heads(
    *,
    target_dsl_version: str | None = None,
) -> tuple[str, ...]:
    """Return every compiler-known authored head in deterministic order."""

    return tuple(sorted(_FORM_REGISTRY))


def reserved_macro_names(
    *,
    target_dsl_version: str | None = None,
) -> frozenset[str]:
    """Return the exact set of macro-reserved authored heads."""

    return _RESERVED_MACRO_NAMES


def list_traversal_authored_heads() -> frozenset[str]:
    """Return target-2.18 list-traversal authored heads."""

    return _LIST_TRAVERSAL_AUTHORED_HEADS


def admitted_top_level_heads(
    *,
    target_dsl_version: str | None = None,
) -> frozenset[str]:
    """Return the exact set of compiler-admitted top-level definition heads."""

    return _ADMITTED_TOP_LEVEL_HEADS
