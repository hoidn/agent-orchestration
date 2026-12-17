"""Compatibility imports for the Pi store."""

from .pi import store as _implementation

__all__ = [name for name in vars(_implementation) if not name.startswith("_")]


def __getattr__(name: str):
    return getattr(_implementation, name)
