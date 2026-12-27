"""Templates and runtime entry points for the full-only providers."""

import json
import re
from dataclasses import replace
from typing import Dict, List

from ..omp_templates import omp_templates
from ..omp_transport import OmpJsonStdoutAccumulator
from ..registry import AGY_ENV_UNSET, _fork_unsupported
from ..session_transport_agy import AgyStreamJsonAccumulator, frame_input_line
from ..session_transport_claude import ClaudeStreamJsonAccumulator, frame_user_line
from ..types import (
    CallPolicyBinding,
    InputMode,
    InteractiveSessionSupport,
    PreparedProviderPolicy,
    ProviderSessionMetadataMode,
    ProviderSessionSupport,
    ProviderTemplate,
)
from .codec import CodexExecJsonlAccumulator
from .interactive import _AgyReader, _ClaudeReader, _CodexReader
from .store import _Claude, _Codex
from .usage import read_usage as read_usage


# Structured-output flags per CLI, inserted at an index of the plain command: after the subcommand prefix
# (`claude -p`, `codex exec`), or before the trailing `-p ${PROMPT}` (`agy`, whose `-p` takes the next argument);
# then the input flags that keep the CLI's standard input open as a stream of messages (design dashboard_chat I1),
# which `open_input_argv` adds to a command. Claude and `agy` have them; Codex has none.
_TRANSPORTS = {
    "claude": (2, ("--output-format", "stream-json", "--verbose"),
               ProviderSessionMetadataMode.CLAUDE_STREAM_JSON_STDOUT.value,
               ("--input-format", "stream-json", "--replay-user-messages")),
    "codex": (2, ("--json",), ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT.value, ()),
    "agy": (-2, ("--output-format", "stream-json"), ProviderSessionMetadataMode.AGY_STREAM_JSON_STDOUT.value,
            ("--input-format", "stream-json")),
}
_ARGV_PROMPT = ["-p", "${PROMPT}"]

SLASH_COMMAND_HINTS = {
    _TRANSPORTS["claude"][2]: "use a bare /command or /namespace:command",
    _TRANSPORTS["agy"][2]: "use a bare /command or /namespace:command",
    _TRANSPORTS["codex"][2]: "use /review or /skill:<name> with a native Codex skill mention name",
}
# Codex's plain $name scanner allows colons and skips common environment names.
_CODEX_MENTION = re.compile(r"[A-Za-z0-9_:-]+")
_CODEX_ENV_NAMES = frozenset({"PATH", "HOME", "USER", "SHELL", "PWD", "TMPDIR", "TEMP", "TMP", "LANG", "TERM",
                             "XDG_CONFIG_HOME"})


def supports_slash_command(mode: str, command: str) -> bool:
    if mode != _TRANSPORTS["codex"][2] or command == "/review":
        return True
    prefix, _, name = command.partition(":")
    return prefix == "/skill" and _CODEX_MENTION.fullmatch(name) is not None and name.upper() not in _CODEX_ENV_NAMES


def prepare_slash(mode: str, command: list[str], slash: str, argument: str, prompt: str,
                  policy: PreparedProviderPolicy) -> tuple[list[str], str | None]:
    if mode != _TRANSPORTS["codex"][2]:
        if policy.input_mode == InputMode.STDIN:
            return command, prompt
        # Insert the native line after command-template escape processing.
        index = -1 if mode == _TRANSPORTS["agy"][2] else command.index("${PROMPT}")
        command[index] = prompt
        return command, None
    if slash == "/review":
        assert policy.model is not None  # All built-in Codex templates bind a prepared model.
        # TOML basic strings accept JSON's escapes, and require DEL to be escaped too.
        review_model = json.dumps(policy.model, ensure_ascii=False).replace("\x7f", r"\u007f")
        target = "-" if argument else "--uncommitted"
        return [*command[:2], "review", *command[2:], "--config", f"review_model={review_model}", target], argument or None
    mention = "$" + slash.removeprefix("/skill:")
    return command, (mention + " " + argument if argument else mention)


