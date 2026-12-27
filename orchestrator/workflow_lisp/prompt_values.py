"""Prompt values and provider values (staged-workflow authoring design §4.1 and §4.4).

A `defprompt` declared `-> T` applied to every slot, `(name :slot value …)`, is a value of type `Prompt[T]`
wherever it is written. It is consumed as the `:prompt` of `provider-result`, as a `request-input` question and
as the argument of a `Prompt[T]` parameter; every other position refuses with `prompt_value_escape`.
`Prompt[...]`, where no declared or imported type is named `Prompt`, is the type of a `defproc` parameter and of
nothing else. A provider is not a value: an extern or a `Provider` parameter is written as the provider of a
call or as the argument of a `Provider` parameter; where the closed build's lowering looks one up as a value,
which on the base was a `compiler_defect`, it refuses with the same code at the name (`refuse_provider_value`).
A procedure with `Prompt[T]` or `Provider` parameters is specialized for their arguments (the second part). A
reference bound over a generic procedure, a role, is called where it is bound (the third part).

Dependencies: the prompt catalog and syntax of the elaborator (`is_prompt_application`), the fill typecheck of
`prompts.py`, the typecheck session's `compile_time_arguments` and `proc_ref_value_env`, the procedure catalog
(`lowers_only_typed`, the third part), and the scoped traversal `expression_traversal.map_expr`. Every function here either returns a fact or raises one
`LispFrontendCompileError`.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, Any, NoReturn

from .diagnostics import LispFrontendCompileError, LispFrontendDiagnostic
from .syntax import SyntaxKeyword
from .type_env import PrimitiveTypeRef, PromptTypeRef, render_type_ref

if TYPE_CHECKING:
    from .expressions import ExprNode, NameExpr
    from .modules import ModuleImportScope
    from .prompts import PromptApplicationExpr, PromptCatalog
    from .spans import SourceSpan
    from .syntax import SyntaxIdentifier, SyntaxList
    from .type_env import FrontendTypeEnvironment, TypeRef
    from .type_expressions import AppliedTypeExpr

PROMPT_VALUE_ESCAPE = "prompt_value_escape"
_ONLY_IN_PROMPT = ("a prompt value is written only as the argument of a `Prompt[T]` parameter, or, applied in "
                   "place, as the `:prompt` of `provider-result` or a `request-input` question")


def _refuse(message: str, *, span: SourceSpan, form_path: tuple[str, ...],
            expansion_stack: tuple[object, ...] = ()) -> NoReturn:
    raise LispFrontendCompileError((LispFrontendDiagnostic(
        code=PROMPT_VALUE_ESCAPE, message=message, span=span, form_path=form_path,
        expansion_stack=expansion_stack),))


def is_prompt_application(datum: SyntaxList, head: SyntaxIdentifier, *, catalog: PromptCatalog | None,
                          taken: frozenset[str]) -> bool:
    """The head rule outside `:prompt`, after language forms and operators have been taken.

    `(name :slot value …)` with `name` a visible prompt is its application, whatever else has the name; a call
    with a keyword first compiles today only when it is one. `(name)` is the application unless `name` is in
    `taken` (a binding, procedure, function or local), so that call keeps its meaning.
    """

    if catalog is None or catalog.resolve(head.resolved_name) is None:
        return False
    if len(datum.items) > 1:
        return isinstance(datum.items[1], SyntaxKeyword)
    return head.resolved_name not in taken


def prompt_type(item_type_ref: TypeRef) -> PromptTypeRef:
    """The type `Prompt[T]` of a prompt declared `-> T`."""
    return PromptTypeRef(name=f"Prompt[{render_type_ref(item_type_ref)}]", item_type_ref=item_type_ref)


def names_builtin_prompt(head: str, *, type_refs: Mapping[str, TypeRef], import_scope: ModuleImportScope | None,
                         local_type_params: frozenset[str]) -> bool:
    """`head` names the built-in `Prompt`: no type of the module, no unqualified import and no type parameter in
    scope has that name."""

    local = type_refs.get(head)
    imported = import_scope is not None and head in import_scope.unqualified_type_bindings
    shadowed = imported or head in local_type_params
    return head == "Prompt" and local == PrimitiveTypeRef(name="Prompt") and not shadowed


def resolve_prompt_type(parsed: AppliedTypeExpr, *, admitted: bool, resolve_arg: Callable[[object], TypeRef],
                        span: SourceSpan, form_path: tuple[str, ...],
                        expansion_stack: tuple[object, ...]) -> PromptTypeRef:
    """`Prompt[T]` written as a type: admitted for the whole type of a `defproc` parameter only."""

    if len(parsed.args) != 1:
        raise LispFrontendCompileError((LispFrontendDiagnostic(
            code="type_expression_invalid", message="`Prompt` takes one type argument, the prompt's result type",
            span=span, form_path=form_path, expansion_stack=expansion_stack),))
    type_ref = prompt_type(resolve_arg(parsed.args[0]))
    if not admitted:
        _refuse(f"`{type_ref.name}` is the type of a `defproc` parameter only", span=span, form_path=form_path,
                expansion_stack=expansion_stack)
    return type_ref


def refuse_prompt_application(application: PromptApplicationExpr, *, recurse: Callable[[ExprNode], object],
                              type_env: FrontendTypeEnvironment) -> NoReturn:
    """Type the fills of a prompt application in value position, then refuse it with its type."""

    from .prompts import typecheck_prompt_application

    typecheck_prompt_application(application, recurse=recurse, type_env=type_env)
    value_type = prompt_type(application.prompt.return_type_ref)
    _refuse(f"a prompt value of type `{value_type.name}` is not admitted here: {_ONLY_IN_PROMPT}",
            span=application.span, form_path=application.form_path, expansion_stack=application.expansion_stack)


def refuse_prompt_name(expr: NameExpr, type_ref: TypeRef) -> None:
    """A name whose type is `Prompt[T]` (a `defproc` parameter) used as a value."""

    if isinstance(type_ref, PromptTypeRef):
        _refuse(f"`{expr.name}` is a prompt value of type `{type_ref.name}` and is not admitted here: "
                f"{_ONLY_IN_PROMPT}", span=expr.span, form_path=expr.form_path,
                expansion_stack=expr.expansion_stack)


def mark_provider_name(expr: NameExpr, type_ref: TypeRef, binding: Any, arguments: Mapping[str, object]) -> NameExpr:
    """A name of the built-in type `Provider` bound at the root of the definition being typed, a provider extern or
    a `Provider` parameter, typed as a value: marked `denotes_provider` for `refuse_provider_value`, and, for a
    parameter of a specialization, replaced by its extern at the name's place. The lowering refuses it in code the
    entry reaches (design §4.4); a definition the entry does not reach builds as before."""

    from dataclasses import replace

    if compile_time_kind(type_ref) != "provider" or getattr(binding, "kind", None) != "root":
        return expr
    bound = arguments.get(expr.name)
    if bound is not None:
        expr = replace(bound, span=expr.span, form_path=expr.form_path, expansion_stack=expr.expansion_stack,
                       authored_span=expr.authored_span)
    return replace(expr, denotes_provider=True)


def carry_provider_marks(authored: Any, typed: Any) -> Any:
    """`authored` with the `denotes_provider` marks typecheck set on the same names in `typed`: a `match` that keeps
    its subject as written still refuses a provider used as a value there."""

    from dataclasses import replace

    from .expression_traversal import map_expr, walk_expr
    from .expressions import NameExpr

    marked = {(node.name, node.span) for node in walk_expr(typed) if isinstance(node, NameExpr) and node.denotes_provider}
    if not marked:
        return authored
    return map_expr(authored, lambda node: replace(node, denotes_provider=True)
                    if (node.name, node.span) in marked else node)


def refuse_provider_value(expr: NameExpr) -> None:
    """Called by the lowering where `expr` is missing from its scope; return to let the lookup fail as before.

    That scope holds the program's bindings and never a provider, so a provider used as a value is missing there
    (defect D7 of the design, a `compiler_defect` on the base). Refuse when typecheck marked the name as denoting a
    provider (`denotes_provider`); a binder spelled like an extern and looked up out of its scope was not marked
    and stays a compiler defect. The diagnostic is at the name as written, its `authored_span` inside an inlined
    procedure, whose call the expansion stack keeps. A program that builds never reaches this, nor an unreached
    definition.
    """

    if expr.denotes_provider:
        _refuse(f"provider `{expr.name}` (type `Provider`) is not a value: it is written only as the provider of "
                "`provider-result` or `agent`, or as the argument of a `Provider` parameter",
                span=expr.authored_span or expr.span, form_path=expr.form_path, expansion_stack=expr.expansion_stack)


def refuse_captured_provider(at: Any, type_ref: object, capture: str | None = None) -> None:
    """A `Provider` is not a value a `let-proc` local receives. Called with `capture` where a local's captures are
    typed, `at` the local's binding: a capture of type `Provider` is a binder (a `Provider` parameter or a `let*`
    name; a provider extern's own name is read by name, never captured), refused called or not. Called without it
    by the closed build where a capture has no binder to read, `at` the call: the provider extern bound by a
    reference over a procedure that is not generic, which the local captures (generic-references test
    `test_local_passed_a_captured_provider_is_refused_where_it_is_called`). Any other type returns."""

    if compile_time_kind(type_ref) != "provider":
        return
    if capture is not None and is_bound_operand(capture):  # `%bound;<reference>;<parameter>;<site>`
        _, reference, parameter, _ = capture.split(HIDDEN_SEPARATOR, 3)
        capture = f"{reference}`'s `:{parameter}"
    what = ("a `Provider` reaches a `let-proc` local as a captured value in or under this call" if capture is None
            else f"`let-proc` local `{at.local_name}` captures `{capture}`, a `Provider`")
    _refuse(f"{what}, which a local does not receive: call the provider outside the local, where it is in scope",
            span=at.span, form_path=at.form_path, expansion_stack=getattr(at, "expansion_stack", ()))


# ---------------------------------------------------------------------------------------------
# Compile-time arguments (Task P2, design §4.2). A procedure with a `Prompt[T]` or `Provider` parameter is
# specialized for those arguments: while a definition is typed, `TypecheckSessionState.compile_time_arguments`
# maps each such parameter to its argument in a specialization (a prompt application whose fills read the
# specialization's fill parameters, or a provider extern's name), and to None in the definition itself, which is
# typed provisionally and never lowered.

# The return type a `:prompt` naming a lexical binding carries until typecheck reads its prompt's contract.
PROMPT_PARAMETER_RETURNS = "%prompt-parameter"


def compile_time_kind(type_ref: object) -> str | None:
    """`"prompt"` for `Prompt[T]`, `"provider"` for the built-in `Provider`, else None."""

    if isinstance(type_ref, PromptTypeRef):
        return "prompt"
    return "provider" if type_ref == PrimitiveTypeRef(name="Provider") else None


def has_compile_time_params(signature: Any) -> bool:
    return any(compile_time_kind(type_ref) for _name, type_ref in signature.params)


def compile_time_arguments(signature: Any, specialization: Any) -> dict[str, object | None]:
    """The compile-time parameters of a definition about to be typed, each bound to its argument or to None."""

    unbound = {name: None for name, type_ref in signature.params if compile_time_kind(type_ref)}
    return {**unbound, **dict(getattr(specialization, "prompt_bindings", None) or {})}


def _parameter_argument(expr: object, kind: str, context: Any) -> tuple[bool, object | None]:
    """Whether `expr` names a compile-time parameter of kind `kind` of the definition being typed, and its
    argument (None in the definition itself)."""

    from .expressions import NameExpr

    arguments = context.session_state.compile_time_arguments
    named = (isinstance(expr, NameExpr) and expr.name in arguments
             and compile_time_kind(context.value_env.get(expr.name)) == kind)
    return named, (arguments[expr.name] if named else None)


def _is_provider_extern(expr: object, context: Any) -> bool:
    from .expressions import NameExpr
    from .workflows import ProviderExtern

    bindings = getattr(context.extern_environment, "bindings_by_name", {})
    return (isinstance(expr, NameExpr) and isinstance(bindings.get(expr.name), ProviderExtern)
            and compile_time_kind(context.value_env.get(expr.name, PrimitiveTypeRef(name="Provider"))) == "provider")


def type_compile_time_argument(arg_expr: Any, param_type: TypeRef, *, context: Any, recurse: Callable,
                               typed_factory: Callable) -> Any:
    """The argument of a `Prompt[T]` or `Provider` parameter, typed; its expression is what the specialization is
    made for. A prompt application written at the call, a provider extern's name, or a compile-time parameter
    passed on: its argument in a specialization, the name itself in the definition (`has_unbound_argument`). Another
    expression of type `Provider` is typed as a value; anything else is `prompt_value_escape` at the argument."""

    from .effects import EMPTY_EFFECT_SUMMARY, merge_effect_summaries
    from .prompts import PromptApplicationExpr, typecheck_prompt_application

    kind = compile_time_kind(param_type)
    named, argument = _parameter_argument(arg_expr, kind, context)
    if named and argument is None:
        return typed_factory(expr=arg_expr, type_ref=context.value_env[arg_expr.name], effect=EMPTY_EFFECT_SUMMARY)
    argument = argument if named else arg_expr
    if kind == "prompt" and isinstance(argument, PromptApplicationExpr):
        application, effects = typecheck_prompt_application(argument, recurse=recurse, type_env=context.type_env)
        return typed_factory(expr=application, type_ref=prompt_type(application.prompt.return_type_ref),
                             effect=merge_effect_summaries(*effects))
    if kind == "provider" and (named or _is_provider_extern(argument, context)):
        return typed_factory(expr=argument, type_ref=PrimitiveTypeRef(name="Provider"), effect=EMPTY_EFFECT_SUMMARY)
    if kind == "provider" and (typed := _provider_value(arg_expr, context, recurse)) is not None:
        return typed  # a provider value: the call is not specialized and the lowering refuses it where reached
    wanted = ("a prompt application written at the call or a `Prompt[T]` parameter passed on" if kind == "prompt"
              else "the name of a provider extern or a `Provider` parameter passed on")
    _refuse(f"the argument of a `{render_type_ref(param_type)}` parameter is {wanted}", span=arg_expr.span,
            form_path=arg_expr.form_path, expansion_stack=getattr(arg_expr, "expansion_stack", ()))


def _provider_value(expr: object, context: Any, recurse: Callable) -> Any:
    """`expr` typed, when it is a provider value; else None, and the argument is refused. In a specialization, a
    name of a compile-time parameter that a binder where the call is made gives another type (`_parameter_argument`
    did not take it) is refused, saying so: the call was rewritten through a reference bound before that binder, which
    keeps the parameter's name as written (`_operand_kept`), as an extern's name rebound before such a call is
    refused (row role-provider-parameter-shadowed). The definition itself, typed provisionally and never lowered,
    keeps the value, so a definition no call reaches builds as before."""

    from .expressions import NameExpr

    typed = recurse(expr)
    if typed.type_ref != PrimitiveTypeRef(name="Provider"):
        return None
    if isinstance(expr, NameExpr) and context.session_state.compile_time_arguments.get(expr.name) is not None:
        _refuse(f"the role bound here reads the `Provider` parameter `{expr.name}`, and `{expr.name}` is bound again, "
                "to a value that is not a provider, before the role is called; give the inner binding another name",
                span=expr.span, form_path=expr.form_path, expansion_stack=getattr(expr, "expansion_stack", ()))
    return typed


def takes_compile_time_arguments(signature: Any, args: tuple, context: Any) -> bool:
    """A call, as written, passes some compile-time parameter of `signature` a prompt application, a provider
    extern's name or a compile-time parameter of the definition being typed; such a call is specialized. Any other
    call of a non-generic procedure is typed as before P2 (a provider value as an argument included)."""

    from .expressions import NameExpr
    from .prompts import PromptApplicationExpr

    arguments = context.session_state.compile_time_arguments
    return any(isinstance(arg, PromptApplicationExpr) or _is_provider_extern(arg, context)
               or (isinstance(arg, NameExpr) and arg.name in arguments)
               for arg, (_name, type_ref) in zip(args, signature.params) if compile_time_kind(type_ref))


def has_unbound_argument(args: tuple, session_state: Any) -> bool:
    """An argument names a compile-time parameter of a definition typed for itself, not for a specialization:
    the call is typed provisionally, as a call whose type arguments are not yet concrete."""

    from .expressions import NameExpr

    arguments = session_state.compile_time_arguments
    return any(isinstance(arg, NameExpr) and arg.name in arguments and arguments[arg.name] is None for arg in args)


def binds(argument: object, type_ref: TypeRef, context: Any) -> bool:
    """A typed argument the specialization is made for: of a `Prompt[T]` parameter, a prompt application; of a
    `Provider` parameter, a provider extern's name. Any other argument (a provider value) stays a value."""

    from .prompts import PromptApplicationExpr

    kind = compile_time_kind(type_ref)
    return (kind == "prompt" and isinstance(argument, PromptApplicationExpr)) or (
        kind == "provider" and _is_provider_extern(argument, context))


