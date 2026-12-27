"""
Provider registry for managing provider templates.

Implements provider template storage, lookup, and parameter merging per specs/providers.md.
"""

import logging
from types import ModuleType
from typing import Any, Dict, List, Optional

from ..contracts.provider_slash import is_provider_slash_command
from .adapters import (
    BUNDLED, PI, BUILTIN_OWNERS, ProviderAdapterIncomplete, ProviderAdapterMissing, owner_for_cli, owner_for_mode,
)
from .types import (
    InputMode,
    InteractiveSessionSupport,
    ProviderSessionMetadataMode,
    ProviderSessionSupport,
    ProviderTemplate,
)


logger = logging.getLogger(__name__)


class ProviderSessionRefusal(ValueError):
    """A native provider call refused before launch; `code` is its diagnostic code."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


def _fork_unsupported(template: ProviderTemplate, why: str) -> ProviderSessionRefusal:
    return ProviderSessionRefusal("provider_session_fork_unsupported", f"provider {template.name!r} {why}")


def _slash_unsupported(name: str, command: str, why: str) -> ProviderSessionRefusal:
    return ProviderSessionRefusal("provider_slash_unsupported", f"provider {name!r} command {command!r}: {why}")


def fork_store(template: ProviderTemplate) -> str:
    """Return the native-store mode of the CLI that forks the template's sessions."""
    cli = template.command[0] if template.command else None
    if cli == "pi":
        return PI.require().fork_store(template)
    if cli == "claude" or (cli == "codex" and template.command[1:2] == ["exec"]):
        return BUNDLED.require().fork_store(template)
    raise _fork_unsupported(template, f"({cli}) cannot fork a session: only `claude`, `codex exec`, `pi` and an `agy` "
                            "template with a resume command can")


def fork_argv(template: ProviderTemplate, command: List[str]) -> List[str]:
    """Turn the command and its policy fragments into a fork of `${SESSION_ID}`."""
    fork_store(template)
    return owner_for_cli(command[0]).require().fork_argv(command)


def metered_templates(builtins: Dict[str, ProviderTemplate]) -> Dict[str, ProviderTemplate]:
    """Produce metered and plain aliases for supported CLI templates."""
    templates = {}
    for owner in (BUNDLED, PI):
        if (adapter := owner.load()) is not None:
            templates.update(adapter.metered_templates(builtins))
    return templates


def open_input_templates(builtins: Dict[str, ProviderTemplate]) -> Dict[str, ProviderTemplate]:
    """Return the open-input variants of the supplied templates."""
    templates = {}
    for owner in (BUNDLED, PI):
        if (adapter := owner.load()) is not None:
            templates.update(adapter.open_input_templates(builtins))
    return templates


def open_input_argv(command: List[str]) -> List[str]:
    """Convert a provider command to its open-input form."""
    cli = command[0]
    owner = owner_for_cli(cli)
    if owner is None:
        raise KeyError(cli)
    return owner.require().open_input_argv(command)


def interactive_continue(cli: str):
    owner = owner_for_cli(cli)
    adapter = owner.load() if owner is not None else None
    return adapter.INTERACTIVE_CONTINUE.get(cli) if adapter is not None else None


def __getattr__(name: str):
    if name not in {"INTERACTIVE_CONTINUE", "INTERACTIVE_LAUNCH"}:
        raise AttributeError(name)
    rows = {}
    for owner in (BUNDLED, PI):
        if (adapter := owner.load()) is not None:
            rows.update(getattr(adapter, name))
    return rows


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


