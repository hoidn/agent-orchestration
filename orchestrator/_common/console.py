"""Best-effort console output shared by the CLI and provider launchers."""

import errno
import os
import sys


_DEAD_DESCRIPTOR = {errno.EPIPE, errno.EBADF, errno.EIO}


def silence_if_dead(stream, exc: Exception) -> None:
    """Point a dead stream's descriptor at /dev/null so the shutdown flush can finish."""
    if not (isinstance(exc, OSError) and exc.errno in _DEAD_DESCRIPTOR):
        return
    try:
        descriptor = stream.fileno()
        null = os.open(os.devnull, os.O_WRONLY)
        if null != descriptor:
            try:
                os.dup2(null, descriptor)
            finally:
                os.close(null)
    except Exception:  # embedded writers may not expose an OS descriptor
        pass


def write_stderr_line(line: str) -> None:
    stream = sys.stderr
    if stream is None:
        return
    try:
        stream.write(line + "\n")
        stream.flush()
    except Exception as exc:
        silence_if_dead(stream, exc)