# The separator of the compiler's names below: the reader ends a token at `;` (a comment), so no authored name
# holds one, and no authored binding or parameter can be spelled like these names.
HIDDEN_SEPARATOR = ";"
_FILL_PREFIX = f"%prompt{HIDDEN_SEPARATOR}"


def fill_parameter(param_index: int, slot_index: int) -> str:
    """The specialization's value parameter that carries fill `slot_index` of the prompt bound to parameter
    `param_index`: named by position, so no authored parameter or slot name can make two of them one, and with
    `HIDDEN_SEPARATOR`, so no authored parameter can be spelled like it."""

    return f"{_FILL_PREFIX}{param_index}{HIDDEN_SEPARATOR}{slot_index}"


def bind_compile_time_arguments(args: tuple, params: tuple, context: Any) -> tuple[dict[str, object], list, list]:
    """What a specialization holds for each compile-time argument of a typed call, by parameter: the extern's
    name, or the prompt application whose fills read fill parameters; and those fill parameters, with the call's
    fill operands as their arguments, to follow the value parameters."""

    bindings: dict[str, object] = {}
    fill_params: list[tuple[str, TypeRef]] = []
    fill_args: list[object] = []
    for index, (argument, (name, type_ref)) in enumerate(zip(args, params, strict=True)):
        if binds(argument, type_ref, context):
            bindings[name] = _bind_to_fill_parameters(index, argument, fill_params, fill_args)
    return bindings, fill_params, fill_args


