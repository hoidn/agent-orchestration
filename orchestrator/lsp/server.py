"""Frame-clean pygls transport for the Workflow Lisp language server."""

from __future__ import annotations

import asyncio
from collections.abc import Iterable, Mapping
import json
import logging
import re
from pathlib import Path
from typing import Literal

from lsprotocol import types
from pygls.exceptions import JsonRpcContentModified, JsonRpcInvalidParams
from pygls.lsp.server import LanguageServer
from pygls.protocol import LanguageServerProtocol, lsp_method

from orchestrator import __version__
from orchestrator.workflow_lisp.diagnostics import LispFrontendCompileError
from orchestrator.workflow_lisp.spans import SourceSpan

from .compile_driver import (
    BuildInMemory,
    LspCompileDriver,
    PreparedCompile,
    initialize_compile_driver,
    probe_disk_source,
)
from .diagnostics import (
    DiagnosticContribution,
    aggregate_diagnostic_contributions,
)
from .coordinates import CoordinateTranslationError, source_span_to_lsp_range
from .navigation import (
    NavigationCompletion,
    NavigationIndex,
    build_navigation_index,
    completion_context_rows,
    completion_for_document,
    definition_at_lsp_position,
    declaration_name,
    definition_under_cursor,
    extern_at_lsp_position,
    extern_uses,
    hover_at_lsp_position,
    references_to,
    semantic_tokens_for_document,
    symbols_for_document,
)
from .progress import (
    ProgressController,
    ProgressEffect,
    ProgressTransition,
    SettlementReason,
)
from .state import (
    AcceptedCompileSnapshot,
    LspInitializationError,
    LspStateTransition,
    canonicalize_workspace_roots,
    change_entry,
    classify_completion_recovery,
    close_entry,
    current_diagnostic_contributions,
    hover_reason,
    initialize_lsp_state,
    open_entry,
    save_observed_entry,
    transition_workspace_root_set,
)


_DOCUMENT_SYMBOL_KIND_BY_INTERNAL_KIND: dict[str, types.SymbolKind] = {
    "module": types.SymbolKind.Module,
    "procedure": types.SymbolKind.Function,
    "workflow": types.SymbolKind.Function,
    "enum": types.SymbolKind.Enum,
    "path": types.SymbolKind.Class,
    "record": types.SymbolKind.Struct,
    "union": types.SymbolKind.Enum,
    "schema": types.SymbolKind.Interface,
    "prompt": types.SymbolKind.String,
}

_COMPLETION_ITEM_KIND_BY_INTERNAL_KIND: dict[
    str,
    types.CompletionItemKind,
] = {
    "procedure": types.CompletionItemKind.Function,
    "workflow": types.CompletionItemKind.Function,
    "form": types.CompletionItemKind.Keyword,
    "prompt": types.CompletionItemKind.Text,  # a prompt is a `String` document symbol (D1); Text is the nearest kind
    "record": types.CompletionItemKind.Struct,
    "union": types.CompletionItemKind.Enum,
    "enum": types.CompletionItemKind.Enum,
    "path": types.CompletionItemKind.Class,
    "local": types.CompletionItemKind.Variable,
    "field": types.CompletionItemKind.Field,
    "member": types.CompletionItemKind.EnumMember,
    "argument": types.CompletionItemKind.Property,
    "option": types.CompletionItemKind.Keyword,
}

# Standard LSP types, so any theme colours them without editor configuration: a prompt is a
# compile-time template (`macro`); a `Prompt[T]` parameter is a `parameter`; the other names are
# `function`, `type`, `variable` and `namespace` (design, "Highlighting"). The custom modifiers `prompt`
# and `effect` let a user style prompts and effectful calls apart; clients ignore modifiers they do not
# know. Append-only: clients and tests hold the numbers.
SEMANTIC_TOKENS_LEGEND = types.SemanticTokensLegend(
    token_types=["macro", "parameter", "function", "type", "variable", "namespace", "enumMember", "property"],
    token_modifiers=["declaration", "definition", "prompt", "effect", "readonly"],
)
_SEMANTIC_TOKEN_TYPES = {name: index for index, name in enumerate(SEMANTIC_TOKENS_LEGEND.token_types)}
_SEMANTIC_MODIFIER_BITS = {name: 1 << index for index, name in enumerate(SEMANTIC_TOKENS_LEGEND.token_modifiers)}


class _Utf16Protocol(LanguageServerProtocol):
    """Every range the server sends or reads is UTF-16 (`coordinates.py`), so announce UTF-16 whatever
    the client prefers; pygls would otherwise take the client's first offer (Neovim offers UTF-8 first)."""

    @lsp_method(types.INITIALIZE)
    def lsp_initialize(self, params: types.InitializeParams):
        if params.capabilities.general is not None:
            params.capabilities.general.position_encodings = [types.PositionEncodingKind.Utf16]
        return (yield from super().lsp_initialize(params))


class _QuietContentModified(logging.Filter):
    """pygls logs every error answer with a traceback; `ContentModified` is an expected answer here."""

    def filter(self, record: logging.LogRecord) -> bool:
        return not (record.exc_info and isinstance(record.exc_info[1], JsonRpcContentModified))


