"""A Codex-shaped TUI stand-in (interactive provider calls plan T3.1): no model, no network.

The kit's `codex` stand-in (`tests/stand_in_kit.py`) runs it for a launch whose first argument is not `exec`, after
recording the argv, and passes the call's name and mode in `STAND_IN_NAME` and `STAND_IN_MODE`. Its arguments are the
interactive launch of design provider_interactive_calls N3: `--no-daemon --dangerously-bypass-approvals-and-sandbox
--model M --config model_reasoning_effort=E --config check_for_update_on_startup=false` and the first prompt last.

Half a second after its start, and not before, it creates `<CODEX_HOME>/sessions/YYYY/MM/DD/rollout-<local time>-<id>.jsonl`
(the home from its own environment, else `$HOME/.codex`), opens it once for appending and holds it until it exits.
Every line has the envelope the design's table "Codex Rollout Lines" gives its kind, and no key the table does not
name; the only text it carries is a `UserMessage` item's `content` (one `text` block: the prompt, or the typed line). The first line is `session_meta`; the first turn is `task_started`, an
injected user-role `response_item`, `world_state`, `turn_context`, `thread_settings_applied`, the prompt's user-role
`response_item`, the `UserMessage` item, a reasoning `response_item`, `token_count` (cumulative
`total_token_usage`), an `AgentMessage` item and `task_complete`. A later turn starts with `thread_settings_applied`,
then `task_started`, and has no injected item or `world_state`.

Its terminal: a line typed while a turn is open joins it as a further `UserMessage` item; a line typed at rest starts
a turn; `/model NAME` writes `thread_settings_applied` and names the model of the turns after it. A hang-up (SIGHUP,
SIGTERM or the loss of its terminal) ends it with status 0. When it exits it writes `kit/tui-exit-<name>.json`: the
turn ends of its root rollouts (`ends`) and its exit time (`at`, Unix seconds).

Modes (the first turn unless stated): `ok`; `block` (waits for `Kit.release` after its `UserMessage`); `dialog`
(prints a question and writes no file until a line is typed); `exit_unstarted` (exits 1 before any file);
`exit_early` (exits 3 after its `UserMessage`, before any end); `abort` (a `turn_aborted`, no `task_complete`);
`self_start` (1 s after its end a `task_started` with `turn_trigger` `goal` and no `UserMessage`, ended 2 s later);
`late_item` (a `CommandExecution` `item_completed` of the ended turn 1 s after its end); `settings_only` (a
`thread_settings_applied` 1 s after its end); `unknown_after_end` (a line of the unknown `type` `stand_in_unknown` 1 s
after its end); `work_after_end` (a reasoning `response_item` and a `token_count` 1 s after its end);
`subagent` (a `SubAgentActivity` item, `kind` `started`, names a thread whose rollout it opens and holds at once; the
thread's turn ends 4 s after the root's); `subagent_late` (the thread's rollout is created 5 s after the root's end
and its turn ends 2 s after that); `subagent_never` (the thread's turn never ends); `foreign_thread` (it also holds a
rollout whose `id`, `session_id` and `parent_thread_id` are of no thread of its session); `switch` (a typed `/new`,
then a line, opens a second root rollout and writes a first turn there); `decoy` (before its own rollout a child in a
session of its own writes and closes a root rollout with the same `cwd`, a `session_meta.timestamp` 1 s later than
its own and a first `UserMessage`, as another client would); `child_writer` (a child in its session, in a process
group of its own, writes and holds the rollout, the TUI passing it the typed lines, and exits when the TUI does);
`handed_off` (the same, with the child in a session of its own and no terminal); `ignore_hup` (ignores SIGHUP and the loss of its terminal); `torn` (writes its
`task_complete` in two parts, a second apart); `garbled` (writes a line that is not JSON after its `UserMessage`).
"""
import json
import os
from pathlib import Path
import select
import signal
import sys
import threading
import time
import uuid

STEP = 0.3
OWN = {"input_tokens": 3, "cached_input_tokens": 0, "cache_write_input_tokens": 0, "output_tokens": 1,
       "reasoning_output_tokens": 0, "total_tokens": 4}
argv = sys.argv[1:]
mode = os.environ.get("STAND_IN_MODE", "ok")
kit, name = Path(os.environ["STAND_IN_KIT"]), os.environ["STAND_IN_NAME"]
home = Path(os.environ.get("CODEX_HOME") or Path(os.environ["HOME"]) / ".codex")
state = {"model": argv[argv.index("--model") + 1], "root": None, "turn": None, "new": False, "ends": 0,
         "writer": True, "effort": next(word.split("=", 1)[1] for word in argv
                                        if word.startswith("model_reasoning_effort="))}
held = []       # every rollout it opened, so none is closed before it exits
terminal = sys.stdin


def stamp(at=None):
    at = time.time() if at is None else at
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(at)) + f".{int(at % 1 * 1000):03d}Z"


