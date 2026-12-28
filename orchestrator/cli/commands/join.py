"""Terminal inspection and exact, writer-mediated actions on a checked run."""

from argparse import Namespace
from contextlib import contextmanager, nullcontext, suppress
from dataclasses import replace
from datetime import datetime, timezone
import errno
import html
import json
import os
from pathlib import Path
import select
import shlex
import signal
import subprocess
import sys
import tempfile
import termios
from threading import Event
from uuid import uuid4

from orchestrator._common.console import silence_if_dead, write_stderr_line
from orchestrator.contracts.closed_program.node_walk import _ast_nodes
from orchestrator.contracts.closed_program.sites import SEPARATOR
from orchestrator.providers.observation import terminal_safe_line, terminal_safe_text
from orchestrator.workflow.evaluated.live_control import Control, edit_client, operator_fingerprint, submit
from orchestrator.workflow.evaluated.live_protocol import MAX_BYTES, checked_reply, text
from orchestrator.workflow.evaluated.live_sessions import (
    SelectionError, _exchange_for, _inspection, _redact_display, _select, checked_fork, native_actions, recent_activity,
)
from . import live_edit
from .human_input import _run_root


INSPECTION_HELP = "list | select N or KEY | refresh | activity | exchange | help | quit"
HELP = INSPECTION_HELP + """
steer TEXT | answer N CHOICE... | converse TEXT
expressions lists private selections for an authorized editable run.
edit prepares a private draft. propose requests a dispatch hold.
confirm TOKEN accepts the writer's preview. cancel releases the proposal.
Choose one numbered option per question, or =text for free text. Quote spaces.
Ctrl-C or Ctrl-D detaches. Native viewing and direct typing are unavailable.
fork opens a separate, confirmed Pi conversation when the checked head is available."""
_INTERVAL = .4


class _TerminalDetached(Exception):
    pass


def _display(value):
    return json.dumps(value, ensure_ascii=False) if value is not None else "[omitted]"


def _answer(questions, choices):
    if len(questions) != len(choices):
        raise ValueError("supply one choice per question")
    answers = []
    for question, choice in zip(questions, choices, strict=True):
        if choice.startswith("=") and question["free_text"]:
            value = choice[1:]
        elif choice.isascii() and choice.isdecimal() and 1 <= int(choice) <= len(question["options"]):
            value = question["options"][int(choice) - 1]
        else:
            raise ValueError("invalid choice")
        if value is None or question["id"] is None:
            raise ValueError("omitted question or choice")
        answers.append(dict(id=question["id"], value=value))
    payload = dict(variant="Answer", answers=answers)
    if not checked_reply(questions, payload):
        raise ValueError("invalid answer")
    return payload


def _question_lines(row, number):
    try:
        deadline = datetime.fromtimestamp(row["deadline"], timezone.utc).isoformat()
    except (OverflowError, OSError, ValueError):
        deadline = str(row["deadline"])
    lines = [f"Request {number} · {row['delivery']} · deadline {deadline} · generation {row['generation']}",
             f"Responder {row['responder'] or 'operator'}"]
    for question in row["questions"]:
        lines.append(f"{_display(question['id'])} {question['prompt']}")
        lines.extend(f"  {n} {_display(option)}" for n, option in enumerate(question["options"], 1))
        if question["free_text"]:
            lines.append("  =text")
    lines.append(f"answer {number} CHOICE..." if "answer" in row["actions"] else row["write_exclusion"])
    return lines


def _summary(node):
    label = node.identity or node.label
    attempt = f" · attempt {node.attempt}" if node.attempt is not None else ""
    return f"{node.kind} {label}{attempt} · {node.status} · {node.key}"


def _details(node):
    lines = [_summary(node)]
    if node.origin:
        lines.append(f"Source {node.origin.file}:{node.origin.line}:{node.origin.column}")
    if node.agent:
        lines.append(f"Agent {node.agent}")
    if node.predecessor_known:
        lines.append(f"Predecessor {node.predecessor or 'none'}")
    if node.request_deadline and node.effect_class == "request_input":
        lines.append(f"Host input {node.request_id} · deadline {node.request_deadline} · use orchestrator input")
    if node.failure_code:
        lines.append(f"Failure {node.failure_code}")
    if node.exchange_digest:
        lines.append("exchange · recorded attempt")
    if node.result_digest:
        lines.append(f"Result {node.result_digest}")
    if node.uses:
        lines.extend(f"Use {key}" for key in node.uses)
    return lines