def _bind_to_fill_parameters(param_index: int, argument: Any, fill_params: list, fill_args: list) -> object:
    from dataclasses import replace

    from .expressions import NameExpr
    from .prompts import PromptApplicationExpr

    if not isinstance(argument, PromptApplicationExpr):
        return argument
    fills = []
    for slot_index, fill in enumerate(argument.fills):
        name = fill_parameter(param_index, slot_index)
        fill_params.append((name, fill.static_type_ref))
        fill_args.append(fill.value_expr)
        fills.append(replace(fill, value_expr=NameExpr(name=name, span=fill.span, form_path=argument.form_path)))
    return replace(argument, fills=tuple(fills))


def fill_parameters(definition: Any, remaining_params: tuple[tuple[str, TypeRef], ...]) -> tuple[Any, ...]:
    """The fill parameters of a specialization's definition, after its value parameters, as its signature has them."""

    from .procedures import ProcedureParam

    return tuple(ProcedureParam(name=name, type_name=render_type_ref(type_ref), span=definition.span,
                                form_path=definition.form_path) for name, type_ref in remaining_params
                 if name.startswith(_FILL_PREFIX))


def compile_time_label(bindings: Mapping[str, object]) -> str:
    """`<prompt,…@extern,…>`, the qualified names of the bound prompts and the bound externs in parameter order."""

    prompts = [bound.prompt.qualified_name for bound in bindings.values() if hasattr(bound, "prompt")]
    externs = [bound.name for bound in bindings.values() if not hasattr(bound, "prompt")]
    return f"<{','.join(prompts)}{'@' + ','.join(externs) if externs else ''}>"


