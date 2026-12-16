"""Operator notices on the provider host execution path."""

import sys
from functools import cache
from threading import Lock


HOST_PROVIDER_ACCESS = "[provider_host_access]"


def _warning(provider_name: str | None) -> str:
    # An unprepared invocation has no template identity. Its argv can carry prompt data.
    provider = f"Provider template {provider_name!r}" if provider_name is not None else "Provider invocation"
    return (f"{HOST_PROVIDER_ACCESS} {provider} runs with host access. A future release will "
            "require an operator access decision. See specs/cli.md#provider-access-migration.")


@cache
def _relayable_warnings() -> frozenset[str]:
    from .registry import ProviderRegistry

    return frozenset(_warning(name) for name in ProviderRegistry().list_providers())


def _write_warning(line: str) -> None:
    if sys.stderr is None:
        return
    try:
        sys.stderr.write(line + "\n")
        sys.stderr.flush()
    except (OSError, ValueError):
        # A closed diagnostic stream must not change the run's result.
        pass


class HostProviderWarnings:
    """Warn once per template in an invocation, including parallel launches."""

    def __init__(self) -> None:
        self._seen: set[str] = set()
        self._lock = Lock()

    def before_launch(self, provider_name: str | None) -> None:
        self._print_once(_warning(provider_name))

    def relay(self, line: str) -> None:
        """Keep access notices visible when a wrapper logs its child runs' stderr."""
        line = line.rstrip("\n")
        # Child stderr can also carry provider output. Only forward complete notices for evaluated templates.
        if line.startswith(HOST_PROVIDER_ACCESS) and line in _relayable_warnings():
            self._print_once(line)

    def _print_once(self, line: str) -> None:
        with self._lock:
            if line in self._seen:
                return
            _write_warning(line)
            self._seen.add(line)
