"""Stateless request/manifest loaders, field validators, and io leaf helpers for the Workflow Lisp build.

Extracted from build.py. Pure functions — no design-delta coupling, no build-state.
Imported by build.py and build_artifacts.py; imports nothing from them.

Contract: see docs/plans/2026-07-07-build-module-split.md (build.py split). Behavior is
byte-identical to the pre-split build.py definitions.
"""

from __future__ import annotations

import errno
import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, fields, is_dataclass
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING, Any

from orchestrator._common.safe_tree import resolve_path_preserving_fd
from .command_boundaries import (
    CertifiedAdapterBinding,
    CertifiedAdapterInputField,
    ExternalToolBinding,
    PROMOTED_CALL_REQUIRED_METADATA_FIELDS,
    TransitionBindingMetadata,
    ViewBindingMetadata,
)
from .diagnostics import LispFrontendCompileError, LispFrontendDiagnostic
from .reader import SourceReadTrace, source_path
from .spans import SourcePosition, SourceSpan
from .workflows import normalize_public_prompt_extern_binding, prompt_extern_source_payload

if TYPE_CHECKING:
    from .build import FrontendBuildRequest


@dataclass(frozen=True)
class ConfigurationReadRecord:
    """One exact JSON configuration-file read observed by a build trace."""

    canonical_path: Path
    revision: str
    ordinal: int


class ConfigurationReadTrace:
    """Ordered JSON configuration reads with fail-closed revision consistency."""

    def __init__(self) -> None:
        self._records: list[ConfigurationReadRecord] = []
        self._revisions_by_path: dict[Path, str] = {}

    @property
    def records(self) -> tuple[ConfigurationReadRecord, ...]:
        """Return immutable records in physical-read order."""

        return tuple(self._records)

    @property
    def revision_vector(self) -> tuple[tuple[Path, str], ...]:
        """Return unique canonical paths and revisions in path order."""

        return tuple(
            sorted(
                self._revisions_by_path.items(),
                key=lambda item: item[0].as_posix(),
            )
        )

    @property
    def revision_conflict_paths(self) -> tuple[Path, ...]:
        """Return paths whose ordered records contain conflicting revisions."""

        first_revision_by_path: dict[Path, str] = {}
        conflicts: list[Path] = []
        for record in self._records:
            first_revision = first_revision_by_path.setdefault(
                record.canonical_path,
                record.revision,
            )
            if (
                first_revision != record.revision
                and record.canonical_path not in conflicts
            ):
                conflicts.append(record.canonical_path)
        return tuple(conflicts)

    def _record(
        self,
        *,
        canonical_path: Path,
        revision: str,
    ) -> ConfigurationReadRecord:
        record = ConfigurationReadRecord(
            canonical_path=canonical_path,
            revision=revision,
            ordinal=len(self._records),
        )
        self._records.append(record)
        previous_revision = self._revisions_by_path.setdefault(
            canonical_path,
            revision,
        )
        if previous_revision != revision:
            raise RuntimeError(
                f"configuration `{canonical_path}` changed during one configuration read trace"
            )
        return record


def _resolve_request(request: FrontendBuildRequest, trace: SourceReadTrace | None = None) -> FrontendBuildRequest:
    from .build import FrontendBuildRequest

    workspace_root = resolve_path_preserving_fd(
        request.workspace_root or Path.cwd()
    )
    entry = source_path(request.source_path, trace)
    pinned = trace is not None and trace.pinned is not None
    if not pinned and not entry.exists():
        raise LispFrontendCompileError(
            (
                _cli_request_diagnostic(
                    code="workflow_lisp_cli_input_missing",
                    message="workflow Lisp entrypoint does not exist",
                    path=entry,
                ),
            )
        )
    source_roots = tuple(
        Path(root) if pinned else resolve_path_preserving_fd(root) for root in request.source_roots
    )
    return FrontendBuildRequest(
        source_path=entry,
        source_roots=source_roots,
        entry_workflow=request.entry_workflow,
        boundary_admission_profile=request.boundary_admission_profile,
        provider_externs_path=resolve_path_preserving_fd(
            request.provider_externs_path)
        if request.provider_externs_path else None,
        prompt_externs_path=resolve_path_preserving_fd(
            request.prompt_externs_path)
        if request.prompt_externs_path else None,
        imported_workflow_bundles_path=resolve_path_preserving_fd(
            request.imported_workflow_bundles_path)
        if request.imported_workflow_bundles_path else None,
        command_boundaries_path=resolve_path_preserving_fd(
            request.command_boundaries_path)
        if request.command_boundaries_path else None,
        workspace_root=workspace_root,
        lint_profile=request.lint_profile,
    )


