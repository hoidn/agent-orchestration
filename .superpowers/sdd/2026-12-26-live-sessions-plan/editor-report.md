# L1 editor consistency follow-up

Base: `d68588a1c7ca99ff7cbf508fcb162a22dd7e99f9` on `feat/live-sessions`.

## Changes

- Added named `parallel` branch binders to LSP local-name projection. The compiler-retained `NamedParallelExpr` controls whether a form is a named group; each authored branch token is linked only through its group's pure join. The test checks same-name outer parameters remain the targets in branch bodies and workspaces, while join references target branch binders. A local callable named `parallel` still navigates to its procedure.
- Updated `with-observer` hover summary to include built-in Codex and Pi profiles.
- Updated the LSP design and setup guide to describe join-only branch navigation and list the already registered live special forms in the Vim syntax section. No Vim asset regeneration was needed.

## TDD and verification

- Red command: `pytest -q tests/test_workflow_lisp_lsp_navigation.py::test_named_parallel_join_names_resolve_only_in_the_join`
  - Output: expected one branch reference at offset `333`; got an empty set (`1 failed in 0.62s`).
- Collection command: `pytest --collect-only -q tests/test_workflow_lisp_lsp_navigation.py tests/test_workflow_lisp_lsp_builtin_hover.py`
  - Output: `190 tests collected in 0.66s`.
- Green command: `pytest -q tests/test_workflow_lisp_lsp_navigation.py tests/test_workflow_lisp_lsp_builtin_hover.py tests/test_workflow_lisp_lsp_semantic_tokens.py tests/test_workflow_lisp_vim_syntax.py tests/test_workflow_lisp_lsp_hover.py tests/test_workflow_lisp_live.py`
  - Output: `376 passed in 18.69s`.
- `git diff --check` exited 0 with no output.

Commands used the plan's `environment` setup and ran from the worktree root. Provider and orchestrator E2E opt-in environment variables were unset.

## Scope and exclusions

The scope is the saved-source navigation index and its authored branch token spans; the LSP request plumbing is unchanged. The navigation test exercises the same position lookup used by the server, and the existing server, registry, semantic-token, Vim-generation, and live-language selectors passed. Rename, completion, generated-origin navigation, and broader LSP features were not added. The broad sampled and full-suite checks are left to the coordinating session.

Commit message: `fix: navigate named parallel branch results in LSP`.
