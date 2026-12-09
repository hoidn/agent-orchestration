"""Run the Workflow Lisp language server over frame-clean stdio."""

from __future__ import annotations

import sys

_LSP_EXTRA_MODULES = frozenset({"lsprotocol", "pygls"})


def main() -> None:
    """Reserve the original binary stdout exclusively for protocol frames."""

    transport_stdin = sys.stdin.buffer
    transport_stdout = sys.stdout.buffer
    ordinary_stdout = sys.stdout
    try:
        sys.stdout = sys.stderr
        try:
            from .server import create_server
        except ModuleNotFoundError as error:
            if error.name not in _LSP_EXTRA_MODULES:
                raise
            raise SystemExit(
                f"orchestrator.lsp: the language server needs the `[lsp]` extra (missing `{error.name}`); "
                'install it with `pip install -e ".[lsp]"` from a checkout, '
                "or `python -m pip install 'pygls>=2.1.1,<3'`"
            ) from None

        create_server().start_io(
            stdin=transport_stdin,
            stdout=transport_stdout,
        )
    finally:
        sys.stdout = ordinary_stdout


if __name__ == "__main__":
    main()
