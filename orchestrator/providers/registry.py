"""
Provider registry for managing provider templates.

Implements provider template storage, lookup, and parameter merging per specs/providers.md.
"""

import logging
from pathlib import Path
from dataclasses import replace
from typing import Any, Dict, List, Optional

from .omp_templates import omp_templates
from .types import (
    CallPolicyBinding,
    InputMode,
    InteractiveSessionSupport,
    ProviderSessionMetadataMode,
    ProviderSessionSupport,
    ProviderTemplate,
)


logger = logging.getLogger(__name__)

# Structured-output flags per CLI, inserted at an index of the plain command: after the subcommand prefix
# (`claude -p`, `codex exec`), or before the trailing `-p ${PROMPT}` (`agy`, whose `-p` takes the next argument);
# then the input flags that keep the CLI's standard input open as a stream of messages (design dashboard_chat I1),
# which `open_input_argv` adds to a command. Claude and `agy` have them; Codex has none.
_TRANSPORTS = {
    "claude": (2, ("--output-format", "stream-json", "--verbose"),
               ProviderSessionMetadataMode.CLAUDE_STREAM_JSON_STDOUT.value,
               ("--input-format", "stream-json", "--replay-user-messages")),
    "pi": (2, ("--mode", "json"), ProviderSessionMetadataMode.PI_JSON_STDOUT.value, ("--mode", "rpc")),
    "codex": (2, ("--json",), ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT.value, ()),
    "agy": (-2, ("--output-format", "stream-json"), ProviderSessionMetadataMode.AGY_STREAM_JSON_STDOUT.value,
            ("--input-format", "stream-json")),
}
_ARGV_PROMPT = ["-p", "${PROMPT}"]
# A call that forks a session named by its id (provider_call_fork_session design D2), by the template's CLI
# (`command[0]`): the native-store mode its sessions are looked up in. Claude appends `--resume ${SESSION_ID}
# --fork-session`; Codex turns `exec` into `exec fork ${SESSION_ID}` and appends `-` (fork reads stdin only for `-`).
# Pi uses `--fork` with the exact native path resolved by the executor.
_FORKS = {"claude": ProviderSessionMetadataMode.CLAUDE_STREAM_JSON_STDOUT.value,
          "codex": ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT.value,
          "pi": ProviderSessionMetadataMode.PI_JSON_STDOUT.value}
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


class ProviderSessionRefusal(ValueError):
    """A call from an existing session refused before launch (design D5); `code` is its diagnostic code."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


def _fork_unsupported(template: ProviderTemplate, why: str) -> ProviderSessionRefusal:
    return ProviderSessionRefusal("provider_session_fork_unsupported", f"provider {template.name!r} {why}")


def fork_store(template: ProviderTemplate) -> str:
    """The native-store mode of the CLI that forks `template`'s sessions; ProviderSessionRefusal if it cannot."""
    cli = template.command[0] if template.command else None
    if cli not in _FORKS or (cli == "codex" and template.command[1:2] != ["exec"]):
        raise _fork_unsupported(template, f"({cli}) cannot fork a session: only `claude`, `codex exec`, `pi` and an `agy` "
                                "template with a resume command can")
    if cli == "codex":
        _check_codex_fork_options(template)
    named = next((token for token in template.command if token.partition("=")[0] in _CLAUDE_SESSION_FLAGS), None)
    if cli == "claude" and named is not None:
        raise _fork_unsupported(template, f"already names a session ({named.partition('=')[0]!r}); a fork adds its own")
    if cli == "pi":
        flags = {"--session", "--session-id", "--fork", "--continue", "--resume", "-c", "-r"}
        if any(token.partition("=")[0] in flags for token in template.command):
            raise _fork_unsupported(template, "already names a Pi session")
    return _FORKS[cli]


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


def fork_argv(template: ProviderTemplate, command: List[str]) -> List[str]:
    """`command`, the template's command with its policy fragments, as a fork of the session `${SESSION_ID}`."""
    fork_store(template)
    if command[0] == "claude":
        return [*command, "--resume", "${SESSION_ID}", "--fork-session"]
    if command[0] == "pi":
        from .native_store_pi import pi_session_root

        command = [word for word in command if word != "--no-session"]
        if not any(word.partition("=")[0] == "--session-dir" for word in command):
            command.extend(["--session-dir", str(pi_session_root())])
        return [*command, "--fork", "${SESSION_ID}"]
    return [*command[:2], "fork", "${SESSION_ID}", *command[2:], "-"]