class Rollout:
    """One thread's rollout: created with its `session_meta` line, opened once for appending."""

    def __init__(self, thread=None, session=None, parent=None, created=None):
        self.id = thread or str(uuid.uuid4())
        created = time.time() if created is None else created
        local = time.localtime(created)
        self.path = (home / "sessions" / time.strftime("%Y/%m/%d", local) /
                     f"rollout-{time.strftime('%Y-%m-%dT%H-%M-%S', local)}-{self.id}.jsonl")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.file, self.ordinal, self.usage = open(self.path, "ab"), 0, dict.fromkeys(OWN, 0)
        held.append(self)
        meta = {"id": self.id, "session_id": session or self.id, "cwd": os.getcwd(), "timestamp": stamp(created),
                "originator": "codex-tui", "history_mode": "paginated", "source": "cli"}
        if parent is not None:
            meta.update(parent_thread_id=parent, source={"subagent": {"thread_spawn": {"parent_thread_id": parent}}})
        self.line("session_meta", meta)

    def write(self, data, torn=False):
        if torn:
            self.file.write(data[: len(data) // 2])
            self.file.flush()
            time.sleep(1)
            data = data[len(data) // 2:]
        self.file.write(data)
        self.file.flush()

    def line(self, kind, payload, torn=False):
        self.write((json.dumps({"timestamp": stamp(), "ordinal": self.ordinal, "type": kind, "payload": payload})
                    + "\n").encode(), torn)
        self.ordinal += 1

    def event(self, kind, torn=False, **payload):
        self.line("event_msg", {"type": kind, **payload}, torn)

    def item(self, turn, item_type, **fields):
        self.event("item_completed", turn_id=turn, thread_id=self.id,
                   item={"id": str(uuid.uuid4()), "type": item_type, **fields})


def begin(rollout, trigger="user"):
    turn = str(uuid.uuid4())
    rollout.event("task_started", turn_id=turn, turn_attribution={"turn_trigger": trigger})
    return turn


def finish(rollout, turn, kind="task_complete", torn=False):
    if kind == "task_complete":
        rollout.event(kind, torn, turn_id=turn, last_agent_message="stand-in")
    else:
        rollout.event(kind, turn_id=turn, reason="interrupted")
    if rollout is state["root"]:
        state["turn"], state["ends"] = None, state["ends"] + 1


def settings(rollout):
    rollout.event("thread_settings_applied", thread_id=rollout.id, thread_settings={})


def work(rollout):
    """A reasoning item and the `token_count` after it, `total_token_usage` cumulative over the thread."""
    rollout.line("response_item", {"type": "reasoning"})
    rollout.usage = {key: rollout.usage[key] + value for key, value in OWN.items()}
    rollout.event("token_count", info={"total_token_usage": rollout.usage, "last_token_usage": OWN}, rate_limits={})


def answer(rollout, turn, torn=False):
    work(rollout)
    rollout.item(turn, "AgentMessage", phase="final_answer")
    pause(STEP)
    finish(rollout, turn, torn=torn)


def read_line():
    """A line typed into the terminal; once it is gone, a hang-up (`ignore_hup`: wait for a signal)."""
    try:
        line = terminal.readline()
    except OSError:
        line = ""
    if line:
        return line.decode() if isinstance(line, bytes) else line
    while mode == "ignore_hup":
        signal.pause()
    leave()


def pause(seconds, until=None):
    """Wait, taking up each line typed meanwhile (a line typed during a turn joins it)."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline and not (until and until()):
        if select.select([terminal], [], [], 0.05)[0]:
            typed(read_line())


def typed(line):
    text, root = line.strip(), state["root"]
    if text.startswith("/model "):
        state["model"] = text.split(None, 1)[1]
        settings(root)
    elif mode == "switch" and text == "/new":
        state["new"] = True     # no rollout until a prompt follows
    elif text and state["turn"] is not None:
        root.item(state["turn"], "UserMessage", content=content(text))
    elif text and state["new"]:
        state["root"], state["new"] = Rollout(), False
        turn(state["root"], fresh=True, text=text)
    elif text:
        turn(root, text=text)


def content(text):
    """A `UserMessage` item's `content`: one block with `type`, `text` and `text_elements` (design, *Store*)."""
    return [{"type": "text", "text": text, "text_elements": []}]


def turn(rollout, fresh=False, special=None, text=argv[-1]):
    """A turn up to its `UserMessage`, then `special` (the first turn's mode) or an answer and its end."""
    if not fresh:
        settings(rollout)
    current = begin(rollout)
    if rollout is state["root"]:
        state["turn"] = current
    if fresh:
        rollout.line("response_item", {"type": "message", "role": "user"})      # the text the CLI injects
        rollout.line("world_state", {"full": True, "state": {}})
    rollout.line("turn_context", {"turn_id": current, "model": state["model"], "effort": state["effort"],
                                  "cwd": os.getcwd()})
    if fresh:
        settings(rollout)
    rollout.line("response_item", {"type": "message", "role": "user"})          # the prompt
    rollout.item(current, "UserMessage", content=content(text))
    pause(STEP)
    (special or answer)(rollout, current)


def after_end(write):
    """Answer, then `write(rollout, turn)` 1 s after the end."""
    def run(rollout, current):
        answer(rollout, current)
        pause(1)
        write(rollout, current)
    return run


def self_start(rollout, _turn):
    goal = begin(rollout, "goal")
    state["turn"] = goal
    pause(2)
    finish(rollout, goal)


def spawn(root, thread):
    rollout = Rollout(thread, session=root.id, parent=root.id)
    return rollout, begin(rollout)


def thread_end(root, thread, child):
    """The sub-agent thread's end: 4 s after the root's, or (`subagent_late`) its rollout 5 s after and its end 2 s
    after that; never in `subagent_never`."""
    if child is None:
        time.sleep(5)
        child = spawn(root, thread)
    time.sleep(2 if mode == "subagent_late" else 4)
    if mode != "subagent_never":
        finish(*child)


def subagent(rollout, current):
    thread = str(uuid.uuid4())
    rollout.item(current, "SubAgentActivity", agent_thread_id=thread, kind="started")
    child = None if mode == "subagent_late" else spawn(rollout, thread)
    answer(rollout, current)
    threading.Thread(target=thread_end, args=(rollout, thread, child), daemon=True).start()


def block(rollout, current):
    release = kit / f"release-{name}"
    pause(3600, until=release.exists)
    answer(rollout, current)


def exit_early(_rollout, _turn):
    raise SystemExit(3)


def garbled(rollout, current):
    rollout.write(b"{not json\n")
    answer(rollout, current)


FIRST = {"block": block, "exit_early": exit_early, "garbled": garbled, "self_start": after_end(self_start),
         "abort": lambda rollout, current: finish(rollout, current, "turn_aborted"),
         "torn": lambda rollout, current: answer(rollout, current, torn=True),
         "late_item": after_end(lambda rollout, current: rollout.item(current, "CommandExecution")),
         "settings_only": after_end(lambda rollout, _turn: settings(rollout)),
         "unknown_after_end": after_end(lambda rollout, _turn: rollout.line("stand_in_unknown", {})),
         "work_after_end": after_end(lambda rollout, _turn: work(rollout)),
         "subagent": subagent, "subagent_late": subagent, "subagent_never": subagent}


def hand_over():
    """`child_writer`, `handed_off`: a child writes the rollouts and this process passes it the typed lines until
    the hang-up, then waits for it (it exits at the end of its input)."""
    global terminal
    reader, writer = os.pipe()
    child = os.fork()
    if child == 0:
        os.close(writer)
        if mode == "child_writer":
            os.setpgid(0, 0)
        else:
            os.setsid()
            null = os.open(os.devnull, os.O_RDWR)
            for descriptor in (0, 1, 2):
                os.dup2(null, descriptor)
        terminal = os.fdopen(reader, "rb", buffering=0)     # unbuffered: `select` sees each line
        return
    os.close(reader)
    state["writer"] = False
    try:
        while True:
            os.write(writer, read_line().encode())
    finally:
        os.close(writer)
        os.waitpid(child, 0)


def write_decoy(created):
    """`decoy`: another client's root rollout, written and closed by a child in a session of its own (so no process
    of this client's session ever holds it), before this client's own rollout exists."""
    global STEP
    child = os.fork()
    if child == 0:
        os.setsid()
        STEP = 0        # no pause: a pause reads the terminal
        decoy = Rollout(created=created + 1)
        turn(decoy, fresh=True)
        decoy.file.close()
        os._exit(0)
    os.waitpid(child, 0)


def start():
    """The rollout (after a `decoy`'s), with the first turn."""
    time.sleep(0.5)
    created = time.time()
    if mode == "decoy":
        write_decoy(created)
    state["root"] = Rollout(created=created)
    if mode == "foreign_thread":
        Rollout(session=str(uuid.uuid4()), parent=str(uuid.uuid4()))
    turn(state["root"], fresh=True, special=FIRST.get(mode))


def hang_up(_signal, _frame):
    leave()


def leave():
    """Exit with status 0 through the exit's writes. A hang-up loses the terminal (the read sees its end) and the
    kernel's SIGHUP follows a moment later, or the other way round: once an exit is under way, that signal must not
    raise a second exit inside the writes, which would leave no exit record."""
    for ending in (signal.SIGHUP, signal.SIGTERM):
        signal.signal(ending, signal.SIG_IGN)
    raise SystemExit(0)


def main():
    if mode == "exit_unstarted":
        raise SystemExit(1)
    signal.signal(signal.SIGHUP, signal.SIG_IGN if mode == "ignore_hup" else hang_up)
    signal.signal(signal.SIGTERM, hang_up)
    if mode == "dialog":
        print("Do you trust the files in this folder? Type a line to go on.", flush=True)
        read_line()
    print("stand-in codex ready", flush=True)
    if mode in ("child_writer", "handed_off"):
        hand_over()
    start()
    while True:
        typed(read_line())


try:
    main()
finally:
    for ending in (signal.SIGHUP, signal.SIGTERM):      # a late hang-up must not cut the exit's writes short
        signal.signal(ending, signal.SIG_IGN)
    if state["writer"]:
        (kit / f"tui-exit-{name}.json").write_text(json.dumps({"ends": state["ends"], "at": time.time()}))
