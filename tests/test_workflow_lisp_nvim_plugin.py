"""Headless Neovim with only `editors/nvim` on the path: the plugin finds each file's options and starts the server."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


REPO_ROOT = Path(__file__).resolve().parents[1]
EDITOR_DIR = REPO_ROOT / "editors" / "nvim"
COVERAGE_ROOT = REPO_ROOT / "tests/fixtures/workflow_lisp/modules/valid/lsp_definition_coverage"
EXAMPLES = REPO_ROOT / "workflows/examples"

# Opens each file in turn, waits for its compile (semantic tokens or a diagnostic), records what the buffer got;
# then, when asked, runs go-to-definition at the first `pattern` on `line` of the last file, or inserts `text`
# as a new line after line `after` of the last file without saving and records the completion labels at its end.
_SCRIPT = r"""
local spec = vim.json.decode(table.concat(vim.fn.readfile(vim.env.ORC_NVIM_SPEC), "\n"))
vim.g.workflow_lisp_cmd = { vim.env.ORC_NVIM_PYTHON, "-m", "orchestrator.lsp" }
local result = { files = {} }

local function compiled(bufnr)
  for _ = 1, 600 do
    if #vim.diagnostic.get(bufnr) > 0 then return end
    local responses = vim.lsp.buf_request_sync(bufnr, "textDocument/semanticTokens/full",
      { textDocument = { uri = vim.uri_from_bufnr(bufnr) } }, 10000) or {}
    for _, response in pairs(responses) do
      if response.result and #(response.result.data or {}) > 0 then return end
    end
    vim.wait(200)
  end
  error("timed out waiting for a compile of " .. vim.api.nvim_buf_get_name(bufnr))
end