class WorkflowLispLanguageServer(LanguageServer):
    """One stdio server process with one atomically initialized compile driver."""

    def __init__(
        self,
        *,
        build_in_memory: BuildInMemory | None = None,
        _defer_compiles: bool = False,
    ) -> None:
        super().__init__(
            "workflow-lisp",
            __version__,
            text_document_sync_kind=types.TextDocumentSyncKind.Full,
            protocol_cls=_Utf16Protocol,
        )
        self.driver: LspCompileDriver | None = None
        self.semantic_tokens_refresh_supported = False
        self._token_snapshots: dict[Path, object] = {}
        # One built index per open document, for its current snapshot only (`_current_navigation`).
        self._navigation_cache: dict[Path, tuple[AcceptedCompileSnapshot, NavigationIndex]] = {}
        # Each open document's last successful compile and, once built, its index: completion only answers from
        # it while the document is unsaved, compiling or failing (owner's ruling, 2026-11-30). Dropped on close.
        # index None: not built yet; False: its build failed
        self._last_good: dict[Path, tuple[AcceptedCompileSnapshot, NavigationIndex | Literal[False] | None]] = {}
        self._build_in_memory = build_in_memory
        self._defer_compiles = _defer_compiles
        self._compile_task: asyncio.Task[None] | None = None
        self._progress_create_tasks: set[asyncio.Task[None]] = set()
        self.progress_controller = ProgressController(supported=False)
        self.watcher_registration_supported = False
        self._watcher_registration_sent = False

    def initialize_runtime(self, params: types.InitializeParams) -> None:
        """Build the immutable runtime locally before exposing it to handlers."""

        try:
            state = initialize_lsp_state(
                root_uri=params.root_uri,
                workspace_folder_uris=tuple(
                    folder.uri for folder in params.workspace_folders or ()
                ),
                initialization_options=params.initialization_options,
            )
        except LspInitializationError as error:
            raise JsonRpcInvalidParams(
                message=str(error),
                data=error.data,
            ) from error
        try:
            if self._build_in_memory is None:
                driver = initialize_compile_driver(
                    state,
                    log_server_error=self.log_internal_error,
                )
            else:
                driver = initialize_compile_driver(
                    state,
                    build_in_memory=self._build_in_memory,
                    log_server_error=self.log_internal_error,
                )
        except LispFrontendCompileError as error:
            diagnostic_rows = [
                {
                    "code": diagnostic.code,
                    "path": _initialization_diagnostic_path(
                        diagnostic.span.start.path
                    ),
                }
                for diagnostic in error.diagnostics
            ]
            raise JsonRpcInvalidParams(
                message=(
                    "Workflow Lisp initialization failed "
                    f"({len(diagnostic_rows)} compiler diagnostics); see data"
                ),
                data={"diagnostics": diagnostic_rows},
            ) from error
        self.driver = driver
        window_capabilities = getattr(params.capabilities, "window", None)
        self.progress_controller = ProgressController(
            supported=(
                getattr(
                    window_capabilities,
                    "work_done_progress",
                    None,
                )
                is True
            )
        )
        watched_files = getattr(
            getattr(params.capabilities, "workspace", None),
            "did_change_watched_files",
            None,
        )
        self.watcher_registration_supported = bool(
            getattr(watched_files, "dynamic_registration", False)
        )
        semantic_tokens = getattr(
            getattr(params.capabilities, "workspace", None),
            "semantic_tokens",
            None,
        )
        self.semantic_tokens_refresh_supported = (
            getattr(semantic_tokens, "refresh_support", None) is True
        )

    def register_watcher_if_supported(self) -> None:
        """Register eager source and frozen-context watchers when supported."""

        if (
            not self.watcher_registration_supported
            or self._watcher_registration_sent
        ):
            return
        driver = self._require_driver()
        vector = driver.state.configuration_vector
        if vector is None:
            raise RuntimeError("compile driver state has no configuration vector")
        frozen_paths = tuple(
            sorted(
                {
                    path
                    for path, _revision in (
                        *vector.configuration_revisions,
                        *vector.recursively_imported_source_revisions,
                    )
                    if not (
                        path.suffix == ".orc"
                        and (
                            path == driver.state.workspace_root
                            or driver.state.workspace_root in path.parents
                        )
                    )
                },
                key=lambda path: path.as_posix(),
            )
        )
        watchers = (
            types.FileSystemWatcher(glob_pattern="**/*.orc"),
            *(
                types.FileSystemWatcher(
                    glob_pattern=types.RelativePattern(
                        base_uri=path.parent.as_uri(),
                        pattern=path.name,
                    )
                )
                for path in frozen_paths
            ),
        )
        self._watcher_registration_sent = True
        self.client_register_capability(
            types.RegistrationParams(
                registrations=(
                    types.Registration(
                        id="workflow-lisp-orc-watch-v1",
                        method=types.WORKSPACE_DID_CHANGE_WATCHED_FILES,
                        register_options=(
                            types.DidChangeWatchedFilesRegistrationOptions(
                                watchers=watchers
                            )
                        ),
                    ),
                )
            )
        )

    def open_document(self, params: types.DidOpenTextDocumentParams) -> None:
        """Adopt one opened disk-equal buffer and run its queued generation."""

        driver = self._require_driver()
        uri = params.text_document.uri
        transition = open_entry(
            driver.state,
            document_uri=uri,
            editor_text=params.text_document.text,
            disk_snapshot=probe_disk_source(_file_uri_path(uri)),
        )
        driver.apply_transition(transition)
        self._drain_and_publish(transition)

    def change_document(
        self,
        params: types.DidChangeTextDocumentParams,
    ) -> None:
        """Adopt the full in-memory overlay and publish visibility effects."""

        driver = self._require_driver()
        document = self.workspace.get_text_document(
            params.text_document.uri
        )
        transition = change_entry(
            driver.state,
            document_uri=params.text_document.uri,
            editor_text=document.source,
        )
        driver.apply_transition(transition)
        self._emit_transition_effects((transition,))

    def save_document(self, params: types.DidSaveTextDocumentParams) -> None:
        """Re-probe authoritative disk text and run any resulting generation."""

        driver = self._require_driver()
        uri = params.text_document.uri
        transition = save_observed_entry(
            driver.state,
            document_uri=uri,
            observed_snapshot=probe_disk_source(_file_uri_path(uri)),
        )
        driver.apply_transition(transition)
        self._drain_and_publish(transition)

    def observe_watched_files(
        self,
        params: types.DidChangeWatchedFilesParams,
    ) -> None:
        """Route delivered `.orc` changes through the existing disk observer."""

        driver = self._require_driver()
        vector = driver.state.configuration_vector
        if vector is None:
            raise RuntimeError("compile driver state has no configuration vector")
        frozen_paths = {
            frozen_path
            for frozen_path, _revision in (
                *vector.configuration_revisions,
                *vector.recursively_imported_source_revisions,
            )
        }
        transitions: list[LspStateTransition] = []
        for change in params.changes:
            path = _file_uri_path(change.uri)
            inside_workspace = (
                path == driver.state.workspace_root
                or driver.state.workspace_root in path.parents
            )
            if not (
                (path.suffix == ".orc" and inside_workspace)
                or path in frozen_paths
            ):
                continue
            transitions.append(driver.observe_disk_path(path))
        if self._defer_compiles:
            self._emit_transition_effects(transitions)
            self._schedule_compile_pump()
            return
        transitions.extend(driver.drain())
        self._emit_transition_effects(transitions)

    def change_workspace_folders(
        self,
        params: types.DidChangeWorkspaceFoldersParams,
    ) -> None:
        """Latch stale state when the client changes the immutable root set."""

        driver = self._require_driver()
        added = canonicalize_workspace_roots(
            root_uri=None,
            workspace_folder_uris=tuple(
                folder.uri for folder in params.event.added
            ),
        )
        removed = canonicalize_workspace_roots(
            root_uri=None,
            workspace_folder_uris=tuple(
                folder.uri for folder in params.event.removed
            ),
        )
        canonical_roots = (
            frozenset({driver.state.workspace_root}) - removed
        ) | added
        transition = transition_workspace_root_set(
            driver.state,
            canonical_roots=canonical_roots,
        )
        driver.apply_transition(transition)
        self._emit_transition_effects((transition,))

    def close_document(self, params: types.DidCloseTextDocumentParams) -> None:
        """Drop one entry and clear only diagnostic targets it formerly owned."""

        driver = self._require_driver()
        transition = close_entry(
            driver.state,
            document_uri=params.text_document.uri,
        )
        driver.apply_transition(transition)
        self._emit_transition_effects((transition,))

    def definition(
        self,
        params: types.DefinitionParams,
    ) -> types.Location | None:
        """The definition of the innermost link under the cursor, from the current compile; for an extern or
        command name, its key in the manifest file; else nothing."""

        uri = params.text_document.uri
        navigation = self._current_navigation(uri)
        if navigation is None:
            return None
        snapshot, index = navigation
        source_path = _file_uri_path(uri)
        cursor = dict(source_path=source_path, line=params.position.line, character=params.position.character,
                      accepted_text_by_path=dict(snapshot.accepted_text_by_path))
        target_span = definition_at_lsp_position(index, **cursor)
        if target_span is None:
            extern = extern_at_lsp_position(index, **cursor)
            return None if extern is None else self._manifest_key_location(*extern)
        return _location_for_span(
            target_span,
            accepted_text_by_path=dict(snapshot.accepted_text_by_path),
        )

    def hover(self, params: types.HoverParams) -> types.Hover | None:
        """Show the compiler's facts at an exact reference; without a current compile, say why."""

        uri = params.text_document.uri
        navigation = self._current_navigation(uri)
        if navigation is None:
            reason = hover_reason(self._require_driver().state, document_uri=uri)
            return types.Hover(contents=types.MarkupContent(kind=types.MarkupKind.Markdown, value=reason))
        snapshot, index = navigation
        source_path = _file_uri_path(uri)
        texts = dict(snapshot.accepted_text_by_path)
        state = self._require_driver().state
        found = hover_at_lsp_position(
            index,
            source_path=source_path,
            line=params.position.line,
            character=params.position.character,
            accepted_text_by_path=texts,
            roots=(state.builtin_stdlib_source_root, state.workspace_root),
        )
        if found is None:
            return None
        value, token = found
        try:
            token_range = _lsp_range(source_span_to_lsp_range(token, texts[source_path]))
        except CoordinateTranslationError:
            return None
        return types.Hover(
            contents=types.MarkupContent(kind=types.MarkupKind.Markdown, value=value), range=token_range
        )

    def references(self, params: types.ReferenceParams) -> list[types.Location] | None:
        """The navigation indexes read backwards: the links sharing the definition under the cursor.

        The definition is read from the requesting document's index; its links from the index of every open
        document with a current compile, without duplicates, in file and source order. An open document
        without a current compile adds nothing. An extern or command name lists every token naming it, its
        manifest key first as the declaration.
        """

        uri = params.text_document.uri
        navigation = self._current_navigation(uri)
        if navigation is None:
            return None
        snapshot, index = navigation
        texts = dict(snapshot.accepted_text_by_path)
        cursor = dict(source_path=_file_uri_path(uri), line=params.position.line,
                      character=params.position.character, accepted_text_by_path=texts)
        definition = definition_under_cursor(index, **cursor)
        if definition is None:
            extern = extern_at_lsp_position(index, **cursor)
            return None if extern is None else self._extern_references(
                navigation, extern, uri, include_declaration=params.context.include_declaration)
        uses: dict[tuple[str, int, int], types.Location | None] = {}
        for other_snapshot, other_index in (navigation, *self._open_navigations(exclude=_file_uri_path(uri))):
            other_texts = dict(other_snapshot.accepted_text_by_path)
            for span in references_to(other_index, definition):
                uses.setdefault(_span_order(span), _location_for_span(span, accepted_text_by_path=other_texts))
        locations = [uses[key] for key in sorted(uses)]
        if params.context.include_declaration:
            locations.insert(0, _location_for_span(declaration_name(index, definition), accepted_text_by_path=texts))
        return None if None in locations else locations

    def _extern_references(
        self,
        navigation: tuple[AcceptedCompileSnapshot, NavigationIndex],
        extern: tuple[str, str],
        uri: str,
        *,
        include_declaration: bool,
    ) -> list[types.Location] | None:
        """Every token naming one extern or command in the open documents' indexes, in file and source order;
        with the declaration, its manifest key first when the manifest has it. `None`, as for other names,
        when a token cannot be placed in its accepted text."""

        uses: dict[tuple[str, int, int], types.Location | None] = {}
        for snapshot, index in (navigation, *self._open_navigations(exclude=_file_uri_path(uri))):
            texts = dict(snapshot.accepted_text_by_path)
            for span in extern_uses(index, *extern):
                uses.setdefault(_span_order(span), _location_for_span(span, accepted_text_by_path=texts))
        locations = [uses[key] for key in sorted(uses)]
        if None in locations:
            return None
        key = self._manifest_key_location(*extern) if include_declaration else None
        return locations if key is None else [key, *locations]

    def _manifest_key_location(self, kind: str, name: str) -> types.Location | None:
        """The key `name` of the manifest of `kind` the server was initialized with, read now."""

        paths = self._require_driver().state.options.configuration
        path = {"provider": paths.provider_externs_path, "prompt": paths.prompt_externs_path,
                "command": paths.command_boundaries_path}[kind]
        return None if path is None else _json_key_location(path, name)

    def _open_navigations(self, *, exclude: Path) -> list[tuple[AcceptedCompileSnapshot, NavigationIndex]]:
        """The current navigation of every other open document, each through `_current_navigation`."""

        paths = [entry.path for entry in self._require_driver().state.entries if entry.path != exclude]
        found = (self._current_navigation(path.as_uri()) for path in paths)
        return [navigation for navigation in found if navigation is not None]

    def document_symbols(
        self,
        params: types.DocumentSymbolParams,
    ) -> tuple[types.DocumentSymbol, ...] | None:
        """Return compiler-proven authored definitions with exact ranges."""

        uri = params.text_document.uri
        navigation = self._current_navigation(uri)
        if navigation is None:
            return None
        snapshot, index = navigation
        source_path = _file_uri_path(uri)
        accepted_text = dict(snapshot.accepted_text_by_path).get(source_path)
        if accepted_text is None:
            return None
        result: list[types.DocumentSymbol] = []
        for symbol in symbols_for_document(index, source_path=source_path):
            symbol_kind = _DOCUMENT_SYMBOL_KIND_BY_INTERNAL_KIND.get(
                symbol.kind
            )
            if symbol_kind is None:
                return None
            try:
                definition_range = _lsp_range(
                    source_span_to_lsp_range(
                        symbol.definition_span,
                        accepted_text,
                    )
                )
                selection_range = _lsp_range(
                    source_span_to_lsp_range(
                        symbol.selection_span,
                        accepted_text,
                    )
                )
            except CoordinateTranslationError:
                return None
            result.append(
                types.DocumentSymbol(
                    name=symbol.name,
                    kind=symbol_kind,
                    range=definition_range,
                    selection_range=selection_range,
                )
            )
        return tuple(result)

    def semantic_tokens(
        self,
        params: types.SemanticTokensParams,
    ) -> types.SemanticTokens:
        """Encode the coloured names, prompts included, of a current snapshot.

        Without one (unsaved edits, a compile in flight or failed, never compiled) the answer is
        `ContentModified`: clients keep the marks they have (VS Code clears them on `null`, Neovim on
        empty data), and the refresh after the next compile replaces them. No stale token is sent.
        """

        uri = params.text_document.uri
        navigation = self._current_navigation(uri)
        if navigation is None:
            raise JsonRpcContentModified("no current compile for this document")
        snapshot, index = navigation
        source_path = _file_uri_path(uri)
        accepted_text = dict(snapshot.accepted_text_by_path).get(source_path)
        if accepted_text is None:
            raise JsonRpcContentModified("no current compile for this document")
        data: list[int] = []
        previous_line = previous_character = 0
        for token in semantic_tokens_for_document(index, source_path=source_path):
            try:
                token_range = source_span_to_lsp_range(token.span, accepted_text)
            except CoordinateTranslationError as error:
                self.log_internal_error(error)
                raise JsonRpcContentModified("semantic token outside the compiled text") from error
            start, end = token_range["start"], token_range["end"]
            line, character = start["line"], start["character"]
            data.extend((
                line - previous_line,
                character - previous_character if line == previous_line else character,
                end["character"] - character,
                _SEMANTIC_TOKEN_TYPES[token.token_type],
                sum(_SEMANTIC_MODIFIER_BITS[modifier] for modifier in token.modifiers),
            ))
            previous_line, previous_character = line, character
        return types.SemanticTokens(data=data)

    def refresh_semantic_tokens_if_newly_current(self) -> None:
        """Ask the client to request tokens again after a compile made a document current.

        A request that arrived earlier got `ContentModified`, and a client asks again only on an
        edit or a refresh.
        """

        current = {
            entry.path: entry.navigation_snapshot
            for entry in self._require_driver().state.entries
            if entry.navigation_snapshot is not None
        }
        gained = any(
            self._token_snapshots.get(path) is not snapshot
            for path, snapshot in current.items()
        )
        self._token_snapshots = current
        if gained and self.semantic_tokens_refresh_supported:
            self.workspace_semantic_tokens_refresh(None)

    def completion(
        self,
        params: types.CompletionParams,
    ) -> types.CompletionList:
        """Names of the current compile; while the document is unsaved, compiling or failing, those of its last
        good compile, or the form heads without one; nothing for a stale configuration or a closed document.
        Rows that fit at the cursor come first."""

        uri = params.text_document.uri
        driver = self._require_driver()
        transitions: list[LspStateTransition] = []
        snapshot = driver.snapshot_if_current(
            uri,
            transition_sink=transitions.append,
        )
        self._emit_transition_effects(transitions)
        if snapshot is None and not transitions:
            return _completion_list((), is_incomplete=False)
        source_path = _file_uri_path(uri)
        recovery_selection = None if snapshot is not None else classify_completion_recovery(
            driver.state,
            entry_path=source_path,
        )
        # Read before the compile advances: the last good compile as of this request; nothing built for `empty`.
        index = None if recovery_selection not in (None, "static-incomplete") else self._completion_index(source_path)
        if snapshot is None:
            self._advance_compiles()
            if recovery_selection != "static-incomplete":
                return _completion_list((), is_incomplete=False)
        if index is None:
            rows = () if snapshot is not None else driver.frozen_form_completions
            return _completion_list(rows, is_incomplete=snapshot is None)
        entry = next(entry for entry in driver.state.entries if entry.path == source_path)
        context = completion_context_rows(
            index, source_path=source_path, text=entry.editor_text or "",
            line=params.position.line, character=params.position.character)
        return _completion_list(
            completion_for_document(index, source_path=source_path), context=context, is_incomplete=snapshot is None)

    def _advance_compiles(self) -> None:
        """Let pending compiles run: schedule the pump on the real transport, else drain now."""

        if self._defer_compiles:
            self._schedule_compile_pump()
        else:
            self._emit_transition_effects(self._require_driver().drain())

    def _completion_index(self, path: Path) -> NavigationIndex | None:
        """The index of the document's last good compile, built once per snapshot and shared with the strict
        requests while that snapshot is current. A failed build is remembered (`False`) and not retried."""

        found = self._last_good.get(path)
        if found is None:
            return None
        snapshot, index = found
        cached = self._navigation_cache.get(path)
        if index is None and cached is not None and cached[0] is snapshot:
            index = cached[1]
        if index is None:
            try:
                index = build_navigation_index(
                    getattr(snapshot.build_value, "compile_result", None),
                    frozen_form_completions=self._require_driver().frozen_form_completions,
                )
            except (TypeError, ValueError) as error:
                self.log_internal_error(error)
                index = False
        self._last_good[path] = (snapshot, index)
        return index or None

    def _remember_last_good(self) -> None:
        """Keep each open document's newest successful compile; forget documents no longer open."""

        entries = self._require_driver().state.entries
        kept = {path: found for path, found in self._last_good.items() if any(entry.path == path for entry in entries)}
        for entry in entries:
            snapshot = entry.navigation_snapshot
            if snapshot is not None and kept.get(entry.path, (None, None))[0] is not snapshot:
                kept[entry.path] = (snapshot, None)
        self._last_good = kept

    def log_internal_error(self, error: Exception) -> None:
        """Report an internal failure without creating a language diagnostic."""

        self.window_log_message(
            types.LogMessageParams(
                type=types.MessageType.Error,
                message=f"{type(error).__name__}: {error}",
            )
        )

    def cancel_progress_presentation(
        self,
        params: types.WorkDoneProgressCancelParams,
    ) -> None:
        """Honor client cancellation as presentation-only suppression."""

        self._apply_progress_transition(
            self.progress_controller.cancel_presentation(str(params.token))
        )

    def _require_driver(self) -> LspCompileDriver:
        driver = self.driver
        if driver is None:
            raise RuntimeError("language server is not initialized")
        return driver

    def _schedule_compile_pump(self) -> None:
        """Ensure the real transport has one event-loop-owned compile pump."""

        if not self._defer_compiles:
            return
        self._reconcile_progress()
        task = self._compile_task
        if task is not None and not task.done():
            return
        self._compile_task = asyncio.create_task(self._run_compile_pump())

    async def _run_compile_pump(self) -> None:
        """Run blocking compiles off-loop while retaining state ownership."""

        driver = self._require_driver()
        try:
            while True:
                prepared = driver.begin_next()
                if prepared is None:
                    return
                if not isinstance(prepared, PreparedCompile):
                    self._emit_transition_effects((prepared,))
                    continue
                completion = await asyncio.to_thread(
                    driver.execute_prepared,
                    prepared,
                )
                transition = driver.finish_prepared(completion)
                self._emit_transition_effects((transition,))
        except asyncio.CancelledError:
            self._settle_progress("pump_task_cancellation")
            raise
        except Exception as error:
            self._settle_progress("pump_exception")
            self._log_internal_error_best_effort(error)
        finally:
            self._compile_task = None
            if driver.queued_generations:
                self._schedule_compile_pump()

    def _current_navigation(
        self,
        document_uri: str,
    ) -> tuple[AcceptedCompileSnapshot, NavigationIndex] | None:
        """Recheck through the sole driver authority and retain all effects."""

        driver = self._require_driver()
        transitions: list[LspStateTransition] = []
        snapshot = driver.snapshot_if_current(
            document_uri,
            transition_sink=transitions.append,
        )
        self._emit_transition_effects(transitions)
        current = {entry.path: entry.navigation_snapshot for entry in driver.state.entries}
        self._navigation_cache = {  # drop closed documents and replaced snapshots
            path: cached for path, cached in self._navigation_cache.items() if current.get(path) is cached[0]}
        if snapshot is None:
            self._advance_compiles()
            return None
        path = _file_uri_path(document_uri)
        cached = self._navigation_cache.get(path)
        if cached is not None and cached[0] is snapshot:
            return cached
        remembered = self._last_good.get(path)  # completion built this very snapshot's index already
        if remembered is not None and remembered[0] is snapshot and remembered[1]:
            self._navigation_cache[path] = remembered
            return remembered
        compile_result = getattr(snapshot.build_value, "compile_result", None)
        try:
            index = build_navigation_index(
                compile_result,
                frozen_form_completions=driver.frozen_form_completions,
            )
        except (TypeError, ValueError) as error:
            self.log_internal_error(error)
            return None
        self._navigation_cache[path] = (snapshot, index)
        return snapshot, index

    def _drain_and_publish(
        self,
        initial_transition: LspStateTransition,
    ) -> None:
        driver = self._require_driver()
        if self._defer_compiles:
            self._emit_transition_effects((initial_transition,))
            self._schedule_compile_pump()
            return
        self._emit_transition_effects(
            (initial_transition, *driver.drain())
        )

    def _emit_transition_effects(
        self,
        transitions: Iterable[LspStateTransition],
    ) -> None:
        driver = self._require_driver()
        retained_transitions = tuple(transitions)
        republish_uris = tuple(
            sorted(
                {
                    uri
                    for transition in retained_transitions
                    for uri in transition.effects.republish_uris
                }
            )
        )
        if republish_uris:
            try:
                aggregated = aggregate_diagnostic_contributions(
                    current_diagnostic_contributions(driver.state)
                )
                publications = tuple(
                    types.PublishDiagnosticsParams(
                        uri=uri,
                        diagnostics=tuple(
                            _lsp_diagnostic(contribution)
                            for contribution in aggregated.get(uri, ())
                        ),
                    )
                    for uri in republish_uris
                )
            except Exception as error:
                self.log_internal_error(error)
            else:
                for publication in publications:
                    self.text_document_publish_diagnostics(publication)
        self._reconcile_progress()
        self.refresh_semantic_tokens_if_newly_current()
        self._remember_last_good()
        if not any(
            transition.effects.restart_notice_required
            for transition in retained_transitions
        ):
            return
        message = (
            "Workflow Lisp initialization context changed; restart the "
            "language server to reinitialize its immutable workspace."
        )
        self.window_show_message(
            types.ShowMessageParams(
                type=types.MessageType.Warning,
                message=message,
            )
        )
        self.window_log_message(
            types.LogMessageParams(
                type=types.MessageType.Warning,
                message=message,
            )
        )

    def _logical_compile_busy(self) -> bool:
        """Project only open, clean, current pending generations as busy."""

        state = self._require_driver().state
        return (
            not state.configuration_stale
            and any(
                entry.editor_text is not None
                and entry.buffer_status == "clean"
                and entry.compile_status == "pending"
                and entry.pending_generation == entry.generation
                for entry in state.entries
            )
        )

    def _reconcile_progress(self) -> None:
        """Reconcile transport presentation after adopted driver state."""

        if not self._defer_compiles:
            return
        self._apply_progress_transition(
            self.progress_controller.observe_busy(
                self._logical_compile_busy()
            )
        )

    def _settle_progress(self, reason: SettlementReason) -> None:
        """Settle local presentation after a pump-level terminal path."""

        self._apply_progress_transition(
            self.progress_controller.settle(reason)
        )

    def _apply_progress_transition(
        self,
        transition: ProgressTransition,
    ) -> None:
        """Adopt pure progress state before interpreting ordered effects."""

        self.progress_controller = transition.controller
        for effect in transition.effects:
            self._interpret_progress_effect(effect)

    def _interpret_progress_effect(self, effect: ProgressEffect) -> None:
        """Interpret one transport-only progress instruction."""

        if effect.kind == "create":
            task = asyncio.create_task(
                self._create_progress_token(
                    token=effect.token,
                    interval=effect.interval,
                )
            )
            self._progress_create_tasks.add(task)
            task.add_done_callback(
                lambda completed,
                token=effect.token,
                interval=effect.interval: self._finish_progress_create_task(
                    completed,
                    token=token,
                    interval=interval,
                )
            )
            return
        if effect.kind == "begin":
            try:
                self.work_done_progress.begin(
                    effect.token,
                    types.WorkDoneProgressBegin(
                        title="Workflow Lisp compile",
                        cancellable=False,
                    ),
                )
            except Exception as error:
                self._apply_progress_transition(
                    self.progress_controller.begin_failed(
                        token=effect.token,
                        interval=effect.interval,
                        error=error,
                    )
                )
            return
        if effect.kind == "end":
            try:
                self.work_done_progress.end(
                    effect.token,
                    types.WorkDoneProgressEnd(),
                )
            except Exception as error:
                self._log_internal_error_best_effort(error)
            return
        if effect.kind == "retire":
            self._retire_progress_token(effect.token)
            return
        if effect.kind == "log_transport_error":
            error = effect.error
            if error is None:
                error = RuntimeError("progress transport failed")
            self._log_internal_error_best_effort(error)
            return
        raise RuntimeError(f"unknown progress effect: {effect.kind}")

    def _finish_progress_create_task(
        self,
        task: asyncio.Task[None],
        *,
        token: str,
        interval: int,
    ) -> None:
        """Consume one create task result and settle any stale Creating state."""

        self._progress_create_tasks.discard(task)
        try:
            task.result()
        except asyncio.CancelledError:
            error: Exception | None = None
        except Exception as task_error:
            error = task_error
        else:
            return
        transition = self.progress_controller.create_task_settled(
            token=token,
            interval=interval,
            error=error,
        )
        try:
            self._apply_progress_transition(transition)
        except Exception as settlement_error:
            self.progress_controller = transition.controller
            self._retire_progress_token(token)
            if error is not None:
                self._log_internal_error_best_effort(error)
            self._log_internal_error_best_effort(settlement_error)

    def _log_internal_error_best_effort(self, error: Exception) -> None:
        """Keep internal logging outside progress and compile authority."""

        try:
            self.log_internal_error(error)
        except Exception:
            return

    async def _create_progress_token(
        self,
        *,
        token: str,
        interval: int,
    ) -> None:
        """Await token acknowledgment off the compile critical path."""

        try:
            await self.work_done_progress.create_async(token)
        except Exception as error:
            transition = self.progress_controller.create_failed(
                token=token,
                interval=interval,
                error=error,
            )
        else:
            transition = self.progress_controller.create_succeeded(
                token=token,
                interval=interval,
            )
        self._apply_progress_transition(transition)

    def _retire_progress_token(self, token: str) -> None:
        """Retire one acknowledged pygls token through the reviewed adapter."""

        self.work_done_progress.tokens.pop(token, None)