class ProviderRegistry:
    """
    Registry for provider templates.

    Manages provider templates from workflow definitions and provides
    lookup and validation capabilities.
    """

    def __init__(self):
        self._providers: Dict[str, ProviderTemplate] = {}
        self._builtin_providers: Dict[str, ProviderTemplate] = {}
        self._open_input: Dict[str, ProviderTemplate] = {}
        self._loaded_owners = set()

    def _load_owner(self, owner) -> None:
        if owner in self._loaded_owners or (adapter := owner.load()) is None:
            return
        templates = adapter.make_templates()
        expected = {name for name, provider_owner in BUILTIN_OWNERS.items() if provider_owner == owner}
        if templates.keys() != expected:
            raise ProviderAdapterIncomplete(f"unexpected templates in {owner.module}; {owner.install_hint}")
        for provider in templates.values():
            self._raise_if_invalid(provider)
        self._builtin_providers.update(templates)
        self._open_input.update(adapter.open_input_templates(templates))
        self._loaded_owners.add(owner)

    def _builtin(self, name: str) -> Optional[ProviderTemplate]:
        if (owner := BUILTIN_OWNERS.get(name)) is not None:
            self._load_owner(owner)
        return self._builtin_providers.get(name)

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

    def require_available(self, name: str) -> bool:
        """Resolve a selected template and distinguish a missing adapter from an unknown name."""
        if self.exists(name):
            return True
        owner = BUILTIN_OWNERS.get(name)
        if owner is not None:
            raise ProviderAdapterMissing(f"{name}: provider adapter is unavailable; {owner.install_hint}")
        return False

    def get(self, name: str) -> Optional[ProviderTemplate]:
        """
        Get a provider template by name.

        Args:
            name: Provider name

        Returns:
            Provider template or None if not found
        """
        # Check workflow providers first, then built-in
        return self._providers.get(name) or self._builtin(name)

    def plain_call(self, name: str, open_input: bool = False) -> Optional[ProviderTemplate]:
        """The template a call of `name` without a provider session launches (design M1): a built-in's
        `<name>_metered` twin when it has one, so the call records usage; otherwise what `get` returns. A template
        registered under a built-in's name is used as registered. With `open_input`, a built-in that `opens_input`
        launches its open-input command (design dashboard_chat I1); every other name resolves as without it."""
        if name in self._providers:
            return self._providers[name]
        template = self._builtin(name)
        opened = self._open_input.get(name) if open_input else None
        return opened or self._builtin_providers.get(f"{name}_metered") or template

    def final_text_capability_error(
        self, name: str, mode: str, *, observation: bool = False, missing: str | None = None,
    ) -> Optional[Dict[str, Any]]:
        """Return a pre-launch refusal unless this built-in route has checked terminal reply evidence."""
        if name in self._providers or name not in BUILTIN_OWNERS:
            adapter = "workflow provider"
            missing = missing or "verified built-in adapter identity"
        else:
            template = self._builtin(name)
            adapter = template.command[0] if template and template.command else "unknown"
            if missing is None:
                if mode == "plain":
                    selected = self.plain_call(name)
                    metadata_mode = selected.command_metadata_mode if selected else None
                    available = selected is not None
                elif mode in {"fresh_session", "continuation"}:
                    support = template.session_support if template else None
                    command = (support.fresh_command if mode == "fresh_session" else support.resume_command) if support else None
                    metadata_mode = support.metadata_mode if support else None
                    available = command is not None
                else:
                    metadata_mode = None
                    available = False
                if not available:
                    missing = f"a verified {mode} dispatch route"
                elif adapter != "codex" or metadata_mode != ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT.value:
                    missing = "a terminal-bound Codex exec JSONL reply with ordinary prompt data"
                elif mode not in {"plain", "fresh_session", "continuation"}:
                    missing = "request-bound terminal evidence for this invocation mode"
        if observation and missing is None:
            # Observation consumes the same provider stdout bytes as the authoritative transport accumulator.
            if adapter != "codex":
                missing = "terminal evidence on the observed stdout transport"
        if missing is None:
            return None
        observed_mode = f"{mode}+observation" if observation else mode
        return {
            "type": "provider_final_text_unsupported",
            "message": f"provider {name!r} adapter {adapter!r} invocation mode {observed_mode!r} lacks {missing}",
            "context": {"provider": name, "adapter": adapter, "mode": observed_mode, "missing_capability": missing},
        }

    def interactive_call(self, name: str) -> Optional[tuple]:
        """The interactive launch row of the built-in `name` (`INTERACTIVE_LAUNCH`); None for any other name and
        for a template a workflow registers under a built-in's name, as `plain_call` treats it."""
        if name in self._providers or self._builtin(name) is None:
            return None
        return BUILTIN_OWNERS[name].require().INTERACTIVE_LAUNCH.get(name)

    def supports_observer_reviewer(self, name: str) -> bool:
        """Only unmodified built-in Codex and Pi session commands have trusted reviewer profiles."""
        template = self._builtin(name) if name not in self._providers else None
        return bool(template is not None and not name.endswith('_plain') and template.session_support is not None
                    and (template.session_support.metadata_mode, template.session_support.fresh_command[:2]) in (
                        (ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT.value, ["codex", "exec"]),
                        (ProviderSessionMetadataMode.PI_JSON_STDOUT.value, ["pi", "-p"]))
                    and template.session_support.resume_command is not None)

    def slash_preflight(self, name: str, command: str) -> ModuleType:
        """Resolve the adapter for a trusted metered built-in's native command."""
        if is_provider_slash_command(command) and not name.endswith("_plain") and self.is_builtin(name):
            mode = self.plain_call(name).command_metadata_mode
            owner = owner_for_mode(mode)
            if owner is not None and owner == BUILTIN_OWNERS[name]:
                adapter = owner.require()
                hint = adapter.SLASH_COMMAND_HINTS.get(mode)
                if hint is not None:
                    if adapter.supports_slash_command(mode, command):
                        return adapter
                    raise _slash_unsupported(name, command, hint)
        raise _slash_unsupported(name, command, "use a bare command with a metered built-in Claude, agy, "
                                 "Codex (/review or /skill:<name>), or Pi (/skill:<name> or /<template>) provider")

    def opens_input(self, name: str) -> bool:
        """Whether a call of `name` launches with its input kept open (open input, `plain_call`)."""
        return name not in self._providers and self._builtin(name) is not None and name in self._open_input

    def exists(self, name: str) -> bool:
        """
        Check if a provider is registered.

        Args:
            name: Provider name

        Returns:
            True if provider exists
        """
        return name in self._providers or self._builtin(name) is not None

    def is_builtin(self, name: str) -> bool:
        """Whether a provider name resolves to its built-in template rather than a workflow override."""
        return name not in self._providers and self._builtin(name) is not None

    def list_providers(self) -> List[str]:
        """
        List all registered provider names.

        Returns:
            List of provider names
        """
        for owner in (BUNDLED, PI):
            self._load_owner(owner)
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