def _require_build_path_within_workspace(
    path: Path,
    *,
    workspace_root: Path,
) -> None:
    """Reject a build destination if following symlinks leaves WORKSPACE."""

    # ponytail: path checks leave a symlink-swap race; use descriptor-rooted
    # publication if concurrent hostile mutation must be covered.
    try:
        workspace = Path(workspace_root).resolve(strict=False)
        resolved_path = Path(path).resolve(strict=False)
        resolved_path.relative_to(workspace)
    except (OSError, RuntimeError, ValueError) as exc:
        raise LispFrontendCompileError(
            (
                _cli_request_diagnostic(
                    code="workflow_lisp_build_path_escapes_workspace",
                    message=(
                        f"build output path `{path}` does not resolve within "
                        f"WORKSPACE `{workspace_root}`"
                    ),
                    path=Path(path),
                    notes=(
                        "build output paths must stay under WORKSPACE "
                        "after following symlinks",
                    ),
                ),
            )
        ) from exc


def _load_string_mapping(
    manifest_path: Path | None,
    *,
    label: str,
    configuration_read_trace: ConfigurationReadTrace | None = None,
) -> Mapping[str, str]:
    if manifest_path is None:
        return {}
    payload = _load_json_file(
        manifest_path,
        label=label,
        configuration_read_trace=configuration_read_trace,
    )
    if not isinstance(payload, Mapping):
        raise LispFrontendCompileError(
            (
                _cli_request_diagnostic(
                    code="workflow_lisp_manifest_invalid",
                    message=f"{label} must be a JSON object",
                    path=manifest_path,
                ),
            )
        )
    entries: dict[str, str] = {}
    for key, value in payload.items():
        if not isinstance(key, str) or not key or not isinstance(value, str):
            raise LispFrontendCompileError(
                (
                    _cli_request_diagnostic(
                        code="workflow_lisp_manifest_invalid",
                        message=f"{label} entries must map non-empty string names to string values",
                        path=manifest_path,
                    ),
                )
            )
        entries[key] = value
    return entries


def _load_prompt_extern_mapping(
    manifest_path: Path | None,
    *,
    configuration_read_trace: ConfigurationReadTrace | None = None,
) -> Mapping[str, str | dict[str, str]]:
    if manifest_path is None:
        return {}
    payload = _load_json_file(
        manifest_path,
        label="prompt externs manifest",
        configuration_read_trace=configuration_read_trace,
    )
    if not isinstance(payload, Mapping):
        raise LispFrontendCompileError(
            (
                _cli_request_diagnostic(
                    code="workflow_lisp_manifest_invalid",
                    message="prompt externs manifest must be a JSON object",
                    path=manifest_path,
                ),
            )
        )
    entries: dict[str, str | dict[str, str]] = {}
    for key, value in payload.items():
        if not isinstance(key, str) or not key:
            raise LispFrontendCompileError(
                (
                    _cli_request_diagnostic(
                        code="workflow_lisp_manifest_invalid",
                        message="prompt externs manifest entries must use non-empty string names",
                        path=manifest_path,
                    ),
                )
            )
        try:
            binding = normalize_public_prompt_extern_binding(key, value)
        except (TypeError, ValueError):
            raise LispFrontendCompileError(
                (
                    _cli_request_diagnostic(
                        code="workflow_lisp_manifest_invalid",
                        message=(
                            "prompt externs manifest entries must map non-empty string names to string values "
                            "or objects with exactly one of `asset_file` or `input_file`"
                        ),
                        path=manifest_path,
                    ),
                )
            ) from None
        entries[key] = binding.path if binding.source_kind == "asset_file" and isinstance(value, str) else prompt_extern_source_payload(binding)
    return entries