def _initialization_diagnostic_path(raw_path: str) -> str:
    """Prefer one canonical diagnostic path and retain unresolvable text."""

    try:
        return Path(raw_path).resolve(strict=False).as_posix()
    except (OSError, RuntimeError, ValueError):
        return raw_path


def create_server(
    *,
    build_in_memory: BuildInMemory | None = None,
) -> WorkflowLispLanguageServer:
    """Create one server and bind its initialization contract."""

    server = WorkflowLispLanguageServer(
        build_in_memory=build_in_memory,
        _defer_compiles=True,
    )
    logging.getLogger("pygls.protocol.json_rpc").addFilter(_QuietContentModified())

    @server.feature(types.INITIALIZE)
    def initialize(params: types.InitializeParams) -> None:
        server.initialize_runtime(params)

    @server.feature(types.INITIALIZED)
    def initialized(_params: types.InitializedParams) -> None:
        server.register_watcher_if_supported()

    @server.feature(types.TEXT_DOCUMENT_DID_OPEN)
    def did_open(params: types.DidOpenTextDocumentParams) -> None:
        server.open_document(params)

    @server.feature(types.TEXT_DOCUMENT_DID_CHANGE)
    def did_change(params: types.DidChangeTextDocumentParams) -> None:
        server.change_document(params)

    @server.feature(types.TEXT_DOCUMENT_DID_SAVE)
    def did_save(params: types.DidSaveTextDocumentParams) -> None:
        server.save_document(params)

    @server.feature(types.TEXT_DOCUMENT_DID_CLOSE)
    def did_close(params: types.DidCloseTextDocumentParams) -> None:
        server.close_document(params)

    @server.feature(types.WORKSPACE_DID_CHANGE_WATCHED_FILES)
    def did_change_watched_files(
        params: types.DidChangeWatchedFilesParams,
    ) -> None:
        server.observe_watched_files(params)

    @server.feature(types.WORKSPACE_DID_CHANGE_WORKSPACE_FOLDERS)
    def did_change_workspace_folders(
        params: types.DidChangeWorkspaceFoldersParams,
    ) -> None:
        server.change_workspace_folders(params)

    @server.feature(types.WINDOW_WORK_DONE_PROGRESS_CANCEL)
    def work_done_progress_cancel(
        params: types.WorkDoneProgressCancelParams,
    ) -> None:
        server.cancel_progress_presentation(params)

    @server.feature(types.TEXT_DOCUMENT_DEFINITION)
    def definition(params: types.DefinitionParams) -> types.Location | None:
        return server.definition(params)

    @server.feature(types.TEXT_DOCUMENT_HOVER)
    def hover(params: types.HoverParams) -> types.Hover | None:
        return server.hover(params)

    @server.feature(types.TEXT_DOCUMENT_REFERENCES)
    def references(params: types.ReferenceParams) -> list[types.Location]:
        # An empty list, never null: Neovim builds that pass a null answer to `locations_to_items` raise on it.
        return server.references(params) or []

    @server.feature(types.TEXT_DOCUMENT_DOCUMENT_SYMBOL)
    def document_symbol(
        params: types.DocumentSymbolParams,
    ) -> tuple[types.DocumentSymbol, ...] | None:
        return server.document_symbols(params)

    @server.feature(types.TEXT_DOCUMENT_COMPLETION, types.CompletionOptions(trigger_characters=[".", ":", "("]))
    def completion(params: types.CompletionParams) -> types.CompletionList:
        return server.completion(params)

    @server.feature(types.TEXT_DOCUMENT_SEMANTIC_TOKENS_FULL, SEMANTIC_TOKENS_LEGEND)
    def semantic_tokens_full(params: types.SemanticTokensParams) -> types.SemanticTokens:
        return server.semantic_tokens(params)

    return server