def compile_time_specialization_name(base_name: str, bindings: Mapping[str, object]) -> str:
    """The internal name of a specialization for `bindings`: one per prompt declaration, fill types and extern."""

    import hashlib

    parts = [base_name, *(f"{name}:{_binding_identity(bound)}" for name, bound in bindings.items())]
    digest = hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:12]
    return f"%prompt-call.{base_name.replace('/', '.').replace('::', '.')}.{digest}"


def _binding_identity(bound: Any) -> str:
    if not hasattr(bound, "prompt"):
        return bound.name
    types = ",".join(render_type_ref(fill.static_type_ref) for fill in bound.fills)
    return f"{bound.prompt.qualified_name}({types})"


def declared_name(declaration: Any, specialization: Any) -> Any:
    """The declared name of a definition's checked key: a specialization for compile-time arguments carries them,
    `wrapper<prompt@extern>`, since the key has no component for a prompt or a provider (design §4.2)."""

    bindings = getattr(specialization, "prompt_bindings", None)
    return f"{declaration}{compile_time_label(bindings)}" if bindings and isinstance(declaration, str) else declaration


def shown_name(name: str, specialization: Any) -> str:
    """The name a diagnostic gives a procedure: a specialization for compile-time arguments as declared,
    `m::wrap<m::ask@providers.a>`, never its internal name."""

    if not getattr(specialization, "prompt_bindings", None):
        return name
    return declared_name(specialization.base_name, specialization)