# The options `codex exec fork --help` lists in codex-cli 0.172.0 (it has no `-s/--sandbox`, `-C/--cd`, `--add-dir`,
# `-p/--profile`), less `-i/--image`, which takes several values and could swallow the trailing `-`.
_CODEX_FORK_FLAGS = frozenset({"--strict-config", "--dangerously-bypass-approvals-and-sandbox", "--json",
                               "--dangerously-bypass-hook-trust", "--worktree", "--skip-git-repo-check", "--trust",
                               "--ephemeral", "--ignore-user-config", "--ignore-rules"})
_CODEX_FORK_VALUED = frozenset({"-c", "--config", "--enable", "--disable", "--remote", "--remote-auth-token-env",
                                "-m", "--model", "--thread-source", "--cyber-access-program", "--output-schema",
                                "-o", "--output-last-message"})
# Claude options that already name a session; a fork appends its own `--resume ID --fork-session`.
_CLAUDE_SESSION_FLAGS = frozenset({"-r", "--resume", "-c", "--continue", "--session-id"})


def _check_codex_fork_options(template: ProviderTemplate) -> None:
    if template.input_mode != InputMode.STDIN:
        raise _fork_unsupported(template, "passes its prompt in argv; `codex exec fork` reads it from stdin")
    tokens = iter(template.command[2:])
    for token in tokens:
        option, _, inline = token.partition("=")
        if option in _CODEX_FORK_VALUED:
            value = inline if inline else next(tokens, "")
            key = value.partition("=")[0].strip("'\" ")
            if option in {"-c", "--config"} and (key.startswith("sandbox") or key == "profile"
                                                 or key.startswith("profiles.")):
                raise _fork_unsupported(template, f"configures a sandbox or a profile ({value!r}), which is not "
                                        "verified to apply to `codex exec fork` (codex-cli 0.172.0)")
        elif token not in _CODEX_FORK_FLAGS:
            raise _fork_unsupported(template, f"passes {token!r}, which `codex exec fork` does not take "
                                    "(codex-cli 0.172.0)")


# The interactive command that continues an ended plain call's conversation in an operator's own terminal (the
# dashboard's Chat tab, design dashboard_chat A4), per CLI: the transport the session id is read from, the id's own
# shape (a canonical UUID; `agy`'s ids by the fork design's D5), and the argv. `agy`'s command appends: its fork is
# the TUI's `/fork`, which the operator types first to leave the conversation as it was (fork design D9).
_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
INTERACTIVE_CONTINUE = {
    "claude": (_TRANSPORTS["claude"][2], _UUID, ("claude", "--resume", "${SESSION_ID}", "--fork-session")),
    "codex": (_TRANSPORTS["codex"][2], _UUID, ("codex", "fork", "${SESSION_ID}")),
    "agy": (_TRANSPORTS["agy"][2], r"[A-Za-z0-9][A-Za-z0-9_-]*", ("agy", "--conversation", "${SESSION_ID}")),
}
# The interactive client that runs a built-in's two-turn task turn under `run --chat` (design
# provider_interactive_calls N3), keyed by the built-in name; `ProviderRegistry.interactive_call` reads it. Not
# `interactive_session_support`, which admits a template to phased delivery. A row with `${SESSION_ID}` pins the
# session's id (Claude); Codex's rows and `agy`'s pin none (N6, AG2).
_CODEX_INTERACTIVE = ("codex", "--no-daemon", "--dangerously-bypass-approvals-and-sandbox", "--model", "${model}",
                      "--config", "model_reasoning_effort=${reasoning_effort}", "--config",
                      "check_for_update_on_startup=false", "${PROMPT}")
INTERACTIVE_LAUNCH = {
    "claude_unrestricted_workspace": ("claude", "--model", "${model}", "--effort", "${effort}", "--permission-mode",
                                      "bypassPermissions", "--session-id", "${SESSION_ID}", "${PROMPT}"),
    "codex_unrestricted_workspace": _CODEX_INTERACTIVE,
    "codex_gpt55_unrestricted_workspace": _CODEX_INTERACTIVE,
    # The headless flags with `-i` for `-p`, the task last. No `--settings` here: its value names the launch
    # directory, so the reader adds it before `-i` (`tui_command`, design AG1).
    "agy": ("agy", "--model", "${model}", "--effort", "${effort}", "--dangerously-skip-permissions", "-i",
            "${PROMPT}"),
}