def _span_order(span: SourceSpan) -> tuple[str, int, int]:
    """A span's place in file and source order: canonical path, start and end offsets."""

    return Path(span.start.path).resolve(strict=False).as_posix(), span.start.offset, span.end.offset


def _file_uri_path(uri: str) -> Path:
    canonical_paths = canonicalize_workspace_roots(
        root_uri=uri,
        workspace_folder_uris=(),
    )
    return next(iter(canonical_paths))


def _completion_list(
    rows: Iterable[NavigationCompletion],
    *,
    is_incomplete: bool,
    context: tuple[NavigationCompletion, ...] = (),
) -> types.CompletionList:
    """The context rows first, their sort text led by a space, then the document's rows."""

    return types.CompletionList(
        is_incomplete=is_incomplete,
        items=tuple(
            types.CompletionItem(
                label=item.label,
                kind=_COMPLETION_ITEM_KIND_BY_INTERNAL_KIND[item.kind],
                detail=item.detail,
                sort_text=f"{lead}{item.label}",
            )
            for lead, group in ((" ", context), ("", rows))
            for item in group
        ),
    )


def _lsp_diagnostic(
    contribution: DiagnosticContribution,
) -> types.Diagnostic:
    notes = contribution.data["notes"]
    if not isinstance(notes, tuple) or not all(
        isinstance(note, str) for note in notes
    ):
        raise TypeError("diagnostic notes must be an ordered tuple of strings")
    visible_message = contribution.message + "".join(
        f"\n\nNote: {note}" for note in notes
    )
    return types.Diagnostic(
        range=_lsp_range(contribution.range),
        message=visible_message,
        severity=types.DiagnosticSeverity(contribution.severity),
        code=contribution.code,
        source=contribution.source,
        related_information=tuple(
            types.DiagnosticRelatedInformation(
                location=types.Location(
                    uri=item["location"]["uri"],
                    range=_lsp_range(item["location"]["range"]),
                ),
                message=(
                    f"{item['frame_role']} {item['location_role']}: "
                    f"{item['name']}"
                    + (
                        f" [{item['expansion_id']}]"
                        if item["expansion_id"] is not None
                        else ""
                    )
                ),
            )
            for item in contribution.related_information
        ),
        data=_plain_value(contribution.data),
    )