def bind_compile_time_operands(expr: Any, *, context: Any, recurse: Callable, typed_factory: Callable) -> tuple:
    """A provider call whose provider or `:prompt` names a compile-time parameter: `(expr, None)` with each such
    name replaced by its argument, so the call is typed as if written so; or, in the definition itself,
    `(expr, typed)` with the call typed provisionally, as its result type with the effects of its policy
    operands, naming no provider. A `:prompt` naming another binding is `provider_result_prompt_invalid`."""

    from dataclasses import replace

    provider_named, provider = _parameter_argument(expr.provider, "provider", context)
    prompt_named, prompt = _parameter_argument(expr.prompt, "prompt", context)
    if expr.return_spec.type_name == PROMPT_PARAMETER_RETURNS and not prompt_named:
        raise LispFrontendCompileError((LispFrontendDiagnostic(
            code="provider_result_prompt_invalid", span=expr.prompt.span, form_path=expr.prompt.form_path,
            message=f"`:prompt {expr.prompt.name}` names neither a prompt extern nor a `Prompt[T]` parameter",
            expansion_stack=expr.prompt.expansion_stack),))
    if provider is not None:
        expr = replace(expr, provider=provider)
    if prompt is not None:  # `returns_type_name` too: `replace` would pass the old one, which overrides the spec
        returns = prompt.prompt.declaration.return_spec
        expr = replace(expr, prompt=prompt, return_spec=returns, returns_type_name=returns.type_name)
    if not ((provider_named and provider is None) or (prompt_named and prompt is None)):
        return expr, None
    return expr, _provisional_call(expr, unbound_prompt=prompt_named and prompt is None, context=context,
                                   recurse=recurse, typed_factory=typed_factory)


