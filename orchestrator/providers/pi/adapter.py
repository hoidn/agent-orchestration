"""Pi templates and runtime entry points."""

from dataclasses import replace
from pathlib import Path

from ..adapters import PI, ProviderAdapterIncomplete
from ..registry import ProviderSessionRefusal, _fork_unsupported
from ..types import (CallPolicyBinding, InputMode, PreparedProviderPolicy, ProviderSessionMetadataMode,
                     ProviderSessionSupport, ProviderTemplate)
from .interactive import _PiReader
from .store import PiNativeStore, pi_session_root
from .transport import PiJsonAccumulator, frame_rpc_prompt, parse_pi_event
from .usage import read_usage as read_usage

_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_PI_CONTEXT_FLAGS = ("--system-prompt", "", "--append-system-prompt", "", "--no-context-files",
                     "--no-skills", "--no-prompt-templates", "--no-extensions", "--no-approve")
_EXTENSION = Path(__file__).with_name("pi_interactive_extension.mjs")
_STEER_EXTENSION = Path(__file__).resolve().with_name("pi_steer_extension.mjs")


def scoped_lead_flags():
    from .scoped_lead import TOOL_NAME

    if not _STEER_EXTENSION.is_file():
        raise ValueError("the packaged Pi steering extension is unavailable")
    return ["--tools", TOOL_NAME, "-e", str(_STEER_EXTENSION)]
_PI_TUI = ("pi", "--provider", "openai-codex", "--model", "${model}", *_PI_CONTEXT_FLAGS,
           "--session-id", "${SESSION_ID}", "-e", str(_EXTENSION),
           "${PROMPT}")
INTERACTIVE_CONTINUE = {
    "pi": (ProviderSessionMetadataMode.PI_JSON_STDOUT.value, _UUID, ("pi", "--fork", "${SESSION_ID}", *_PI_CONTEXT_FLAGS)),
}
INTERACTIVE_LAUNCH = {"pi": _PI_TUI, "pi_metered": _PI_TUI, "pi_plain": _PI_TUI}
SLASH_COMMAND_HINTS = {
    ProviderSessionMetadataMode.PI_JSON_STDOUT.value: "use /skill:<name> with one colon or /<template>",
}


def supports_slash_command(_mode: str, command: str) -> bool:
    return not command.startswith("/skill:") or command.count(":") == 1


def prepare_slash(_mode: str, command: list[str], slash: str, _argument: str, prompt: str,
                  _policy: PreparedProviderPolicy) -> tuple[list[str], str | None]:
    flag = "--no-skills" if slash.startswith("/skill:") else "--no-prompt-templates"
    index = command.index(flag, command.index("--no-session") + 1)
    return [*command[:index], *command[index + 1:]], prompt


def pi_provider() -> ProviderTemplate:
    """pi print mode for calls that want its short default prompt and tools; empty system-prompt values
    suppress auto-loaded system-prompt files, and opt-out flags suppress context sources.
    It still trusts pi's global config and account state. `--provider openai-codex` selects a provider, but
    does not guarantee billing treatment. The model has no default. Ordinary calls are ephemeral; `pi_plain` selects text output
    with unknown usage, while `pi` and `pi_metered` use JSON output."""
    flags = ["--provider", "openai-codex", "--model", "${model}", *_PI_CONTEXT_FLAGS]
    persistent = ["pi", "-p", "--mode", "json", *flags, "--session-dir", str(pi_session_root())]
    return ProviderTemplate(
        name="pi",
        command=["pi", "-p", *flags[:4], "--no-session", *flags[4:]],
        session_support=ProviderSessionSupport(
            metadata_mode=ProviderSessionMetadataMode.PI_JSON_STDOUT.value,
            fresh_command=persistent,
            resume_command=[*persistent, "--session", "${SESSION_ID}"],
            turn_boundary_resume=False,
        ),
        defaults={},
        input_mode=InputMode.STDIN,
        call_policy_bindings={
            "model": CallPolicyBinding(target_param="model"),
            "effort": CallPolicyBinding(target_param="effort", argv_fragment=["--thinking", "${effort}"]),
        },
    )


def metered_templates(builtins: dict[str, ProviderTemplate]) -> dict[str, ProviderTemplate]:
    metered = {}
    for name, template in builtins.items():
        if template.command[:1] != ["pi"] or template.command_metadata_mode is not None:
            continue
        command = [*template.command[:2], "--mode", "json", *template.command[2:]]
        metered[f"{name}_metered"] = replace(template, name=f"{name}_metered", command=command,
                                            command_metadata_mode=ProviderSessionMetadataMode.PI_JSON_STDOUT.value)
        metered[f"{name}_plain"] = replace(template, name=f"{name}_plain")
    return metered


def make_templates() -> dict[str, ProviderTemplate]:
    if not _EXTENSION.is_file():
        raise ProviderAdapterIncomplete(f"Pi interactive extension is missing at {_EXTENSION}; {PI.install_hint}")
    builtins = {"pi": pi_provider()}
    builtins.update(metered_templates(builtins))
    return builtins