def _load_command_boundaries_manifest_payload(
    manifest_path: Path | None,
    *,
    configuration_read_trace: ConfigurationReadTrace | None = None,
) -> Mapping[str, object]:
    if manifest_path is None:
        return {}
    payload = _load_json_file(
        manifest_path,
        label="command boundaries manifest",
        configuration_read_trace=configuration_read_trace,
    )
    if not isinstance(payload, Mapping):
        raise LispFrontendCompileError(
            (
                _cli_request_diagnostic(
                    code="command_boundary_manifest_invalid",
                    message="command boundaries manifest must be a JSON object",
                    path=manifest_path,
                ),
            )
        )
    entries: dict[str, object] = {}
    for name, raw_entry in payload.items():
        if not isinstance(name, str) or not name:
            raise LispFrontendCompileError(
                (
                    _cli_request_diagnostic(
                        code="command_boundary_manifest_invalid",
                        message="command boundaries manifest entries must use non-empty string names",
                        path=manifest_path,
                    ),
                )
            )
        entries[name] = raw_entry
    return entries


def _parse_command_boundaries_manifest(
    payload: Mapping[str, object],
    *,
    manifest_path: Path | None,
) -> Mapping[str, ExternalToolBinding | CertifiedAdapterBinding]:
    rows = payload
    shared_closure: tuple[str, ...] | None = None
    schema = payload.get("$schema")
    if isinstance(schema, str):
        if schema != "workflow-command-boundaries.v1":
            raise LispFrontendCompileError(
                (
                    _cli_request_diagnostic(
                        code="command_boundary_manifest_invalid",
                        message=f"unsupported command boundaries manifest schema `{schema}`",
                        path=manifest_path,
                    ),
                )
            )
        if set(payload) != {"$schema", "shared_closure", "commands"}:
            raise LispFrontendCompileError(
                (
                    _cli_request_diagnostic(
                        code="command_boundary_manifest_invalid",
                        message="shared command boundaries manifest requires exactly `$schema`, `shared_closure`, and `commands`",
                        path=manifest_path,
                    ),
                )
            )
        commands = payload["commands"]
        if not isinstance(commands, Mapping):
            raise LispFrontendCompileError(
                (
                    _cli_request_diagnostic(
                        code="command_boundary_manifest_invalid",
                        message="`commands` in shared command boundaries manifest must be an object",
                        path=manifest_path,
                    ),
                )
            )
        rows = commands
        for name in rows:
            if not isinstance(name, str) or not name:
                raise LispFrontendCompileError(
                    (
                        _cli_request_diagnostic(
                            code="command_boundary_manifest_invalid",
                            message="shared command boundaries entries must use non-empty string names",
                            path=manifest_path,
                        ),
                    )
                )
        shared_closure = _require_closure_array(
            payload["shared_closure"],
            binding_name="manifest",
            field_name="shared_closure",
            manifest_path=manifest_path,
        )

    bindings: dict[str, ExternalToolBinding | CertifiedAdapterBinding] = {}
    for name, raw_entry in rows.items():
        if not isinstance(raw_entry, Mapping):
            raise LispFrontendCompileError(
                (
                    _cli_request_diagnostic(
                        code="command_boundary_manifest_invalid",
                        message=f"manifest entry for `{name}` must be a JSON object",
                        path=manifest_path or Path(name),
                    ),
                )
            )
        stable_command = _require_string_array(
            raw_entry.get("stable_command", ()),
            field_name="stable_command",
            binding_name=name,
            manifest_path=manifest_path,
        )
        kind = raw_entry.get("kind", "external_tool")
        if not isinstance(kind, str) or not kind:
            raise LispFrontendCompileError(
                (
                    _cli_request_diagnostic(
                        code="command_boundary_manifest_invalid",
                        message=f"`kind` for `{name}` must be a non-empty string",
                        path=manifest_path or Path(name),
                    ),
                )
            )
        local_closure = (
            _require_closure_array(
                raw_entry["closure"],
                binding_name=name,
                manifest_path=manifest_path,
            )
            if "closure" in raw_entry
            else (() if shared_closure is not None else None)
        )
        closure = (
            shared_closure + local_closure
            if shared_closure is not None and local_closure is not None
            else local_closure
        )
        frozen = _require_frozen_field(raw_entry, kind=kind, closure=closure, binding_name=name,
                                       manifest_path=manifest_path)
        if kind == "external_tool":
            bindings[name] = ExternalToolBinding(
                name=name,
                stable_command=stable_command,
                closure=closure,
                frozen=frozen,
                must_not_repeat=_require_boolean_field(
                    raw_entry.get("must_not_repeat", False),
                    field_name="must_not_repeat",
                    binding_name=name,
                    manifest_path=manifest_path,
                ),
                retirement_class=_require_optional_string_field(
                    raw_entry.get("retirement_class"),
                    field_name="retirement_class",
                    binding_name=name,
                    manifest_path=manifest_path,
                ),
                retirement_label=_require_optional_string_field(
                    raw_entry.get("retirement_label"),
                    field_name="retirement_label",
                    binding_name=name,
                    manifest_path=manifest_path,
                ),
                replacement_surface=_require_optional_string_field(
                    raw_entry.get("replacement_surface"),
                    field_name="replacement_surface",
                    binding_name=name,
                    manifest_path=manifest_path,
                ),
                bridge_owner=_require_optional_string_field(
                    raw_entry.get("bridge_owner"),
                    field_name="bridge_owner",
                    binding_name=name,
                    manifest_path=manifest_path,
                ),
                expiry_condition=_require_optional_string_field(
                    raw_entry.get("expiry_condition"),
                    field_name="expiry_condition",
                    binding_name=name,
                    manifest_path=manifest_path,
                ),
                evidence_refs=_require_optional_string_array(
                    raw_entry.get("evidence_refs"),
                    field_name="evidence_refs",
                    binding_name=name,
                    manifest_path=manifest_path,
                ),
                retirement_status=_require_optional_string_field(
                    raw_entry.get("retirement_status"),
                    field_name="retirement_status",
                    binding_name=name,
                    manifest_path=manifest_path,
                ),
            )
            continue
        if kind == "certified_adapter":
            declared_promoted_fields = frozenset(
                key
                for key in PROMOTED_CALL_REQUIRED_METADATA_FIELDS
                if key in raw_entry
            )
            bindings[name] = CertifiedAdapterBinding(
                name=name,
                stable_command=stable_command,
                closure=closure,
                must_not_repeat=_require_boolean_field(
                    raw_entry.get("must_not_repeat", False),
                    field_name="must_not_repeat",
                    binding_name=name,
                    manifest_path=manifest_path,
                ),
                input_contract=_require_mapping_field(
                    raw_entry.get("input_contract", {}),
                    field_name="input_contract",
                    binding_name=name,
                    manifest_path=manifest_path,
                ),
                output_type_name=_require_string_field(
                    raw_entry.get("output_type_name", ""),
                    field_name="output_type_name",
                    binding_name=name,
                    manifest_path=manifest_path,
                ),
                effects=_require_string_array(
                    raw_entry.get("effects", ()),
                    field_name="effects",
                    binding_name=name,
                    manifest_path=manifest_path,
                ),
                path_safety=_require_mapping_field(
                    raw_entry.get("path_safety", {}),
                    field_name="path_safety",
                    binding_name=name,
                    manifest_path=manifest_path,
                ),
                source_map_behavior=_require_string_field(
                    raw_entry.get("source_map_behavior", ""),
                    field_name="source_map_behavior",
                    binding_name=name,
                    manifest_path=manifest_path,
                ),
                fixture_ids=_require_string_array(
                    raw_entry.get("fixture_ids", ()),
                    field_name="fixture_ids",
                    binding_name=name,
                    manifest_path=manifest_path,
                ),
                negative_fixture_ids=_require_string_array(
                    raw_entry.get("negative_fixture_ids", ()),
                    field_name="negative_fixture_ids",
                    binding_name=name,
                    manifest_path=manifest_path,
                ),
                behavior_class=_require_optional_string_field(
                    raw_entry.get("behavior_class"),
                    field_name="behavior_class",
                    binding_name=name,
                    manifest_path=manifest_path,
                ),
                input_signature=_require_input_signature(
                    raw_entry.get("input_signature", ()),
                    binding_name=name,
                    manifest_path=manifest_path,
                ),
                artifact_contracts=_require_string_array(
                    raw_entry.get("artifact_contracts", ()),
                    field_name="artifact_contracts",
                    binding_name=name,
                    manifest_path=manifest_path,
                ),
                state_writes=_require_string_array(
                    raw_entry.get("state_writes", ()),
                    field_name="state_writes",
                    binding_name=name,
                    manifest_path=manifest_path,
                ),
                error_codes=_require_string_array(
                    raw_entry.get("error_codes", ()),
                    field_name="error_codes",
                    binding_name=name,
                    manifest_path=manifest_path,
                ),
                owner_module=_require_optional_string_field(
                    raw_entry.get("owner_module"),
                    field_name="owner_module",
                    binding_name=name,
                    manifest_path=manifest_path,
                ),
                replacement_path=_require_optional_string_field(
                    raw_entry.get("replacement_path"),
                    field_name="replacement_path",
                    binding_name=name,
                    manifest_path=manifest_path,
                ),
                invocation_protocol=_require_optional_string_field(
                    raw_entry.get("invocation_protocol"),
                    field_name="invocation_protocol",
                    binding_name=name,
                    manifest_path=manifest_path,
                ),
                transition_binding=_require_transition_binding(
                    raw_entry.get("transition_binding"),
                    binding_name=name,
                    manifest_path=manifest_path,
                ),
                view_binding=_require_view_binding(
                    raw_entry.get("view_binding"),
                    binding_name=name,
                    manifest_path=manifest_path,
                ),
                declared_promoted_fields=declared_promoted_fields,
                retirement_class=_require_optional_string_field(
                    raw_entry.get("retirement_class"),
                    field_name="retirement_class",
                    binding_name=name,
                    manifest_path=manifest_path,
                ),
                retirement_label=_require_optional_string_field(
                    raw_entry.get("retirement_label"),
                    field_name="retirement_label",
                    binding_name=name,
                    manifest_path=manifest_path,
                ),
                replacement_surface=_require_optional_string_field(
                    raw_entry.get("replacement_surface"),
                    field_name="replacement_surface",
                    binding_name=name,
                    manifest_path=manifest_path,
                ),
                bridge_owner=_require_optional_string_field(
                    raw_entry.get("bridge_owner"),
                    field_name="bridge_owner",
                    binding_name=name,
                    manifest_path=manifest_path,
                ),
                expiry_condition=_require_optional_string_field(
                    raw_entry.get("expiry_condition"),
                    field_name="expiry_condition",
                    binding_name=name,
                    manifest_path=manifest_path,
                ),
                evidence_refs=_require_optional_string_array(
                    raw_entry.get("evidence_refs"),
                    field_name="evidence_refs",
                    binding_name=name,
                    manifest_path=manifest_path,
                ),
                retirement_status=_require_optional_string_field(
                    raw_entry.get("retirement_status"),
                    field_name="retirement_status",
                    binding_name=name,
                    manifest_path=manifest_path,
                ),
            )
            continue
        raise LispFrontendCompileError(
            (
                _cli_request_diagnostic(
                    code="command_boundary_manifest_invalid",
                    message=f"unsupported command boundary kind `{kind}` for `{name}`",
                    path=manifest_path,
                ),
            )
        )
    return bindings