def continues_sessions(template: ProviderTemplate) -> bool:
    """Whether `:continue-session` can append through agy or Pi's checked native resume command."""
    session = template.session_support
    if session is None or session.resume_command is None:
        return False
    return template.command[:1] == ["agy"] or (template.command[:1] == ["pi"]
        and session.metadata_mode == ProviderSessionMetadataMode.PI_JSON_STDOUT.value)


def forks_in_tui(template: Optional[ProviderTemplate]) -> bool:
    """Whether `:fork-session` forks through the agy TUI's `/fork` step and then resumes the fork: agy with a
    `resume_command` (design D9). Such a template is not forked by its argv (`fork_store` refuses it)."""
    return template is not None and template.command[:1] == ["agy"] and continues_sessions(template)


# The agy fork step (design D9): the TUI it opens on the source, with no model, effort or other flag and no prompt,
# and the last `agy` release on which the step was checked live, named in a refusal on a screen (no version pin):
# L1 on 1.5.20, its screens captured by hand; L2 on 1.5.23, the step succeeding twice through the product with the
# session-only trust, its own screens not captured (fork plan ledger).
AGY_FORK_TUI = ("agy", "--conversation", "${SESSION_ID}")
AGY_FORK_VERIFIED = "1.5.23"
# The last `agy` release whose interactive task turn was checked live (design AG4): L3's full checks on 1.5.22, and
# stage D's unattended turn with the session-only trust on 1.5.23. Named in the notices of a stalled rule, never a pin.
AGY_INTERACTIVE_VERIFIED = "1.5.23"


# The interactive command that continues an ended plain call's conversation in an operator's own terminal (the
# dashboard's Chat tab, design dashboard_chat A4), per CLI: the transport the session id is read from, the id's own
# shape (a canonical UUID; `agy`'s ids by the fork design's D5), and the argv. `agy`'s command appends: its fork is
# the TUI's `/fork`, which the operator types first to leave the conversation as it was (fork design D9).
_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_PI_CONTEXT_FLAGS = ("--system-prompt", "", "--append-system-prompt", "", "--no-context-files",
                     "--no-skills", "--no-prompt-templates", "--no-extensions", "--no-approve")
_PI_TUI = ("pi", "--provider", "openai-codex", "--model", "${model}", *_PI_CONTEXT_FLAGS,
           "--session-id", "${SESSION_ID}", "-e", str(Path(__file__).with_name("pi_interactive_extension.mjs")),
           "${PROMPT}")
INTERACTIVE_CONTINUE = {
    "claude": (_TRANSPORTS["claude"][2], _UUID, ("claude", "--resume", "${SESSION_ID}", "--fork-session")),
    "codex": (_TRANSPORTS["codex"][2], _UUID, ("codex", "fork", "${SESSION_ID}")),
    "pi": (_TRANSPORTS["pi"][2], _UUID, ("pi", "--fork", "${SESSION_ID}", *_PI_CONTEXT_FLAGS)),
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
    "pi": _PI_TUI,
    "pi_metered": _PI_TUI,
    "pi_plain": _PI_TUI,
    "claude_unrestricted_workspace": ("claude", "--model", "${model}", "--effort", "${effort}", "--permission-mode",
                                      "bypassPermissions", "--session-id", "${SESSION_ID}", "${PROMPT}"),
    "codex_unrestricted_workspace": _CODEX_INTERACTIVE,
    "codex_gpt55_unrestricted_workspace": _CODEX_INTERACTIVE,
    # The headless flags with `-i` for `-p`, the task last. No `--settings` here: its value names the launch
    # directory, so the reader adds it before `-i` (`tui_command`, design AG1).
    "agy": ("agy", "--model", "${model}", "--effort", "${effort}", "--dangerously-skip-permissions", "-i",
            "${PROMPT}"),
}
# The `agy` TUI's own environment, for its terminal status (design AG3), and no other launch's.
AGY_INTERACTIVE_ENV = {"AGY_CLI_OSC7501": "on", "AGY_CLI_OSC7501_MESSAGES": "brief"}
# The variables a surrounding Claude Code session sets (design dashboard_chat X9). The browser terminal unsets them
# with the result locator (`dashboard/terminal.py` SESSION_UNSET); an interactive client's environment drops them
# (design provider_interactive_calls N11). Exact names only: headless launches strip no prefix.
CLAUDE_SESSION_EXACT = ("CLAUDECODE", "CLAUDE_PID", "CLAUDE_EFFORT")
CLAUDE_SESSION_NAMES = (*CLAUDE_SESSION_EXACT, "CLAUDE_CODE_CHILD_NOTES_DIR", "CLAUDE_CODE_CHILD_SESSION",
                        "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_EXECPATH", "CLAUDE_CODE_MESSAGING_SOCKET",
                        "CLAUDE_CODE_MESSAGING_TOKEN", "CLAUDE_CODE_SESSION_ATTENDED", "CLAUDE_CODE_SESSION_ID")
