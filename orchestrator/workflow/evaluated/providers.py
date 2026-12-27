"""Resolve the file inputs captured by one checked provider effect."""

from __future__ import annotations

from contextlib import ExitStack
from dataclasses import asdict, dataclass, field, replace
from functools import partial
from hashlib import sha256
import json
import logging
import math
import os
import re
import sys
import time
from pathlib import Path
from types import MappingProxyType, SimpleNamespace
from typing import Any, Mapping, Sequence

from orchestrator.deps.content_snapshot import (
    DependencyContentSnapshot,
    snapshot_content_dependencies_with_sha256,
)
from orchestrator.deps.resolver import DependencyResolver
from orchestrator.workflow.assets import WorkflowAssetResolver
from orchestrator.workflow.prompting import CanonicalPromptCut, PromptComposer
from orchestrator.workflow.evaluated.values import EvaluatedValue
from orchestrator.workflow.evaluated.provider_io import WorkflowIOReader
from orchestrator.contracts.closed_program.sites import _effect_value_children
from orchestrator.workflow.run_ref.contracts import canonical_sha256
from orchestrator.workflow.workspace_files import AttemptStream, WorkspaceFiles
from orchestrator.providers.adapters import owner_for_cli
from orchestrator.providers.executor import ProviderExecutor
from orchestrator.providers.registry import forks_in_tui
from orchestrator.providers.observation import ActivityStream, LabelledLines, terminal_safe_line
from orchestrator.providers.session_transport import create_session_transport_accumulator
from orchestrator.providers.usage import MERGE_RULES, is_codex_review, merged_usage, usage_from_stdout
from orchestrator.providers.types import (LiveOutput, OpenInput, ProviderParams, ProviderSessionMetadataMode,
                                          ProviderSessionMode, ProviderSessionRequest)
from orchestrator.contracts.output_contract import (
    ContractViolation, OutputContractError, validate_expected_outputs,
    validate_prompt_output_position_destinations,
)

from . import interactive_turns, operator_messages
from .attempt_processes import ATTEMPT_PROMPT_PATH_ENV
from .attempts import map_item
from .commands import CommandPerformerError, validate_effect_result
from .declaration import declaration_digest
from .prompts import (SLASH_DELIVERY_NAME, TEXT_DELIVERY_NAME, assemble_provider_prompt_with_cut, delivered_cut,
                      is_text_result, is_two_turn, provider_expected_outputs)


logger = logging.getLogger(__name__)
# `file/2-absolute` is the `file/2` text with the result file's absolute path on its `- path:` line: an agy fork call's
# rendering (fork design D9), since the fork's model takes the source's workspace as its place.
AGY_FORK_DELIVERY_NAME = "file/2-absolute"
FILE_DELIVERY_NAME = "file/2"  # the current file rendering for new ordinary provider rows
PHASED_DELIVERY_NAME = "file/1"  # the phased protocol retains its separator-inclusive contract cut
DELIVERY_SELECTORS = {"legacy": "legacy", "file/1": "file", "file/2": "file/2", AGY_FORK_DELIVERY_NAME: "file/2",
                      SLASH_DELIVERY_NAME: SLASH_DELIVERY_NAME, TEXT_DELIVERY_NAME: TEXT_DELIVERY_NAME}
DELIVERY_NAMES_BY_DIGEST = {canonical_sha256(name): name for name in DELIVERY_SELECTORS}


class ProviderPerformerError(RuntimeError):
    def __init__(self, code: str, message: str, *, exit_info=None, violations=None):
        self.code = code
        self.exit_info = exit_info
        self.violations = violations
        super().__init__(message)


def observer_reviewer_prompt(prompt: str) -> str:
    """Render before hashing observation input; retain the contract's native recovery path marker."""
    return prompt + ("\n\nReturn the JSON value required by the output contract as your final response. "
                     "The CLI saves it to the result path; your tools are read-only.")


@dataclass(frozen=True)
class ResolvedProviderInput:
    prompt: str     # as delivered: the result path absolute (`delivered_cut`)
    policy: Mapping[str, Any]
    input_parts: Mapping[str, str]
    expected_outputs: list[dict[str, Any]]
    canonical_cut: CanonicalPromptCut | None = None     # `prompt` as task and contract slices (phased, two-turn)
    digested_prompt: str | None = None      # as digested in `input_parts["prompt"]`: the result path as given (R3)
    restricted_profile: str | None = None
    wait_evidence: str | None = None


@dataclass(frozen=True)
class ProviderIOReads:
    """C6 text and raw-byte evidence, without the physical reader root."""

    source_kind: str | None
    source_path: str | None
    source_text: str | None
    source_sha256: str | None
    dependency_snapshot: DependencyContentSnapshot | None
    dependency_sha256s: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "dependency_sha256s", MappingProxyType(dict(self.dependency_sha256s))
        )


def resolve_provider_io(
    node: Mapping[str, Any],
    operands: Sequence[EvaluatedValue],
    *,
    workspace: Path,
    reader: WorkflowIOReader | None,
) -> ProviderIOReads:
    """Read one reached provider's source and dependency snapshot exactly once."""

    if node.get("class") not in {"provider", "provider_phased"}:
        raise TypeError("checked provider effect required")
    children = _effect_value_children(dict(node))
    if len(children) != len(operands) or not all(
        isinstance(value, EvaluatedValue) for value in operands
    ):
        raise ValueError("provider operands do not match the checked effect node")
    values = tuple(value.json_value() for value in operands)
    prompt = node.get("prompt")
    if not isinstance(prompt, Mapping):
        raise ValueError("checked provider prompt shape is invalid")

    source_kind, source_path, source_text, source_sha256 = _read_source(
        node, prompt, workspace=workspace, reader=reader
    )
    snapshot, digests = _snapshot_dependencies(node, values, Path(workspace))
    return ProviderIOReads(
        source_kind,
        source_path,
        source_text,
        source_sha256,
        snapshot,
        digests,
    )