def _exchange_lines(files, node):
    evidence = _exchange_for(files, node)
    return [f"Exchange {evidence.status} · omissions {', '.join(evidence.omissions) or 'none'}",
            "Sensitive provider output", html.unescape(evidence.text or "")]


class Navigator:
    """A local number names one stable key for the entire attachment."""

    def __init__(self, run, workspace, selection, fd, *, lead=None):
        self.run, self.workspace, self.focus = run, workspace, selection
        self.lead = lead
        self.fd = fd
        self.displayed_focus = None
        self.numbers = {}
        self.requests = {}
        self.conversation = None
        self.view = None
        self.last = None
        self.expressions = False
        self.owner = None
        self.preview = None
        self.proposal = None
        self.proposal_display = None
        self.confirmation = None

    def refresh(self, *, force=False, exchange=False):
        prior = self.view.frontier if self.view is not None else None
        operator = self.conversation[1:] if self.conversation and self.focus == self.conversation[0] else None
        with _inspection(self.run, self.workspace, controls=True, operator=operator,
                         edits=self.expressions) as (capture, view):
            owner = None
            if self.expressions:
                view, owner = self._expressions(capture, view)
            rendered = self._render(capture.files, view, exchange)
        if not force and select.select([self.fd], [], [], 0)[0]:
            return False
        edit_changed = self._poll_proposal()
        if force or rendered != self.last or self.focus != self.displayed_focus or owner != self.owner:
            _print(f"{self.run.name} · {view.status} · frontier {view.frontier}\n{rendered}")
        elif prior != view.frontier:
            _print(f"{view.status} · frontier {view.frontier}")
        else:
            return edit_changed
        # Output itself can block. A draft queued before the display finished
        # must not inherit its authority. The first view can still serve reads.
        if select.select([self.fd], [], [], 0)[0]:
            if self.view is None:
                self.view = view
            return True
        self.view = view
        self.owner = owner
        self.displayed_focus = self.focus
        self.last = rendered
        return True

    def _switch_index(self, expressions):
        # A queued line may defer the next display. It must never select from the other index.
        if self.expressions != expressions:
            self.view = self.displayed_focus = self.owner = self.last = None
        self.expressions = expressions
        self.focus = self.lead = self.preview = None

    def _expressions(self, capture, view):
        private = tuple(node for node in view.nodes if "edit" in node.actions)
        owner = live_edit.generation(capture, self.workspace) if private else None
        if (owner and (not self.owner or owner == self.owner)
                and (self.focus is None or any(n.key == self.focus for n in private))):
            return replace(view, nodes=private), owner
        self._switch_index(False)
        _print("Inspection only" if view.retired else
               "Inspection only · offline edits on ordinary runs use resume --accept-changes")
        return replace(view, nodes=tuple(n for n in view.nodes if n.edit_origin is None)), None

    def _render(self, files, view, exchange):
        if self.lead is not None:
            self._follow(view)
        node = self._refresh_focus(view)
        lines = self._index(view) if node is None else self._focused(files, node, view, exchange)
        return "\n".join(lines)

    def _refresh_focus(self, view):
        if self.focus is None:
            return None
        try:
            return _select(view, self.focus, "inspect")
        except SelectionError as exc:
            if exc.code != "selection_absent" or self.view is None:
                raise
        # A lead can change keys at a revision switch and again when it closes.
        # Revoke the old display even if queued input delays the new index.
        self._switch_index(self.expressions)
        self.view = self.displayed_focus = self.owner = self.last = self.conversation = None
        return None

    def _follow(self, view):
        lead = next((n for n in view.nodes if n.kind == "lead" and n.identity == self.lead), None)
        if lead is None or lead.agent_key is None:
            return
        # A responder or operator can also make a lead busy. Only program
        # turns run in the scope body, outside these service sites.
        prefix = f"{lead.identity}{SEPARATOR}body{SEPARATOR}"
        if any(n.effect_class == "agent_turn" and n.identity.startswith(prefix) and n.agent_key == lead.agent_key
               for n in view.nodes):
            self.focus = lead.key
            self.lead = None

    def _index(self, view):
        lines = []
        for node in view.nodes:
            if node.kind == "source" and not node.sites and not self.expressions:
                continue
            number = self.numbers.setdefault(node.key, len(self.numbers) + 1)
            lines.append(f"{number} {_summary(node)}")
            if self.expressions:
                lines.append(node.selected_bytes.decode())
        return lines or ["Waiting for the first occurrence."]

    def _focused(self, files, node, view, exchange):
        live = view.controls
        lines = _details(node)
        if node.edit_origin is not None:
            return [*lines, *live_edit.edited_lines(node), "Edit expression · edit"]
        if exchange:
            lines.extend(_exchange_lines(files, node))
        elif activity := recent_activity(files, node):
            lines.extend(["Sensitive provider output · last 8192 bytes", activity])
        elif node.status in {"running", "settling"} and node.kind == "attempt":
            lines.append("Activity unavailable")
        if node.kind == "attempt" and node.effect_class in {"provider", "agent_turn"}:
            lines.append("Native view and direct input unavailable")
            lines.append("fork · separate Pi conversation" if "fork" in native_actions(node)
                         else "Fork unavailable · no verified, tool-free Pi head")
        if not live:
            return [*lines, node.write_exclusion]
        if node.kind == "lead":
            if "operator" in live:
                lines.extend(self._conversation_lines(files, node, view))
            lines.append("converse TEXT" if "converse" in node.actions else node.write_exclusion)
        else:
            lines.extend(self._turn_lines(node, live))
        if live["generation"] is None:
            lines.append(live["recovery"])
        return lines

    def _conversation_lines(self, files, lead, view):
        outcome = view.controls["operator"]
        if outcome.get("scope") != lead.identity:
            return [f"Conversation {self.conversation[1]} · {outcome['status']}"]
        turn = _select(view, outcome["selection"], "inspect")
        lines = [f"Operator turn {turn.key} · {turn.status}"]
        if turn.failure_code:
            lines.append(f"Failure {turn.failure_code}")
        if turn.outcome == "completed":
            lines.extend(_exchange_lines(files, turn))
        return lines

    def _turn_lines(self, node, live):
        turn = next((t for t in live["turns"] if t["selection"] == node.key), None)
        if turn is None:
            return [node.write_exclusion]
        lines = [f"Route {' → '.join(turn['route']) or 'operator'}",
                 "steer TEXT" if "steer" in node.actions else node.write_exclusion]
        for row in live["requests"]:
            if row["target"] == turn["key"]:
                number = self.requests.setdefault(row["key"], len(self.requests) + 1)
                lines.extend(_question_lines(row, number))
        for row in live["deliveries"]:
            if row["target"] == turn["key"]:
                lines.append(f"{row['action']} · {row['disposition']}")
        return lines

    def _select(self, token):
        if self.view is None:
            raise SelectionError("selection_absent", "the index changed")
        key = next((k for k, n in self.numbers.items() if str(n) == token), token)
        self.focus = _select(self.view, key, "inspect").key
        self.preview = None
        self.lead = None

    def _command(self, action, payload):
        if self.focus is None:
            raise ValueError("select an occurrence first")
        if self.focus != self.displayed_focus:
            raise ValueError("refresh the selection before submitting")
        node = _select(self.view, self.focus, action)
        live = self.view.controls
        nonce = uuid4().hex
        if action == "converse":
            scope = next(s for s in live["scopes"] if s["selection"] == node.key)
            return Control(live["generation"], nonce, action, scope["key"], payload, predecessor=scope["predecessor"])
        turn = next(t for t in live["turns"] if t["selection"] == node.key)
        if action == "answer":
            number, *choices = shlex.split(payload)
            row = next((q for q in live["requests"] if q["target"] == turn["key"]
                        and str(self.requests.get(q["key"])) == number and action in q["actions"]), None)
            if row is None:
                raise ValueError("unknown or closed request")
            return Control(live["generation"], nonce, action, turn["key"],
                           _answer(row["questions"], choices), request=row["key"])
        return Control(live["generation"], nonce, action, turn["key"], payload)

    def _submit(self, action, payload):
        if not text(payload, MAX_BYTES if action == "answer" else 8192) or terminal_safe_text(payload) != payload:
            raise ValueError("invalid payload")
        control = self._command(action, payload)
        conversation = None
        if action == "converse":
            scope = next(row for row in self.view.controls["scopes"] if row["key"] == control.target)
            predecessor = _select(self.view, control.predecessor, "inspect").identity
            conversation = self.focus, control.nonce, operator_fingerprint(
                scope["scope"], predecessor, control.nonce, control.payload, control.generation)
        try:
            decision = submit(self.run, control, fresh=True)
        except (OSError, ValueError, TypeError, RecursionError):
            if action == "converse":
                self.conversation = conversation
            _print("Delivery unknown. Inspect the report before any further action.")
            return
        if action == "converse" and decision.disposition == "queued":
            self.conversation = conversation
        _print(f"{decision.disposition} · {decision.nonce} · refresh")

    def _fork(self):
        if self.focus is None or self.focus != self.displayed_focus:
            raise ValueError("select and refresh an eligible Pi turn")
        node = _select(self.view, self.focus, "fork")
        raw, policy = checked_fork(self.run, self.workspace, node)
        from orchestrator.providers.pi.fork import idle_clone

        _print(f"Separate Pi fork · {policy['model']} · {policy['effort']} · one prompt, 120 seconds")
        _print("This shares the entire conversation with the provider and spends outside the workflow budget.")
        _print("Type confirm to authorize that context and spend.")
        if _fresh_line(self.fd, "confirm> ") != "confirm":
            _print("fork declined")
            return

        def recheck():
            if checked_fork(self.run, self.workspace, node) != (raw, policy):
                raise ValueError("the selected checkpoint changed")

        recheck()
        with idle_clone(raw, policy, self.workspace, self.run) as clone:
            recheck()
            prompt = _fresh_line(self.fd, "fork> ")
            if (not text(prompt, 8192) or not prompt.strip() or prompt.lstrip().startswith(("/", "!", "@"))
                    or not prompt.isprintable() or terminal_safe_text(prompt) != prompt):
                raise ValueError("supply one plain text prompt")
            reply, usage = clone.prompt(prompt, recheck)
            recheck()
            _print(f"Sensitive provider output · separate fork\n{_redact_display(reply, (clone.original, clone.sid))}")
            _print("Separate usage · " + json.dumps(usage))

    def _edit(self, action):
        if not self.owner or not self.expressions or not self.focus or self.displayed_focus != self.focus:
            raise ValueError("select an authorized expression first")
        node = _select(self.view, self.focus, "edit")
        if action == "export":
            if self.preview is None or not self.preview.source_only:
                raise ValueError("no source-only diff to export")
            with _inspection(self.run, self.workspace, edits=True) as (capture, view):
                live_edit._current(capture, view, self.workspace, node, self.owner)
            _print(live_edit.diff(node, self.preview))
            return
        self.preview = None
        candidate = live_edit.prepare(self.run, self.workspace, node, self.owner)
        _print("\n".join(live_edit.preview_lines(node, candidate)))
        self.preview = candidate

    def _propose(self):
        if self.proposal is not None:
            raise ValueError("cancel the current proposal first")
        if self.preview is None or self.preview.source_only or self.focus != self.displayed_focus or not self.owner:
            raise ValueError("prepare an authorized edit with a changed program first")
        node = _select(self.view, self.focus, "edit")
        with _inspection(self.run, self.workspace, edits=True) as (capture, view):
            live_edit._current(capture, view, self.workspace, node, self.owner)
        replacement = self.preview.index.slice(self.preview.row).decode()
        client = edit_client(self.run, self.owner, uuid4().hex)
        request = client.__enter__()
        self.proposal = client, request
        try:
            self._show_proposal(request("hold", node.key, replacement))
        except BaseException:
            self.close()
            raise

    def _show_proposal(self, reply):
        lines = live_edit.proposal_lines(reply)
        if lines == self.proposal_display and (reply["state"] != "preview" or self.confirmation):
            return False
        self.proposal_display = lines
        _print("\n".join(lines))
        if reply["state"] == "preview":
            if not select.select([self.fd], [], [], 0)[0]:
                self.confirmation = reply["token"]
        elif reply["state"] not in {"draining", "checking", "confirming"}:
            self.close()
        return True

    def _poll_proposal(self):
        if self.proposal is None or select.select([self.fd], [], [], 0)[0]:
            return False
        try:
            return self._show_proposal(self.proposal[1]("status"))
        except (OSError, ValueError, TypeError, KeyError, RecursionError):
            self.close()
            _print("Edit proposal closed · writer connection lost · refresh before proposing again")
            return True

    def _edit_action(self, action, payload):
        if action in {"edit", "export"} and not payload:
            self._edit(action)
        elif action == "propose" and not payload:
            self._propose()
        elif action in {"confirm", "cancel"} and self.proposal is not None:
            if action == "confirm" and (not self.confirmation or payload != self.confirmation):
                self.close()
                raise ValueError("edit proposal closed because the displayed confirmation token did not match")
            if action == "cancel" and payload:
                raise ValueError("cancel takes no arguments")
            self._show_proposal(self.proposal[1](action, payload=payload))
        else:
            raise ValueError("there is no attached edit proposal for that action")

    def close(self):
        proposal, self.proposal = self.proposal, None
        self.confirmation = self.proposal_display = None
        if proposal is not None:
            proposal[0].__exit__(None, None, None)

    def dispatch(self, line):
        action, _, payload = line.partition(" ")
        if action == "quit" and not payload:
            return False
        if action == "list" or (action == "expressions" and not payload):
            self._switch_index(action == "expressions")
        elif action in {"edit", "export", "propose", "confirm", "cancel"}:
            try:
                self._edit_action(action, payload)
            except (OSError, ValueError, TypeError, KeyError, RecursionError) as exc:
                _print(f"invalid · {exc} · refresh")
        elif action == "select":
            self._select(payload.strip())
        elif action in {"steer", "answer", "converse"}:
            try:
                self._submit(action, payload)
            except ValueError as exc:
                _print(f"invalid · {exc} · refresh")
        elif action == "fork" and not payload:
            try:
                self._fork()
            except (OSError, ValueError, TypeError, KeyError, RecursionError):
                _print("invalid · fork refused or incomplete · check separate spend before retrying")
        elif action == "help":
            _print(INSPECTION_HELP if self.view and self.view.retired else HELP)
        elif action not in {"refresh", "activity", "exchange", ""}:
            _print("invalid · unknown action · help")
            return True
        self.refresh(force=True, exchange=action == "exchange")
        return True


