"""Compatibility imports for the Pi transport."""

from .pi import transport as _implementation

__all__ = [name for name in vars(_implementation) if not name.startswith("_")]


def __getattr__(name: str):
    return getattr(_implementation, name)