def _require_closure_array(
    value: object,
    *,
    binding_name: str,
    manifest_path: Path | None,
    field_name: str = "closure",
) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)) or any(
        not isinstance(path, str) or not path or "\x00" in path for path in value
    ):
        raise LispFrontendCompileError(
            (
                _cli_request_diagnostic(
                    code="command_boundary_manifest_invalid",
                    message=f"`{field_name}` for `{binding_name}` must be an array of nonempty literal paths without NUL",
                    path=manifest_path or Path(binding_name),
                ),
            )
        )
    return tuple(value)


def _require_string_array(
    value: object,
    *,
    field_name: str,
    binding_name: str,
    manifest_path: Path | None,
) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)) or any(not isinstance(item, str) for item in value):
        raise LispFrontendCompileError(
            (
                _cli_request_diagnostic(
                    code="command_boundary_manifest_invalid",
                    message=f"`{field_name}` for `{binding_name}` must be an array of strings",
                    path=manifest_path or Path(binding_name),
                ),
            )
        )
    return tuple(value)


def _require_optional_string_array(
    value: object,
    *,
    field_name: str,
    binding_name: str,
    manifest_path: Path | None,
) -> tuple[str, ...]:
    if value is None:
        return ()
    return _require_string_array(
        value,
        field_name=field_name,
        binding_name=binding_name,
        manifest_path=manifest_path,
    )


