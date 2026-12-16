"""Code-owned routing for provider integrations shipped with Orchestrator."""

from dataclasses import dataclass
from importlib import import_module
from importlib.util import find_spec
from types import ModuleType

from orchestrator import __version__

from .types import ProviderSessionMetadataMode


class ProviderAdapterError(ValueError):
    """A selected provider integration cannot be used."""


class ProviderAdapterMissing(ProviderAdapterError):
    code = "provider_adapter_missing"


class ProviderAdapterIncomplete(ProviderAdapterError):
    code = "provider_adapter_incomplete"


@dataclass(frozen=True)
class AdapterOwner:
    module: str
    install_hint: str

    def load(self) -> ModuleType | None:
        # Check the expected module separately so a broken installation raises its own error.
        try:
            available = find_spec(self.module) is not None
        except ModuleNotFoundError as exc:
            if exc.name is None or not self.module.startswith(exc.name + "."):
                raise
            available = False
        if not available:
            return None
        try:
            return import_module(self.module)
        except ImportError as exc:
            raise ProviderAdapterIncomplete(f"cannot load {self.module}: {exc}; {self.install_hint}") from exc

    def require(self) -> ModuleType:
        adapter = self.load()
        if adapter is None:
            raise ProviderAdapterMissing(f"provider adapter is unavailable; {self.install_hint}")
        return adapter


PI = AdapterOwner("orchestrator.providers.pi.adapter", f"install orchestrator-pi=={__version__}")
BUNDLED = AdapterOwner(
    "orchestrator.providers.bundled.adapter",
    f"install the full orchestrator=={__version__} distribution in a separate environment",
)

_BUNDLED_METERED_BASES = (
    "agy", "claude", "claude_haiku_summary", "claude_sonnet_summary", "claude_unrestricted_workspace",
    "codex", "codex_gpt55", "codex_gpt55_unrestricted_workspace", "codex_unrestricted_workspace",
)
BUILTIN_OWNERS = {
    **{name: BUNDLED for name in (*_BUNDLED_METERED_BASES, "gemini", "omp", "omp_conf", "omp_conf_inference",
                                  "omp_no_tools", "omp_unrestricted_workspace")},
    **{name + suffix: BUNDLED for name in _BUNDLED_METERED_BASES for suffix in ("_metered", "_plain")},
    **dict.fromkeys(("pi", "pi_plain", "pi_metered"), PI),
}

_CLI_OWNERS = {
    **dict.fromkeys(("agy", "claude", "codex", "gemini", "omp"), BUNDLED),
    "pi": PI,
}
_MODE_OWNERS = {
    mode.value: PI if mode is ProviderSessionMetadataMode.PI_JSON_STDOUT else BUNDLED
    for mode in ProviderSessionMetadataMode
}


def owner_for_cli(cli: str) -> AdapterOwner | None:
    return _CLI_OWNERS.get(cli)


def owner_for_mode(mode: str | None) -> AdapterOwner | None:
    return _MODE_OWNERS.get(mode)
