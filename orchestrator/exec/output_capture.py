"""
Output capture module for handling step outputs with truncation.
Implements text, lines, and JSON capture modes per specs/io.md.

AT-1: Lines capture - output_capture: lines → steps.X.lines[] populated
AT-2: JSON capture - output_capture: json → steps.X.json object available
AT-45: STDOUT capture threshold - text > 8 KiB truncates state and spills to logs
AT-52: Output tee semantics - output_file receives full stdout while limits apply
"""

import json
import re
from hashlib import sha256
from pathlib import Path
from enum import Enum
from typing import TYPE_CHECKING, Any, Dict, List, Optional
from dataclasses import dataclass

from ..workflow.workspace_files import AttemptStream

if TYPE_CHECKING:
    from ..workflow.workspace_files import WorkspaceFiles


class CaptureMode(str, Enum):
    """Output capture modes per spec."""
    TEXT = "text"
    LINES = "lines"
    JSON = "json"


@dataclass
class CaptureResult:
    """Result of output capture processing."""
    mode: CaptureMode
    output: Optional[str] = None  # Raw text (for text mode or parse errors)
    lines: Optional[List[str]] = None  # For lines mode
    json_data: Optional[Dict[str, Any]] = None  # For json mode
    truncated: bool = False
    exit_code: int = 0
    error: Optional[Dict[str, Any]] = None
    debug: Optional[Dict[str, Any]] = None

    def to_state_dict(self) -> Dict[str, Any]:
        """Convert to state.json format."""
        result: Dict[str, Any] = {
            "exit_code": self.exit_code,
            "truncated": self.truncated,
        }

        # Per spec: For lines/json, omit raw output to avoid duplication
        if self.mode == CaptureMode.TEXT or (self.mode == CaptureMode.JSON and self.json_data is None):
            if self.output is not None:
                result["output"] = self.output

        if self.mode == CaptureMode.LINES and self.lines is not None:
            result["lines"] = self.lines

        if self.mode == CaptureMode.JSON and self.json_data is not None:
            result["json"] = self.json_data

        if self.error:
            result["error"] = self.error

        if self.debug:
            result["debug"] = self.debug

        return result


class _RedactedAtClose:
    """A command's `stderr.txt` under a redaction token: nothing while it runs; created, redacted, at the first
    `close` (design V1's exception)."""

    def __init__(self, files: "WorkspaceFiles", token: str) -> None:
        self._files: "WorkspaceFiles | None" = files
        self._token = token.encode("utf-8")

    def append(self, chunk: bytes) -> None:
        pass

    def close(self, final: bytes = b"") -> None:
        files, self._files = self._files, None
        if files is not None:
            files.create("stderr.txt", final.replace(self._token, b"[redacted]"), exclusive=True, mode=0o600)


