"""Pure prompt assembly for checked Workflow Lisp provider effects."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import json
from typing import Any

from orchestrator.contracts.prompt_contract import (
    render_output_bundle_contract_block,
    render_output_contract_block,
    render_variant_output_contract_block,
)
from orchestrator.contracts.prompt_json_shape import render_json_shape_contract_block, render_answer_contract_block
from orchestrator.deps.content_snapshot import (
    DependencyContentSnapshot,
    render_content_snapshot,
)
from orchestrator.deps.injector import DependencyInjector
from orchestrator.workflow.prompting import (
    CanonicalPromptCut,
    _prompt_byte_projection,
    PromptComposer,
    append_prompt_block,
    render_prompt_fragment_value,
    substitute_prompt_template,
)
from orchestrator.workflow.provider_phased_delivery.models import CompositionProjection
from orchestrator.workflow.evaluated.values import EvaluatedValue
from orchestrator.contracts.closed_program.sites import _effect_value_children
from orchestrator.workflow.typed_prompt_inputs import render_typed_prompt_input_blocks


SLASH_DELIVERY_NAME = "slash/1"
TEXT_DELIVERY_NAME = "text/1"


def is_text_result(node: Mapping[str, Any]) -> bool:
    """Ordinary inline text, distinct from the native checker sharing its result mode."""
    return node.get("result_mode") == "text" and "slash_command" not in node.get("prompt", {})


def _evaluated_values(
    node: Mapping[str, Any], operands: Sequence[EvaluatedValue]
) -> tuple[Any, ...]:
    children = _effect_value_children(dict(node))
    if len(operands) != len(children) or not all(
        isinstance(value, EvaluatedValue) for value in operands
    ):
        raise ValueError("provider operands do not match the checked effect node")
    return tuple(value.json_value() for value in operands)


def _template_base(prompt: Mapping[str, Any], values: Sequence[Any]) -> str:
    fills = prompt.get("fills", ())
    if not isinstance(fills, list) or len(fills) != len(values):
        raise ValueError("checked prompt fills do not match evaluated operands")
    substitutions: dict[str, str] = {}
    for fill, value in zip(fills, values, strict=True):
        if not isinstance(fill, Mapping) or fill.get("kind") == "doc":
            continue
        name = fill.get("name")
        renderer_id = fill.get("renderer_id")
        if not isinstance(name, str) or not isinstance(renderer_id, str):
            raise ValueError("checked prompt fill has no renderer")
        substitutions[name], _rendered = render_prompt_fragment_value(
            renderer_id,
            value,
        )
    template = prompt.get("template")
    if not isinstance(template, str):
        raise ValueError("checked prompt template is invalid")
    return substitute_prompt_template(template, substitutions)


def _dependency_block(
    snapshot: DependencyContentSnapshot | None,
    *,
    instruction: str | None,
    required: bool,
    position: str,
    prompt: str,
) -> str:
    if snapshot is None:
        raise ValueError("captured dependency snapshot is required")
    selected_instruction = instruction
    if selected_instruction is None:
        selected_instruction = DependencyInjector._get_default_instruction(
            "content",
            required,
        )
    rendered = render_content_snapshot(snapshot, instruction=selected_instruction)
    return PromptComposer.apply_rendered_content_dependency(
        prompt,
        rendered,
        position=position,
    )


def _with_dependencies(
    node: Mapping[str, Any],
    fills: Sequence[Mapping[str, Any]],
    prompt: str,
    snapshot: DependencyContentSnapshot | None,
) -> str:
    dependencies = node.get("dependencies")
    if isinstance(dependencies, Mapping):
        required_count = len(dependencies.get("required", ()))
        optional_count = len(dependencies.get("optional", ()))
        if required_count + optional_count:
            return _dependency_block(
                snapshot,
                instruction=dependencies.get("instruction"),
                required=required_count > 0,
                position=str(dependencies.get("position", "prepend")),
                prompt=prompt,
            )
    if any(fill.get("kind") == "doc" for fill in fills):
        return _dependency_block(
            snapshot,
            instruction=None,
            required=True,
            position="prepend",
            prompt=prompt,
        )
    return prompt


def assemble_host_question(question, answer_descriptor):
    return append_prompt_block(question, render_answer_contract_block(answer_descriptor))


def assemble_task_prompt(node, fill_values, *, dependency_snapshot):
    """Render the shared typed prompt task without provider delivery instructions."""
    prompt = node['prompt']
    return _with_dependencies(node, prompt.get('fills', ()),
        _template_base(prompt, fill_values), dependency_snapshot)


def provider_expected_outputs(
    fills: Sequence[Mapping[str, Any]], fill_values: Sequence[Any]
) -> list[dict[str, Any]]:
    """The same output-position rows feed prompt rendering and validation."""
    return [
        {
            "name": fill["name"],
            "path": value,
            "type": "string",
            "required": True,
        }
        for fill, value in zip(fills, fill_values, strict=True)
        if fill.get("output_role") == "required_string_file"
    ]


def _output_contract_prompt(
    prompt: str,
    node: Mapping[str, Any],
    fills: Sequence[Mapping[str, Any]],
    fill_values: Sequence[Any],
    result_path: str,
    delivery: str = "legacy",
    locator: str | None = None,
) -> CanonicalPromptCut:
    if delivery == TEXT_DELIVERY_NAME:
        return _cut(prompt.encode("utf-8"), b"")
    expected_outputs = provider_expected_outputs(fills, fill_values)
    contributions: list[tuple[str, str]] = []
    if expected_outputs:
        contributions.append(
            ("output_positions", render_output_contract_block(expected_outputs))
        )
    contract = node.get("contract")
    if isinstance(contract, Mapping):
        payload = contract.get("payload")
        if not isinstance(payload, Mapping):
            raise ValueError("checked provider result contract is invalid")
        contract_payload = {**payload, "path": result_path}
        if delivery == "file/2":
            if contract.get("kind") not in {"output_bundle", "variant_output"}:
                raise ValueError("checked provider result contract kind is invalid")
            block = render_json_shape_contract_block(contract, node["result"], result_path)
        elif contract.get("kind") == "output_bundle":
            block = render_output_bundle_contract_block(contract_payload, delivery=delivery)
        elif contract.get("kind") == "variant_output":
            block = render_variant_output_contract_block(contract_payload, delivery=delivery)
        else:
            raise ValueError("checked provider result contract kind is invalid")
        contributions.append(("structured_result", block))
    if locator is not None:
        contributions.append(("result_locator", locator))
    task = prompt.encode("utf-8")
    suffix = "".join(insertion for _kind, insertion in
        PromptComposer._output_contract_insertions(prompt, contributions)).encode("utf-8")
    return _cut(task, suffix)


def _cut(task: bytes, suffix: bytes) -> CanonicalPromptCut:
    canonical = task + suffix
    return CanonicalPromptCut(task, suffix, canonical, CompositionProjection(
        canonical_composed=_prompt_byte_projection(canonical),
        task_slice=_prompt_byte_projection(task),
        materialization_slice=_prompt_byte_projection(suffix)))


def delivered_cut(cut: CanonicalPromptCut, result_path: str, absolute: str) -> CanonicalPromptCut:
    """The rendering a CLI is sent: `cut`, the digested one, with its output contract's one `- path: <result_path>`
    line carrying `absolute` instead, the value `ORCHESTRATOR_OUTPUT_BUNDLE_PATH` holds, so that no CLI resolves the
    result path itself (`agy` resolved a workspace-relative one against its own working directory). `cut` unchanged
    when the path is absolute already (an agy fork's); a `ValueError` when the contract does not hold the line exactly
    once, or the task holds it too, since the call would then be sent a path it may resolve wrongly."""
    old, new = f"- path: {result_path}\n".encode("utf-8"), f"- path: {absolute}\n".encode("utf-8")
    if old == new:
        return cut
    count = cut.materialization_slice.count(old)
    if count != 1 or old in cut.task_slice:
        where = "its task text holds it too" if old in cut.task_slice else f"its output contract holds it {count} times"
        raise ValueError(f"the result path line `- path: {result_path}` cannot be sent absolute: {where} (the "
                         f"contract must hold it exactly once and the task never), for a call launched outside the "
                         "workspace root")
    return _cut(cut.task_slice, cut.materialization_slice.replace(old, new))


def assemble_provider_prompt(
    checked_node: Mapping[str, Any],
    evaluated_operands: Sequence[EvaluatedValue],
    *,
    source_text: str | None,
    dependency_snapshot: DependencyContentSnapshot | None,
    result_path: str,
    logical_workspace: bool = False,
    delivery: str = "legacy",
) -> str:
    """Keep the composed string interface over the same single rendering."""
    return assemble_provider_prompt_with_cut(
        checked_node, evaluated_operands, source_text=source_text,
        dependency_snapshot=dependency_snapshot, result_path=result_path,
        logical_workspace=logical_workspace, delivery=delivery).canonical_composed.decode("utf-8")


def assemble_provider_prompt_with_cut(
    checked_node: Mapping[str, Any],
    evaluated_operands: Sequence[EvaluatedValue],
    *,
    source_text: str | None,
    dependency_snapshot: DependencyContentSnapshot | None,
    result_path: str,
    logical_workspace: bool = False,
    delivery: str = "legacy",
) -> CanonicalPromptCut:
    """Assemble a prompt from one checked provider operation and captured inputs.

    `delivery` selects structured, ordinary text or native command rendering.
    """

    if checked_node.get("class") not in {"provider", "provider_phased"}:
        raise TypeError("checked provider effect node required")
    if not isinstance(result_path, str) or not result_path:
        raise ValueError("explicit provider result path is required")
    operand_values = _evaluated_values(checked_node, evaluated_operands)
    input_rows = checked_node.get("inputs", ())
    prompt_data = checked_node.get("prompt")
    if not isinstance(prompt_data, Mapping):
        raise ValueError("checked provider prompt shape is invalid")
    input_values = operand_values[: len(input_rows)]
    if ("slash_command" in prompt_data) != (delivery == SLASH_DELIVERY_NAME):
        raise ValueError("native provider commands require slash/1 delivery")
    if "slash_command" in prompt_data:
        argument = input_values[0] if input_values else ""
        if checked_node.get("timing_role") == "monitor":
            payload = {"command": prompt_data["slash_command"], "argument": argument}
            return _cut(json.dumps(payload, ensure_ascii=False).encode("utf-8"), b"")
        line = prompt_data["slash_command"] + (" " + argument if argument else "")
        return _cut(line.encode("utf-8"), b"")
    fill_rows = prompt_data.get("fills", ())
    fill_start = len(input_rows)
    fill_values = operand_values[fill_start : fill_start + len(fill_rows)]
    if "template" in prompt_data:
        prompt = assemble_task_prompt(checked_node, fill_values, dependency_snapshot=dependency_snapshot)
    else:
        if not isinstance(source_text, str):
            raise ValueError("captured provider prompt source text is required")
        prompt = source_text
    typed_rows = [
        (
            str(row[0]),
            str(row[1]),
            1,
            value,
        )
        for row, value in zip(input_rows, input_values, strict=True)
    ]
    typed_block, _rendered = render_typed_prompt_input_blocks(typed_rows)
    prompt = prompt if "template" in prompt_data else _with_dependencies(
        checked_node,
        tuple(fill for fill in fill_rows if isinstance(fill, Mapping)),
        prompt,
        dependency_snapshot,
    )
    if "template" not in prompt_data:
        prompt = append_prompt_block(prompt, typed_block)
    locator = None
    if logical_workspace:
        prompt, locator = _with_workspace_paths(prompt, two_turn=is_two_turn(checked_node),
                                               text=delivery == TEXT_DELIVERY_NAME)
    return _output_contract_prompt(
        prompt,
        checked_node,
        fill_rows,
        fill_values,
        result_path,
        delivery,
        locator,
    )


RESULT_LOCATOR = "Write the structured result to ORCHESTRATOR_OUTPUT_BUNDLE_PATH."


def _with_workspace_paths(prompt: str, *, two_turn: bool, text: bool = False) -> tuple[str, str | None]:
    """The task followed by where relative paths resolve, for a call launched in its own workspace. The result
    locator ends that block for a composed call; for a two-turn call it is contract text, returned to end the
    contract suffix instead (two-turn design D3). A change here must keep both places."""
    if text:
        return append_prompt_block(prompt,
            "Resolve typed workspace-relative input paths against ORCHESTRATOR_WORKSPACE_ROOT, not the process cwd."), None
    paths = ("Resolve typed workspace-relative input paths and declared relative output/artifact paths "
             "against the directory in ORCHESTRATOR_WORKSPACE_ROOT, not the process cwd. "
             "Keep those paths workspace-relative in returned values.")
    if two_turn:
        return append_prompt_block(prompt, paths), RESULT_LOCATOR
    return append_prompt_block(prompt, f"{paths} {RESULT_LOCATOR}"), None


def is_two_turn(node: Mapping[str, Any]) -> bool:
    """Whether a checked provider node delivers its contract in a second turn (`:delivery :two-turn`)."""
    delivery = (node.get("policy") or {}).get("delivery")
    return isinstance(delivery, Mapping) and delivery.get("v") == "two-turn"
