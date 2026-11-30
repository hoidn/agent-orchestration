-- Starts the Workflow Lisp language server for an `orc` buffer with the options the CLI would use for that file.
-- Rules: docs/workflow_lisp_language_server_setup.md, "Neovim". Manifest names mirror orchestrator/cli/defaults.py.
local M = {}

-- This file is <checkout>/editors/nvim/lua/workflow_lisp.lua.
local CHECKOUT = vim.fn.fnamemodify(debug.getinfo(1, "S").source:sub(2), ":p:h:h:h:h")

local MANIFESTS = {
  { "provider_externs_path", "providers.json" },
  { "prompt_externs_path", "prompts.json" },
  { "command_boundaries_path", "commands.json" },
}

local function inside(path, root)
  return path == root or vim.startswith(path, root .. "/")
end

-- The path with the first `(defmodule a/b/c)`'s `/a/b/c.orc` removed; else the file's directory.
local function source_root(bufnr, path)
  for _, line in ipairs(vim.api.nvim_buf_get_lines(bufnr, 0, -1, false)) do
    local module = line:match("%(defmodule%s+([^%s()]+)")
    if module then
      local suffix = "/" .. module .. ".orc"
      if path:sub(-#suffix) == suffix then
        return path:sub(1, -#suffix - 1)
      end
      break
    end
  end
  return vim.fs.dirname(path)
end

--- The client configuration for the buffer's file, or nil for a buffer without a file name.
function M.config(bufnr)
  local name = vim.api.nvim_buf_get_name(bufnr)
  if name == "" then
    return nil
  end
  local path = vim.uv.fs_realpath(name) or vim.fs.normalize(vim.fn.fnamemodify(name, ":p"))
  local dir, stem = vim.fs.dirname(path), vim.fn.fnamemodify(path, ":t:r")
  local src = source_root(bufnr, path)
  local git = vim.fs.find(".git", { upward = true, path = src })[1]
  local root = git and vim.fs.dirname(git) or src

  local roots = { src }
  for _, extra in ipairs(vim.g.workflow_lisp_source_roots or {}) do
    extra = vim.fs.normalize(extra)
    if extra ~= src and inside(extra, root) then
      table.insert(roots, extra)
    end
  end
  local options = { source_roots = roots }
  local labels = vim.deepcopy(roots)
  for _, manifest in ipairs(MANIFESTS) do
    for _, candidate in ipairs({ dir .. "/" .. manifest[2], dir .. "/inputs/" .. stem .. "/" .. manifest[2] }) do
      if vim.uv.fs_stat(candidate) then
        options[manifest[1]] = candidate
        table.insert(labels, candidate)
        break
      end
    end
  end
  for i, label in ipairs(labels) do
    labels[i] = label == root and "." or label:sub(#root + 2)
  end

  local has_cmp, cmp = pcall(require, "cmp_nvim_lsp")
  return {
    -- vim.lsp.start reuses a client by name and root_dir: the name carries the rest of the option set.
    name = "workflow-lisp (" .. table.concat(labels, ", ") .. ")",
    cmd = vim.g.workflow_lisp_cmd or { "python", "-m", "orchestrator.lsp" },
    cmd_env = { PYTHONPATH = CHECKOUT },
    root_dir = root,
    init_options = options,
    capabilities = has_cmp and cmp.default_capabilities() or nil,
  }
end

function M.start(bufnr)
  local config = M.config(bufnr)
  if config then
    vim.lsp.start(config, { bufnr = bufnr })
  end
end

return M