def _provisional_call(expr: Any, *, unbound_prompt: bool, context: Any, recurse: Callable,
                      typed_factory: Callable) -> Any:
    from .effects import merge_effect_summaries
    from .expressions import ProviderSlashCommand
    from .prompts import PromptApplicationExpr
    from .typecheck_effects import typecheck_provider_inputs

    if unbound_prompt:
        type_ref = context.value_env[expr.prompt.name].item_type_ref
    elif isinstance(expr.prompt, PromptApplicationExpr):
        type_ref = expr.prompt.prompt.return_type_ref
    else:
        type_ref = context.type_env.resolve_type(expr.returns_type_name, span=expr.span, form_path=expr.form_path)
    operands = [recurse(each) for each in (expr.model, expr.effort, expr.timeout_sec, expr.fork_session,
                                           expr.continue_session) if each is not None]
    inputs = typecheck_provider_inputs(expr, recurse) if isinstance(expr.prompt, ProviderSlashCommand) else []
    return typed_factory(expr=expr, type_ref=type_ref,
                         effect=merge_effect_summaries(*(each.effect_summary for each in operands), *inputs))


def refuse_prompt_question(question: object, value_env: Mapping[str, TypeRef]) -> None:
    """A `request-input` question that names a `Prompt[T]` parameter: a question takes an application written in
    place (design §4.1)."""

    from .expressions import NameExpr

    type_ref = value_env.get(question.name) if isinstance(question, NameExpr) else None
    if isinstance(type_ref, PromptTypeRef):
        _refuse(f"`{question.name}` is a `{type_ref.name}` parameter; a `request-input` question takes a prompt "
                "application written in place", span=question.span, form_path=question.form_path,
                expansion_stack=question.expansion_stack)


def lowers_only_typed(subject: Any, context: Any) -> bool:
    """`subject` holds a call of a procedure with compile-time parameters, a provider call whose provider or
    `:prompt` names one, or a call through a reference over a generic procedure (`_calls_a_generic_reference`):
    each lowers only as typecheck rewrote it (the specialization's call, the argument)."""

    from .expression_traversal import walk_expr
    from .expressions import NameExpr, ProcedureCallExpr, ProviderResultExpr

    signatures = getattr(context.procedure_catalog, "signatures_by_name", {})
    arguments = context.session_state.compile_time_arguments

    def names_parameter(operand: object) -> bool:
        return isinstance(operand, NameExpr) and operand.name in arguments

    return any((isinstance(node, ProcedureCallExpr) and node.callee_name in signatures
                and has_compile_time_params(signatures[node.callee_name]))
               or (isinstance(node, ProviderResultExpr) and (names_parameter(node.provider) or names_parameter(node.prompt)))
               or _calls_a_generic_reference(node, context)
               for node in walk_expr(subject))