local ok, failure = xpcall(function()
  for _, path in ipairs(spec.files) do
    vim.cmd("edit " .. vim.fn.fnameescape(path))
    local bufnr = vim.api.nvim_get_current_buf()
    if not vim.wait(10000, function() return #vim.lsp.get_clients({ bufnr = bufnr }) > 0 end, 20) then
      error("no client attached to " .. path .. " (filetype " .. vim.bo[bufnr].filetype .. ")")
    end
    compiled(bufnr)
    local entry = {
      path = path,
      filetype = vim.bo[bufnr].filetype,
      commentstring = vim.bo[bufnr].commentstring,
      client = vim.lsp.get_clients({ bufnr = bufnr })[1].id,
      diagnostics = {},
    }
    for _, diagnostic in ipairs(vim.diagnostic.get(bufnr)) do
      table.insert(entry.diagnostics, diagnostic.message)
    end
    table.insert(result.files, entry)
  end
  if spec.definition then
    local bufnr = vim.api.nvim_get_current_buf()
    local row = spec.definition.line
    local text = vim.api.nvim_buf_get_lines(bufnr, row - 1, row, true)[1]
    vim.api.nvim_win_set_cursor(0, { row, assert(text:find(spec.definition.pattern, 1, true)) - 1 })
    vim.lsp.buf.definition()
    vim.wait(30000, function() return vim.api.nvim_get_current_buf() ~= bufnr end, 20)
    result.definition = {
      path = vim.api.nvim_buf_get_name(0),
      cursor = vim.api.nvim_win_get_cursor(0),
      line = vim.api.nvim_get_current_line(),
    }
  end
  if spec.completion then
    local bufnr = vim.api.nvim_get_current_buf()
    local after, text = spec.completion.after, spec.completion.text
    vim.api.nvim_buf_set_lines(bufnr, after, after, true, { text })
    local responses = vim.lsp.buf_request_sync(bufnr, "textDocument/completion", {
      textDocument = { uri = vim.uri_from_bufnr(bufnr) }, position = { line = after, character = #text } }, 30000) or {}
    result.completion = {}
    for _, response in pairs(responses) do
      for _, item in ipairs((response.result or {}).items or {}) do table.insert(result.completion, item.label) end
    end
  end
  for _, client in ipairs(vim.lsp.get_clients()) do client:stop() end
  vim.wait(30000, function() return #vim.lsp.get_clients() == 0 end, 20)
end, debug.traceback)
if not ok then result.error = failure end
vim.fn.writefile({ vim.json.encode(result) }, vim.env.ORC_NVIM_RESULT)
vim.cmd(ok and "qa!" or "cquit 1")
"""


def open_in_neovim(
    tmp_path: Path, files: list[Path], definition: dict | None = None, cwd: Path | None = None,
    completion: dict | None = None,
) -> dict:
    """Run `_SCRIPT` in `nvim --clean` with the plugin on the path; return its result (raises on a script error)."""
    nvim = shutil.which("nvim")
    assert nvim is not None, "the plugin tests require installed nvim"
    spec_path, result_path, script_path = tmp_path / "spec.json", tmp_path / "result.json", tmp_path / "plugin.lua"
    spec = {"files": [str(f) for f in files], **({"definition": definition} if definition else {}),
            **({"completion": completion} if completion else {})}
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    script_path.write_text(_SCRIPT, encoding="utf-8")
    # No PYTHONPATH from the test: the plugin sets it to the checkout that holds it.
    environment = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}
    environment.update(ORC_NVIM_SPEC=str(spec_path), ORC_NVIM_RESULT=str(result_path),
                       ORC_NVIM_PYTHON=sys.executable, ORC_NVIM_EDITOR_DIR=str(EDITOR_DIR))
    completed = subprocess.run(
        (nvim, "--clean", "--headless", "-n", "--cmd", "lua vim.opt.runtimepath:prepend(vim.env.ORC_NVIM_EDITOR_DIR)",
         "-c", "filetype plugin on", "-c", f"luafile {script_path}"),
        cwd=cwd or tmp_path, env=environment, text=True, capture_output=True, timeout=300, check=False,
    )
    assert result_path.is_file(), f"stdout={completed.stdout!r}; stderr={completed.stderr!r}"
    result = json.loads(result_path.read_text(encoding="utf-8"))
    assert "error" not in result, result["error"]
    return result


CHECK_SOURCE = """(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule check)
  (export run)
  (defrecord Report (status String))
  (defworkflow run () -> Report
    (command-result dev-check :argv ("python" "dev_check.py") :returns Report)))
"""
CHECK_COMMANDS = '{"dev-check": {"stable_command": ["python", "dev_check.py"], "closure": ["dev_check.py"]}}\n'


def test_a_source_with_commands_json_beside_it_compiles_without_diagnostics(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "check.orc").write_text(CHECK_SOURCE, encoding="utf-8")
    (workspace / "commands.json").write_text(CHECK_COMMANDS, encoding="utf-8")

    [entry] = open_in_neovim(tmp_path, [workspace / "check.orc"])["files"]

    assert (entry["filetype"], entry["commentstring"], entry["diagnostics"]) == ("orc", "; %s", [])


def test_a_module_path_sets_the_source_root_and_definition_crosses_files(tmp_path: Path) -> None:
    source_root = tmp_path / "src"
    shutil.copytree(COVERAGE_ROOT / "lsp_gd", source_root / "lsp_gd")
    shutil.copy(COVERAGE_ROOT / "providers.json", source_root / "lsp_gd" / "providers.json")
    entry_path = source_root / "lsp_gd" / "entry.orc"

    result = open_in_neovim(tmp_path, [entry_path], definition={"line": 15, "pattern": "describe note"})

    assert result["files"][0]["diagnostics"] == []
    definition = result["definition"]
    assert (definition["path"], definition["line"].lstrip()[:17]) == (
        str(source_root / "lsp_gd" / "types.orc"), "(defproc describe")


def test_buffers_with_equal_options_share_a_client_and_different_options_get_another(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    (workspace / "inputs" / "check").mkdir(parents=True)
    for name in ("first", "second"):
        (workspace / f"{name}.orc").write_text(
            CHECK_SOURCE.replace("(defmodule check)", f"(defmodule {name})").replace(
                '(command-result dev-check :argv ("python" "dev_check.py") :returns Report)',
                '(record Report :status "ok")'),
            encoding="utf-8")
    (workspace / "check.orc").write_text(CHECK_SOURCE, encoding="utf-8")
    (workspace / "inputs" / "check" / "commands.json").write_text(CHECK_COMMANDS, encoding="utf-8")

    first, second, check = open_in_neovim(
        tmp_path, [workspace / "first.orc", workspace / "second.orc", workspace / "check.orc"])["files"]

    assert (first["client"] == second["client"], check["client"] != first["client"]) == (True, True)


def test_the_inputs_stem_directory_supplies_a_missing_sibling_manifest(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    (workspace / "inputs" / "ask_roles").mkdir(parents=True)
    shutil.copy(EXAMPLES / "ask_roles.orc", workspace / "ask_roles.orc")
    shutil.copy(EXAMPLES / "inputs/ask_roles/providers.json", workspace / "inputs/ask_roles/providers.json")

    [entry] = open_in_neovim(tmp_path, [workspace / "ask_roles.orc"])["files"]

    assert entry["diagnostics"] == []


def test_completion_in_an_unsaved_line_offers_the_fields_of_the_binder_first(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    (workspace / "inputs" / "ask_roles").mkdir(parents=True)
    shutil.copy(EXAMPLES / "ask_roles.orc", workspace / "ask_roles.orc")
    shutil.copy(EXAMPLES / "inputs/ask_roles/providers.json", workspace / "inputs/ask_roles/providers.json")

    result = open_in_neovim(tmp_path, [workspace / "ask_roles.orc"],
                            completion={"after": 34, "text": "      (reviewer (judge :task task :steps plan."})

    assert (result["files"][0]["diagnostics"], result["completion"][:1]) == ([], ["steps"])