def _write(message, *, end="\n"):
    try:
        print(terminal_safe_text(message), end=end, flush=True)
    except OSError as exc:
        if not _dead_stream_error(exc):
            raise
        silence_if_dead(sys.stdout, exc)
        raise _TerminalDetached from exc


def _print(message):
    _write(message)


def _dead_stream_error(exc):
    return isinstance(exc, OSError) and exc.errno in {errno.EPIPE, errno.EBADF, errno.EIO}


def _flush_output():
    try:
        sys.stdout.flush()
    except OSError as exc:
        if _dead_stream_error(exc):
            silence_if_dead(sys.stdout, exc)
            return False
        raise
    return True


def _terminal_eio(exc):
    return isinstance(exc, termios.error) and (
        getattr(exc, "errno", None) == errno.EIO or bool(exc.args) and exc.args[0] == errno.EIO
    )


def _detach(*_):
    raise KeyboardInterrupt


@contextmanager
def _detach_signals(handler):
    previous = {sig: signal.signal(sig, handler) for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)}
    try:
        yield
    finally:
        for sig, saved in previous.items():
            signal.signal(sig, saved)


@contextmanager
def _terminal(fd):
    previous = termios.tcgetattr(fd)
    settings = termios.tcgetattr(fd)
    settings[3] &= ~termios.ICANON
    settings[3] |= termios.ISIG | termios.ECHO | termios.ECHOCTL
    settings[6][termios.VMIN] = 1
    settings[6][termios.VTIME] = 0
    try:
        termios.tcsetattr(fd, termios.TCSANOW, settings)
        yield
    finally:
        with suppress(OSError, termios.error):
            termios.tcsetattr(fd, termios.TCSAFLUSH, previous)