# ---------------------------------------------------------------------------------------------
# A reference over a generic procedure, called where it is bound (Task P3, design §4.4). In a `let*`,
# `(name (bind-proc (proc-ref g) :x operand …))` with `g` generic may be called by name in the `let*`'s scope:
# the `let*` first binds each operand that is not written into the call as it is under a compiler name
# (`prebind_called_references`), and a call through the reference is then the direct call of `g` with those
# names and the call's own arguments (`generic_reference_call`), which infers `g`'s type parameters as any direct
# call does. A reference that is never called is left as written: a call through one was refused before, so no
# program that built before changes.

_BOUND_OPERAND = f"%bound{HIDDEN_SEPARATOR}"


def is_bound_operand(name: str) -> bool:
    """`name` is the compiler name of a pre-bound operand (`prebind_called_references`)."""

    return name.startswith(_BOUND_OPERAND)


def _generic_reference(value: object, procedure_catalog: Any) -> bool:
    """`value` is `(bind-proc (proc-ref g) …)` with `g` a generic procedure."""

    from .expressions import BindProcExpr, ProcRefLiteralExpr

    if not isinstance(value, BindProcExpr) or not isinstance(value.base_expr, ProcRefLiteralExpr):
        return False
    signature = getattr(procedure_catalog, "signatures_by_name", {}).get(value.base_expr.target_name)
    return signature is not None and bool(signature.type_params)


def _called_later(expr: Any, index: int, name: str) -> bool:
    """`name`, bound by binding `index` of the `let*` `expr`, is the callee of a call in a later binding or the body
    that no inner binder shadows."""

    from .expression_traversal import map_expr
    from .expressions import LetStarExpr

    callees: set[str] = set()
    rest = LetStarExpr(bindings=expr.bindings[index + 1:], body=expr.body, span=expr.span, form_path=expr.form_path)
    map_expr(rest, lambda node: node, on_free_callee=callees.add)
    return name in callees


def _operand_kept(operand: object, context: Any) -> bool:
    """An operand written into a call through the reference as it is: a literal, a provider extern's name, a
    compile-time parameter (a `let*` alias of either would be a provider or prompt value), or a compiler name."""

    from .expressions import LiteralExpr, NameExpr

    return isinstance(operand, LiteralExpr) or (isinstance(operand, NameExpr) and (
        operand.name.startswith(_BOUND_OPERAND) or operand.name in context.session_state.compile_time_arguments
        or _is_provider_extern(operand, context)))


def prebind_called_references(expr: Any, context: Any) -> Any:
    """`expr`, a `let*`, with each operand of a called reference over a generic procedure that is not kept as
    written (`_operand_kept`) bound once, under a compiler name, just before the reference, which then reads that
    name: the operand is evaluated once, at the binding and in its scope, and a name rebound before a call does
    not change what the call reads. Applying it again changes nothing (a serial map's body is typed twice)."""

    from dataclasses import replace

    bindings: list[tuple[str, object]] = []
    inserted: set[int] = set()
    for index, (name, value) in enumerate(expr.bindings):
        if _generic_reference(value, context.procedure_catalog) and _called_later(expr, index, name):
            value = _prebind_operands(name, value, context, bindings, inserted)
        bindings.append((name, value))
    if not inserted:
        return expr

    def spread(parallel: tuple) -> tuple:  # the fields parallel to `bindings`, None for each compiler binding
        values = iter(parallel)
        return parallel and tuple(None if at in inserted else next(values, None) for at in range(len(bindings)))

    return replace(expr, bindings=tuple(bindings), binding_labels=spread(expr.binding_labels),
                   binding_identities=spread(expr.binding_identities),
                   binding_capture_sources=spread(expr.binding_capture_sources))


def _binding_site(value: Any) -> str:
    """Where the `bind-proc` is written: its position, then the call position of each macro expansion it came from,
    innermost first. Two roles bound under one name (an inner `let*` that binds it again, two expansions of one
    template) pre-bind under two names, so a `let-proc` local that captures the first one's operand
    (`procedure_typecheck._capture_value_expr`) does not read the second's. Positions, not a counter: a definition
    is typed several times, and each typing must give the same name."""

    sites = [value.span, *(getattr(frame, "call_span", None) for frame in getattr(value, "expansion_stack", ()))]
    return "@".join(f"{site.start.line}.{site.start.column}" for site in sites if site is not None)