def _read_source(node, prompt, *, workspace, reader):
    source_kind = prompt.get("source_kind")
    source_path = prompt.get("path")
    if source_kind is None and ("template" in prompt or "slash_command" in prompt):
        return None, None, None, None
    if source_kind not in {"asset_file", "input_file"}:
        raise ValueError("checked provider has no prompt source")
    if source_kind == "asset_file" and reader is None:
        raise ValueError("provider file read requires its checked reader")
    assets = None if reader is None else WorkflowAssetResolver(reader.workflow_path, logical_source=reader.logical_source)
    # A declared source that cannot be read refuses before `started`: no launch, no attempt.
    text, digest, error = PromptComposer(
        workspace=Path(workspace), asset_resolver=assets
    ).read_prompt_source_with_sha256(
        {source_kind: source_path},
        step_name=str(node.get("provider", "provider")),
        contract_violation_result=lambda _message, context: context,
    )
    if error is not None:
        raise ProviderPerformerError(error["reason"], f"{source_kind} {source_path}: {error['error']}")
    return source_kind, source_path, text, digest


def _snapshot_dependencies(node, values, workspace):
    required_rows, optional_rows = provider_dependency_rows(node, values)
    if not required_rows and not optional_rows:
        return None, {}
    resolved = DependencyResolver(str(workspace)).resolve_exact(
        required=required_rows, optional=optional_rows
    )
    return snapshot_content_dependencies_with_sha256(
        workspace, resolved.classified_rows
    )


def provider_dependency_rows(node, values):
    """`(name, path)` rows of `:doc` fills plus required, then optional, dependencies (C6)."""
    prompt = node["prompt"]
    fills = prompt.get("fills", ())
    dependencies = node.get("dependencies") or {}
    required = dependencies.get("required", ())
    optional = dependencies.get("optional", ())
    cursor = len(node.get("inputs", ()))
    fill_values = values[cursor : cursor + len(fills)]
    cursor += len(fills)
    required_values = values[cursor : cursor + len(required)]
    cursor += len(required)
    optional_values = values[cursor : cursor + len(optional)]
    required_rows = [
        (fill["name"], path)
        for fill, path in zip(fills, fill_values, strict=True)
        if fill.get("kind") == "doc"
    ]
    required_rows.extend(
        (f"required:{index}", path) for index, path in enumerate(required_values)
    )
    optional_rows = [
        (f"optional:{index}", path) for index, path in enumerate(optional_values)
    ]
    return required_rows, optional_rows


def resolve_provider_input(node, operands, *, workspace, reader, result_path, delivery_name, logical_workspace=False):
    """Capture a reached provider's request and all content-bound input parts.

    `delivery_name` selects the contract rendering or native slash dispatch and is
    recorded as the `delivery` part; None replays a row committed before the
    part existed: it renders `legacy` and records no part.

    `input_parts["prompt"]` digests the rendering whose result path line is `result_path` as given (R3, workspace
    relative). For a call launched outside the workspace root (`logical_workspace`), the prompt delivered, and written
    to `prompt.txt`, carries that path joined to the workspace on that one line (`delivered_cut`), so no CLI resolves
    it against its own working directory; every other call, and a `legacy` rendering, is sent the digested one.
    """
    reads = resolve_provider_io(node, operands, workspace=workspace, reader=reader)
    values = [value.json_value() for value in operands]
    fills = node["prompt"].get("fills", ())
    cursor = len(node["inputs"])
    fill_values = values[cursor : cursor + len(fills)]
    policy_count = len(node["policy"])
    policy_values = values[-policy_count:] if policy_count else ()
    policy = dict(zip(node["policy"], policy_values, strict=True))
    _check_timeout(policy, dict(zip(node["policy"], operands[len(operands) - policy_count:], strict=True)))
    cut = assemble_provider_prompt_with_cut(
        node, operands, source_text=reads.source_text,
        dependency_snapshot=reads.dependency_snapshot, result_path=result_path, logical_workspace=logical_workspace,
        delivery=DELIVERY_SELECTORS["legacy" if delivery_name is None else delivery_name],
    )
    prompt = cut.canonical_composed.decode("utf-8")
    dependency_rows = (
        [] if reads.dependency_snapshot is None
        else [asdict(row) for row in reads.dependency_snapshot.authored_rows]
    )
    parts = {
        "declaration": declaration_digest(node),
        "values": canonical_sha256(values),
        "policy": canonical_sha256(policy),
        "params": canonical_sha256({}),
        "prompt": "sha256:" + sha256(prompt.encode("utf-8")).hexdigest(),
        "dependency_rows": canonical_sha256(dependency_rows),
    }
    if delivery_name is not None:
        parts["delivery"] = canonical_sha256(delivery_name)
    if reads.source_kind is not None:
        parts[f"source:{reads.source_kind}:{reads.source_path}"] = reads.source_sha256
    parts.update({
        f"dependency:{path}": digest
        for path, digest in reads.dependency_sha256s.items()
    })
    if node["class"] == "provider_phased":
        if delivery_name != PHASED_DELIVERY_NAME or logical_workspace:
            raise ValueError("phased providers require file/1 rendering in a physical workspace")
        parts["phased_protocol"] = canonical_sha256("provider_phased_protocol_frame.v1")
        parts["phased_cut"] = canonical_sha256(asdict(cut.projection))
    if not logical_workspace or delivery_name in (None, "legacy", SLASH_DELIVERY_NAME, TEXT_DELIVERY_NAME):
        return ResolvedProviderInput(prompt, policy, parts, provider_expected_outputs(fills, fill_values), cut, prompt)
    sent = delivered_cut(cut, result_path, os.path.normpath(os.path.join(workspace, result_path)))
    return ResolvedProviderInput(sent.canonical_composed.decode("utf-8"), policy, parts,
                                 provider_expected_outputs(fills, fill_values), sent, prompt)


class ProviderTimeoutNonpositive(ProviderPerformerError):
    """`producers`: the steps whose results the value came from; `identity`: the refused step, set by the caller
    that knows it (`effect_inputs`), for the recovery lines."""

    def __init__(self, value, producers):
        super().__init__("provider_timeout_nonpositive", f"provider timeout must be positive; value={value}, minimum=1")
        self.producers = producers
        self.identity = None


