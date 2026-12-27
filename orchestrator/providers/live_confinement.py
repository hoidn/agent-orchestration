"""Exec a managed provider in an isolated abstract AF_UNIX socket scope."""

import ctypes
import os
import platform
import sys


def socket_scope_available():
    if sys.platform != "linux" or platform.machine() not in {"x86_64", "aarch64"}:
        return False
    libc = ctypes.CDLL(None, use_errno=True)
    return libc.syscall(444, None, 0, 1) >= 6  # Landlock ABI with abstract UNIX socket scoping


def socket_scoped_command(command):
    if not socket_scope_available():
        raise ValueError("managed provider requires Linux Landlock ABI 6")
    return [sys.executable, "-I", "-S", os.path.abspath(__file__), *command]


def _exec_scoped(command):
    if not socket_scope_available():
        raise OSError("managed provider requires Linux Landlock ABI 6")
    libc = ctypes.CDLL(None, use_errno=True)
    ruleset = (ctypes.c_uint64 * 3)(0, 0, 1)  # FS rights, network rights, abstract socket scope
    fd = libc.syscall(444, ctypes.byref(ruleset), ctypes.sizeof(ruleset), 0)
    if fd < 0:
        raise OSError(ctypes.get_errno(), "cannot create managed socket ruleset")
    try:
        if libc.prctl(38, 1, 0, 0, 0) != 0 or libc.syscall(446, fd, 0) != 0:
            raise OSError(ctypes.get_errno(), "cannot enforce managed socket scope")
    finally:
        os.close(fd)
    os.execvp(command[0], command)


if __name__ == "__main__":
    _exec_scoped(sys.argv[1:])
