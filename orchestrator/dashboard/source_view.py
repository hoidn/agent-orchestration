"""The run page's Source tab (plan docs/plans/2026-11-30-dashboard-source-tab-plan.md, decisions 1 to 10).

Input is a `DashboardRunDetail` and its selected `DashboardStep`. The tab shows the `.orc` file holding the form
that ran the step, coloured by `lex`, with that form marked (`selected`, id `form`) and every other effect site's
form of the file marked by the status of its latest step, or as not run; a run site's head atom links to its latest
step. A step is joined to its form by the runtime's own rule: its identity is looked up in `site_nodes` of the run's
`closed_program.json` with `class_in` (a `[*]` site matching its indices), and the node's `@` span names the form's
file, line and column. Reads the run's `closed_program.json` and the one source file, the latter only when its
resolved path is inside the workspace root (`FileReferenceResolver`, symbolic links included) or the packaged
standard library; nothing is compiled and nothing is written. Every text shown is escaped.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Optional

from orchestrator.contracts.closed_program.program import ClosedProgram
from orchestrator.dashboard.effect_html import SOURCE_FRAGMENT, select_href
from orchestrator.dashboard.file_pages import e, file_href
from orchestrator.dashboard.files import FileReferenceResolver, UnsafePathError
from orchestrator.dashboard.models import FileReference
from orchestrator.dashboard.preview import PreviewRenderer
from orchestrator.lsp.vim_syntax import head_group
from orchestrator.workflow.evaluated.authority import PROGRAM_FILENAME
from orchestrator.workflow.evaluated.machine import site_nodes
from orchestrator.workflow.evaluated.memo_reducer import class_in
from orchestrator.workflow.evaluated.views import IN_FLIGHT
from orchestrator.workflow_lisp.compiler import _builtin_stdlib_source_root

_TOKEN = re.compile(r'(?P<space>\s+)|(?P<comment>;[^\n]*)|(?P<string>"(?:[^"\\\n]|\\.)*"?)|(?P<paren>[()])'
                    r'|(?P<atom>[^\s()";]+)')
_ESCAPE = re.compile(r'(\\[\\"nt])')
_NUMBER = re.compile(r"-?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")
_SPAN = re.compile(r"(.+):([1-9][0-9]*):([1-9][0-9]*)")


@dataclass(frozen=True)
class SourceView:
    """The tab's HTML lines, and each step row's form class (`s3`) for the hover rules."""

    lines: list[str]
    sites: Mapping[str, str] = field(default_factory=dict)


def lex(text: str) -> list[tuple[str, Optional[str]]]:
    """The whole text as (text, class) rows, in order, joining back to `text`; the classes are the Vim syntax
    groups (`orcComment`, `orcString`, `orcEscape`, `orcNumber`, `orcKeyword`, and a head's group by the form
    registry's kind), None for blanks, parentheses and other atoms. Never fails: an unterminated string ends at
    its line's end and an unbalanced parenthesis is a parenthesis."""
    rows: list[tuple[str, Optional[str]]] = []
    for match in _TOKEN.finditer(text):
        kind, token = match.lastgroup, match.group()
        if kind == "string":
            rows.extend((piece, "orcEscape" if index % 2 else "orcString")
                        for index, piece in enumerate(_ESCAPE.split(token)) if piece)
        elif kind == "atom":
            rows.append((token, _atom_class(token, head=bool(rows) and rows[-1] == ("(", None))))
        else:
            rows.append((token, "orcComment" if kind == "comment" else None))
    return rows


def _atom_class(atom: str, *, head: bool) -> Optional[str]:
    if head:
        return head_group(atom)
    if atom.startswith(":") and len(atom) > 1:
        return "orcKeyword"
    return "orcNumber" if _NUMBER.fullmatch(atom) else None


def source_view(detail, step) -> SourceView:
    """The Source tab of `step`: the file its form's span names (the run's entry file without one), or the line
    that says why it is not shown."""
    row = detail.row
    nodes = site_nodes(_program(row))
    span = _span(class_in(nodes, step.ref))
    entry = Path(row.workspace_root, row.workflow_file or "")
    notes = [] if span is not None else ['<p class="note">No source position is recorded for this step (a form a '
                                         "macro produced, or a generated procedure); the run's entry file is shown.</p>"]
    target = entry if span is None else span[0]
    ref = _confined(row, target)
    if ref is None:
        return SourceView([*notes, f'<p class="note">{e(target)} is outside the workspace and the standard '
                                   "library; it is not read.</p>"])
    text, refusal = _read(row, ref)
    if text is None:
        return SourceView([*notes, refusal])
    if ref.absolute_path != Path(entry).resolve():
        notes.append('<p class="note">The run records no checksum for this file; the text shown is the current '
                     "file's.</p>")
    elif "sha256:" + hashlib.sha256(text).hexdigest() != detail.state.get("workflow_checksum"):
        notes.append('<p class="note">This file changed after the run started; positions may not match, so no form '
                     "is marked.</p>")
        return SourceView([*notes, *_code(row, _decoded(text), {}, None)])
    forms = _forms(detail, nodes, ref.absolute_path)
    selected = span[1:] if span is not None else None
    sites = {member.ref: f"s{number}" for number, steps in enumerate(forms.values(), 1) for member in steps}
    return SourceView([*notes, *_code(row, _decoded(text), forms, selected)], sites)


def _program(row) -> ClosedProgram:
    """The run's checked program; the scanner has verified the same file before this page was built."""
    ref = FileReferenceResolver(row.workspace_root, row.run_root).run_ref(PROGRAM_FILENAME)
    return ClosedProgram.from_artifact(ref.absolute_path.read_text(encoding="utf-8"))


def _span(node) -> Optional[tuple[Path, int, int]]:
    """(file, line, column) of a node's `@` span; None for a node without a well-formed one."""
    provenance = node.get("@") if isinstance(node, Mapping) else None
    match = _SPAN.fullmatch(str(provenance.get("span", ""))) if isinstance(provenance, Mapping) else None
    return None if match is None else (Path(match[1]), int(match[2]), int(match[3]))


def _confined(row, path: Path) -> Optional[FileReference]:
    """The file reference of `path` when it resolves inside the workspace root or the packaged standard library;
    None for any other path."""
    try:
        return FileReferenceResolver(row.workspace_root, row.run_root).from_any(path)
    except UnsafePathError:
        root = _builtin_stdlib_source_root()
        resolved = Path(path).resolve()
        if not resolved.is_relative_to(root):
            return None
        status = "ok" if resolved.is_file() else "missing" if not resolved.exists() else "not_file"
        return FileReference(scope="stdlib", route_path=resolved.relative_to(root).as_posix(),
                             absolute_path=resolved, exists=resolved.exists(), status=status)


def _read(row, ref: FileReference) -> tuple[Optional[bytes], str]:
    """The file's bytes, or None and the line that says why they are not shown: its state, its size above the
    preview limit (with a link to the file), or the read's error."""
    name = e(ref.route_path)
    if ref.status != "ok":
        return None, f'<p class="note">{name}: {e(ref.status)}</p>'
    limit = PreviewRenderer().max_bytes
    try:
        size = ref.absolute_path.stat().st_size
        data = None if size > limit else ref.absolute_path.read_bytes()
    except OSError as exc:
        return None, f'<p class="note">{name} cannot be read: {e(exc.strerror or exc)}</p>'
    if data is None or len(data) > limit:
        link = f' <a href="{file_href(row, ref)}">Open {name}</a>' if ref.scope in ("workspace", "run") else ""
        return None, f'<p class="note">{name} is larger than {limit} bytes and is not shown here.{link}</p>'
    return data, ""


def _decoded(data: bytes) -> str:
    """The text the reader positions: UTF-8, line ends as `\\n`."""
    return data.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")


def _forms(detail, nodes, path: Path) -> dict[tuple[int, int], list]:
    """Each effect site's form in `path`, by (line, column) in file order, with the steps that ran it in page
    order (none for a site no step has reached)."""
    resolved: dict[Path, Path] = {}
    forms: dict[tuple[int, int], list] = {}
    for node in nodes.values():
        span = _span(node)
        if span is not None and resolved.setdefault(span[0], span[0].resolve()) == path:
            forms.setdefault(span[1:], [])
    for step in detail.steps:
        span = _span(class_in(nodes, step.ref))
        if span is not None and span[1:] in forms and resolved.get(span[0]) == path:
            forms[span[1:]].append(step)
    return dict(sorted(forms.items()))


@dataclass(frozen=True)
class _Mark:
    start: int              # index of the form's first token
    end: int                # index of its last token
    head: int               # index of the token that links the form's latest step
    attributes: str         # the `<mark>` element's class and title
    href: str               # the latest step's selection link; empty for a site not run
    selected: bool

    def opening(self, index: int) -> str:
        """The `<mark>` tag of the fragment that starts at token `index`; the selected form's first carries the id."""
        anchor = f' id="{SOURCE_FRAGMENT}"' if self.selected and index == self.start else ""
        return f"<mark {self.attributes}{anchor}>"


def _code(row, text: str, forms, selected) -> list[str]:
    """The code box: one `div.line` per line (`id="L<n>"`, its number drawn by CSS, its indentation as `--i` for the
    hanging indent of a wrapped line), each form a `<mark>` reopened after the indentation of each line it spans,
    then one hover rule per site that has run."""
    tokens = lex(text)
    starts, closing = _layout(tokens)
    at = {start: index for index, start in enumerate(starts) if not tokens[index][0].isspace()}
    owner: dict[int, _Mark] = {}
    for number, (position, steps) in enumerate(forms.items(), 1):
        if position in at:
            mark = _mark(row, tokens, closing, at[position], number, steps, position == selected)
            owner.update(dict.fromkeys(range(mark.start, mark.end + 1), mark))
    rows = [f'<div class="line" id="L{number}" data-n="{number}"{_indent(pieces)}>{_line_html(pieces, owner)}</div>'
            for number, pieces in enumerate(_split_lines(tokens), 1)]
    rules = [f".columns:has(.step.s{n}:hover) mark.s{n},.columns:has(mark.s{n}:hover) .step.s{n}"
             for n, steps in enumerate(forms.values(), 1) if steps]
    return ['<div class="code" role="region" aria-label="Source code" tabindex="0">', *rows, "</div>",
            *([f"<style>{','.join(rules)}{{background:#FFF0B3}}</style>"] if rules else [])]


def _layout(tokens) -> tuple[list[tuple[int, int]], dict[int, int]]:
    """Each token's (line, column), both from 1 as the reader counts them, and the closing token of each `(`."""
    starts, closing, stack = [], {}, []
    line, column = 1, 1
    for index, token in enumerate(tokens):
        starts.append((line, column))
        if token == ("(", None):
            stack.append(index)
        elif token == (")", None) and stack:
            closing[stack.pop()] = index
        text = token[0]
        newlines = text.count("\n")
        line, column = (line + newlines, len(text) - text.rfind("\n")) if newlines else (line, column + len(text))
    return starts, closing


def _mark(row, tokens, closing, start: int, number: int, steps: list, selected: bool) -> _Mark:
    """A form from its token at `start`: to its closing parenthesis (to the end of the file when it has none), its
    head the atom right after the parenthesis (else the first token); marked by its latest step's status, or as
    not run."""
    is_list = tokens[start] == ("(", None)
    end = closing.get(start, len(tokens) - 1) if is_list else start
    head = start + 1 if is_list and _is_atom(tokens, start + 1) else start
    latest = steps[-1] if steps else None
    classes = " ".join(("form", f"s{number}", _tone(latest), *(("selected",) if selected else ())))
    title = "not run" if latest is None else f"{latest.status}: {latest.label or latest.ref}"
    href = "" if latest is None else select_href(row, latest.ref, "source")
    return _Mark(start, end, head, f'class="{e(classes)}" title="{e(title)}"', href, selected)


def _tone(latest) -> str:
    """The mark's class for a form's latest step: its status, in flight as running; `not-run` without one."""
    if latest is None:
        return "not-run"
    return "is-running" if latest.status in IN_FLIGHT else f"is-{latest.status}"


def _is_atom(tokens, index: int) -> bool:
    if index >= len(tokens):
        return False
    text, kind = tokens[index]
    return not text.isspace() and text not in ("(", ")") and kind not in ("orcString", "orcEscape", "orcComment")


def _split_lines(tokens) -> list[list[tuple[int, str, Optional[str]]]]:
    """The tokens by line as (token index, text, class), a blank cut at each line end; a final line end ends the last
    line and starts none."""
    lines: list[list[tuple[int, str, Optional[str]]]] = [[]]
    for index, (text, kind) in enumerate(tokens):
        for number, piece in enumerate(text.split("\n")):
            if number:
                lines.append([])
            if piece:
                lines[-1].append((index, piece, kind))
    return lines[:-1] if len(lines) > 1 and not lines[-1] else lines


def _indent(pieces) -> str:
    """The `--i` style of a line that starts with a blank: its width in characters."""
    blank = pieces[0][1] if pieces and pieces[0][1].isspace() else ""
    return f' style="--i:{len(blank)}"' if blank else ""


def _line_html(pieces, owner: Mapping[int, _Mark]) -> str:
    """One line's tokens, escaped; a form's `<mark>` opens at its first token that is not a blank (the selected
    form's first fragment carries the fragment id) and closes at the form's end or the line's."""
    parts, opened = [], None
    for index, text, kind in pieces:
        mark = owner.get(index)
        if opened is not None and mark is not opened:
            parts.append("</mark>")
            opened = None
        if mark is not None and opened is None and not text.isspace():
            parts.append(mark.opening(index))
            opened = mark
        parts.append(_token_html(text, kind, mark.href if mark is not None and index == mark.head else ""))
    return "".join(parts) + ("</mark>" if opened is not None else "")


def _token_html(text: str, kind: Optional[str], href: str) -> str:
    """One token, escaped, in its class's `span`, inside the link `href` when there is one."""
    shown = e(text) if kind is None else f'<span class="{kind}">{e(text)}</span>'
    return f'<a href="{href}">{shown}</a>' if href else shown