def open_input_argv(command: list[str]) -> list[str]:
    # RPC owns stdin and must not inherit print mode.
    command = list(command)
    if "--mode" in command:
        at = command.index("--mode")
        del command[at:at + 2]
    return [word for word in command if word != "-p"] + ["--mode", "rpc"]


def open_input_templates(builtins: dict[str, ProviderTemplate]) -> dict[str, ProviderTemplate]:
    return {name: replace(twin, command=open_input_argv(twin.command), input_mode=InputMode.STDIN)
            for name, template in builtins.items()
            if (twin := builtins.get(f"{name}_metered")) is not None and twin.command[0] == "pi"
            and (template.input_mode == InputMode.STDIN or template.command[-2:] == ["-p", "${PROMPT}"])}


def fork_store(template: ProviderTemplate) -> str:
    flags = {"--session", "--session-id", "--fork", "--continue", "--resume", "-c", "-r"}
    if any(token.partition("=")[0] in flags for token in template.command):
        raise _fork_unsupported(template, "already names a Pi session")
    return ProviderSessionMetadataMode.PI_JSON_STDOUT.value


def fork_argv(command: list[str]) -> list[str]:
    command = [word for word in command if word != "--no-session"]
    if not any(word.partition("=")[0] == "--session-dir" for word in command):
        command.extend(["--session-dir", str(pi_session_root())])
    return [*command, "--fork", "${SESSION_ID}"]


def fork_policy(policy):
    model, effort = policy["model"], policy["effort"]
    validate_effort(effort)
    if not isinstance(model, str) or not model or model.startswith("-") or effort is None:
        raise ValueError("invalid Pi fork policy")
    return model, effort


def fork_rpc_command(policy, source, sessions):
    """The tool-free managed profile uses an isolated copy, never the provider's live file."""
    from ..live_confinement import socket_scoped_command

    model, effort = fork_policy(policy)
    return socket_scoped_command(["pi", "--mode", "rpc", "--provider", "openai-codex",
                                  "--model", model, "--thinking", effort, *_PI_CONTEXT_FLAGS,
                                  "--no-tools", "--no-mcp", "--no-themes", "--offline",
                                  "--session-dir", str(sessions), "--fork", str(source)])


def create_codec(metadata_mode, *, assistant_text_callback, tool_activity_callback, on_progress,
                 expected_session_id, expectation, acknowledgment_callback):
    return PiJsonAccumulator(assistant_text_callback=assistant_text_callback,
                             tool_activity_callback=tool_activity_callback,
                             on_progress=on_progress,
                             expected_session_id=expected_session_id,
                             acknowledgment_callback=acknowledgment_callback)


def native_store(metadata_mode):
    return PiNativeStore()


def input_framing(cli: str):
    return frame_rpc_prompt, True


def interactive_reader(cli: str):
    return _PiReader


_THINKING_LEVELS = frozenset({"off", "minimal", "low", "medium", "high", "xhigh", "max"})


def validate_effort(effort: str | None) -> None:
    if effort is not None and effort not in _THINKING_LEVELS:
        raise ValueError(f"pi effort must be one of: {', '.join(sorted(_THINKING_LEVELS))}")


def reviewer_argv(command: list[str], result_path: str) -> list[str]:
    return [*command, "--tools", "read,grep,find,ls"]


def checked_source(session_id: str):
    """Pi must resume an exact checked path; UUID lookup across workspaces may prompt to fork."""
    from ..native_store import NativeStoreError
    from ..session_source import _SESSION_UUID, _locate_source, _require_session_id
    _require_session_id(session_id, _SESSION_UUID, "a canonical session UUID")
    adapter = PiNativeStore()
    try:
        source = _locate_source("pi", adapter, session_id)
        head = adapter.head(source.path)
    except NativeStoreError as exc:
        raise ProviderSessionRefusal("provider_session_not_found", "Pi native session cannot be verified") from exc
    if head.locator != session_id or head.open_turn or head.position is None:
        raise ProviderSessionRefusal("provider_session_not_found", "Pi native session has no safe completed head")
    return source


def joined_session_id(complete: bytes) -> str | None:
    """Two-turn stdout concatenates launches; each Pi launch keeps its own strict codec."""
    codec = PiJsonAccumulator()
    identities = set()
    for line in complete.splitlines(keepends=True):
        if not line.strip():
            continue
        if parse_pi_event(line)["type"] == "session" and codec.event_count:
            if not codec.snapshot().terminal_seen:
                return None
            codec = PiJsonAccumulator()
        codec.feed(line)
        snapshot = codec.snapshot()
        if snapshot.status == "invalid":
            return None
        identities.update(snapshot.session_ids)
    return next(iter(identities)) if len(identities) == 1 else None


def continue_argv(command: tuple[str, ...], session_id: str) -> list[str]:
    source = checked_source(session_id)
    path = str(source.path.absolute())
    return [*(path if word == "${SESSION_ID}" else word for word in command), "--session-dir", str(source.home)]