def _require_mapping_field(
    value: object,
    *,
    field_name: str,
    binding_name: str,
    manifest_path: Path | None,
) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise LispFrontendCompileError(
            (
                _cli_request_diagnostic(
                    code="command_boundary_manifest_invalid",
                    message=f"`{field_name}` for `{binding_name}` must be a JSON object",
                    path=manifest_path or Path(binding_name),
                ),
            )
        )
    return dict(value)


def _require_boolean_field(
    value: object,
    *,
    field_name: str,
    binding_name: str,
    manifest_path: Path | None,
) -> bool:
    if type(value) is not bool:
        raise LispFrontendCompileError(
            (
                _cli_request_diagnostic(
                    code="command_boundary_manifest_invalid",
                    message=f"`{field_name}` for `{binding_name}` must be a boolean",
                    path=manifest_path or Path(binding_name),
                ),
            )
        )
    return value


def _require_frozen_field(
    raw_entry: Mapping[str, object],
    *,
    kind: str,
    closure: tuple[str, ...] | None,
    binding_name: str,
    manifest_path: Path | None,
) -> bool:
    """`frozen` (design attested_runs F1): a boolean, true only on an external tool row whose closure has an entry."""
    frozen = _require_boolean_field(raw_entry.get("frozen", False), field_name="frozen",
                                    binding_name=binding_name, manifest_path=manifest_path)
    if frozen and (kind != "external_tool" or not closure):
        raise LispFrontendCompileError(
            (
                _cli_request_diagnostic(
                    code="command_boundary_manifest_invalid",
                    message=f"`frozen` for `{binding_name}` needs an external_tool row with a nonempty closure",
                    path=manifest_path or Path(binding_name),
                ),
            )
        )
    return frozen


