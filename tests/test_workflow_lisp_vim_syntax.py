"""The generated Vim syntax file for `.orc` (lexical layer of the highlighting design).

Plan: docs/plans/2026-11-30-lsp-whole-language-highlighting-plan.md, slice S1.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import subprocess

import pytest

from orchestrator.lsp.vim_syntax import head_group, render_vim_syntax
from orchestrator.workflow_lisp.form_registry import FormKind, get_form_spec, registered_form_heads
from orchestrator.workflow_lisp.reader import _Reader, exponent_float_literal
from orchestrator.workflow_lisp.diagnostics import LispFrontendCompileError
from orchestrator.workflow_lisp.sexpr import BoolAtom, FloatAtom, IntAtom, KeywordAtom, StringAtom, SymbolAtom


REPO_ROOT = Path(__file__).resolve().parents[1]
SYNTAX_DIR = REPO_ROOT / "editors" / "nvim"
VECTORS = REPO_ROOT / "tests" / "fixtures" / "workflow_lisp" / "editor" / "lexical_vectors.orc"
ASK_ROLES = REPO_ROOT / "workflows" / "examples" / "ask_roles.orc"
HEAD_GROUPS = ("orcDefine", "orcSpecial", "orcBuiltin", "orcEffect", "orcMacro")
_TEXT_GROUPS = ("orcString", "orcEscape", "orcPlaceholder", "orcComment")

# One row per run of one syntax group; outside strings and comments a run is split at blanks.
# Runs of parentheses are left out here and checked on their own.
_DUMP_LUA = r"""
if vim.env.ORC_RTP_LATE then vim.opt.runtimepath:append(vim.env.ORC_RTP_LATE) end
vim.opt.runtimepath:prepend(vim.env.ORC_RTP)
vim.cmd('syntax on')
vim.cmd('edit ' .. vim.fn.fnameescape(vim.env.ORC_FILE))
vim.bo.filetype = 'orc'
local text_groups = { orcString = true, orcEscape = true, orcPlaceholder = true, orcComment = true }
local rows = {}
for l, text in ipairs(vim.api.nvim_buf_get_lines(0, 0, -1, false)) do
  local runs = {}
  for c = 1, #text do
    local group = vim.fn.synIDattr(vim.fn.synID(l, c, 1), 'name')
    local last = runs[#runs]
    if last and last[3] == group then last[2] = c else table.insert(runs, { c, c, group }) end
  end
  for _, run in ipairs(runs) do
    local piece = text:sub(run[1], run[2])
    if text_groups[run[3]] then
      table.insert(rows, { l, piece, run[3], run[1] })
    else
      local from = 1
      while true do
        local s, e = piece:find('%S+', from)
        if not s then break end
        table.insert(rows, { l, piece:sub(s, e), run[3], run[1] + s - 1 })
        from = e + 1
      end
    end
  end
end
vim.fn.writefile({ vim.json.encode(rows) }, vim.env.ORC_OUT)
vim.cmd('qa!')
"""


def _syntax_rows(tmp_path: Path, source: Path, *, late_rtp: Path | None = None) -> list[tuple[int, str, str, int]]:
    """(line, text, group, byte column) for every run of `source`, read with `synID` in headless Neovim."""

    nvim = shutil.which("nvim")
    assert nvim is not None, "the lexical-layer check needs an installed nvim"
    script = tmp_path / "dump.lua"
    script.write_text(_DUMP_LUA, encoding="utf-8")
    out = tmp_path / "rows.json"
    env = {"ORC_RTP": str(SYNTAX_DIR), "ORC_FILE": str(source), "ORC_OUT": str(out), "PATH": "/usr/bin:/bin"}
    if late_rtp is not None:
        env["ORC_RTP_LATE"] = str(late_rtp)
    completed = subprocess.run(
        (nvim, "--clean", "--headless", "-n", "-u", "NONE", "-c", f"luafile {script}"),
        capture_output=True, text=True, timeout=120, env=env, check=False,
    )
    assert completed.returncode == 0, completed.stderr
    return [tuple(row) for row in json.loads(out.read_text(encoding="utf-8"))]


def _without_parens(rows: list[tuple[int, str, str, int]]) -> list[tuple[int, str, str]]:
    return [(line, text, group) for line, text, group, _ in rows if group != "orcParen"]


# fmt: off
VECTOR_ROWS = [
    (1, "; Lexical vectors for editors/nvim/syntax/orc.vim; deliberately not a valid program.", "orcComment"),
    (2, "workflow-lisp", "orcDefine"),
    (3, ":language", "orcKeyword"), (3, '"0.1"', "orcString"),
    (4, "defmodule", "orcDefine"), (4, "vectors", ""),
    (5, "defenum", "orcDefine"), (5, "Decision", "orcType"), (5, "APPROVE", "orcConstant"),
    (5, "FINDINGS", "orcConstant"), (5, "codex", ""),
    (6, "defunion", "orcDefine"), (6, "Outcome", "orcType"), (6, ":forall", "orcKeyword"), (6, "T", "orcType"),
    (6, "SELECTED", "orcConstant"), (6, "item", ""), (6, "T", "orcType"), (6, "EMPTY", "orcConstant"),
    (7, "defrecord", "orcDefine"), (7, "R", "orcType"), (7, "m", ""), (7, "Map[String,", "orcType"),
    (7, "List[Int]]", "orcType"), (7, "o", ""), (7, "Optional[", "orcType"), (7, "String", "orcType"),
    (7, "]", "orcType"), (7, "p", ""), (7, "Prompt[T]", "orcType"),
    # a parameter named like a head, opening its binding pair: the one false colour of the lexical layer
    (8, "defproc", "orcDefine"), (8, "f", ""), (8, "list", "orcBuiltin"), (8, "Int", "orcType"),
    (8, "max", "orcBuiltin"), (8, "Float", "orcType"), (8, "->", ""), (8, "Bool", "orcType"),
    (9, "let*", "orcSpecial"), (9, "n", ""), (9, "-2", "orcNumber"), (9, "x", ""), (9, "3.5", "orcNumber"),
    (9, "y", ""), (9, "1e5", "orcNumber"), (9, "z", ""), (9, ".5", "orcNumber"), (9, "w", ""),
    (9, "3.", "orcNumber"), (9, "b", ""), (9, "true", "orcBoolean"), (9, "c", ""), (9, "false", "orcBoolean"),
    (9, "ys", ""), (9, "list/take", "orcBuiltin"), (9, "list", ""), (9, "2", "orcNumber"),
    (10, "if", "orcSpecial"), (10, "and", "orcBuiltin"), (10, "=", "orcBuiltin"), (10, "n", ""),
    (10, "1", "orcNumber"), (10, "not", "orcBuiltin"), (10, "b", ""), (10, "list/map", "orcBuiltin"),
    (10, "v", ""), (10, "xs", ""), (10, "v", ""), (10, "list", "orcBuiltin"), (10, "1", "orcNumber"),
    (10, "2", "orcNumber"),
    (11, "defprompt", "orcDefine"), (11, "p", ""), (11, ":fills", "orcKeyword"), (11, "task", ""),
    (11, ":text", "orcKeyword"), (11, "->", ""), (11, "R", "orcType"),
    (12, '"a ', "orcString"), (12, '\\"', "orcEscape"), (12, "q", "orcString"), (12, '\\"', "orcEscape"),
    (12, " ", "orcString"), (12, "{task}", "orcPlaceholder"), (12, " {{x}} ", "orcString"),
    (12, "\\n", "orcEscape"), (12, ' ; no comment \\q {bad name}"', "orcString"),
    (13, '; a comment "not a string" (let* x)', "orcComment"),
    (14, "defworkflow", "orcDefine"), (14, "w", ""), (14, "task", ""), (14, "String", "orcType"),
    (14, "->", ""), (14, "R", "orcType"),
    (15, "match", "orcSpecial"), (15, "provider-result", "orcEffect"), (15, "providers.claude", ""),
    (15, ":prompt", "orcKeyword"), (15, "p", ""), (15, ":task", "orcKeyword"), (15, "task", ""),
    (15, ":returns", "orcKeyword"), (15, "Outcome[R]", "orcType"),
    (16, "SELECTED", "orcConstant"), (16, "s", ""), (16, "s.item", ""),
    (17, "EMPTY", "orcConstant"), (17, "e", ""), (17, "list/map-effect", "orcEffect"), (17, "s", ""),
    (17, "xs", ""), (17, ":max", "orcKeyword"), (17, "4", "orcNumber"), (17, "command-result", "orcEffect"),
    (17, "check", ""), (17, ":argv", "orcKeyword"), (17, '"true"', "orcString"), (17, ":returns", "orcKeyword"),
    (17, "R", "orcType"),
    (18, "broken", ""), (18, '"unterminated string', "orcString"),
    # the line after an unclosed quote is coloured as in a good file
    (19, "let*", "orcSpecial"), (19, "after", ""), (19, "request-input", "orcEffect"), (19, "approve", ""),
    (19, ":what", "orcKeyword"), (19, "after", ""), (19, ":returns", "orcKeyword"), (19, "Decision", "orcType"),
    (19, "after", ""),
    # retired and compiler-private heads stay plain
    (20, "review-revise-loop", "orcMacro"), (20, "x", ""), (20, "phase-target", ""), (20, "y", ""),
    (20, "__with-phase__", ""), (20, "z", ""), (20, "provider", ""), (20, "x", ""), (20, "trial", ""),
    (20, "y", ""), (20, "done", "orcSpecial"),
    (21, "let*", "orcSpecial"),
    (22, "x", ""),
    # look-alikes of heads stay plain; a head right before `)` is a head
    (23, "my-let*", ""), (23, "a", ""), (23, "list/map-effect-x", ""), (23, "b", ""), (23, "let*", "orcSpecial"),
]

ASK_ROLES_ROWS = [
    (27, "defworkflow", "orcDefine"), (27, "run", ""), (27, "task", ""), (27, "String", "orcType"),
    (27, "->", ""), (27, "Verdict", "orcType"),
    *(
        row
        for line, role, model, effort in (
            (28, "planner", "claude-opus-5-5", "high"),
            (29, "coder", "claude-sonnet-5-5", "medium"),
            (30, "reviewer", "claude-opus-5-5", "high"),
        )
        for row in (
            (line, "let*", "orcSpecial") if line == 28 else None,
            (line, role, ""), (line, "bind-proc", "orcSpecial"), (line, "proc-ref", "orcSpecial"), (line, "ask", ""),
            (line, ":who", "orcKeyword"), (line, "providers.claude", ""), (line, ":model", "orcKeyword"),
            (line, f'"{model}"', "orcString"), (line, ":effort", "orcKeyword"), (line, f'"{effort}"', "orcString"),
            (line, ":timeout", "orcKeyword"), (line, "1800", "orcNumber"),
        )
        if row is not None
    ),
    (31, "plan", ""), (31, "planner", ""), (31, "plan-steps", ""), (31, ":task", "orcKeyword"), (31, "task", ""),
    (32, "changes", ""), (32, "list/map-effect", "orcEffect"), (32, "step", ""), (32, "list/take", "orcBuiltin"),
    (32, "plan.steps", ""), (32, "4", "orcNumber"), (32, ":max", "orcKeyword"), (32, "4", "orcNumber"),
    (33, "coder", ""), (33, "do-step", ""), (33, ":task", "orcKeyword"), (33, "task", ""),
    (33, ":step", "orcKeyword"), (33, "step", ""),
    (34, "reviewer", ""), (34, "judge", ""), (34, ":task", "orcKeyword"), (34, "task", ""),
    (34, ":steps", "orcKeyword"), (34, "plan.steps", ""), (34, ":changes", "orcKeyword"), (34, "changes", ""),
]
# fmt: on


def test_committed_syntax_file_is_the_rendering() -> None:
    assert (SYNTAX_DIR / "syntax" / "orc.vim").read_text(encoding="utf-8") == render_vim_syntax()


@pytest.mark.parametrize(
    ("head", "group"),
    [
        ("defworkflow", "orcDefine"),
        ("let*", "orcSpecial"),
        ("list/take", "orcBuiltin"),
        ("provider-result", "orcEffect"),
        ("review-revise-loop", "orcMacro"),
        ("__with-phase__", None),
    ],
)
def test_head_group_of_a_registered_head(head: str, group: str | None) -> None:
    assert head_group(head) == group


def test_every_registered_head_is_in_exactly_one_rule_or_is_private() -> None:
    alternatives = {}
    for line in render_vim_syntax().splitlines():
        match = re.match(r"syntax keyword (orc\w+) contained (.*)", line)
        if match:
            alternatives[match.group(1)] = match.group(2).split()
    placed = {head: [group for group, names in alternatives.items() if head in names] for head in registered_form_heads()}
    private = {head for head in registered_form_heads() if get_form_spec(head).kind is FormKind.TEMP_COMPILER_INTRINSIC}
    assert sorted(alternatives) == sorted(HEAD_GROUPS)
    assert {head: groups for head, groups in placed.items() if len(groups) != (0 if head in private else 1)} == {}


def test_neovim_colours_the_lexical_vectors(tmp_path: Path) -> None:
    assert _without_parens(_syntax_rows(tmp_path, VECTORS)) == VECTOR_ROWS


def test_neovim_colours_every_parenthesis_outside_strings_and_comments(tmp_path: Path) -> None:
    rows = _syntax_rows(tmp_path, VECTORS)
    parens = [text for _, text, group, _ in rows if group == "orcParen"]
    assert parens and all(set(text) <= {"(", ")"} for text in parens)

    def count(text: str) -> int:
        return text.count("(") + text.count(")")

    in_text = sum(count(text) for _, text, group, _ in rows if group in _TEXT_GROUPS)
    assert sum(map(len, parens)) == count(VECTORS.read_text(encoding="utf-8")) - in_text


def test_neovim_colours_ask_roles_lines_27_to_34(tmp_path: Path) -> None:
    rows = [row for row in _without_parens(_syntax_rows(tmp_path, ASK_ROLES)) if 27 <= row[0] <= 34]
    assert rows == ASK_ROLES_ROWS


def test_an_older_syntax_file_later_on_the_runtimepath_is_passed_over(tmp_path: Path) -> None:
    old = tmp_path / "old"
    (old / "syntax").mkdir(parents=True)
    (old / "syntax" / "orc.vim").write_text(
        'if exists("b:current_syntax")\n  finish\nendif\nsyntax match orcOld /\\w\\+/\nlet b:current_syntax = "orc"\n',
        encoding="utf-8",
    )
    assert _without_parens(_syntax_rows(tmp_path, VECTORS, late_rtp=old)) == VECTOR_ROWS


_LITERAL_GROUPS = {IntAtom: "orcNumber", FloatAtom: "orcNumber", BoolAtom: "orcBoolean", KeywordAtom: "orcKeyword"}


def _reader_group(text: str) -> str | None:
    """The literal group the reader's own reading of one atom implies, or None for a plain symbol."""

    atom = _Reader(text, "atom")._read_expr()
    if isinstance(atom, SymbolAtom):
        return "orcNumber" if exponent_float_literal(text) is not None else None
    return _LITERAL_GROUPS[type(atom)]


def test_each_atom_group_agrees_with_the_reader(tmp_path: Path) -> None:
    literal_groups = set(_LITERAL_GROUPS.values())
    disagreements = [
        (line, text, group)
        for line, text, group in _without_parens(_syntax_rows(tmp_path, VECTORS))
        if group not in _TEXT_GROUPS and group != "orcType" and "[" not in text and "]" not in text
        and (group if group in literal_groups else None) != _reader_group(text)
    ]
    assert disagreements == []


def test_each_string_group_ends_where_the_reader_ends_the_string(tmp_path: Path) -> None:
    lines = VECTORS.read_text(encoding="utf-8").splitlines()
    rows = _syntax_rows(tmp_path, VECTORS)
    starts = [(line, column) for line, text, group, column in rows if group == "orcString" and text.startswith('"')]
    for line, column in starts:
        text = lines[line - 1][column - 1 :]
        try:
            atom = _Reader(text, "string")._read_expr()
            assert isinstance(atom, StringAtom)
            expected_end = column + atom.span.end.offset - 1
        except LispFrontendCompileError as error:
            if "invalid string escape" in str(error.diagnostics[0].message):
                continue  # the reader refuses the string; the colour runs on to the closing quote
            expected_end = len(lines[line - 1])  # unterminated: the colour stops at the end of the line
        string_columns = [
            column_ + len(text_) - 1
            for line_, text_, group_, column_ in rows
            if line_ == line and group_ in ("orcString", "orcEscape", "orcPlaceholder") and column_ >= column
        ]
        assert max(string_columns) == expected_end, (line, column)


_GROUPS_LUA = r"""
vim.opt.runtimepath:prepend(vim.env.ORC_RTP)
vim.cmd('syntax on')
vim.o.lines = 60
vim.cmd('edit ' .. vim.fn.fnameescape(vim.env.ORC_FILE))
vim.bo.filetype = 'orc'
vim.cmd('syntime on')
vim.cmd('redraw!')
local report = vim.api.nvim_exec2('syntime report', { output = true }).output
local links = {}
for _, group in ipairs({ 'orcParen', 'orcKeyword', 'orcPlaceholder', 'orcEffect' }) do
  local definition = vim.api.nvim_get_hl(0, { name = group, link = true })
  links[group] = definition.link or (next(definition) and 'attributes' or '')
end
vim.fn.writefile({ vim.json.encode({ report = report, links = links }) }, vim.env.ORC_OUT)
vim.cmd('qa!')
"""


def _groups_and_syntime(tmp_path: Path) -> dict:
    script = tmp_path / "groups.lua"
    script.write_text(_GROUPS_LUA, encoding="utf-8")
    out = tmp_path / "groups.json"
    env = {"ORC_RTP": str(SYNTAX_DIR), "ORC_FILE": str(ASK_ROLES), "ORC_OUT": str(out), "PATH": "/usr/bin:/bin"}
    completed = subprocess.run(
        (shutil.which("nvim"), "--clean", "--headless", "-n", "-u", "NONE", "-c", f"luafile {script}"),
        capture_output=True, text=True, timeout=120, env=env, check=False,
    )
    assert completed.returncode == 0, completed.stderr
    return json.loads(out.read_text(encoding="utf-8"))


def test_form_heads_are_looked_up_not_tried_as_patterns_at_each_position(tmp_path: Path) -> None:
    """A head is a keyword reached from `(`; an alternation of 41 names tried everywhere made a redraw slow."""

    tried = {line.split()[5] for line in _groups_and_syntime(tmp_path)["report"].splitlines()[1:] if len(line.split()) > 5}
    assert tried & set(HEAD_GROUPS) == set()


def test_parentheses_are_plain_and_keywords_are_not_in_the_effect_colour(tmp_path: Path) -> None:
    assert _groups_and_syntime(tmp_path)["links"] == {
        "orcParen": "", "orcKeyword": "PreProc", "orcPlaceholder": "Special", "orcEffect": "Exception",
    }
