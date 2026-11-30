if vim.b.did_ftplugin then
  return
end
vim.b.did_ftplugin = 1
vim.b.undo_ftplugin = "setlocal commentstring<"
vim.bo.commentstring = "; %s"
require("workflow_lisp").start(vim.api.nvim_get_current_buf())