def metered_templates(builtins: Dict[str, ProviderTemplate]) -> Dict[str, ProviderTemplate]:
    """`<name>_metered` and `<name>_plain` for each plain built-in `claude`/`codex`/`agy` template.

    `<name>_metered` is the same call printing transport JSON: the plain command gains its CLI's structured-output
    flags and `command_metadata_mode`, so the attempt's `usage.json` reports tokens; everything else is the original
    template's. `<name>_plain` is the original template under another name, which `ProviderRegistry.plain_call` does
    not redirect: the explicit unmetered call.
    """
    metered = {}
    for name, template in builtins.items():
        transport = _TRANSPORTS.get(template.command[0])
        if transport is None or template.command_metadata_mode is not None:
            continue
        at, flags, mode, _input = transport
        if at < 0 and template.command[at:] != _ARGV_PROMPT:
            raise ValueError(f"template {name!r} must end in `-p ${{PROMPT}}` to take metered flags before it")
        command = [*template.command[:at], *flags, *template.command[at:]]
        metered[f"{name}_metered"] = replace(template, name=f"{name}_metered", command=command,
                                             command_metadata_mode=mode)
        metered[f"{name}_plain"] = replace(template, name=f"{name}_plain")
    return metered


def open_input_argv(command: List[str]) -> List[str]:
    """`command` (a metered or fresh-session command) with its CLI's input flags: appended, or for a command that
    ends in `-p ${PROMPT}` (`agy`) put before `-p ""`, since the prompt is then the first input line (design
    dashboard_chat I1, I2)."""
    flags = list(_TRANSPORTS[command[0]][3])
    return [*command[:-2], *flags, "-p", ""] if command[-2:] == _ARGV_PROMPT else [*command, *flags]


def open_input_templates(builtins: Dict[str, ProviderTemplate]) -> Dict[str, ProviderTemplate]:
    """The open-input command of each plain built-in whose CLI has input flags and whose prompt travels on standard
    input or as the trailing `-p ${PROMPT}` (`agy`) (design dashboard_chat I1): its `<name>_metered` twin by
    `open_input_argv`, reading standard input, keyed by the plain name. Not registered:
    `ProviderRegistry.plain_call(name, open_input=True)` alone returns it, so template data is unchanged."""
    return {name: replace(twin, command=open_input_argv(twin.command), input_mode=InputMode.STDIN)
            for name, template in builtins.items()
            if (twin := builtins.get(f"{name}_metered")) is not None and twin.command[0] in _TRANSPORTS
            and _TRANSPORTS[twin.command[0]][3]
            and (template.input_mode == InputMode.STDIN or template.command[-2:] == _ARGV_PROMPT)}