def _check_timeout(policy, operands) -> None:
    """A timeout from a name or a field is checked here, before `started`; a literal one at compile time."""
    if policy.get("timeout_sec", 1) < 1:
        raise ProviderTimeoutNonpositive(policy["timeout_sec"], sorted(operands["timeout_sec"].dependencies))


def check_output_slots(node, resolved, *, workspace, result_path):
    """Refuse, before a fresh launch, output slots that collide (specs/io.md, provider output contracts).

    A slot named like an artifact the structured result has whatever the provider returns is
    `duplicate_artifact_name`; two slots, or a slot and the result bundle (`result_path`, workspace-relative), on
    one destination are `prompt_output_position_destination_collision`; a slot whose path leaves the workspace is
    `prompt_output_position_contract_mismatch`.
    """
    if is_text_result(node):
        return
    slots = {row["name"]: row["path"] for row in resolved.expected_outputs}
    clashing = sorted(set(slots) & _result_artifact_names(node["contract"]))
    if clashing:
        raise ProviderPerformerError(
            "duplicate_artifact_name", f"output slots named like structured result fields: {', '.join(clashing)}")
    try:
        validate_prompt_output_position_destinations(
            rendered_paths=slots, expected_outputs=resolved.expected_outputs,
            structured_output={"path": result_path, "contract_name": "__structured_result_bundle__"},
            workspace=Path(workspace), provider_subject=None,
        )
    except OutputContractError as exc:
        violation = exc.violations[0]
        context = violation["context"]
        message = (f"output slot {context['name']} path {context['rendered_path']} leaves the workspace"
                   if violation["type"] == "prompt_output_position_contract_mismatch"
                   else f"{violation['message']}: {context}")
        raise ProviderPerformerError(violation["type"], message) from exc


def _result_artifact_names(contract):
    """The names in every result the contract admits: a variant result's discriminant, its shared fields and the
    fields every variant has (a field of only some variants collides only when the provider returns one of them)."""
    payload = contract["payload"]
    if contract["kind"] != "variant_output":
        return {field["name"] for field in payload["fields"]}
    in_every_variant = set.intersection(
        *({field["name"] for field in variant["fields"]} for variant in payload["variants"].values()))
    return {payload["discriminant"]["name"], *(field["name"] for field in payload["shared_fields"]), *in_every_variant}


def provider_delivery_name_for_template(template) -> str:
    """`legacy` for OMP JSON transports (parent-materialized output), else the current file rendering."""
    omp = ProviderSessionMetadataMode.OMP_JSON_STDOUT.value
    session = template.session_support
    if template.command_metadata_mode == omp or (session is not None and session.metadata_mode == omp):
        return "legacy"
    return FILE_DELIVERY_NAME


def launch_provider(
    node, resolved, identity, *, executor: ProviderExecutor,
    attempt_files: WorkspaceFiles, workspace_files: WorkspaceFiles,
    result_path: str, stream_output: bool = False, launch_cwd=None, logical_workspace_root=None,
    session_request=None, observation_handle=None, control=None, usage_baseline=None, chat=False,
    on_progress=None, reviewer=False, restricted_profile=None, managed_io=None,
):
    """Prepare once, dispatch at most once, keep exclusive attempt evidence, and return the execution.

    `stream_output` tees the provider's stdout/stderr to this process's streams
    while it runs. `stdout.txt` and `stderr.txt` are created before the call and grow as its pipes deliver
    bytes (design V1); when it ends they hold the execution's stdout (its raw transport when it has one) and
    stderr. Inside a parallel map each console line carries the item's label (design V2). A call whose stdout is a
    Claude, Codex or `agy` transport also writes its readable stream to `activity.txt` (design V3).
    `session_request` selects the template's session command variant; `observation_handle` (owned and finalized
    by the caller) and `control` are forwarded to the executor. `usage_baseline` is the transport stdout of the
    launch that last ended the session this one resumes (an agent turn's predecessor), for the usage reader.
    `on_progress` receives scoped public evidence; `reviewer` is set only after checked watch ownership and
    reviewer preflight. Render `observer_reviewer_prompt` before freezing the reviewer's input digest.
    `chat` (open input: the default of `run`, not under `--no-chat`) launches a plain call whose template
    `opens_input` with its input kept open (design dashboard_chat I1): `messages/` (mode 0700) is created before
    the launch, and `messages/closed` before the input
    closes and before the attempt's terminal record (O2).
    """
    attempt_files.create("prompt.txt", resolved.prompt.encode("utf-8"), exclusive=True)
    messages = None
    try:
        if chat and managed_io is None and restricted_profile is None:
            messages = _chat_messages(executor, node, resolved, attempt_files, session_request)
        output = _AttemptOutput(attempt_files, identity, stream_output,
                                continued=_has_history(resolved.policy, session_request), baseline=usage_baseline)
        try:
            session_request = _session_source(executor, node, resolved, attempt_files, identity,
                                              cwd=launch_cwd or workspace_files.workspace,
                                              logical_workspace_root=logical_workspace_root) or session_request
            execution = _launch_once(node, resolved, output, session_request, executor=executor,
                                     cwd=launch_cwd or workspace_files.workspace, stream_output=stream_output,
                                     options=_launch_options(identity, logical_workspace_root, observation_handle,
                                                             control),
                                     open_input=_open_input(executor, node, messages,
                                                            partial(_show_operator, output, stream_output)),
                                     on_progress=on_progress, reviewer=reviewer, restricted_profile=restricted_profile,
                                     managed_io=managed_io)
        finally:
            output.close()
    except BaseException:
        _close_messages(messages, in_flight=True)      # the error already in flight is the attempt's
        raise
    _close_messages(messages)
    invocation = output.launches[-1][0]
    if (reviewer and invocation.metadata_mode == ProviderSessionMetadataMode.PI_JSON_STDOUT.value
            and execution.exit_code == 0 and execution.error is None and execution.provider_session is not None):
        attempt_files.create("result.json", execution.provider_session["last_assistant_text"].encode("utf-8"), exclusive=True)
    if invocation.metadata_mode == ProviderSessionMetadataMode.OMP_JSON_STDOUT.value:
        if not execution.normalized_stdout:
            raise ProviderPerformerError(
                "provider_result_missing",
                f"provider did not provide normalized output for {result_path}{_reply_excerpt(attempt_files)}",
            )
        attempt_files.create("result.json", execution.normalized_stdout, exclusive=True)
    return execution