# Key and cloud-credential variables the `agy` binary reads; a built-in `agy` call never hands the parent's to it.
AGY_ENV_UNSET = ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_GENAI_USE_VERTEXAI", "GOOGLE_GENAI_USE_ENTERPRISE",
                 "GOOGLE_APPLICATION_CREDENTIALS", "GOOGLE_CLOUD_PROJECT", "GOOGLE_CLOUD_LOCATION")


def metered_templates(builtins: Dict[str, ProviderTemplate]) -> Dict[str, ProviderTemplate]:
    """`<name>_metered` and `<name>_plain` for each plain built-in `claude`/`codex`/`agy`/`pi` template.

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
    if command[0] == "pi":
        # RPC owns stdin and must not inherit print mode.
        command = list(command)
        if "--mode" in command:
            at = command.index("--mode")
            del command[at:at + 2]
        return [word for word in command if word != "-p"] + ["--mode", "rpc"]
    flags = list(_TRANSPORTS[command[0]][3])
    return [*command[:-2], *flags, "-p", ""] if command[-2:] == _ARGV_PROMPT else [*command, *flags]


def open_input_templates(builtins: Dict[str, ProviderTemplate]) -> Dict[str, ProviderTemplate]:
    """The open-input command of each plain built-in whose CLI has input flags and whose prompt travels on standard
    input or as the trailing `-p ${PROMPT}` (`agy`) (design dashboard_chat I1): its `<name>_metered` twin by
    `open_input_argv`, reading standard input, keyed by the plain name. Not registered:
    `ProviderRegistry.plain_call(name, open_input=True)` alone returns it, so template data is unchanged."""
    return {name: replace(twin, command=open_input_argv(twin.command), input_mode=InputMode.STDIN)
            for name, template in builtins.items()
            if (twin := builtins.get(f"{name}_metered")) is not None and _TRANSPORTS[twin.command[0]][3]
            and (template.input_mode == InputMode.STDIN or template.command[-2:] == _ARGV_PROMPT)}


class ProviderRegistry:
    """
    Registry for provider templates.

    Manages provider templates from workflow definitions and provides
    lookup and validation capabilities.
    """

    def __init__(self):
        """Initialize empty provider registry."""
        self._providers: Dict[str, ProviderTemplate] = {}
        builtin_providers = self._load_builtin_providers()
        for provider in builtin_providers.values():
            self._raise_if_invalid(provider)
        self._builtin_providers = builtin_providers
        self._open_input = open_input_templates(builtin_providers)

    def _load_builtin_providers(self) -> Dict[str, ProviderTemplate]:
        """
        Load built-in provider templates.

        Returns:
            Dictionary of built-in provider templates
        """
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

        def pi_provider() -> ProviderTemplate:
            """pi print mode for calls that want its short default prompt and tools; empty system-prompt values
            suppress auto-loaded system-prompt files, and opt-out flags suppress context sources.
            It still trusts pi's global config and account state. `--provider openai-codex` selects a provider, but
            does not guarantee billing treatment. The model has no default. Ordinary calls are ephemeral; `pi_plain` selects text output
            with unknown usage, while `pi` and `pi_metered` use JSON output."""
            from .native_store_pi import pi_session_root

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
            "pi": pi_provider(),
            **omp_templates(),
        }
        builtins.update(metered_templates(builtins))
        return builtins

    @staticmethod
    def _raise_if_invalid(provider: ProviderTemplate) -> None:
        """Reject an invalid template at either registry entry boundary."""
        errors = provider.validate()
        if errors:
            raise ValueError(f"Invalid provider template: {'; '.join(errors)}")

    def register(self, provider: ProviderTemplate) -> None:
        """
        Register a provider template.

        Args:
            provider: Provider template to register

        Raises:
            ValueError: If provider is invalid
        """
        self._raise_if_invalid(provider)

        self._providers[provider.name] = provider
        logger.debug(f"Registered provider: {provider.name}")

    def register_from_workflow(self, providers_config: Dict[str, Dict]) -> List[str]:
        """
        Register providers from workflow configuration.

        Args:
            providers_config: Provider definitions from a compiled workflow

        Returns:
            List of validation errors (empty if all valid)
        """
        errors = []

        for name, config in providers_config.items():
            try:
                # Parse input mode
                input_mode = InputMode(config.get("input_mode", "argv"))

                interactive_session_support = None
                if "interactive_session_support" in config:
                    interactive_session_support = (
                        self._parse_interactive_session_support(
                            config["interactive_session_support"]
                        )
                    )

                provider = ProviderTemplate(
                    name=name,
                    command=config.get("command", []),
                    defaults=config.get("defaults", {}),
                    input_mode=input_mode,
                    session_support=self._parse_session_support(config.get("session_support")),
                    interactive_session_support=interactive_session_support,
                )

                # Validate before registering
                validation_errors = provider.validate()
                if validation_errors:
                    errors.extend(validation_errors)
                else:
                    self.register(provider)

            except Exception as e:
                errors.append(f"Error registering provider '{name}': {e}")

        return errors

    def _parse_session_support(self, config: Any) -> Optional[ProviderSessionSupport]:
        """Parse optional session-support command variants from workflow config."""
        if config is None or not isinstance(config, dict):
            return None

        fresh_command = config.get("fresh_command", [])
        resume_command = config.get("resume_command")
        metadata_mode = config.get("metadata_mode", "")
        return ProviderSessionSupport(
            metadata_mode=metadata_mode,
            fresh_command=fresh_command if isinstance(fresh_command, list) else [],
            resume_command=resume_command if isinstance(resume_command, list) else None,
            turn_boundary_resume=config.get("turn_boundary_resume", False),
        )

    def _parse_interactive_session_support(
        self,
        config: Any,
    ) -> InteractiveSessionSupport:
        """Parse one closed queued-interactive-session capability object."""
        if not isinstance(config, dict):
            raise ValueError(
                "interactive_session_support must be an object"
            )

        required_fields = {
            "schema_version",
            "turn_boundary_messages",
            "command",
            "message_submit_keys",
            "graceful_close_text",
            "graceful_close_submit_keys",
        }
        observed_fields = set(config)
        missing = sorted(required_fields - observed_fields)
        extra = sorted(observed_fields - required_fields)
        field_errors = []
        if missing:
            field_errors.append(f"missing fields: {', '.join(missing)}")
        if extra:
            field_errors.append(f"extra fields: {', '.join(extra)}")
        if field_errors:
            raise ValueError(
                "interactive_session_support "
                + "; ".join(field_errors)
            )

        expected_types = {
            "schema_version": (str, "string"),
            "turn_boundary_messages": (bool, "boolean"),
            "command": (list, "list"),
            "message_submit_keys": (list, "list"),
            "graceful_close_text": (str, "string"),
            "graceful_close_submit_keys": (list, "list"),
        }
        for field_name, (expected_type, type_label) in expected_types.items():
            if type(config[field_name]) is not expected_type:
                raise ValueError(
                    "interactive_session_support."
                    f"{field_name} must be a {type_label}"
                )

        return InteractiveSessionSupport(
            schema_version=config["schema_version"],
            turn_boundary_messages=config["turn_boundary_messages"],
            command=config["command"],
            message_submit_keys=config["message_submit_keys"],
            graceful_close_text=config["graceful_close_text"],
            graceful_close_submit_keys=config[
                "graceful_close_submit_keys"
            ],
        )

    def get(self, name: str) -> Optional[ProviderTemplate]:
        """
        Get a provider template by name.

        Args:
            name: Provider name

        Returns:
            Provider template or None if not found
        """
        # Check workflow providers first, then built-in
        return self._providers.get(name) or self._builtin_providers.get(name)

    def plain_call(self, name: str, open_input: bool = False) -> Optional[ProviderTemplate]:
        """The template a call of `name` without a provider session launches (design M1): a built-in's
        `<name>_metered` twin when it has one, so the call records usage; otherwise what `get` returns. A template
        registered under a built-in's name is used as registered. With `open_input`, a built-in that `opens_input`
        launches its open-input command (design dashboard_chat I1); every other name resolves as without it."""
        if name in self._providers:
            return self._providers[name]
        opened = self._open_input.get(name) if open_input else None
        return opened or self._builtin_providers.get(f"{name}_metered") or self._builtin_providers.get(name)

    def interactive_call(self, name: str) -> Optional[tuple]:
        """The interactive launch row of the built-in `name` (`INTERACTIVE_LAUNCH`); None for any other name and
        for a template a workflow registers under a built-in's name, as `plain_call` treats it."""
        return None if name in self._providers else INTERACTIVE_LAUNCH.get(name)

    def supports_observer_reviewer(self, name: str) -> bool:
        """Only unmodified built-in Codex and Pi session commands have trusted reviewer profiles."""
        template = self._builtin_providers.get(name) if name not in self._providers else None
        return bool(template is not None and not name.endswith('_plain') and template.session_support is not None
                    and (template.session_support.metadata_mode, template.session_support.fresh_command[:2]) in (
                        (ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT.value, ["codex", "exec"]),
                        (ProviderSessionMetadataMode.PI_JSON_STDOUT.value, ["pi", "-p"]))
                    and template.session_support.resume_command is not None)

    def opens_input(self, name: str) -> bool:
        """Whether a call of `name` launches with its input kept open (open input, `plain_call`)."""
        return name not in self._providers and name in self._open_input

    def exists(self, name: str) -> bool:
        """
        Check if a provider is registered.

        Args:
            name: Provider name

        Returns:
            True if provider exists
        """
        return name in self._providers or name in self._builtin_providers

    def is_builtin(self, name: str) -> bool:
        """Whether a provider name resolves to its built-in template rather than a workflow override."""
        return name not in self._providers and name in self._builtin_providers

    def list_providers(self) -> List[str]:
        """
        List all registered provider names.

        Returns:
            List of provider names
        """
        return list(set(self._providers.keys()) | set(self._builtin_providers.keys()))

    def merge_params(
        self,
        provider_name: str,
        step_params: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Merge provider defaults with step parameters.

        Step parameters override defaults per specs/providers.md.
        Supports nested structures for AT-44.

        Args:
            provider_name: Provider name
            step_params: Step-level provider parameters (can be nested)

        Returns:
            Merged parameters (step wins over defaults)
        """
        provider = self.get(provider_name)
        if not provider:
            return step_params or {}

        # Start with defaults
        merged = self._deep_copy_dict(provider.defaults)

        # Deep merge step params (step wins)
        if step_params:
            merged = self._deep_merge(merged, step_params)

        logger.debug(f"Merged params for {provider_name}: {merged}")
        return merged

    def _deep_copy_dict(self, source: Dict[str, Any]) -> Dict[str, Any]:
        """
        Create a deep copy of a dictionary.

        Args:
            source: Source dictionary

        Returns:
            Deep copy of the dictionary
        """
        import copy
        return copy.deepcopy(source)

    def _deep_merge(self, base: Dict[str, Any], overlay: Dict[str, Any]) -> Dict[str, Any]:
        """
        Deep merge overlay dict into base dict.

        Args:
            base: Base dictionary
            overlay: Overlay dictionary (takes precedence)

        Returns:
            Merged dictionary
        """
        result = self._deep_copy_dict(base)

        for key, value in overlay.items():
            if key in result and isinstance(result[key], dict) and isinstance(value, dict):
                # Recursively merge nested dicts
                result[key] = self._deep_merge(result[key], value)
            else:
                # Overlay value takes precedence
                result[key] = value

        return result