def _require_string_field(
    value: object,
    *,
    field_name: str,
    binding_name: str,
    manifest_path: Path | None,
) -> str:
    if not isinstance(value, str):
        raise LispFrontendCompileError(
            (
                _cli_request_diagnostic(
                    code="command_boundary_manifest_invalid",
                    message=f"`{field_name}` for `{binding_name}` must be a string",
                    path=manifest_path or Path(binding_name),
                ),
            )
        )
    return value


def _require_optional_string_field(
    value: object,
    *,
    field_name: str,
    binding_name: str,
    manifest_path: Path | None,
) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise LispFrontendCompileError(
            (
                _cli_request_diagnostic(
                    code="command_boundary_manifest_invalid",
                    message=f"`{field_name}` for `{binding_name}` must be a string or null",
                    path=manifest_path or Path(binding_name),
                ),
            )
        )
    return value


def _require_input_signature(
    value: object,
    *,
    binding_name: str,
    manifest_path: Path | None,
) -> tuple[CertifiedAdapterInputField, ...]:
    if not isinstance(value, (list, tuple)):
        raise LispFrontendCompileError(
            (
                _cli_request_diagnostic(
                    code="command_boundary_manifest_invalid",
                    message=f"`input_signature` for `{binding_name}` must be an array of objects",
                    path=manifest_path or Path(binding_name),
                ),
            )
        )
    fields: list[CertifiedAdapterInputField] = []
    for index, item in enumerate(value):
        if not isinstance(item, Mapping):
            raise LispFrontendCompileError(
                (
                    _cli_request_diagnostic(
                        code="command_boundary_manifest_invalid",
                        message=f"`input_signature[{index}]` for `{binding_name}` must be a JSON object",
                        path=manifest_path or Path(binding_name),
                    ),
                )
            )
        name = _require_string_field(
            item.get("name", ""),
            field_name=f"input_signature[{index}].name",
            binding_name=binding_name,
            manifest_path=manifest_path,
        )
        type_name = _require_string_field(
            item.get("type_name", ""),
            field_name=f"input_signature[{index}].type_name",
            binding_name=binding_name,
            manifest_path=manifest_path,
        )
        required = item.get("required", True)
        if not isinstance(required, bool):
            raise LispFrontendCompileError(
                (
                    _cli_request_diagnostic(
                        code="command_boundary_manifest_invalid",
                        message=f"`input_signature[{index}].required` for `{binding_name}` must be a boolean",
                        path=manifest_path or Path(binding_name),
                    ),
                )
            )
        transport_key = _require_string_field(
            item.get("transport_key", ""),
            field_name=f"input_signature[{index}].transport_key",
            binding_name=binding_name,
            manifest_path=manifest_path,
        )
        fields.append(
            CertifiedAdapterInputField(
                name=name,
                type_name=type_name,
                required=required,
                transport_key=transport_key,
            )
        )
    return tuple(fields)