def verified_slash_text(execution) -> str:
    """Only send a successful terminal reply across the worker boundary."""
    session = execution.provider_session or {}
    text = session.get("last_assistant_text")
    if not execution.is_promotable or session.get("is_error") or not isinstance(text, str):
        raise ProviderPerformerError("provider_slash_result_invalid", "native command returned no successful final text")
    return text


def _session_source(executor, node, resolved, attempt_files: WorkspaceFiles, identity, *, cwd,
                    logical_workspace_root=None) -> ProviderSessionRequest | None:
    """A fork's `session_source.json`, created before the call's first launch (design D4): for an agy fork, after the
    fork step (D9), naming the fork, and the RESUME request on the fork that every launch of the call uses; for a
    Claude or Codex fork, the source's size and SHA-256 read now, and None. None for any other call."""
    fork_session = resolved.policy.get("fork_session")
    if fork_session is None:
        return None
    request = None
    if forks_in_tui(executor.registry.get(node["provider"])):
        from orchestrator.providers.agy_fork import AgyForkFailed

        try:
            source = executor.fork_agy(
                node["provider"], fork_session, cwd=cwd,
                env={"ORCHESTRATOR_OUTPUT_BUNDLE_PATH": str(attempt_files.workspace / "result.json")},
                overlay=_launch_options(identity)["execution_env_overlay"],
                logical_workspace_root=logical_workspace_root)
        except AgyForkFailed as exc:
            raise ProviderPerformerError("provider_preparation_failed", str(exc), exit_info={
                "error": {"type": "agy_fork_failed", "reason": exc.reason}}) from exc
        request = ProviderSessionRequest(mode=ProviderSessionMode.RESUME, session_id=source["fork_id"])
    else:
        source = executor.session_source(node["provider"], fork_session)
    attempt_files.create("session_source.json", (json.dumps(source, sort_keys=True) + "\n").encode(), exclusive=True)
    return request


def _has_history(policy, session_request) -> bool:
    """Whether the call's session has history from before the attempt: a fork, an append, an agent turn's resume."""
    resumes = session_request is not None and session_request.mode == ProviderSessionMode.RESUME
    return resumes or any(policy.get(key) is not None for key in ("fork_session", "continue_session"))


class _AttemptOutput:
    """An attempt's `stdout.txt`, `stderr.txt` and, for a readable transport, `activity.txt`: created once, appended
    by every launch of the attempt as its pipes deliver, and closed once with the launches' output joined in order
    (designs V1 to V3; two-turn D6); `usage.json` is then written from each launch's own stdout.

    `launches` holds `[invocation, stdout, stderr]` per launch, in order; `continued` and `baseline` are passed to
    the usage reader (`usage.usage_from_stdout`).
    """

    def __init__(self, attempt_files: WorkspaceFiles, identity: str, stream_output: bool, *, continued: bool = False,
                 baseline: bytes | None = None) -> None:
        self.attempt_files = attempt_files
        self.continued, self.baseline = continued, baseline
        self.streams = [AttemptStream(attempt_files, name) for name in ("stdout.txt", "stderr.txt")]
        self.consoles = _labelled_consoles(identity) if stream_output else ()
        self.activity: ActivityStream | None = None
        self.launches: list[list] = []
        self.incomplete: str | None = None      # the reason `usage.json` is incomplete whatever the launches report

    def live_output(self, invocation) -> LiveOutput:
        if is_codex_review(invocation.metadata_mode, getattr(invocation, "slash_command", None)):
            self.incomplete = "codex_review"
        if self.activity is None:
            self.activity = _activity_stream(invocation, self.attempt_files, self.streams)
        self.launches.append([invocation, b"", b""])
        return LiveOutput(self.streams[0].append, self.streams[1].append, *self.consoles, activity=self.activity)

    def ended(self, execution) -> None:
        self.launches[-1][1:] = [execution.raw_stdout if execution.raw_stdout is not None else execution.stdout,
                                 execution.stderr]

    def close(self) -> None:
        stdout, stderr = (b"".join(launch[index] for launch in self.launches) for index in (1, 2))
        with ExitStack() as closing:        # every stream is closed even when one close fails
            for console in self.consoles:
                closing.callback(console.close)
            for stream, final in zip(self.streams, (stdout, stderr, b"")):
                closing.callback(stream.close, final)
        record_usage(self.attempt_files, [(invocation, out) for invocation, out, _err in self.launches],
                     continued=self.continued, baseline=self.baseline, incomplete=self.incomplete)

    def note(self, metadata_mode: str | None, text: str) -> None:
        """A line of the runtime's own in `activity.txt`, opened for `metadata_mode` before the first launch."""
        if self.activity is None:
            self.activity = _activity_stream(SimpleNamespace(metadata_mode=metadata_mode), self.attempt_files,
                                             self.streams)
        if self.activity is not None:
            self.activity.notice((terminal_safe_line(text) + "\n").encode("utf-8"))


def _launch_options(identity, logical_workspace_root=None, observation_handle=None, control=None) -> dict:
    """The executor keywords every launch of one attempt shares."""
    return {**{key: value for key, value in (("logical_workspace_root", logical_workspace_root),
                                             ("observation_handle", observation_handle), ("control", control))
               if value is not None},
            "session_runtime": None,
            "execution_env_overlay": {
                "ORCHESTRATOR_PROVIDER_ATTEMPT_SITE_KEY": "sha256:" + sha256(identity.encode("utf-8")).hexdigest()}}


def _chat_messages(executor, node, resolved, attempt_files: WorkspaceFiles, session_request) -> WorkspaceFiles | None:
    """The attempt's new `messages/` (mode 0700) when the call opens its input under `chat`: a call of a template
    that `opens_input` launched without a session request, fork or continuation (a plain call, or a two-turn call,
    whose task launch is passed no request here); None for every other call."""
    policy = resolved.policy
    if ("slash_command" in node["prompt"] or session_request is not None or policy.get("fork_session") is not None
            or policy.get("continue_session") is not None or not executor.registry.opens_input(node["provider"])):
        return None
    messages = attempt_files.mkdir_exclusive("messages")
    try:
        os.fchmod(messages.root_fd, 0o700)
    except BaseException:
        messages.close()
        raise
    return messages


