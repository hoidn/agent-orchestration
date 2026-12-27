"""Syntax shared by authored and checked native provider commands."""

import re


_COMMAND = re.compile(r"/[A-Za-z0-9_][A-Za-z0-9_-]*(?:[.:][A-Za-z0-9_][A-Za-z0-9_-]*)*")


def is_provider_slash_command(value: object) -> bool:
    return isinstance(value, str) and _COMMAND.fullmatch(value) is not None