def _require_transition_binding(
    value: object,
    *,
    binding_name: str,
    manifest_path: Path | None,
) -> TransitionBindingMetadata | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise LispFrontendCompileError(
            (
                _cli_request_diagnostic(
                    code="command_boundary_manifest_invalid",
                    message=f"`transition_binding` for `{binding_name}` must be an object",
                    path=manifest_path or Path(binding_name),
                ),
            )
        )
    return TransitionBindingMetadata(
        transition_name=_require_string_field(
            value.get("transition_name", ""),
            field_name="transition_binding.transition_name",
            binding_name=binding_name,
            manifest_path=manifest_path,
        ),
        resource_kind=_require_string_field(
            value.get("resource_kind", ""),
            field_name="transition_binding.resource_kind",
            binding_name=binding_name,
            manifest_path=manifest_path,
        ),
        contract_role=_require_string_field(
            value.get("contract_role", ""),
            field_name="transition_binding.contract_role",
            binding_name=binding_name,
            manifest_path=manifest_path,
        ),
        backend_selector=_require_string_field(
            value.get("backend_selector", ""),
            field_name="transition_binding.backend_selector",
            binding_name=binding_name,
            manifest_path=manifest_path,
        ),
    )


def _require_view_binding(
    value: object,
    *,
    binding_name: str,
    manifest_path: Path | None,
) -> ViewBindingMetadata | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise LispFrontendCompileError(
            (
                _cli_request_diagnostic(
                    code="command_boundary_manifest_invalid",
                    message=f"`view_binding` for `{binding_name}` must be an object",
                    path=manifest_path or Path(binding_name),
                ),
            )
        )
    renderer_version = value.get("renderer_version")
    if not isinstance(renderer_version, int):
        raise LispFrontendCompileError(
            (
                _cli_request_diagnostic(
                    code="command_boundary_manifest_invalid",
                    message=f"`view_binding.renderer_version` for `{binding_name}` must be an integer",
                    path=manifest_path or Path(binding_name),
                ),
            )
        )
    return ViewBindingMetadata(
        view_name=_require_string_field(
            value.get("view_name", ""),
            field_name="view_binding.view_name",
            binding_name=binding_name,
            manifest_path=manifest_path,
        ),
        renderer_id=_require_string_field(
            value.get("renderer_id", ""),
            field_name="view_binding.renderer_id",
            binding_name=binding_name,
            manifest_path=manifest_path,
        ),
        renderer_version=renderer_version,
        contract_role=_require_string_field(
            value.get("contract_role", ""),
            field_name="view_binding.contract_role",
            binding_name=binding_name,
            manifest_path=manifest_path,
        ),
    )