def _open_input(executor, node, messages: WorkspaceFiles | None, show) -> OpenInput | None:
    """The call's open input, framed for its CLI, whose further messages are the operator's message files (O3)."""
    if messages is None:
        return None
    cli = executor.registry.plain_call(node["provider"], open_input=True).command[0]
    frame, by_count = owner_for_cli(cli).require().input_framing(cli)
    return OpenInput(frame=frame, by_count=by_count, messages=operator_messages.message_source(messages, show))


def _show_operator(output: "_AttemptOutput", stream_output: bool, by: str, text: str) -> None:
    """O4: `Operator (<by>): <text>`, one terminal-safe line (a newline in the text shows as `\\n`), appended to the
    readable stream and, unless quiet, written to the call's console (labelled inside a parallel map)."""
    line = (terminal_safe_line(f"Operator ({by}): {text}") + "\n").encode("utf-8")
    if output.activity is not None:
        output.activity.notice(line)
    if not stream_output:
        return
    console = output.consoles[0] if output.consoles else sys.stdout
    try:
        stream = getattr(console, "buffer", console)
        stream.write(line)
        stream.flush()
    except (OSError, ValueError) as exc:     # a console that went away: the message was offered and is recorded
        logger.warning("[operator_message_not_shown] %s", exc)


def _close_messages(messages: WorkspaceFiles | None, *, in_flight: bool = False) -> None:
    """`closed` (when the last look did not create it) before the attempt's terminal record; then the handle. With
    an error `in_flight`, a failure to create it is logged and the error in flight stays the attempt's."""
    if messages is None:
        return
    try:
        operator_messages.create_closed(messages)
    except OSError as exc:
        if not in_flight:
            raise
        logger.warning("[provider_messages_closed_unwritten] %s: %s", messages.workspace, exc)
    finally:
        messages.close()


def _launch_once(node, resolved, output: _AttemptOutput, session_request, *, executor, cwd, stream_output, options,
                 open_input=None, on_progress=None, reviewer=False, restricted_profile=None, managed_io=None):
    """One process of the attempt: `resolved.prompt` by the command `session_request` selects, its output appended
    to `output`; raises `ProviderPerformerError` when it cannot be prepared, exits nonzero or its transport fails."""
    invocation, error = _prepare_provider_invocation(
        node, resolved, str(output.attempt_files.workspace / "result.json"), executor, session_request=session_request,
        open_input=open_input, on_progress=on_progress, reviewer=reviewer, restricted_profile=restricted_profile)
    if error is not None or invocation is None:
        raise ProviderPerformerError(
            "provider_preparation_failed", str(error or "provider invocation missing"), exit_info={"error": error})
    invocation.live_output = output.live_output(invocation)
    if managed_io is not None:
        invocation.managed_io = managed_io
    execution = executor.execute(invocation, cwd=cwd, stream_output=stream_output, **options)
    output.ended(execution)
    if execution.exit_code != 0 or execution.error is not None:
        raise _provider_execution_failure(execution)
    return execution


_AGY = ProviderSessionMetadataMode.AGY_STREAM_JSON_STDOUT.value     # its assistant texts are deltas of one reply
_READABLE_TRANSPORTS = frozenset(mode.value for mode in (
    ProviderSessionMetadataMode.CLAUDE_STREAM_JSON_STDOUT, ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT,
    ProviderSessionMetadataMode.AGY_STREAM_JSON_STDOUT, ProviderSessionMetadataMode.PI_JSON_STDOUT))
CORRECTION_DETAIL_LIMIT = 2000      # characters of the validator's message a correction launch quotes


def two_turn_capable(template) -> bool:
    """Whether a template can deliver in two turns (design D2): session support with a fresh and a resume command
    and a codec that reads the session id and checks it on resume. Never inferred from the name."""
    session = None if template is None else template.session_support
    return (session is not None and bool(session.fresh_command) and session.resume_command is not None
            and session.metadata_mode in _READABLE_TRANSPORTS)


def launch_two_turn(node, resolved, identity, *, executor: ProviderExecutor, attempt_files: WorkspaceFiles,
                    workspace_files: WorkspaceFiles, result_path: str, stream_output: bool = False, launch_cwd=None,
                    logical_workspace_root=None, chat=False, capped=False, interactive=False, on_progress=None):
    """One two-turn attempt (design D3, D4): the task slice by the fresh session command, then the contract slice
    by the resume command of the session it printed, then, when the result does not validate, one correction (the
    validator's diagnostic and the contract again) in the same session. At most three launches, one deadline taken
    before the first, one set of streams and one merged `usage.json`. Returns after the first valid result; a launch
    that fails, or a result still invalid after the correction, raises and makes no later launch. Under `chat`
    (open input) the task launch of a template that `opens_input` keeps its input open as a plain call's does
    (design dashboard_chat I1, O2): `messages/` is created before it and `closed` when it ends, so the contract
    and correction launches take no message. Under `interactive` (`--chat` given), a call that qualifies runs its
    task turn in its CLI's own TUI instead (`_task_session`, design provider_interactive_calls N1); `capped` is
    whether the run has a spend cap. An agy fork (fork design D9) runs its fork step before the deadline is taken,
    and all three launches resume the fork."""
    attempt_files.create("prompt.txt", resolved.prompt.encode("utf-8"), exclusive=True)
    cwd = launch_cwd or workspace_files.workspace
    output = _AttemptOutput(attempt_files, identity, stream_output, continued=_has_history(resolved.policy, None))
    validate = partial(provider_result, node, resolved, attempt_files, workspace_files, result_path,
                       transport=provider_transport(executor, node))
    task, contract = (part.decode("utf-8") for part in (resolved.canonical_cut.task_slice,
                                                         resolved.canonical_cut.materialization_slice))
    try:
        fork = _session_source(executor, node, resolved, attempt_files, identity, cwd=cwd,
                               logical_workspace_root=logical_workspace_root)
        timeout = resolved.policy.get("timeout_sec")
        deadline = None if timeout is None else time.monotonic() + timeout
        launch = partial(_timed_launch, node, resolved, output, deadline, executor=executor, cwd=cwd,
                         stream_output=stream_output, options=_launch_options(identity, logical_workspace_root),
                         on_progress=on_progress)
        task_session = _task_session(
            node, resolved, task, launch, output, executor=executor, chat=chat, interactive=interactive, capped=capped,
            deadline=deadline,
            cwd=cwd, identity=identity, logical_workspace_root=logical_workspace_root, stream_output=stream_output,
            fork=fork)
        session = fork or ProviderSessionRequest(mode=ProviderSessionMode.RESUME, session_id=task_session)
        launch(contract, session)
        try:
            return validate()
        except ProviderPerformerError as invalid:
            launch(_correction(invalid) + contract, session)
        return validate()
    finally:
        output.close()