def _lsp_range(value: Mapping[str, object]) -> types.Range:
    start = value["start"]
    end = value["end"]
    if not isinstance(start, Mapping) or not isinstance(end, Mapping):
        raise TypeError("diagnostic range endpoints must be mappings")
    return types.Range(
        start=types.Position(
            line=int(start["line"]),
            character=int(start["character"]),
        ),
        end=types.Position(
            line=int(end["line"]),
            character=int(end["character"]),
        ),
    )


def _location_for_span(
    span: object,
    *,
    accepted_text_by_path: Mapping[Path, str],
) -> types.Location | None:
    try:
        path = Path(span.start.path).resolve(strict=False)
        accepted_text = accepted_text_by_path.get(path)
        if accepted_text is None:
            return None
        return types.Location(
            uri=path.as_uri(),
            range=_lsp_range(source_span_to_lsp_range(span, accepted_text)),
        )
    except (AttributeError, CoordinateTranslationError, TypeError, ValueError):
        return None


def _json_key_location(path: Path, name: str) -> types.Location | None:
    """The range of `"name"` as a key of the top-level object of a JSON file; `None` when the file cannot be
    read or parsed, or has no such key."""

    try:
        text = path.read_text(encoding="utf-8")
        keys = json.loads(text)
    except (OSError, ValueError):
        return None
    found = _top_level_key(text, name) if isinstance(keys, dict) and name in keys else None
    if found is None:
        return None
    return types.Location(uri=path.as_uri(), range=types.Range(start=_text_position(text, found[0]),
                                                               end=_text_position(text, found[1])))