def _fresh_line(fd, label):
    """Require a fresh line after the preceding display or clone check."""
    _write(label, end="")
    if select.select([fd], [], [], 0)[0]:
        termios.tcflush(fd, termios.TCIFLUSH)
        raise ValueError("queued input discarded")
    line = _line(fd, None, None)
    if isinstance(line, int):
        raise KeyboardInterrupt
    if select.select([fd], [], [], 0)[0]:
        termios.tcflush(fd, termios.TCIFLUSH)
        raise ValueError("queued input discarded")
    return line


def _read_terminal_byte(fd):
    try:
        return os.read(fd, 1)
    except OSError as exc:
        if exc.errno == errno.EIO:
            return b""
        raise


def _line(fd, navigator, finished):
    """Freeze the displayed binding from the first typed byte until submission."""
    draft = bytearray()
    while True:
        if finished is not None and (status := finished()) is not None:
            return status
        if not select.select([fd], [], [], _INTERVAL)[0]:
            if navigator is not None and not draft and navigator.refresh():
                _write("> ", end="")
            continue
        char = _read_terminal_byte(fd)
        if char in {b"", b"\x04", b"\x03"}:
            return 0
        if char in {b"\r", b"\n"}:
            _write("")
            return draft.decode("utf-8")
        if char in {b"\x08", b"\x7f"}:
            if draft:
                while draft and draft[-1] & 0xC0 == 0x80:
                    draft.pop()
                if draft:
                    draft.pop()
        elif len(draft) < MAX_BYTES + 1:
            draft.extend(char)