def _task_session(node, resolved, task: str, launch, output: _AttemptOutput, *, executor, chat: bool,
                  interactive: bool, capped: bool, deadline, cwd, identity: str, logical_workspace_root,
                  stream_output: bool, fork: ProviderSessionRequest | None = None) -> str:
    """The session a two-turn attempt's contract launches resume. Under `interactive`: the task turn in the CLI's
    TUI when the call qualifies (design provider_interactive_calls N1), else the task launch as below, with one
    console line saying which and why. Otherwise the task launch with its input open under `chat` when the
    template opens it, else the plain task launch, and no console line. A `fork` (an agy fork's resume) never runs
    interactive (`interactive_fork_session`, design AG10): only an agy fork reaches two-turn delivery, and an
    interactive turn on a fork is not built; its input stays closed, as every fork's."""
    say = partial(_say, output, stream_output)
    turn = interactive_turns.TaskTurn(None, "")
    if interactive and fork is not None:
        turn = interactive_turns.TaskTurn(None, "interactive_fork_session")
    elif interactive:
        turn = _interactive_task_turn(node, resolved, task, output, executor=executor, capped=capped,
                                      deadline=deadline, cwd=cwd, identity=identity,
                                      logical_workspace_root=logical_workspace_root, say=say)
    if turn.session_id is not None:
        return turn.session_id
    output.incomplete = None        # a refusal, or a client that did not take the task: nothing ran unmetered
    messages = _chat_messages(executor, node, resolved, output.attempt_files, None) if chat else None
    if interactive:
        say(interactive_turns.console_line("open input" if messages is not None else "headless", turn.code,
                                           turn.detail))
    first = _task_launch(launch, task, messages, _open_input(executor, node, messages,
                                                             partial(_show_operator, output, stream_output)),
                         fork or ProviderSessionRequest(mode=ProviderSessionMode.FRESH))
    return first.provider_session["session_id"]


def _interactive_task_turn(node, resolved, task, output, *, executor, capped, deadline, cwd, identity,
                           logical_workspace_root, say):
    """`interactive_turns.task_turn` with the headless launch's environment additions; its failures as the
    attempt's."""
    env = {"ORCHESTRATOR_OUTPUT_BUNDLE_PATH": str(output.attempt_files.workspace / "result.json"),
           **_launch_options(identity)["execution_env_overlay"]}
    output.incomplete = "interactive_task_turn"     # marked before the turn, so a turn that fails is not read as zero
    try:
        return interactive_turns.task_turn(
            node, resolved, task, executor=executor, attempt_files=output.attempt_files, cwd=cwd, env=env,
            logical_workspace_root=logical_workspace_root, identity=identity, deadline=deadline, capped=capped,
            say=say, note=partial(output.note, provider_transport(executor, node)))
    except interactive_turns.InteractiveTurnError as error:
        if error.code == "provider_preparation_failed":     # nothing was dispatched
            output.incomplete = None
        raise ProviderPerformerError(error.code, str(error)) from error


def _say(output: _AttemptOutput, stream_output: bool, line: str) -> None:
    """One console line of the runtime's own for the call (labelled inside a parallel map), unless quiet."""
    if not stream_output:
        return
    console = output.consoles[1] if output.consoles else sys.stderr
    try:
        stream = getattr(console, "buffer", console)
        stream.write((terminal_safe_line(line) + "\n").encode("utf-8"))
        stream.flush()
    except (OSError, ValueError) as exc:     # a console that went away: the line is not the call's outcome
        logger.warning("[provider_console_line_not_shown] %s", exc)


def _task_launch(launch, task: str, messages: WorkspaceFiles | None, open_input: OpenInput | None,
                 session_request: ProviderSessionRequest):
    """A two-turn attempt's task launch by `session_request` (the fresh session command, or an agy fork's resume),
    its input open when `messages` is set; `closed` is created when it ends, before any later launch or terminal
    record (O2)."""
    try:
        execution = launch(task, session_request, open_input=open_input)
    except BaseException:
        _close_messages(messages, in_flight=True)
        raise
    _close_messages(messages)
    return execution


def _timed_launch(node, resolved, output, deadline, prompt, session_request, **launch):
    """One launch of a two-turn attempt, given what is left of the deadline in whole seconds; none starts with less
    than one second left. A launch whose stream ends in an error marker fails as `provider_exit_nonzero`."""
    policy = dict(resolved.policy)
    if deadline is not None:
        policy["timeout_sec"] = math.floor(deadline - time.monotonic())
        if policy["timeout_sec"] < 1:
            raise ProviderPerformerError("provider_timeout", "evaluated provider failed: less than one second of "
                                         f"its {resolved.policy['timeout_sec']}s timeout left for its next launch")
    execution = _launch_once(node, replace(resolved, prompt=prompt, policy=policy), output, session_request, **launch)
    if (execution.provider_session or {}).get("is_error"):
        raise ProviderPerformerError("provider_exit_nonzero", "evaluated provider failed: its stream ends in an error",
                                     exit_info={"exit_code": execution.exit_code, "error": None})
    return execution


def _correction(invalid: ProviderPerformerError) -> str:
    """The correction launch's opening: that the result did not pass, and the validator's diagnostic, bounded."""
    detail = " ".join(f"[{invalid.code}] {invalid}".split())[:CORRECTION_DETAIL_LIMIT]
    return f"The result file did not pass validation.\n{detail}"