def _load_json_file(
    path: Path,
    *,
    label: str,
    configuration_read_trace: ConfigurationReadTrace | None = None,
) -> Any:
    canonical_path = resolve_path_preserving_fd(path)
    try:
        raw_bytes = canonical_path.read_bytes()
    except FileNotFoundError as exc:
        if configuration_read_trace is not None:
            configuration_read_trace._record(
                canonical_path=canonical_path,
                revision="missing",
            )
        raise LispFrontendCompileError(
            (
                _cli_request_diagnostic(
                    code="workflow_lisp_manifest_missing",
                    message=f"{label} does not exist",
                    path=path,
                ),
            )
        ) from exc
    except OSError:
        if configuration_read_trace is not None:
            configuration_read_trace._record(
                canonical_path=canonical_path,
                revision="unreadable",
            )
        raise

    revision = f"sha256:{hashlib.sha256(raw_bytes).hexdigest()}"
    if configuration_read_trace is not None:
        configuration_read_trace._record(
            canonical_path=canonical_path,
            revision=revision,
        )
    decoded_text = raw_bytes.decode("utf-8", errors="strict")
    parser_text = decoded_text.replace("\r\n", "\n").replace("\r", "\n")
    try:
        return json.loads(parser_text)
    except json.JSONDecodeError as exc:
        raise LispFrontendCompileError(
            (
                _cli_request_diagnostic(
                    code="workflow_lisp_manifest_invalid_json",
                    message=f"{label} must contain valid JSON",
                    path=path,
                    line=exc.lineno,
                    column=exc.colno,
                    offset=exc.pos,
                    notes=(exc.msg,),
                ),
            )
        ) from exc


def _resolve_manifest_relative_path(manifest_path: Path, entry_path: str) -> Path:
    candidate = Path(entry_path)
    if not candidate.is_absolute():
        try:
            candidate = (manifest_path.parent / candidate).resolve()
        except RuntimeError as exc:
            raise OSError(errno.ELOOP, str(exc), str(manifest_path.parent / candidate)) from exc
    return candidate


def _sha256_path(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _cli_request_diagnostic(
    *,
    code: str,
    message: str,
    path: Path,
    line: int = 1,
    column: int = 1,
    offset: int = 0,
    notes: tuple[str, ...] = (),
) -> LispFrontendDiagnostic:
    return LispFrontendDiagnostic(
        code=code,
        message=message,
        span=SourceSpan(
            start=SourcePosition(path=str(path), line=line, column=column, offset=offset),
            end=SourcePosition(path=str(path), line=line, column=column, offset=offset),
        ),
        notes=notes,
        phase="cli_request",
    )


def _json_data(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Mapping):
        return {str(key): _json_data(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_json_data(item) for item in value]
    if isinstance(value, list):
        return [_json_data(item) for item in value]
    if is_dataclass(value):
        payload: dict[str, Any] = {}
        for field in fields(value):
            item = getattr(value, field.name)
            if field.metadata.get("json_omit_legacy"):
                continue
            if field.metadata.get("json_omit_always"):
                continue
            if field.metadata.get("json_omit_if_none") and item is None:
                continue
            if field.metadata.get("json_omit_if_empty") and not item:
                continue
            value_attr = field.metadata.get("json_value_attr")
            if isinstance(value_attr, str):
                item = getattr(item, value_attr)
            name = field.metadata.get("json_name", field.name)
            payload[str(name)] = _json_data(item)
        return payload
    if hasattr(value, "__dict__"):
        return {
            key: _json_data(item)
            for key, item in vars(value).items()
            if not key.startswith("_")
        }
    return repr(value)