def navigate(run, workspace, selection=None, *, finished=None, lead=None, detached=None):
    """Attach to an existing run. An optional executor status belongs to run --join."""
    fd = sys.stdin.fileno()
    navigator = Navigator(run, workspace, selection, fd, lead=lead)
    try:
        with _terminal(fd):
            return _navigate(navigator, fd, finished, detached)
    finally:
        navigator.close()


def _navigate(navigator, fd, finished, detached):
    if detached is not None and detached.is_set():
        return 0
    navigator.refresh(force=True)
    _print(INSPECTION_HELP if navigator.view.retired else HELP)
    while True:
        _write("> ", end="")
        try:
            line = _line(fd, navigator, finished)
            if isinstance(line, int):
                if navigator.conversation and finished is not None and finished() is not None:
                    navigator.refresh(force=True)
                return line
            if not navigator.dispatch(line):
                return 0
        except (SelectionError, UnicodeError) as exc:
            _print(f"invalid · {exc} · refresh")


def join_command(args: Namespace) -> int:
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        write_stderr_line("join requires a terminal")
        return 2
    try:
        if args.run_id in {"", ".", ".."} or Path(args.run_id).name != args.run_id:
            raise ValueError("invalid run ID")
        run = _run_root(args.run_id, args.state_dir)
        return _attach(run, args.select)
    except (OSError, ValueError) as exc:
        write_stderr_line(terminal_safe_text(f"join: {exc}"))
        return 2


