"""Repository-real Neovim evidence for the shipped LSP lifecycle."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from orchestrator.workflow_lisp.form_registry import FORM_TEXT


REPO_ROOT = Path(__file__).resolve().parents[1]
INVALID_SOURCE = (
    REPO_ROOT
    / "tests"
    / "fixtures"
    / "workflow_lisp"
    / "modules"
    / "invalid"
    / "path_mismatch"
    / "neurips"
    / "bad.orc"
)


WorkspaceEntry = tuple[str, bytes | str | None]


def _workspace_entries(root: Path) -> dict[str, WorkspaceEntry]:
    entries: dict[str, WorkspaceEntry] = {}

    def visit(directory: Path) -> None:
        with os.scandir(directory) as children:
            ordered_children = sorted(children, key=lambda child: child.name)
        for child in ordered_children:
            path = Path(child.path)
            relative_path = path.relative_to(root).as_posix()
            if child.is_symlink():
                entries[relative_path] = ("symlink", os.readlink(path))
            elif child.is_dir(follow_symlinks=False):
                entries[relative_path] = ("directory", None)
                visit(path)
            elif child.is_file(follow_symlinks=False):
                entries[relative_path] = ("regular_file", path.read_bytes())
            else:
                raise AssertionError(
                    f"unsupported workspace entry type: {relative_path}"
                )

    visit(root)
    return entries


def test_workspace_entry_snapshot_records_topology_without_following_symlinks(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "regular.txt").write_bytes(b"regular")
    (workspace / "empty").mkdir()
    external = tmp_path / "external"
    external.mkdir()
    (external / "unobserved.txt").write_bytes(b"outside")
    (workspace / "linked-file").symlink_to("regular.txt")
    (workspace / "linked-directory").symlink_to(external, target_is_directory=True)

    assert _workspace_entries(workspace) == {
        "empty": ("directory", None),
        "linked-directory": ("symlink", str(external)),
        "linked-file": ("symlink", "regular.txt"),
        "regular.txt": ("regular_file", b"regular"),
    }


def test_neovim_observes_current_diagnostics_and_one_save_progress_interval(
    tmp_path: Path,
) -> None:
    nvim = shutil.which("nvim")
    assert nvim is not None, "the L4 acceptance gate requires installed nvim"

    workspace = (tmp_path / "workspace").resolve()
    source_path = workspace / "neurips" / "bad.orc"
    source_path.parent.mkdir(parents=True)
    shutil.copy2(INVALID_SOURCE, source_path)
    initial_text = source_path.read_text(encoding="utf-8")
    saved_text = initial_text.replace(
        "  (defmodule other/place)\n",
        "  (defmodule neurips/bad)\n",
    )
    assert saved_text != initial_text
    before_entries = _workspace_entries(workspace)

    # The harness delays the initial ACK until publication and releases build 2 on begin.
    control_root = tmp_path / "control"
    control_root.mkdir()
    release_build = control_root / "release-build-2"
    server_path = (
        REPO_ROOT
        / "tests/fixtures/workflow_lisp/lsp_transport/controlled_compile_server.py"
    )
    result_path = (tmp_path / "neovim-result.json").resolve()
    script_path = (tmp_path / "neovim-l4.lua").resolve()
    script_path.write_text(
        r"""
local result_path = assert(vim.env.ORC_NEOVIM_RESULT)
local source_path = assert(vim.env.ORC_NEOVIM_SOURCE)
local workspace = assert(vim.env.ORC_NEOVIM_WORKSPACE)
local python = assert(vim.env.ORC_NEOVIM_PYTHON)
local server_path = assert(vim.env.ORC_NEOVIM_SERVER)
local release_build = assert(vim.env.ORC_NEOVIM_RELEASE_BUILD)

local result = {
  create_events = {},
  progress_events = {},
  publish_events = {},
  sequence = {},
}

local function record(kind, payload)
  table.insert(result.sequence, {
    kind = kind,
    payload = vim.deepcopy(payload),
  })
end

local default_publish =
  assert(vim.lsp.handlers["textDocument/publishDiagnostics"])
local default_create =
  assert(vim.lsp.handlers["window/workDoneProgress/create"])
local default_progress = assert(vim.lsp.handlers["$/progress"])

local function wait_for(label, predicate)
  if not vim.wait(30000, predicate, 10) then
    error("timed out waiting for " .. label)
  end
end

local function write_result()
  vim.fn.writefile({ vim.json.encode(result) }, result_path)
end

