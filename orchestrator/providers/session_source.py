"""Shared native session location and provenance checks."""

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict

from .registry import ProviderSessionRefusal


_SESSION_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def _require_session_id(value: Any, form: "re.Pattern[str]", what: str) -> None:
    if not isinstance(value, str) or not form.fullmatch(value):
        raise ProviderSessionRefusal("provider_session_id_invalid", f"session id {value!r} is not {what}")


@dataclass(frozen=True)
class _ForkSource:
    """A located source session: its CLI, the home searched and the file (never shown: a refusal names the home)."""

    cli: str
    session_id: str
    home: Path
    path: Path

    def unreadable(self, exc: OSError) -> ProviderSessionRefusal:
        return ProviderSessionRefusal("provider_session_not_found", f"{self.cli} session {self.session_id} under "
                                      f"{self.home} cannot be read ({exc.strerror or type(exc).__name__})")

    def evidence(self) -> Dict[str, Any]:
        """The file's size and SHA-256, read once at launch (design D4)."""
        try:
            with open(self.path, "rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
                size = stream.tell()
        except OSError as exc:
            raise self.unreadable(exc) from None
        return {"cli": self.cli, "session_id": self.session_id, "home": str(self.home), "size": size,
                "sha256": "sha256:" + digest}


def _locate_source(cli: str, adapter: Any, session_id: str) -> _ForkSource:
    """Locate the source with the native-store adapter and check it opens; nothing is read."""
    try:
        found = adapter.locate(session_id)
    except OSError as exc:
        raise _ForkSource(cli, session_id, adapter.home, adapter.home).unreadable(exc) from None
    if found.ambiguous:
        raise ProviderSessionRefusal("provider_session_ambiguous",
                                     f"{cli} session {session_id} matches more than one file under {adapter.home}")
    if found.path is None:
        raise ProviderSessionRefusal("provider_session_not_found", f"no {cli} session {session_id} under {adapter.home}")
    source = _ForkSource(cli, session_id, adapter.home, found.path)
    try:
        open(found.path, "rb").close()
    except OSError as exc:
        raise source.unreadable(exc) from None
    return source