def _activity_stream(invocation, attempt_files: WorkspaceFiles, streams: list) -> ActivityStream | None:
    """The call's readable stream in a new `activity.txt`, appended to `streams`, when its stdout is a Claude, Codex
    or `agy` transport (design V3); a plain-text stdout is already readable, and OMP calls have none yet."""
    if invocation.metadata_mode not in _READABLE_TRANSPORTS:
        return None
    streams.append(AttemptStream(attempt_files, "activity.txt"))
    return ActivityStream(streams[-1].append, whole_messages=invocation.metadata_mode != _AGY)


def _labelled_consoles(identity: str) -> tuple[LabelledLines, ...]:
    """The call's labelled stdout and stderr inside a parallel map (`r[1] | ...`, design V2); none outside one."""
    label = map_item(identity)
    return () if label is None else (LabelledLines(sys.stdout, label), LabelledLines(sys.stderr, label))


def _provider_execution_failure(execution):
    reason = (execution.error or {}).get("type")
    code = {"timeout": "provider_timeout", "provider_slash_unsupported": "provider_slash_unsupported"}.get(
        reason, "provider_exit_nonzero")
    return ProviderPerformerError(code,
        f"evaluated provider failed: {execution.error or execution.exit_code}",
        exit_info={"exit_code": execution.exit_code, "error": execution.error})


def _prepare_provider_invocation(node, resolved, result_path, executor, *, session_request=None, open_input=None,
                                 on_progress=None, reviewer=False, restricted_profile=None):
    slash = None if node.get("timing_role") == "monitor" else node["prompt"].get("slash_command")
    inline = is_text_result(node)
    input_file = (
        node["prompt"].get("path")
        if node["prompt"].get("source_kind") == "input_file" else None
    )
    if resolved.policy.get("continue_session") is not None:   # an agy append, through its resume command (D3)
        session_request = ProviderSessionRequest(mode=ProviderSessionMode.RESUME,
                                                 session_id=resolved.policy["continue_session"])
    prepare = executor.prepare_invocation if restricted_profile is None else partial(
        executor.prepare_restricted_invocation, restricted_profile)
    return prepare(
        provider_name=node["provider"],
        params=ProviderParams(params={}, input_file=input_file),
        context={},
        prompt_content=resolved.prompt,
        session_request=session_request,
        env=({ATTEMPT_PROMPT_PATH_ENV: str(Path(result_path).with_name("prompt.txt"))}
             if slash or inline or (session_request is not None and session_request.request_key is not None)
             else {"ORCHESTRATOR_OUTPUT_BUNDLE_PATH": result_path}),
        **({"slash_command": slash} if slash else {}),
        **({"require_final_text": True} if inline else {}),
        secrets=None,
        timeout_sec=resolved.policy.get("timeout_sec"),
        provider_call_policy={
            key: resolved.policy[key] for key in ("model", "effort")
            if key in resolved.policy
        },
        provider_session_dir=None,
        provider_session_identity=None,
        open_input=open_input,
        **({"on_progress": on_progress, "reviewer": reviewer}
           if on_progress is not None or reviewer else {}),
        # a Claude or Codex fork is its argv; an agy fork's launches resume the fork by `session_request` (D9)
        **({"fork_session": resolved.policy["fork_session"]}
           if "fork_session" in resolved.policy and session_request is None else {}),
    )


NOT_DISPATCHED_USAGE = {"status": "reported", "source": "not_dispatched", "reported_cost_usd": None,
                        "complete": True, "rows": []}
NO_TRANSPORT_USAGE = {"status": "unknown", "reason": "no_transport"}


def record_usage(attempt_files, launches, *, continued=False, baseline=None, incomplete=None):
    """Write `usage.json`: what the attempt's transport stdout reports (`unknown` without one), each launch's own
    stdout read on its own and merged by its codec's rule (`usage.MERGE_RULES`), or zero when preparation failed
    and nothing was dispatched (`launches`, `(invocation, raw_stdout)` pairs, is empty); with the call's policy model
    as `requested_model` when it has one (design M2), beside the model ids the rows name. `continued` (the session
    has history from before the attempt) and `baseline` go to the reader for every launch; an attempt with history
    has one launch, except a two-turn agy fork, whose launches all resume the fork and are each read with
    `continued` (agy's reader takes each launch's own steps, merged by `sum`). `incomplete` marks reported usage
    `complete: false` with that `reason` (an interactive task turn ran without a stream, design
    provider_interactive_calls N12); with no launch it makes the usage `unknown` for that reason, since the turn
    may have spent tokens."""
    model = getattr(launches[-1][0].prepared_provider_policy, "model", None) if launches else None
    try:
        usage = (NOT_DISPATCHED_USAGE if incomplete is None else {"status": "unknown", "reason": incomplete}) \
            if not launches else merged_usage(
            [usage_from_stdout(invocation.metadata_mode, raw_stdout, model=model, continued=continued,
                               baseline=baseline) for invocation, raw_stdout in launches],
            MERGE_RULES.get(launches[-1][0].metadata_mode, "sum"))
    except Exception as exc:  # the reader never raises; this keeps a reader bug from deciding an outcome
        usage = {"status": "unknown", "reason": "malformed"}
        logger.warning("[provider_usage_malformed] %s: %s", attempt_files.workspace, exc)
    if incomplete is not None and usage.get("status") == "reported":
        usage = {**usage, "complete": False, "reason": incomplete}
    write_usage(attempt_files, usage if model is None else {**usage, "requested_model": model})


def write_usage(attempt_files, usage):
    """Create `usage.json`, a view beside the attempt evidence that no memo row, input part or digest refers to.

    Never raises: a failure is logged, the call's own outcome stands, and the missing file reads as
    unmetered under a spend cap.
    """
    try:
        attempt_files.create("usage.json", (json.dumps(usage, sort_keys=True) + "\n").encode("utf-8"), exclusive=True)
    except Exception as exc:
        logger.warning("[provider_usage_unrecorded] %s: %s", attempt_files.workspace, exc)


