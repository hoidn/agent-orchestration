"""What each built-in form is, read from the language specification's Form Index, for hover.

The Form Index (`docs/design/workflow_lisp_frontend_specification.md`, "Form Index") is the one table that
says what every registered head means and where it is defined; `tests/test_workflow_lisp_reference_coverage.py`
fails when a registered head has no entry. Hover reads that table, so no second description of a form exists.

Dependencies: the specification file of this checkout, read once per process. An install without the
`docs/` tree (not an editable install) has no table, and hover then says nothing about forms.
"""

from __future__ import annotations

import functools
import os
import re
from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType


REPOSITORY = Path(__file__).resolve().parents[2]
SPECIFICATION = REPOSITORY / "docs" / "design" / "workflow_lisp_frontend_specification.md"
_ROW = re.compile(r"^\| `([^`]+)` \| (.+?) \| \[([^\]]+)\]\(([^)]+)\) \|$")


@functools.lru_cache(maxsize=1)
def form_meanings() -> Mapping[str, tuple[str, str]]:
    """Each head of the Form Index with its meaning and where it is defined (a file, and a section of it).

    Rows of "Removed forms" are not read: a retired head's diagnostic says what it was.
    """

    try:
        text = SPECIFICATION.read_text(encoding="utf-8")
    except OSError:  # the docs are not installed: no form hover, every other answer unchanged
        return MappingProxyType({})
    start = text.find("\n## Form Index")
    end = text.find("\n### Removed forms", start)
    rows = {}
    for line in text[start:end].splitlines() if 0 <= start < end else ():
        found = _ROW.match(line)
        if found is not None:
            head, meaning, label, target = found.groups()
            rows[head] = (meaning, _where(label, target))
    return MappingProxyType(rows)


def _where(label: str, target: str) -> str:
    """`docs/….md` and, for a section of the specification itself (`[§10](#10-…)`), the section."""

    path, _, anchor = target.partition("#")
    document = Path(os.path.normpath(SPECIFICATION.parent / path)) if path else SPECIFICATION
    shown = f"`{document.relative_to(REPOSITORY).as_posix()}`"
    return f"{shown} {label}" if anchor and label.startswith("§") else shown