local ok, failure = xpcall(function()
  vim.cmd("edit " .. vim.fn.fnameescape(source_path))
  local bufnr = vim.api.nvim_get_current_buf()
  vim.bo[bufnr].filetype = "workflow-lisp"

  local capabilities = vim.lsp.protocol.make_client_capabilities()
  capabilities.window = capabilities.window or {}
  capabilities.window.workDoneProgress = true

  local client_id = assert(vim.lsp.start({
    name = "workflow-lisp-l4-acceptance",
    cmd = { python, server_path },
    root_dir = workspace,
    capabilities = capabilities,
    init_options = {
      source_roots = { workspace },
    },
    handlers = {
      ["textDocument/publishDiagnostics"] = function(err, params, ctx, config)
        table.insert(result.publish_events, vim.deepcopy(params))
        record("publish", params)
        return default_publish(err, params, ctx, config)
      end,
      ["window/workDoneProgress/create"] = function(err, params, ctx, config)
        table.insert(result.create_events, vim.deepcopy(params))
        record("create", params)
        if result.initial_publish == nil then
          wait_for("diagnostic before initial create ACK", function()
            return #result.publish_events > 0
          end)
        end
        return default_create(err, params, ctx, config)
      end,
      ["$/progress"] = function(err, params, ctx, config)
        table.insert(result.progress_events, vim.deepcopy(params))
        record("progress", params)
        if params.value.kind == "begin" then
          vim.fn.writefile({}, release_build)
        end
        return default_progress(err, params, ctx, config)
      end,
    },
  }, { bufnr = bufnr }))
  result.client_id = client_id

  wait_for("initial invalid-source diagnostic", function()
    if #vim.diagnostic.get(bufnr) ~= 1 then
      return false
    end
    for _, publication in ipairs(result.publish_events) do
      if #publication.diagnostics == 1 then
        return true
      end
    end
    return false
  end)
  wait_for("initial create handling", function()
    return #result.create_events == 1
  end)
  local client = assert(vim.lsp.get_client_by_id(client_id))
  local function request_barrier()
    local response, request_error = client.request_sync(
      "textDocument/documentSymbol",
      { textDocument = { uri = vim.uri_from_bufnr(bufnr) } },
      30000,
      bufnr
    )
    assert(response, request_error)
    assert(response.err == nil, vim.inspect(response.err))
  end
  request_barrier()
  result.initial_progress = vim.deepcopy(result.progress_events)
  assert(#result.initial_progress == 0, "late initial ACK emitted progress")
  result.initial_view_count = #vim.diagnostic.get(bufnr)
  for _, publication in ipairs(result.publish_events) do
    if #publication.diagnostics == 1 then
      result.initial_publish = vim.deepcopy(publication)
      break
    end
  end

  result.create_events = {}
  result.progress_events = {}
  result.publish_events = {}
  result.sequence = {}
  vim.api.nvim_buf_set_lines(
    bufnr,
    3,
    4,
    false,
    { "  (defmodule neurips/bad)" }
  )
  wait_for("dirty diagnostic clear", function()
    if #vim.diagnostic.get(bufnr) ~= 0 then
      return false
    end
    for _, publication in ipairs(result.publish_events) do
      if #publication.diagnostics == 0 then
        return true
      end
    end
    return false
  end)
  result.dirty_view_count = #vim.diagnostic.get(bufnr)
  result.dirty_publish =
    vim.deepcopy(result.publish_events[#result.publish_events])

  result.create_events = {}
  result.progress_events = {}
  result.publish_events = {}
  result.sequence = {}
  vim.cmd("write")
  wait_for("saved-source progress and current diagnostic result", function()
    local ended = false
    for _, event in ipairs(result.progress_events) do
      if event.value.kind == "end" then
        ended = true
      end
    end
    return #result.create_events == 1
      and ended
      and #result.publish_events > 0
      and #vim.diagnostic.get(bufnr) == 0
  end)
  request_barrier()
  result.post_save_view_count = #vim.diagnostic.get(bufnr)
  result.post_save_publish =
    vim.deepcopy(result.publish_events[#result.publish_events])
  vim.lsp.status()
  result.final_progress_status = vim.lsp.status()

  vim.lsp.stop_client(client_id)
  wait_for("language-server shutdown", function()
    return vim.lsp.get_client_by_id(client_id) == nil
  end)
end, debug.traceback)

vim.fn.writefile({}, release_build)
if not ok then
  result.error = failure
end
write_result()
if ok then
  vim.cmd("qa!")
else
  vim.cmd("cquit 1")
end
""".strip()
        + "\n",
        encoding="utf-8",
    )

    environment = dict(os.environ)
    environment.update(
        {
            "ORC_NEOVIM_RESULT": str(result_path),
            "ORC_NEOVIM_SOURCE": str(source_path),
            "ORC_NEOVIM_WORKSPACE": str(workspace),
            "ORC_NEOVIM_PYTHON": sys.executable,
            "ORC_NEOVIM_SERVER": str(server_path),
            "ORC_NEOVIM_RELEASE_BUILD": str(release_build),
            "WORKFLOW_LSP_TEST_CONTROL_ROOT": str(control_root),
            "WORKFLOW_LSP_TEST_GATED_BUILD": "2",
            "PYTHONPATH": os.pathsep.join(
                (
                    str(REPO_ROOT),
                    environment.get("PYTHONPATH", ""),
                )
            ).rstrip(os.pathsep),
        }
    )
    try:
        completed = subprocess.run(
            (
                nvim,
                "--clean",
                "--headless",
                "-n",
                "-u",
                "NONE",
                "-c",
                "lua dofile(vim.env.ORC_NEOVIM_SCRIPT)",
            ),
            cwd=workspace,
            env={**environment, "ORC_NEOVIM_SCRIPT": str(script_path)},
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=45,
            check=False,
        )
    finally:
        release_build.touch()
    assert result_path.is_file(), (
        f"Neovim produced no result; stdout={completed.stdout!r}; "
        f"stderr={completed.stderr!r}"
    )
    result = json.loads(result_path.read_text(encoding="utf-8"))
    assert completed.returncode == 0, (
        f"Neovim failed: {result.get('error')!r}; "
        f"stdout={completed.stdout!r}; stderr={completed.stderr!r}"
    )
    assert "error" not in result

    initial_publish = result["initial_publish"]
    assert initial_publish["uri"] == source_path.as_uri()
    assert len(initial_publish["diagnostics"]) == 1
    initial_diagnostic = initial_publish["diagnostics"][0]
    assert initial_diagnostic["code"] == "module_path_mismatch"
    assert initial_diagnostic["range"] == {
        "start": {"line": 3, "character": 2},
        "end": {"line": 3, "character": 25},
    }
    assert initial_diagnostic["data"] == {
        "diagnostic_kind": "validation",
        "phase": "syntax",
        "validation_pass": "module",
        "authority_layer": "frontend",
        "raw_span": {
            "path": str(source_path),
            "start": {"line": 4, "column": 3, "offset": 60},
            "end": {"line": 4, "column": 26, "offset": 83},
        },
        "form_path": ["workflow-lisp", "defmodule", "other/place"],
        "notes": [],
        "expansion_frames": [],
        "compile_entry_uri": source_path.as_uri(),
        "accepted_generation": 1,
    }
    assert result["initial_view_count"] == 1
    assert result["initial_progress"] == []
    assert (control_root / "build-1-started").is_file()
    assert not (control_root / "build-1-finished").exists()
    assert (control_root / "build-2-started").is_file()
    assert (control_root / "build-2-finished").is_file()
    assert result["dirty_publish"] == {
        "uri": source_path.as_uri(),
        "diagnostics": [],
    }
    assert result["dirty_view_count"] == 0

    creates = result["create_events"]
    progress = result["progress_events"]
    assert len(creates) == 1
    assert [event["value"]["kind"] for event in progress] == ["begin", "end"]
    token = creates[0]["token"]
    assert [event["token"] for event in progress] == [token, token]
    assert progress[0]["value"]["cancellable"] is False
    assert "percentage" not in progress[0]["value"]
    assert [event["kind"] for event in result["sequence"]] == [
        "create",
        "progress",
        "publish",
        "progress",
    ]
    assert result["post_save_publish"] == {
        "uri": source_path.as_uri(),
        "diagnostics": [],
    }
    assert result["post_save_view_count"] == 0
    assert result["final_progress_status"] == ""

    after_entries = _workspace_entries(workspace)
    expected_after_entries = dict(before_entries)
    expected_after_entries["neurips/bad.orc"] = (
        "regular_file",
        saved_text.encode("utf-8"),
    )
    assert after_entries == expected_after_entries
    assert not (workspace / ".orchestrate").exists()


PROMPT_TOKENS_ROOT = (
    REPO_ROOT / "tests/fixtures/workflow_lisp/modules/valid/lsp_prompt_tokens"
)
_PROMPT_TOKENS_SCRIPT = r"""
local result_path = assert(vim.env.ORC_NEOVIM_RESULT)
local workspace = assert(vim.env.ORC_NEOVIM_WORKSPACE)
local result = { attach = {}, saved = {} }
local updates = {}

local function wait_for(label, predicate)
  if not vim.wait(60000, predicate, 20) then
    error("timed out waiting for " .. label)
  end
end

local function macro_at(bufnr, line, col)
  for _, item in ipairs(vim.inspect_pos(bufnr, line, col).semantic_tokens) do
    if item.opts.hl_group == "@lsp.type.macro.workflow-lisp" then
      return true
    end
  end
  return false
end

local function update_on(line, start_col)
  for _, token in ipairs(updates) do
    if token.line == line and token.start_col == start_col then
      return token
    end
  end
  return nil
end

local ok, failure = xpcall(function()
  vim.cmd("edit " .. vim.fn.fnameescape(workspace .. "/lsp_prompt_tokens/entry.orc"))
  local bufnr = vim.api.nvim_get_current_buf()
  vim.bo[bufnr].filetype = "workflow-lisp"
  vim.api.nvim_create_autocmd("LspTokenUpdate", {
    buffer = bufnr,
    callback = function(args)
      local token = args.data.token
      table.insert(updates, {
        line = token.line, start_col = token.start_col, end_col = token.end_col,
        type = token.type, modifiers = vim.tbl_keys(token.modifiers),
      })
    end,
  })
  local client_id = assert(vim.lsp.start({
    name = "workflow-lisp-prompt-tokens",
    cmd = { vim.env.ORC_NEOVIM_PYTHON, "-m", "orchestrator.lsp" },
    root_dir = workspace,
    init_options = {
      source_roots = { workspace },
      provider_externs_path = "providers.json",
      prompt_externs_path = "prompts.json",
    },
  }, { bufnr = bufnr }))
  local client = assert(vim.lsp.get_client_by_id(client_id))

  -- After attach, with no manual refresh: the server's refresh brings the tokens.
  wait_for("tokens after attach", function() return update_on(9, 13) ~= nil end)
  result.offset_encoding = client.offset_encoding
  result.attach.definition = update_on(9, 13)
  local wide = vim.api.nvim_buf_get_lines(bufnr, 33, 34, true)[1]
  local wide_start = assert(wide:find("(local-ask", 1, true))  -- 1-based byte index of "("
  vim.api.nvim_win_set_cursor(0, { 34, 0 })  -- tokens are drawn, and reported, for visible lines only
  vim.cmd("redraw")
  wait_for("tokens on the non-ASCII line", function() return update_on(33, wide_start) ~= nil end)
  result.attach.wide = update_on(33, wide_start)
  vim.api.nvim_win_set_cursor(0, { 1, 0 })
  vim.cmd("redraw")
  result.attach.wide_text = result.attach.wide
    and wide:sub(result.attach.wide.start_col + 1, result.attach.wide.end_col)

  -- An unsaved edit: the marks stay (moved with the text).
  vim.api.nvim_buf_set_lines(bufnr, 0, 0, false, { ";; an unsaved line" })
  vim.wait(1500, function() return false end, 50)
  result.dirty_kept = macro_at(bufnr, 10, 14)

  -- Save: the compile's refresh brings fresh tokens at the moved line.
  updates = {}
  vim.cmd("write")
  wait_for("tokens after save", function() return update_on(10, 13) ~= nil end)
  result.saved.definition = update_on(10, 13)
  result.saved.stale = update_on(9, 13) ~= nil

  vim.lsp.stop_client(client_id)
  wait_for("shutdown", function() return vim.lsp.get_client_by_id(client_id) == nil end)
end, debug.traceback)
if not ok then
  result.error = failure
end
vim.fn.writefile({ vim.json.encode(result) }, result_path)
vim.cmd(ok and "qa!" or "cquit 1")
"""


def test_neovim_keeps_prompt_colours_through_attach_edit_and_save(tmp_path: Path) -> None:
    nvim = shutil.which("nvim")
    assert nvim is not None, "the prompt-token acceptance gate requires installed nvim"
    workspace = tmp_path / "workspace"
    shutil.copytree(PROMPT_TOKENS_ROOT, workspace)
    script_path = tmp_path / "prompt-tokens.lua"
    script_path.write_text(_PROMPT_TOKENS_SCRIPT, encoding="utf-8")
    result_path = tmp_path / "prompt-tokens.json"
    environment = {
        **os.environ,
        "ORC_NEOVIM_RESULT": str(result_path),
        "ORC_NEOVIM_WORKSPACE": str(workspace),
        "ORC_NEOVIM_PYTHON": sys.executable,
        "PYTHONPATH": os.pathsep.join(
            (str(REPO_ROOT), os.environ.get("PYTHONPATH", ""))
        ).rstrip(os.pathsep),
    }
    completed = subprocess.run(
        (nvim, "--clean", "--headless", "-n", "-u", "NONE", "-c", f"luafile {script_path}"),
        cwd=workspace,
        env=environment,
        text=True,
        capture_output=True,
        timeout=180,
        check=False,
    )
    assert result_path.is_file(), f"stdout={completed.stdout!r}; stderr={completed.stderr!r}"
    result = json.loads(result_path.read_text(encoding="utf-8"))
    assert "error" not in result, result["error"]
    assert completed.returncode == 0

    assert result["offset_encoding"] == "utf-16"
    definition = result["attach"]["definition"]
    assert (definition["end_col"], definition["type"]) == (22, "macro")
    assert set(definition["modifiers"]) == {"declaration", "definition", "prompt"}
    assert result["attach"]["wide_text"] == "local-ask"
    assert result["dirty_kept"] is True
    assert result["saved"]["definition"]["end_col"] == 22
    assert result["saved"]["stale"] is False


_ROLE_DEFINITION_SCRIPT = r"""
local result_path = assert(vim.env.ORC_NEOVIM_RESULT)
local workspace = assert(vim.env.ORC_NEOVIM_WORKSPACE)
local result = {}
local compiled = false

local ok, failure = xpcall(function()
  vim.cmd("edit " .. vim.fn.fnameescape(workspace .. "/ask_roles.orc"))
  local bufnr = vim.api.nvim_get_current_buf()
  vim.bo[bufnr].filetype = "workflow-lisp"
  vim.api.nvim_create_autocmd("LspTokenUpdate", {
    buffer = bufnr,
    callback = function() compiled = true end,
  })
  local client_id = assert(vim.lsp.start({
    name = "workflow-lisp-definition",
    cmd = { vim.env.ORC_NEOVIM_PYTHON, "-m", "orchestrator.lsp" },
    root_dir = workspace,
    init_options = { source_roots = { workspace }, provider_externs_path = "providers.json" },
  }, { bufnr = bufnr }))
  -- `gd` on `plan-steps`, the prompt given to the `planner` role, once its token is drawn (a current compile).
  local line = vim.api.nvim_buf_get_lines(bufnr, 30, 31, true)[1]
  vim.api.nvim_win_set_cursor(0, { 31, assert(line:find("plan-steps", 1, true)) - 1 })
  vim.cmd("redraw")
  if not vim.wait(60000, function() return compiled end, 20) then error("timed out waiting for the compile") end
  -- `K` on the same name: the hover float's lines.
  local function float()
    for _, win in ipairs(vim.api.nvim_list_wins()) do
      if vim.api.nvim_win_get_config(win).relative ~= "" then return win end
    end
  end
  vim.cmd("normal K")
  if not vim.wait(30000, function() return float() ~= nil end, 20) then error("timed out waiting for the hover") end
  result.hover = vim.api.nvim_buf_get_lines(vim.api.nvim_win_get_buf(float()), 0, -1, true)
  vim.api.nvim_win_close(float(), true)
  vim.lsp.buf.definition()
  vim.wait(30000, function() return vim.api.nvim_win_get_cursor(0)[1] ~= 31 end, 20)
  result.cursor = vim.api.nvim_win_get_cursor(0)
  result.line = vim.api.nvim_get_current_line()
  -- `K` on the keyword `:max` of `list/map-effect`: the line the form registry's hover text gives it.
  local map_line = vim.api.nvim_buf_get_lines(bufnr, 31, 32, true)[1]
  vim.api.nvim_win_set_cursor(0, { 32, assert(map_line:find(":max", 1, true)) - 1 })
  vim.cmd("normal K")
  if not vim.wait(30000, function() return float() ~= nil end, 20) then error("timed out waiting for the hover") end
  result.keyword_hover = table.concat(vim.api.nvim_buf_get_lines(vim.api.nvim_win_get_buf(float()), 0, -1, true), "\n")
  vim.api.nvim_win_close(float(), true)

  vim.lsp.stop_client(client_id)
  vim.wait(30000, function() return vim.lsp.get_client_by_id(client_id) == nil end, 20)
end, debug.traceback)
if not ok then
  result.error = failure
end
vim.fn.writefile({ vim.json.encode(result) }, result_path)
vim.cmd(ok and "qa!" or "cquit 1")
"""


def test_neovim_hovers_and_goes_to_the_definition_of_a_prompt_given_to_a_role(tmp_path: Path) -> None:
    nvim = shutil.which("nvim")
    assert nvim is not None, "the go-to-definition acceptance gate requires installed nvim"
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    examples = REPO_ROOT / "workflows/examples"
    shutil.copy(examples / "ask_roles.orc", workspace / "ask_roles.orc")
    shutil.copy(examples / "inputs/ask_roles/providers.json", workspace / "providers.json")
    script_path = tmp_path / "role-definition.lua"
    script_path.write_text(_ROLE_DEFINITION_SCRIPT, encoding="utf-8")
    result_path = tmp_path / "role-definition.json"
    environment = {
        **os.environ,
        "ORC_NEOVIM_RESULT": str(result_path),
        "ORC_NEOVIM_WORKSPACE": str(workspace),
        "ORC_NEOVIM_PYTHON": sys.executable,
        "PYTHONPATH": os.pathsep.join((str(REPO_ROOT), os.environ.get("PYTHONPATH", ""))).rstrip(os.pathsep),
    }
    completed = subprocess.run(
        (nvim, "--clean", "--headless", "-n", "-u", "NONE", "-c", f"luafile {script_path}"),
        cwd=workspace,
        env=environment,
        text=True,
        capture_output=True,
        timeout=180,
        check=False,
    )
    assert result_path.is_file(), f"stdout={completed.stdout!r}; stderr={completed.stderr!r}"
    result = json.loads(result_path.read_text(encoding="utf-8"))
    assert "error" not in result, result["error"]
    assert (result["cursor"], result["line"].lstrip()[:22]) == ([20, 2], "(defprompt plan-steps ")
    assert result["hover"][0] == "**prompt** `ask_roles::plan-steps` · `ask_roles.orc:20`"
    assert "(defprompt plan-steps (:fills (task :text)) -> Plan" in result["hover"]
    assert FORM_TEXT["list/map-effect"].keywords[":max"] in result["keyword_hover"]


# Whole-language highlighting (plan 2026-11-30): the repository's syntax file and the server's name tokens.
# A row is (line, text, syntax group, semantic token as "type modifier…"), read with `vim.inspect_pos`.
_HIGHLIGHTING_SCRIPT = r"""
local result_path = assert(vim.env.ORC_NEOVIM_RESULT)
local workspace = assert(vim.env.ORC_NEOVIM_WORKSPACE)
vim.opt.runtimepath:prepend(assert(vim.env.ORC_NEOVIM_EDITOR_DIR))
vim.o.lines = 60
vim.o.columns = 200
vim.cmd("syntax on")
vim.cmd("filetype plugin off")  -- This fixture starts its own LSP client below.
local result = {}

local function rows(bufnr, first, last)
  vim.cmd("redraw")
  local out = {}
  for l = first, last do
    local text = vim.api.nvim_buf_get_lines(bufnr, l - 1, l, true)[1]
    local from = 1
    while true do
      local s, e = text:find("[^%s()]+", from)
      if not s then break end
      local info = vim.inspect_pos(bufnr, l - 1, s - 1)
      local syntax = info.syntax[#info.syntax]
      local token, modifiers = "", {}
      for _, item in ipairs(info.semantic_tokens) do
        local group = item.opts.hl_group
        token = group:match("^@lsp%.type%.(.-)%.orc$") or token
        table.insert(modifiers, group:match("^@lsp%.mod%.(.-)%.orc$"))
      end
      table.sort(modifiers)
      table.insert(out, { l, text:sub(s, e), syntax and syntax.hl_group or "",
        vim.trim(token .. " " .. table.concat(modifiers, " ")) })
      from = e + 1
    end
  end
  return out
end

local ok, failure = xpcall(function()
  vim.cmd("edit " .. vim.fn.fnameescape(workspace .. "/ask_roles.orc"))
  local bufnr = vim.api.nvim_get_current_buf()
  vim.bo[bufnr].filetype = "orc"
  result.lexical = rows(bufnr, 27, 34)
  local client_id = assert(vim.lsp.start({
    name = "workflow-lisp-highlighting",
    cmd = { vim.env.ORC_NEOVIM_PYTHON, "-m", "orchestrator.lsp" },
    root_dir = workspace,
    init_options = { source_roots = { workspace }, provider_externs_path = "providers.json" },
  }, { bufnr = bufnr }))
  local function compiled()
    vim.cmd("redraw")
    return #vim.inspect_pos(bufnr, 30, 18).semantic_tokens > 0
  end
  if not vim.wait(90000, compiled, 20) then error("timed out waiting for the tokens") end
  result.compiled = rows(bufnr, 27, 34)
  result.effect_link = vim.api.nvim_get_hl(0, { name = "@lsp.typemod.function.effect.orc" }).link
  result.readonly_link = vim.api.nvim_get_hl(0, { name = "@lsp.typemod.variable.readonly.orc" }).link

  -- An unsaved edit that unbalances the parentheses: a new effect line before line 34.
  vim.api.nvim_buf_set_lines(bufnr, 33, 33, false,
    { "      (provider-result providers.claude :prompt (judge :task task) :returns Verdict" })
  vim.wait(1500, function() return false end, 50)
  result.edited = rows(bufnr, 27, 35)

  -- Saved, the file does not compile: the marks of the last good compile stay.
  vim.cmd("write")
  if not vim.wait(60000, function() return #vim.diagnostic.get(bufnr) > 0 end, 20) then
    error("timed out waiting for the diagnostic")
  end
  vim.wait(1000, function() return false end, 50)
  result.broken = rows(bufnr, 27, 35)

  vim.lsp.stop_client(client_id)
  vim.wait(30000, function() return vim.lsp.get_client_by_id(client_id) == nil end, 20)
end, debug.traceback)
if not ok then
  result.error = failure
end
vim.fn.writefile({ vim.json.encode(result) }, result_path)
vim.cmd(ok and "qa!" or "cquit 1")
"""

_D = "declaration definition"
_ROLE_LINE = (
    (":who", "orcKeyword", ""), ("providers.claude", "", "variable readonly"), (":model", "orcKeyword", ""),
)
# fmt: off
ASK_ROLES_HIGHLIGHT_ROWS = [
    [27, "defworkflow", "orcDefine", ""], [27, "run", "", f"function {_D}"], [27, "task", "", f"parameter {_D}"],
    [27, "String", "orcType", "type"], [27, "->", "", ""], [27, "Verdict", "orcType", "type"],
    *(
        [line, *row]
        for line, role, model, effort in (
            (28, "planner", '"claude-opus-5-5"', '"high"'),
            (29, "coder", '"claude-sonnet-5-5"', '"medium"'),
            (30, "reviewer", '"claude-opus-5-5"', '"high"'),
        )
        for row in (
            *((("let*", "orcSpecial", ""),) if line == 28 else ()),
            (role, "", f"function {_D}"), ("bind-proc", "orcSpecial", ""), ("proc-ref", "orcSpecial", ""),
            ("ask", "", "function"), *_ROLE_LINE, (model, "orcString", ""), (":effort", "orcKeyword", ""),
            (effort, "orcString", ""), (":timeout", "orcKeyword", ""), ("1800", "orcNumber", ""),
        )
    ),
    [31, "plan", "", f"variable {_D}"], [31, "planner", "", "function effect"],
    [31, "plan-steps", "", "macro prompt"], [31, ":task", "orcKeyword", ""], [31, "task", "", "parameter"],
    [32, "changes", "", f"variable {_D}"], [32, "list/map-effect", "orcEffect", ""],
    [32, "step", "", f"variable {_D}"], [32, "list/take", "orcBuiltin", ""], [32, "plan.steps", "", "variable"],
    [32, "4", "orcNumber", ""], [32, ":max", "orcKeyword", ""], [32, "4", "orcNumber", ""],
    [33, "coder", "", "function effect"], [33, "do-step", "", "macro prompt"], [33, ":task", "orcKeyword", ""],
    [33, "task", "", "parameter"], [33, ":step", "orcKeyword", ""], [33, "step", "", "variable"],
    [34, "reviewer", "", "function effect"], [34, "judge", "", "macro prompt"], [34, ":task", "orcKeyword", ""],
    [34, "task", "", "parameter"], [34, ":steps", "orcKeyword", ""], [34, "plan.steps", "", "variable"],
    [34, ":changes", "orcKeyword", ""], [34, "changes", "", "variable"],
]
# The new line: lexical colours only, the effect form coloured at once.
INSERTED_ROWS = [
    [34, "provider-result", "orcEffect", ""], [34, "providers.claude", "", ""], [34, ":prompt", "orcKeyword", ""],
    [34, "judge", "", ""], [34, ":task", "orcKeyword", ""], [34, "task", "", ""],
    [34, ":returns", "orcKeyword", ""], [34, "Verdict", "orcType", ""],
]
# fmt: on


def test_neovim_colours_the_whole_language_through_compile_edit_and_a_broken_save(tmp_path: Path) -> None:
    nvim = shutil.which("nvim")
    assert nvim is not None, "the highlighting acceptance gate requires installed nvim"
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    examples = REPO_ROOT / "workflows/examples"
    shutil.copy(examples / "ask_roles.orc", workspace / "ask_roles.orc")
    shutil.copy(examples / "inputs/ask_roles/providers.json", workspace / "providers.json")
    script_path = tmp_path / "highlighting.lua"
    script_path.write_text(_HIGHLIGHTING_SCRIPT, encoding="utf-8")
    result_path = tmp_path / "highlighting.json"
    environment = {
        **os.environ,
        "ORC_NEOVIM_RESULT": str(result_path),
        "ORC_NEOVIM_WORKSPACE": str(workspace),
        "ORC_NEOVIM_EDITOR_DIR": str(REPO_ROOT / "editors" / "nvim"),
        "ORC_NEOVIM_PYTHON": sys.executable,
        "PYTHONPATH": os.pathsep.join((str(REPO_ROOT), os.environ.get("PYTHONPATH", ""))).rstrip(os.pathsep),
    }
    completed = subprocess.run(
        (nvim, "--clean", "--headless", "-n", "-u", "NONE", "-c", f"luafile {script_path}"),
        cwd=workspace, env=environment, text=True, capture_output=True, timeout=240, check=False,
    )
    assert result_path.is_file(), f"stdout={completed.stdout!r}; stderr={completed.stderr!r}"
    result = json.loads(result_path.read_text(encoding="utf-8"))
    assert "error" not in result, result["error"]

    lexical = [[line, text, group, ""] for line, text, group, _ in ASK_ROLES_HIGHLIGHT_ROWS]
    kept = [
        *(row for row in ASK_ROLES_HIGHLIGHT_ROWS if row[0] < 34),
        *INSERTED_ROWS,
        *([line + 1, *rest] for line, *rest in ASK_ROLES_HIGHLIGHT_ROWS if line == 34),
    ]
    assert result["lexical"] == lexical
    assert result["compiled"] == ASK_ROLES_HIGHLIGHT_ROWS
    assert (result["effect_link"], result["readonly_link"]) == ("orcEffect", "Constant")
    assert result["edited"] == kept
    assert result["broken"] == kept


# S3 of the highlighting plan: members, fields and macros, on a one-file module.
SHAPES = """(workflow-lisp
  (:language "0.1")
  (:target-dsl "2.40")
  (defmodule shapes)
  (export pick)
  (defenum Pace SLOW FAST)
  (defunion Outcome
    (DONE (note String))
    (FAILED (reason String)))
  (defrecord Plan (steps List[String]))
  (defmacro twice (x) (string/concat x x))
  (defproc pick ((outcome Outcome) (pace Pace)) -> String
    (match outcome
      ((DONE done) (twice done.note))
      ((FAILED failed) (if (= pace Pace.FAST) failed.reason "slow")))))
"""
_MEMBERS_SCRIPT = _HIGHLIGHTING_SCRIPT[: _HIGHLIGHTING_SCRIPT.index("local ok, failure")] + r"""
local ok, failure = xpcall(function()
  -- A configuration that clears the bare `macro` group (prompts bold only) keeps it cleared.
  vim.api.nvim_set_hl(0, "@lsp.type.macro.orc", {})
  vim.cmd("edit " .. vim.fn.fnameescape(workspace .. "/shapes.orc"))
  local bufnr = vim.api.nvim_get_current_buf()
  vim.bo[bufnr].filetype = "orc"
  local client_id = assert(vim.lsp.start({
    name = "workflow-lisp-members",
    cmd = { vim.env.ORC_NEOVIM_PYTHON, "-m", "orchestrator.lsp" },
    root_dir = workspace,
    init_options = { source_roots = { workspace } },
  }, { bufnr = bufnr }))
  local function compiled()
    vim.cmd("redraw")
    return #vim.inspect_pos(bufnr, 5, 11).semantic_tokens > 0
  end
  if not vim.wait(90000, compiled, 20) then error("timed out waiting for the tokens") end
  result.rows = rows(bufnr, 6, 15)
  result.macro_group = vim.tbl_count(vim.api.nvim_get_hl(0, { name = "@lsp.type.macro.orc" }))
  -- References on a built-in form: nothing to list, and the editor's own command must not raise.
  vim.api.nvim_win_set_cursor(0, { 6, 5 })
  local client = assert(vim.lsp.get_client_by_id(client_id))
  local params = vim.lsp.util.make_position_params(0, client.offset_encoding)
  params.context = { includeDeclaration = true }
  local answer = assert(client:request_sync("textDocument/references", params, 20000, bufnr))
  result.references_type = type(answer.result)
  vim.v.errmsg = ""
  vim.lsp.buf.references()
  vim.wait(2000, function() return vim.v.errmsg ~= "" end, 20)
  result.references_error = vim.v.errmsg
  vim.lsp.stop_client(client_id)
  vim.wait(30000, function() return vim.lsp.get_client_by_id(client_id) == nil end, 20)
end, debug.traceback)
if not ok then
  result.error = failure
end
vim.fn.writefile({ vim.json.encode(result) }, result_path)
vim.cmd(ok and "qa!" or "cquit 1")
"""
# fmt: off
SHAPES_ROWS = [
    [6, "defenum", "orcDefine", ""], [6, "Pace", "orcType", f"type {_D}"],
    [6, "SLOW", "orcConstant", f"enumMember {_D}"], [6, "FAST", "orcConstant", f"enumMember {_D}"],
    [7, "defunion", "orcDefine", ""], [7, "Outcome", "orcType", f"type {_D}"],
    [8, "DONE", "orcConstant", f"enumMember {_D}"], [8, "note", "", f"property {_D}"], [8, "String", "orcType", "type"],
    [9, "FAILED", "orcConstant", f"enumMember {_D}"], [9, "reason", "", f"property {_D}"],
    [9, "String", "orcType", "type"],
    [10, "defrecord", "orcDefine", ""], [10, "Plan", "orcType", f"type {_D}"], [10, "steps", "", f"property {_D}"],
    [10, "List[String]", "orcType", "type"],
    # inside `defmacro` only its name is a token
    [11, "defmacro", "orcDefine", ""], [11, "twice", "", f"macro {_D}"], [11, "x", "", ""],
    [11, "string/concat", "orcBuiltin", ""], [11, "x", "", ""], [11, "x", "", ""],
    [12, "defproc", "orcDefine", ""], [12, "pick", "", f"function {_D}"], [12, "outcome", "", f"parameter {_D}"],
    [12, "Outcome", "orcType", "type"], [12, "pace", "", f"parameter {_D}"], [12, "Pace", "orcType", "type"],
    [12, "->", "", ""], [12, "String", "orcType", "type"],
    [13, "match", "orcSpecial", ""], [13, "outcome", "", "parameter"],
    [14, "DONE", "orcConstant", "enumMember"], [14, "done", "", f"variable {_D}"], [14, "twice", "", "macro"],
    [14, "done.note", "", ""],  # inside the macro call
    [15, "FAILED", "orcConstant", "enumMember"], [15, "failed", "", f"variable {_D}"], [15, "if", "orcSpecial", ""],
    [15, "=", "orcBuiltin", ""], [15, "pace", "", "parameter"], [15, "Pace.FAST", "", "enumMember"],
    [15, "failed.reason", "", "variable"], [15, '"slow"', "orcString", ""],
]
# fmt: on


def _run_headless(tmp_path: Path, script: str, workspace: Path) -> dict:
    script_path = tmp_path / "script.lua"
    script_path.write_text(script, encoding="utf-8")
    result_path = tmp_path / "result.json"
    environment = {
        **os.environ,
        "ORC_NEOVIM_RESULT": str(result_path),
        "ORC_NEOVIM_WORKSPACE": str(workspace),
        "ORC_NEOVIM_EDITOR_DIR": str(REPO_ROOT / "editors" / "nvim"),
        "ORC_NEOVIM_PYTHON": sys.executable,
        "PYTHONPATH": os.pathsep.join((str(REPO_ROOT), os.environ.get("PYTHONPATH", ""))).rstrip(os.pathsep),
    }
    completed = subprocess.run(
        (shutil.which("nvim"), "--clean", "--headless", "-n", "-u", "NONE", "-c", f"luafile {script_path}"),
        cwd=workspace, env=environment, text=True, capture_output=True, timeout=240, check=False,
    )
    assert result_path.is_file(), f"stdout={completed.stdout!r}; stderr={completed.stderr!r}"
    result = json.loads(result_path.read_text(encoding="utf-8"))
    assert "error" not in result, result["error"]
    return result


def test_neovim_colours_members_fields_and_macros(tmp_path: Path) -> None:
    assert shutil.which("nvim") is not None, "the highlighting acceptance gate requires installed nvim"
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "shapes.orc").write_text(SHAPES, encoding="utf-8")
    result = _run_headless(tmp_path, _MEMBERS_SCRIPT, workspace)
    assert result["rows"] == SHAPES_ROWS
    # the syntax file links no `macro` group: prompts share that type, and a user's prompt style must not move
    assert result["macro_group"] == 0
    assert (result["references_type"], result["references_error"]) == ("table", "")