def _attach(run, selection=None, *, finished=None, lead=None, recovery=None, detached=None):
    startup = recovery is not None and detached is not None
    handler = (lambda *_: detached.set()) if startup else _detach
    try:
        with _detach_signals(handler):
            return _attach_active(run, selection, finished=finished, lead=lead, recovery=recovery, detached=detached,
                                  startup=startup)
    except KeyboardInterrupt:
        _flush_output()
        return 0


def _attach_active(run, selection=None, *, finished=None, lead=None, recovery=None, detached=None, startup=False):
    try:
        if recovery:
            _print(recovery)
        with (_detach_signals(_detach) if startup else nullcontext()):
            status = navigate(run, Path.cwd(), selection, finished=finished, lead=lead, detached=detached)
            return status if _flush_output() else 0
    except (KeyboardInterrupt, BrokenPipeError, _TerminalDetached):
        _flush_output()
        return 0
    except (OSError, ValueError, RecursionError, termios.error) as exc:
        if _terminal_eio(exc):
            _flush_output()
            return 0
        if not _flush_output():
            return 0
        error = str(exc)
    try:
        with (_detach_signals(_detach) if startup else nullcontext()):
            write_stderr_line(terminal_safe_text(f"join: {error}"))
            if recovery:
                _print(recovery)
    except (KeyboardInterrupt, BrokenPipeError, _TerminalDetached):
        _flush_output()
    return 2