def make_templates() -> Dict[str, ProviderTemplate]:
    """Build the full-only templates for one registry."""
    def codex_provider(
        name: str,
        model: str,
        *,
        turn_boundary_resume: bool = False,
        interactive_session: bool = False,
    ) -> ProviderTemplate:
        unrestricted_flags = ["--dangerously-bypass-approvals-and-sandbox"]
        return ProviderTemplate(
            name=name,
            command=[
                "codex",
                "exec",
                "--model",
                "${model}",
                "--config",
                "model_reasoning_effort=${reasoning_effort}",
                *unrestricted_flags,
            ],
            defaults={"model": model, "reasoning_effort": "high"},
            input_mode=InputMode.STDIN,
            session_support=ProviderSessionSupport(
                metadata_mode=ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT.value,
                fresh_command=[
                    "codex",
                    "exec",
                    "--json",
                    "--model",
                    "${model}",
                    "--config",
                    "model_reasoning_effort=${reasoning_effort}",
                    *unrestricted_flags,
                ],
                resume_command=[
                    "codex",
                    "exec",
                    "resume",
                    "${SESSION_ID}",
                    "--json",
                    "--model",
                    "${model}",
                    "--config",
                    "model_reasoning_effort=${reasoning_effort}",
                    *unrestricted_flags,
                ],
                turn_boundary_resume=turn_boundary_resume,
            ),
            interactive_session_support=(
                InteractiveSessionSupport(
                    schema_version="interactive_terminal_turn_queue.v1",
                    turn_boundary_messages=True,
                    command=(
                        "codex",
                        "--model",
                        "${model}",
                        "--config",
                        "model_reasoning_effort=${reasoning_effort}",
                        *unrestricted_flags,
                        "${PROMPT}",
                    ),
                    message_submit_keys=("ENTER", "ENTER"),
                    graceful_close_text="/exit",
                    graceful_close_submit_keys=("ENTER", "ENTER"),
                )
                if interactive_session
                else None
            ),
            call_policy_bindings={
                "model": CallPolicyBinding(target_param="model"),
                "effort": CallPolicyBinding(target_param="reasoning_effort"),
            },
        )

    def claude_provider(name: str, model: str) -> ProviderTemplate:
        return ProviderTemplate(
            name=name,
            command=["claude", "-p", "${PROMPT}", "--model", "${model}"],
            defaults={"model": model},
            input_mode=InputMode.ARGV,
            call_policy_bindings={
                "model": CallPolicyBinding(target_param="model"),
                "effort": CallPolicyBinding(
                    target_param="effort",
                    argv_fragment=["--effort", "${effort}"],
                ),
            },
        )

    def unrestricted_codex_provider(name: str, defaults: Dict[str, str]) -> ProviderTemplate:
        """The plain call, and session commands built from its own flags (two-turn design D2): fresh
        `codex exec --json <flags>`, resume `codex exec resume ${SESSION_ID} - --json <flags>`, where `-` is the
        prompt argument that reads stdin. Agent turns on them have not run against the real CLI."""
        flags = ["--dangerously-bypass-approvals-and-sandbox", "--skip-git-repo-check", "--model", "${model}",
                 "--config", "model_reasoning_effort=${reasoning_effort}"]
        return ProviderTemplate(
            name=name,
            command=["codex", "exec", *flags],
            defaults=defaults,
            input_mode=InputMode.STDIN,
            call_policy_bindings={
                "model": CallPolicyBinding(target_param="model"),
                "effort": CallPolicyBinding(target_param="reasoning_effort"),
            },
            session_support=ProviderSessionSupport(
                metadata_mode=ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT.value,
                fresh_command=["codex", "exec", "--json", *flags],
                resume_command=["codex", "exec", "resume", "${SESSION_ID}", "-", "--json", *flags],
                turn_boundary_resume=False,
            ),
        )

    def agy_provider() -> ProviderTemplate:
        flags = ["--model", "${model}", "--effort", "${effort}", "--dangerously-skip-permissions"]
        stream = ["--output-format", "stream-json"]
        return ProviderTemplate(
            name="agy",
            command=["agy", *flags, "-p", "${PROMPT}"],
            defaults={"model": "gemini-3.8-flash", "effort": "low"},
            input_mode=InputMode.ARGV,
            call_policy_bindings={
                "model": CallPolicyBinding(target_param="model"),
                "effort": CallPolicyBinding(target_param="effort"),
            },
            session_support=ProviderSessionSupport(
                metadata_mode=ProviderSessionMetadataMode.AGY_STREAM_JSON_STDOUT.value,
                fresh_command=["agy", *flags, *stream, "-p", "${PROMPT}"],
                resume_command=["agy", *flags, *stream, "--conversation", "${SESSION_ID}", "-p", "${PROMPT}"],
                turn_boundary_resume=False,
            ),
            env_unset=AGY_ENV_UNSET,
        )

    builtins = {
        "claude": claude_provider("claude", "claude-opus-4-6"),
        "claude_sonnet_summary": claude_provider(
            "claude_sonnet_summary", "claude-sonnet-4-6"
        ),
        "claude_haiku_summary": claude_provider(
            "claude_haiku_summary", "haiku"
        ),
        "gemini": ProviderTemplate(
            name="gemini",
            command=["gemini", "-p", "${PROMPT}"],
            defaults={},
            input_mode=InputMode.ARGV
        ),
        "codex": codex_provider(
            "codex",
            "gpt-5.5",
            turn_boundary_resume=True,
            interactive_session=True,
        ),
        "codex_gpt55": codex_provider("codex_gpt55", "gpt-5.5"),
        "codex_unrestricted_workspace": unrestricted_codex_provider("codex_unrestricted_workspace", {}),
        "codex_gpt55_unrestricted_workspace": unrestricted_codex_provider(
            "codex_gpt55_unrestricted_workspace", {"model": "gpt-5.5", "reasoning_effort": "high"}),
        "claude_unrestricted_workspace": ProviderTemplate(
            name="claude_unrestricted_workspace",
            command=[
                "claude",
                "-p",
                "--model",
                "${model}",
                "--effort",
                "${effort}",
                "--permission-mode",
                "bypassPermissions",
            ],
            defaults={},
            input_mode=InputMode.STDIN,
            call_policy_bindings={
                "model": CallPolicyBinding(target_param="model"),
                "effort": CallPolicyBinding(target_param="effort"),
            },
            session_support=ProviderSessionSupport(
                metadata_mode=ProviderSessionMetadataMode.CLAUDE_STREAM_JSON_STDOUT.value,
                fresh_command=[
                    "claude", "-p", "--output-format", "stream-json", "--verbose",
                    "--model", "${model}", "--effort", "${effort}",
                    "--permission-mode", "bypassPermissions",
                ],
                resume_command=[
                    "claude", "-p", "--resume", "${SESSION_ID}",
                    "--output-format", "stream-json", "--verbose",
                    "--model", "${model}", "--effort", "${effort}",
                    "--permission-mode", "bypassPermissions",
                ],
                turn_boundary_resume=False,
            ),
        ),
        "agy": agy_provider(),
        **omp_templates(),
    }
    builtins.update(metered_templates(builtins))
    return builtins


