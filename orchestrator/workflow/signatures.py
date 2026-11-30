"""Workflow-boundary input/output contract helpers."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Mapping

from orchestrator.contracts.output_contract import OutputContractError, validate_contract_value


class WorkflowSignatureError(ValueError):
    """Raised when workflow-boundary input/output contracts fail."""

    def __init__(self, message: str, *, context: Dict[str, Any]):
        self.error = {
            "type": "contract_violation",
            "message": message,
            "context": context,
        }
        super().__init__(message)


def _binding_failure(context: Dict[str, Any]) -> WorkflowSignatureError:
    """`Workflow input binding failed: <why>`, naming the input, built from the error's context."""
    reason = context["reason"]
    if reason == "unknown_inputs":
        why = "the workflow declares no input named " + ", ".join(repr(name) for name in context["inputs"])
    elif reason == "missing_required_input":
        why = f"input {context['input']!r} is missing: it is required and has no default"
    else:
        why = "; ".join(_violation_text(context["input"], violation) for violation in context["violations"])
    return WorkflowSignatureError(f"Workflow input binding failed: {why}", context=context)


def _violation_text(name: str, violation: Mapping[str, Any]) -> str:
    detail = violation.get("context") or {}
    if violation["type"] == "float_not_finite":
        return f"float_not_finite: input '{name}' is {detail['value']}, not a finite Float"
    return f"input {name!r} is invalid: {violation['type']}: {detail.get('error') or violation['message']}"


def bind_workflow_inputs(
    input_specs: Mapping[str, Dict[str, Any]] | None,
    provided_inputs: Mapping[str, Any] | None,
    workspace: Path,
    *,
    finite_floats: bool = False,
) -> Dict[str, Any]:
    """Bind and validate workflow inputs from CLI/runtime values.

    `finite_floats` refuses a non-finite `Float` input with `float_not_finite`
    (numeric surface N6); the caller derives it from the workflow's target.
    """
    specs = dict(input_specs or {})
    raw_inputs = dict(provided_inputs or {})
    bound_inputs: Dict[str, Any] = {}

    unexpected = sorted(name for name in raw_inputs if name not in specs)
    if unexpected:
        raise _binding_failure({
            "scope": "workflow_inputs",
            "reason": "unknown_inputs",
            "inputs": unexpected,
        })

    for name, spec in specs.items():
        if name in raw_inputs:
            candidate = raw_inputs[name]
        elif "default" in spec:
            candidate = spec["default"]
        elif spec.get("required", True):
            raise _binding_failure({
                "scope": "workflow_inputs",
                "input": name,
                "reason": "missing_required_input",
            })
        else:
            continue

        try:
            bound_inputs[name] = validate_contract_value(
                candidate,
                spec,
                workspace=workspace,
                finite_floats=finite_floats,
            )
        except OutputContractError as exc:
            raise _binding_failure({
                "scope": "workflow_inputs",
                "input": name,
                "reason": "invalid_value",
                "violations": exc.violations,
            }) from exc

    return bound_inputs