_JSON_STRING = re.compile(r'"(?:[^"\\]|\\.)*"')
_KEY_COLON = re.compile(r"\s*:")


def _top_level_key(text: str, name: str) -> tuple[int, int] | None:
    """The offsets of the string token, at depth 1 of a parsed JSON text and followed by `:`, that decodes to
    `name`: a key of the top-level object, never one nested in a value, and its last spelling when it is
    written twice. Strings are skipped whole, so a bracket inside one does not count."""

    depth, index, found = 0, 0, None
    while index < len(text):
        token = _JSON_STRING.match(text, index) if text[index] == '"' else None
        if token is None:
            depth += (text[index] in "{[") - (text[index] in "}]")
            index += 1
            continue
        if depth == 1 and _KEY_COLON.match(text, token.end()) and json.loads(token.group()) == name:
            found = token.start(), token.end()  # a key written twice: the last, as a JSON reader keeps it
        index = token.end()
    return found


def _text_position(text: str, offset: int) -> types.Position:
    """The LSP position of a code-point offset: its line and the UTF-16 length of the line before it."""

    line_start = text.rfind("\n", 0, offset) + 1
    return types.Position(line=text.count("\n", 0, offset),
                          character=len(text[line_start:offset].encode("utf-16-le")) // 2)


def _plain_value(value: object) -> object:
    if isinstance(value, Mapping):
        return {key: _plain_value(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_plain_value(item) for item in value]
    return value


__all__ = [
    "WorkflowLispLanguageServer",
    "create_server",
]