def fork_store(template: ProviderTemplate) -> str:
    cli = template.command[0]
    if cli == "codex":
        _check_codex_fork_options(template)
    else:
        named = next((token for token in template.command if token.partition("=")[0] in _CLAUDE_SESSION_FLAGS), None)
        if named is not None:
            raise _fork_unsupported(template, f"already names a session ({named.partition('=')[0]!r}); a fork adds its own")
    return _TRANSPORTS[cli][2]


def fork_argv(command: List[str]) -> List[str]:
    if command[0] == "claude":
        return [*command, "--resume", "${SESSION_ID}", "--fork-session"]
    return [*command[:2], "fork", "${SESSION_ID}", *command[2:], "-"]


def create_codec(metadata_mode, *, assistant_text_callback, tool_activity_callback, on_progress,
                 expected_session_id, expectation, acknowledgment_callback):
    if metadata_mode == ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT.value:
        return CodexExecJsonlAccumulator(
            assistant_text_callback=assistant_text_callback,
            tool_activity_callback=tool_activity_callback,
            on_progress=on_progress,
            expected_session_id=expected_session_id,
        )
    if metadata_mode == ProviderSessionMetadataMode.CLAUDE_STREAM_JSON_STDOUT.value:
        return ClaudeStreamJsonAccumulator(
            assistant_text_callback=assistant_text_callback,
            tool_activity_callback=tool_activity_callback,
            acknowledgment_callback=acknowledgment_callback,
        )
    if metadata_mode == ProviderSessionMetadataMode.AGY_STREAM_JSON_STDOUT.value:
        return AgyStreamJsonAccumulator(
            assistant_text_callback=assistant_text_callback,
            tool_activity_callback=tool_activity_callback,
            acknowledgment_callback=acknowledgment_callback,
        )

    return OmpJsonStdoutAccumulator(expectation=expectation, assistant_text_callback=assistant_text_callback)


def native_store(metadata_mode):
    return _Codex() if metadata_mode == ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT.value else _Claude()


def input_framing(cli: str):
    if cli == "claude":
        return frame_user_line, False
    if cli == "agy":
        return frame_input_line, True
    raise KeyError(cli)


def interactive_reader(cli: str):
    return {"agy": _AgyReader, "claude": _ClaudeReader, "codex": _CodexReader}[cli]


def reviewer_argv(command: list[str], result_path: str) -> list[str]:
    command = [token for token in command if token != "--dangerously-bypass-approvals-and-sandbox"]
    command[2:2] = ["--sandbox", "read-only"]
    return [*command, "--output-last-message", result_path]