class OutputCapture:
    """
    Handles output capture with mode-specific processing and truncation.
    Implements specs/io.md requirements.
    """

    # Capture limits per spec
    TEXT_LIMIT_BYTES = 8 * 1024  # 8 KiB for text mode
    LINES_LIMIT = 10_000  # 10,000 lines max
    JSON_BUFFER_LIMIT = 1024 * 1024  # 1 MiB for JSON parsing
    LOG_FILENAME_LIMIT_BYTES = 240

    def __init__(
        self,
        workspace: Path,
        logs_dir: Optional[Path] = None,
        *,
        attempt_capture_files: Optional["WorkspaceFiles"] = None,
    ):
        """
        Initialize output capture.

        Args:
            workspace: Base workspace directory
            logs_dir: Directory for overflow logs (default: workspace/logs)
            attempt_capture_files: Pinned owner for an existing attempt directory
        """
        self.workspace = workspace
        self.logs_dir = logs_dir or workspace / "logs"
        self.attempt_capture_files = attempt_capture_files
        if attempt_capture_files is None:
            self.logs_dir.mkdir(exist_ok=True, parents=True)

    def _log_file(self, step_name: str, suffix: str) -> Path:
        """Return a deterministic log path whose filename fits common filesystems."""
        filename = f"{step_name}.{suffix}"
        if len(filename.encode("utf-8")) <= self.LOG_FILENAME_LIMIT_BYTES:
            return self.logs_dir / filename

        digest = sha256(step_name.encode("utf-8")).hexdigest()[:16]
        safe_prefix = re.sub(r"[^A-Za-z0-9_.%-]+", "_", step_name)
        reserved = len(f"__{digest}.{suffix}".encode("utf-8"))
        budget = self.LOG_FILENAME_LIMIT_BYTES - reserved
        prefix = safe_prefix
        while len(prefix.encode("utf-8")) > budget:
            prefix = prefix[:-1]
        return self.logs_dir / f"{prefix}__{digest}.{suffix}"

    def open_live(self, *, redact_token: Optional[str] = None) -> Dict[str, Any]:
        """The attempt's `stdout.txt` and `stderr.txt`, created for appending while the command runs (design V1).

        With a redaction token, `stderr.txt` is written only when its stream is closed, redacted. Closing a stream
        twice does nothing, so an interrupted command's files are closed with what it printed. Without an attempt
        directory nothing is created and the result is empty.
        """
        if self.attempt_capture_files is None:
            return {}
        stderr = (_RedactedAtClose(self.attempt_capture_files, redact_token) if redact_token
                  else AttemptStream(self.attempt_capture_files, "stderr.txt"))
        return {"stdout": AttemptStream(self.attempt_capture_files, "stdout.txt"), "stderr": stderr}

    def _write_attempt_files(self, stdout: bytes, stderr: bytes, live: Dict[str, Any]) -> None:
        """Close each live stream with its final bytes; create the file of a stream that was not live."""
        for name, content in (("stdout", stdout), ("stderr", stderr)):
            if name in live:
                live[name].close(content)
            else:
                self.attempt_capture_files.create(f"{name}.txt", content, exclusive=True, mode=0o600)

    def capture(
        self,
        stdout: bytes,
        stderr: bytes,
        step_name: str,
        mode: CaptureMode = CaptureMode.TEXT,
        output_file: Optional[Path] = None,
        allow_parse_error: bool = False,
        exit_code: int = 0,
        redact_token: Optional[str] = None,
        workspace_files: Any | None = None,
        live: Optional[Dict[str, Any]] = None,
    ) -> CaptureResult:
        """
        Process captured output according to mode and limits.

        Args:
            stdout: Raw stdout bytes
            stderr: Raw stderr bytes
            step_name: Step name for logging
            mode: Capture mode (text/lines/json)
            output_file: Optional file to tee full output to
            allow_parse_error: For JSON mode, whether to allow parse errors
            exit_code: Process exit code
            redact_token: Exact secret token bytes to redact from captured
                stderr before it is persisted (credential hygiene).
            live: The attempt streams `open_live` returned: each is closed with
                its final bytes instead of creating the file.

        Returns:
            CaptureResult with processed output
        """
        if self.attempt_capture_files is not None and output_file is not None:
            raise ValueError("output_file cannot be used with attempt capture")

        # Redact stderr before it is persisted to attempt files or legacy logs.
        if stderr and redact_token:
            stderr = stderr.replace(redact_token.encode("utf-8"), b"[redacted]")
        if self.attempt_capture_files is not None:
            self._write_attempt_files(stdout, stderr, live or {})
        elif stderr:
            stderr_file = self._log_file(step_name, "stderr")
            stderr_file.parent.mkdir(parents=True, exist_ok=True)
            stderr_file.write_bytes(stderr)

        # Tee full stdout to output_file if specified (AT-52)
        if output_file:
            if workspace_files is None:
                output_file.parent.mkdir(parents=True, exist_ok=True)
                output_file.write_bytes(stdout)
            else:
                workspace_files.create(
                    workspace_files.relative(output_file), stdout, mode=0o666
                )

        # Decode stdout for processing
        try:
            stdout_text = stdout.decode('utf-8', errors='replace')
        except Exception:
            stdout_text = stdout.decode('latin-1', errors='replace')

        # Process based on mode
        if mode == CaptureMode.TEXT:
            return self._capture_text(stdout_text, stdout, step_name, exit_code)
        elif mode == CaptureMode.LINES:
            return self._capture_lines(stdout_text, stdout, step_name, exit_code)
        elif mode == CaptureMode.JSON:
            return self._capture_json(stdout_text, stdout, step_name, allow_parse_error, exit_code)
        else:
            raise ValueError(f"Unknown capture mode: {mode}")

    def _capture_text(self, text: str, raw_stdout: bytes, step_name: str, exit_code: int) -> CaptureResult:
        """
        Capture text mode with 8 KiB limit (AT-45).
        """
        truncated = False
        output = text

        # Check size limit (8 KiB)
        if len(text.encode('utf-8')) > self.TEXT_LIMIT_BYTES:
            truncated = True
            # Truncate to fit in 8 KiB when encoded
            output = text[:self.TEXT_LIMIT_BYTES]
            # Ensure we don't split multi-byte characters
            while len(output.encode('utf-8')) > self.TEXT_LIMIT_BYTES:
                output = output[:-1]

            # Write full output to logs
            if self.attempt_capture_files is None:
                stdout_file = self._log_file(step_name, "stdout")
                stdout_file.parent.mkdir(parents=True, exist_ok=True)
                stdout_file.write_bytes(raw_stdout)

        return CaptureResult(
            mode=CaptureMode.TEXT,
            output=output,
            truncated=truncated,
            exit_code=exit_code,
        )

    def _capture_lines(self, text: str, raw_stdout: bytes, step_name: str, exit_code: int) -> CaptureResult:
        """
        Capture lines mode with 10,000 line limit (AT-1).
        Normalizes CRLF to LF per spec.
        """
        # Normalize line endings and split
        text = text.replace('\r\n', '\n')
        lines = text.split('\n')

        # Remove empty trailing line if present
        if lines and lines[-1] == '':
            lines = lines[:-1]

        truncated = False
        if len(lines) > self.LINES_LIMIT:
            truncated = True
            lines = lines[:self.LINES_LIMIT]

            # Write full output to logs
            if self.attempt_capture_files is None:
                stdout_file = self._log_file(step_name, "stdout")
                stdout_file.parent.mkdir(parents=True, exist_ok=True)
                stdout_file.write_bytes(raw_stdout)

        return CaptureResult(
            mode=CaptureMode.LINES,
            lines=lines,
            truncated=truncated,
            exit_code=exit_code,
        )

    def _capture_json(
        self,
        text: str,
        raw_stdout: bytes,
        step_name: str,
        allow_parse_error: bool,
        exit_code: int
    ) -> CaptureResult:
        """
        Capture JSON mode with 1 MiB buffer limit (AT-2, AT-14, AT-15).
        """
        # Check buffer limit first
        if len(raw_stdout) > self.JSON_BUFFER_LIMIT:
            if allow_parse_error:
                # AT-15: With allow_parse_error, treat as text with 8 KiB limit
                truncated_output = text[:self.TEXT_LIMIT_BYTES]
                while len(truncated_output.encode('utf-8')) > self.TEXT_LIMIT_BYTES:
                    truncated_output = truncated_output[:-1]

                # Write full output to logs (AT-52: spill consistency with text mode)
                if self.attempt_capture_files is None:
                    stdout_file = self._log_file(step_name, "stdout")
                    stdout_file.parent.mkdir(parents=True, exist_ok=True)
                    stdout_file.write_bytes(raw_stdout)

                return CaptureResult(
                    mode=CaptureMode.JSON,
                    output=truncated_output,
                    truncated=True,
                    exit_code=0,  # Success with parse error allowed
                    debug={"json_parse_error": f"JSON buffer overflow: {len(raw_stdout)} bytes exceeds 1 MiB limit"}
                )
            else:
                # AT-14: JSON overflow fails with exit 2
                return CaptureResult(
                    mode=CaptureMode.JSON,
                    exit_code=2,
                    error={
                        "type": "json_overflow",
                        "message": f"JSON buffer overflow: {len(raw_stdout)} bytes exceeds 1 MiB limit",
                        "context": {
                            "buffer_size": len(raw_stdout),
                            "limit": self.JSON_BUFFER_LIMIT,
                        }
                    }
                )

        # Try to parse JSON
        try:
            json_data = json.loads(text)
            return CaptureResult(
                mode=CaptureMode.JSON,
                json_data=json_data,
                exit_code=exit_code,
            )
        except (json.JSONDecodeError, ValueError) as e:
            if allow_parse_error:
                # AT-15: With allow_parse_error, store raw output (8 KiB limit)
                truncated = False
                output = text
                if len(text.encode('utf-8')) > self.TEXT_LIMIT_BYTES:
                    truncated = True
                    output = text[:self.TEXT_LIMIT_BYTES]
                    while len(output.encode('utf-8')) > self.TEXT_LIMIT_BYTES:
                        output = output[:-1]

                    # Write full output to logs
                    if self.attempt_capture_files is None:
                        stdout_file = self._log_file(step_name, "stdout")
                        stdout_file.parent.mkdir(parents=True, exist_ok=True)
                        stdout_file.write_bytes(raw_stdout)

                return CaptureResult(
                    mode=CaptureMode.JSON,
                    output=output,
                    truncated=truncated,
                    exit_code=0,  # Success with parse error allowed
                    debug={"json_parse_error": str(e)}
                )
            else:
                # Parse failure without allow_parse_error: exit 2
                return CaptureResult(
                    mode=CaptureMode.JSON,
                    exit_code=2,
                    error={
                        "type": "json_parse_error",
                        "message": f"Failed to parse JSON: {e}",
                        "context": {}
                    }
                )
