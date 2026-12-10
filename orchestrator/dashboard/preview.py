"""Safe capped file previews for the local dashboard."""

from __future__ import annotations

import html
import json
from pathlib import Path

from orchestrator.dashboard.models import PreviewResult, RawFileResult


DASHBOARD_CSP = (
    "default-src 'none'; base-uri 'none'; object-src 'none'; "
    "frame-ancestors 'none'; script-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:"
)
# `dashboard --write` (design dashboard_chat S7): the run page may hold the Chat tab's frame and post its form; the
# frame route may be framed by the dashboard's own pages and by no other origin's.
RUN_PAGE_WRITE_CSP = f"{DASHBOARD_CSP}; frame-src 'self'; form-action 'self'"
FRAME_CSP = DASHBOARD_CSP.replace("frame-ancestors 'none'", "frame-ancestors 'self'")


class PreviewRenderer:
    """Read file bodies as inert text or safe attachment responses."""

    def __init__(self, max_bytes: int = 64 * 1024) -> None:
        self.max_bytes = max_bytes

    def preview(self, path: str | Path) -> PreviewResult:
        file_path = Path(path)
        headers = self.preview_headers()
        try:
            before = file_path.stat()
        except FileNotFoundError:
            return PreviewResult(path=file_path, status="missing", headers=headers)
        except OSError as exc:
            return PreviewResult(path=file_path, status="unreadable", headers=headers, error=str(exc))
        if not file_path.is_file():
            return PreviewResult(
                path=file_path,
                status="not_file",
                size_bytes=before.st_size,
                headers=headers,
            )

        try:
            with file_path.open("rb") as handle:
                data = handle.read(self.max_bytes + 1)
            after = file_path.stat()
        except FileNotFoundError:
            return PreviewResult(path=file_path, status="missing", headers=headers)
        except OSError as exc:
            return PreviewResult(
                path=file_path,
                status="unreadable",
                size_bytes=before.st_size,
                headers=headers,
                error=str(exc),
            )

        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            return PreviewResult(
                path=file_path,
                status="changed",
                size_bytes=after.st_size,
                headers=headers,
            )

        truncated = len(data) > self.max_bytes
        if truncated:
            data = data[: self.max_bytes]
        if self._looks_binary(data):
            return PreviewResult(
                path=file_path,
                status="binary",
                size_bytes=before.st_size,
                truncated=truncated,
                is_binary=True,
                headers=headers,
            )

        text = data.decode("utf-8", errors="replace")
        display_text = self._format_display_text(file_path, text)
        return PreviewResult(
            path=file_path,
            status="ok",
            display_text=display_text,
            size_bytes=before.st_size,
            truncated=truncated or before.st_size > len(data),
            headers=headers,
        )

    def tail(self, path: str | Path, lines: int) -> PreviewResult:
        """The last `lines` lines of the file's last `max_bytes` bytes (a partial first line dropped), escaped;
        `truncated` when earlier text is left out. For a stream that is still growing; reads only the end."""
        file_path = Path(path)
        headers = self.preview_headers()
        if not file_path.is_file():
            return PreviewResult(path=file_path, status="missing" if not file_path.exists() else "not_file",
                                 headers=headers)
        try:
            with file_path.open("rb") as handle:
                size = handle.seek(0, 2)
                handle.seek(max(0, size - self.max_bytes))
                data = handle.read(self.max_bytes)
        except OSError as exc:
            return PreviewResult(path=file_path, status="unreadable", headers=headers, error=str(exc))
        if self._looks_binary(data):
            return PreviewResult(path=file_path, status="binary", size_bytes=size, is_binary=True, headers=headers)
        text = data.decode("utf-8", errors="replace").splitlines()
        if size > len(data):
            text = text[1:]
        return PreviewResult(path=file_path, status="ok", display_text=html.escape("\n".join(text[-lines:]), quote=False),
                             size_bytes=size, truncated=size > len(data) or len(text) > lines, headers=headers)

    def raw(self, path: str | Path) -> RawFileResult:
        file_path = Path(path)
        try:
            data = file_path.read_bytes()
        except FileNotFoundError:
            return RawFileResult(path=file_path, status="missing", headers=self.raw_headers(False))
        except OSError as exc:
            return RawFileResult(
                path=file_path,
                status="unreadable",
                headers=self.raw_headers(False),
                error=str(exc),
            )

        is_text = not self._looks_binary(data)
        return RawFileResult(
            path=file_path,
            status="ok",
            body=data,
            headers=self.raw_headers(is_text),
        )

    def preview_headers(self) -> dict[str, str]:
        return {
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": DASHBOARD_CSP,
        }

    def raw_headers(self, is_text: bool) -> dict[str, str]:
        return {
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": "attachment; filename=download",
            "Content-Type": "text/plain; charset=utf-8" if is_text else "application/octet-stream",
        }

    def _format_display_text(self, path: Path, text: str) -> str:
        if path.suffix.lower() == ".json":
            try:
                text = json.dumps(json.loads(text), indent=2, sort_keys=True)
            except json.JSONDecodeError:
                pass
        return html.escape(text, quote=False)

    def _looks_binary(self, data: bytes) -> bool:
        return b"\x00" in data