def _outer_lead(program):
    """Only entry-local scopes outside another lead or repeated activation qualify."""
    tree = program.tree
    leads = [node["site"] for node in _ast_nodes(tree["body"]) if node["k"] == "lead-scope"
             and not any(segment.startswith(("lead-scope:", "loop:", "par-map:"))
                         for segment in node["site"].split(SEPARATOR)[:-1])]
    return SEPARATOR.join((tree["entry"], leads[0])) if len(leads) == 1 else None


def _executor(fd):
    """Child entry point. The announcement pipe never reaches a worker."""
    from orchestrator.cli.main import main
    from orchestrator.providers.control import mark_process_entry

    os.set_inheritable(fd, False)
    sys.argv[0] = sys.argv.pop(1)
    logs = sys.argv[1:3]
    del sys.argv[1:3]
    mark_process_entry()
    with os.fdopen(fd, "w") as channel:
        def published(authority):
            # Losing the launching client must never abort a published run.
            with suppress(OSError):
                json.dump(dict(run=str(authority.run_root), lead=_outer_lead(authority.program), logs=logs), channel)
                channel.close()

        status = main(published=published)
        if not channel.closed:
            json.dump(dict(error=status, logs=logs), channel)
        sys.exit(status)


def _spawn(argv):
    with tempfile.NamedTemporaryFile(prefix="orc-join-", suffix=".stdout", delete=False) as out, \
            tempfile.NamedTemporaryFile(prefix="orc-join-", suffix=".stderr", delete=False) as err:
        read, write = os.pipe()
        with os.fdopen(read) as channel, os.fdopen(write, "wb") as sender:
            child = subprocess.Popen(
                [sys.executable, "-P", "-c",
                 "import sys; sys.path.insert(0, sys.argv.pop(1)); "
                 f"from orchestrator.cli.commands.join import _executor; _executor({write})",
                 str(Path(__file__).resolve().parents[3]), sys.argv[0], out.name, err.name, *argv],
                stdin=subprocess.DEVNULL, stdout=out, stderr=err, pass_fds=(write,), start_new_session=True,
            )
            sender.close()
            identity = channel.read()
    # An interpreter startup failure can close the pipe before the first message.
    return child, json.loads(identity) if identity else dict(logs=[out.name, err.name])


def _status(child):
    status = child.poll()
    return 128 - status if status is not None and status < 0 else status


def launch_joined(args: Namespace) -> int:
    if not sys.stdin.isatty() or not sys.stdout.isatty() or args.dry_run or args.chat is not None:
        write_stderr_line("run --join requires a terminal and excludes --dry-run, --chat and --no-chat")
        return 2
    # Keep the publication pipe intact even if the operator detaches before the run has an ID.
    detached = Event()
    with _detach_signals(lambda *_: detached.set()):
        return _launch(args.run_argv, detached)


def _launch(argv, detached):
    from orchestrator.cli.progress import launcher
    from orchestrator.cli.recovery import in_workspace, state_dir_flag

    try:
        child, startup = _spawn(argv)
    except OSError as exc:
        write_stderr_line(terminal_safe_text(f"run --join: {exc}"))
        return 1
    out, err = map(Path, startup["logs"])
    if "run" not in startup:
        child.wait()
        with err.open("rb") as stream:
            stream.seek(max(0, stream.seek(0, os.SEEK_END) - 65536))
            write_stderr_line(terminal_safe_text(stream.read().decode(errors="replace")))
        return _status(child) or 1
    run = Path(startup["run"])
    command = in_workspace(str(Path.cwd())) + launcher() + f" join {shlex.quote(run.name)}"
    recovery = f"{terminal_safe_line(command + state_dir_flag(str(run.parent)))}\nstdout {out}\nstderr {err}"
    return _attach(run, finished=lambda: _status(child), lead=startup["lead"], recovery=recovery, detached=detached)
