"""Service the serial writer during E1 I/O without changing child ownership."""

from contextlib import contextmanager
from contextvars import ContextVar
import fcntl
import subprocess


_SERVICE = ContextVar("run_ref_wait_service", default=None)
_POLL_SECONDS = .05


@contextmanager
def service_waits(service):
    token = _SERVICE.set(service)
    try:
        yield
    finally:
        _SERVICE.reset(token)


def run_blocking(argv, *, check=False, **kwargs):
    service = _SERVICE.get()
    if service is None:
        return subprocess.run(argv, check=check, **kwargs)
    service(0)
    with subprocess.Popen(argv, **kwargs) as process:
        try:
            while True:
                try:
                    stdout, stderr = process.communicate(timeout=_POLL_SECONDS)
                    break
                except subprocess.TimeoutExpired:
                    service(0)
        except BaseException:
            # Match subprocess.run's direct-child cleanup and retain the inherited process group.
            process.kill()
            raise
        if check and process.returncode:
            raise subprocess.CalledProcessError(process.returncode, argv, output=stdout, stderr=stderr)
        return subprocess.CompletedProcess(argv, process.returncode, stdout, stderr)


def lock_exclusive(fd):
    service = _SERVICE.get()
    if service is None:
        fcntl.flock(fd, fcntl.LOCK_EX)
        return
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            service(_POLL_SECONDS)