def provider_transport(executor, node) -> str | None:
    """The transport of the template a provider node launches (`plain_call`): its plain call's
    (`command_metadata_mode`), or its session commands' for a two-turn node."""
    template = executor.registry.plain_call(node["provider"])
    if template is None:
        return None
    return template.session_support.metadata_mode if two_turn_capable(template) and is_two_turn(node) \
        else template.command_metadata_mode


def decoded_assistant_text(metadata_mode, raw_stdout: bytes) -> str | None:
    """The assistant text a Claude or Codex transport carried (up to any bad line), else None."""
    if metadata_mode == ProviderSessionMetadataMode.OMP_JSON_STDOUT.value:
        return None
    accumulator = create_session_transport_accumulator(metadata_mode)
    if accumulator is None:
        return None
    try:
        accumulator.feed(raw_stdout)
        accumulator.finalize(expected_session_id=None, require_terminal=False)
    except RecursionError:
        return None
    return accumulator.normalized_stdout


def _reply_excerpt(attempt_files, transport=None):
    """`; reply began: <head>` from the attempt's reply for operators, or "" when it is blank.

    A transport's decoded assistant text is the reply when it has one, else the raw stdout.
    Non-printable characters (NUL, ANSI escapes) become spaces: the memo rejects a NUL in the terminal message.
    """
    raw = attempt_files.read("stdout.txt")
    reply = decoded_assistant_text(transport, raw) or raw.decode("utf-8", errors="replace")
    head = " ".join("".join(c if c.isprintable() else " " for c in reply).split())[:240]
    return f"; reply began: {head}" if head else ""


_JSON_ESCAPE = re.compile(r"\\(?:u([0-9a-fA-F]{4})|.)", re.S)


def replace_lone_surrogates(data: bytes) -> tuple[bytes, int]:
    """`data` (JSON text) with each `\\uXXXX` escape of an unpaired UTF-16 surrogate replaced by `\\ufffd`, and how
    many were replaced. Paired surrogates, every other escape and every other byte are unchanged; text that is not
    UTF-8 is returned as it is, for the validation to refuse."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return data, 0
    escapes = list(_JSON_ESCAPE.finditer(text))
    units = [int(m.group(1), 16) if m.group(1) else None for m in escapes]
    pieces, position, count, k = [], 0, 0, 0
    while k < len(escapes):
        paired = (k + 1 < len(escapes) and escapes[k + 1].start() == escapes[k].end()
                  and _in(units[k], 0xD800, 0xDBFF) and _in(units[k + 1], 0xDC00, 0xDFFF))
        if not paired and _in(units[k], 0xD800, 0xDFFF):
            pieces += [text[position:escapes[k].start()], "\\ufffd"]
            position, count = escapes[k].end(), count + 1
        k += 2 if paired else 1
    return ("".join(pieces) + text[position:]).encode("utf-8") if count else data, count


def _in(unit, low, high):
    return unit is not None and low <= unit <= high


def _read_provider_result(attempt_files, result_path, transport):
    """Read the provider's file, retaining the original bytes on disk when repairing lone surrogates."""
    try:
        result_bytes = attempt_files.read("result.json")
    except FileNotFoundError as exc:
        raise ProviderPerformerError(
            "provider_result_missing",
            f"provider did not create {result_path}{_reply_excerpt(attempt_files, transport)}",
        ) from exc
    except (OSError, ValueError) as exc:
        raise ProviderPerformerError("provider_result_unreadable", str(exc)) from exc
    result_bytes, replaced = replace_lone_surrogates(result_bytes)
    if replaced:
        attempt_files.write_atomic("result-repair.json",
                                   json.dumps({"lone_surrogates_replaced": replaced}).encode("utf-8"))
    return result_bytes


def _publish_terminal_result(attempt_files, result_bytes, *, recover):
    try:
        attempt_files.create("result.json", result_bytes, exclusive=True)
    except FileExistsError:
        if not recover or attempt_files.read("result.json") != result_bytes:
            raise


def text_result(text: str) -> tuple[EvaluatedValue, str]:
    """Project only the protocol-verified final payload, without a bundle."""
    if not isinstance(text, str):
        raise ProviderPerformerError("provider_final_text_invalid", "missing verified terminal assistant text")
    return EvaluatedValue(text, {"kind": "primitive", "name": "String"}), canonical_sha256(text)


def provider_result(node, resolved, attempt_files, workspace_files, result_path, *, transport=None, slash_text=None,
                    terminal_json=None, recover_terminal=False):
    """Validate native text from the worker or read the provider's structured result."""
    if terminal_json is not None:
        from .live_protocol import checked_terminal_json
        result_bytes = checked_terminal_json(terminal_json, node["result"])
        _publish_terminal_result(attempt_files, result_bytes, recover=recover_terminal)
    elif "slash_command" in node["prompt"]:
        if not isinstance(slash_text, str):
            raise ProviderPerformerError("provider_slash_result_invalid", "missing native command reply")
        result_bytes = json.dumps(slash_text).encode("utf-8")
        try:
            attempt_files.create("result.json", result_bytes, exclusive=True)
        except (OSError, ValueError) as exc:
            raise ProviderPerformerError("provider_slash_result_invalid", f"cannot publish command result: {exc}") from exc
    else:
        result_bytes = _read_provider_result(attempt_files, result_path, transport)
    try:
        expected = validate_expected_outputs(
            resolved.expected_outputs, workspace=workspace_files.workspace,
            workspace_files=workspace_files, finite_floats=True,
        )
        result, digest, artifacts = validate_effect_result(
            node, result_bytes, result_path, workspace_files
        )
        overlap = sorted(set(expected) & set(artifacts))
        if overlap:
            raise OutputContractError([ContractViolation(
                type="duplicate_artifact_name",
                message="Expected and structured output contracts must publish disjoint artifact names",
                context={"names": overlap},
            )])
        return result, digest
    except OutputContractError as exc:
        raise ProviderPerformerError(
            "provider_result_invalid", str(exc), violations=exc.violations
        ) from exc
    except CommandPerformerError as exc:
        raise ProviderPerformerError(
            exc.code.replace("command_", "provider_", 1), str(exc), exit_info=exc.exit_info
        ) from exc