def _prebind_operands(name: str, value: Any, context: Any, bindings: list, inserted: set[int]) -> Any:
    from dataclasses import replace

    from .expressions import NameExpr

    operands = []
    for operand in value.bindings:
        kept = operand.value_expr
        if not _operand_kept(kept, context):
            hidden = f"{_BOUND_OPERAND}{name}{HIDDEN_SEPARATOR}{operand.name}{HIDDEN_SEPARATOR}{_binding_site(value)}"
            inserted.add(len(bindings))
            bindings.append((hidden, kept))
            kept = NameExpr(name=hidden, span=kept.span, form_path=kept.form_path,
                            expansion_stack=getattr(kept, "expansion_stack", ()))
        operands.append(replace(operand, value_expr=kept))
    return replace(value, bindings=tuple(operands))


def generic_reference_call(expr: Any, reference: Any, context: Any) -> Any:
    """The direct call of the generic procedure `reference` is bound over, with its bound operands and the call's
    arguments in parameter order, when `expr` calls through such a reference by the name its operands were kept
    under (`_called_by_its_name`); None for any other call, which is typed as before."""

    from dataclasses import replace

    if reference is None:
        return None
    signature = context.procedure_catalog.signatures_by_name.get(reference.procedure_name)
    if signature is None or not signature.type_params or len(expr.args) != len(reference.residual_params):
        return None
    bound = {binding.name: binding.value_expr for binding in reference.bound_args}
    if not _called_by_its_name(expr.callee_name, bound.values(), context) or _captured_with_a_provider(
            expr.callee_name, reference, context):
        return None
    residual = iter(expr.args)
    return replace(expr, callee_name=signature.name,
                   args=tuple(bound[name] if name in bound else next(residual) for name, _type in signature.params))


def _called_by_its_name(callee: str, operands: Any, context: Any) -> bool:
    """Every operand is kept as written, and each pre-bound one under `callee`'s own name. A call through an alias
    reads the hidden names where the call is made, where an inner `let*` that rebinds the role's name rebinds them
    too; such a call is typed as before (review of P3, finding 1)."""

    from .expressions import NameExpr

    own = f"{_BOUND_OPERAND}{callee}{HIDDEN_SEPARATOR}"
    return all(_operand_kept(operand, context) and not (
        isinstance(operand, NameExpr) and operand.name.startswith(_BOUND_OPERAND) and not operand.name.startswith(own))
        for operand in operands)


def _captured_with_a_provider(callee: str, reference: Any, context: Any) -> bool:
    """`callee`, in a `let-proc` local's body, is a reference of the scope the local is written in whose provider
    reaches the local as a capture parameter (`references_captured_with_a_provider`): the closed build cannot lower
    that capture, so the call keeps the base's refusal (the coordinator's ruling on the review of P3, finding 2). A
    role bound in the local, or copied into it with a provider extern's name bound, is rewritten."""

    return context.session_state.captured_references.get(callee) == reference


def references_captured_with_a_provider(references: Mapping[str, Any], capture_names: Any) -> dict[str, Any]:
    """The references in scope at a `let-proc` local whose provider the local receives as a capture parameter: the
    reference itself is one, or it binds a provider by a name the local captures (a `Provider` parameter, a
    provider value). A reference that binds a provider extern's name, copied into the local, reads the extern
    there (`procedure_typecheck._bind_captured_references`) and is not one of them."""

    from .expressions import NameExpr

    def captures_its_provider(name: str, reference: Any) -> bool:
        provided = [binding.value_expr for binding in reference.bound_args
                    if compile_time_kind(binding.type_ref) == "provider"]
        return bool(provided) and (name in capture_names or any(
            isinstance(value, NameExpr) and value.name in capture_names for value in provided))

    return {name: reference for name, reference in references.items() if captures_its_provider(name, reference)}


def _calls_a_generic_reference(node: object, context: Any) -> bool:
    """`node` calls through a reference over a generic procedure, or is a `let*` that binds one it calls."""

    from .expressions import LetStarExpr, ProcedureCallExpr

    catalog = context.procedure_catalog
    if isinstance(node, ProcedureCallExpr):
        reference = context.session_state.proc_ref_value_env.get(node.callee_name)
        signature = None if reference is None else getattr(catalog, "signatures_by_name", {}).get(
            reference.procedure_name)
        return signature is not None and bool(signature.type_params)
    return isinstance(node, LetStarExpr) and any(
        _generic_reference(value, catalog) and _called_later(node, index, name)
        for index, (name, value) in enumerate(node.bindings))
