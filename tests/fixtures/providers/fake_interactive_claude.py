"""A Claude-shaped TUI stand-in (interactive provider calls plan T1.1): no model, no network.

The kit's `claude` stand-in (`tests/stand_in_kit.py`) runs it for a launch without `-p`, after recording the argv,
and passes the call's name and mode in `STAND_IN_NAME` and `STAND_IN_MODE`. Its arguments are the interactive launch
of design provider_interactive_calls N3: `--model M --effort E --permission-mode bypassPermissions --session-id ID`
and the first prompt last. It writes Claude Code 2.1.333's two files, with the keys the registry probe saw, under the
config home of its own environment (`CLAUDE_CONFIG_DIR`, else `$HOME/.claude`):

- the transcript `projects/<working directory, each non-alphanumeric as ->/<session id>.jsonl`, one line at a
  time. A turn is a submitted `user` row, one assistant message written as two rows (one per content block, equal
  `message.id`, `message.usage` and `message.model`, `stop_reason` `end_turn`), then `system`/`turn_duration`;
- the registry `sessions/<pid>.json` (`pid`, `sessionId`, `status`), written once it is at its prompt and removed
  when it exits.

The registry moves as the real client's did in the probe: `idle` at its prompt, `busy` from the submitted prompt,
`idle` 0.1 s before a turn's `turn_duration` (unless a typed line is already waiting); with background work `shell`
from a `turn_duration` while the work runs, and `busy` while its report starts a turn. Each line typed into its
terminal is a further turn, except `/model NAME`, which names the model of the turns after it and writes no row. A
hang-up ends it with status 0: SIGHUP, or the loss of its terminal (after
`kill-pane` the `sh -c` wrapper's child sees its terminal read fail, and on Linux 7.0 it is not reliably sent
SIGHUP; a real TUI exits then too).

Modes (the first turn unless stated): `ok`; `block` (waits for `Kit.release` before answering); `dialog` (prints a
question and writes neither file until a line is typed); `exit_unstarted` (exits 1 before writing any file);
`interrupted` (an interrupt marker and no `turn_duration`); `bg_after_end` (`shell` for 5 s from the `turn_duration`,
then a `<task-notification>` turn, `busy`, then `idle` and a second `turn_duration`); `bg_during_turn` (a report
enqueued and removed inside the turn, `busy` throughout, one `turn_duration`); `bg_never` (`shell` from its
`turn_duration` until it is ended); `no_registry` (no registry file); `unknown_status` (a status on no list from
its `turn_duration`); `peer` (a `turnOrigin` `peer` row mid-turn); `notices` (waits for `Kit.release`, then writes an `isMeta` user row
and a `<task-notification>` user row before it answers); `switch` (a typed `/clear` moves it to a new
session id, in its registry file and a new transcript); `exit_early` (exits 3 before any `turn_duration`);
`ignore_hup` (ignores SIGHUP and the loss of its terminal); `torn` (writes its `turn_duration` line in two parts, a second apart);
`garbled` (writes a line that is not JSON into its transcript before it answers); `slow_busy` (a typed line turns the
registry `busy` 1.5 s after it is read, not at once, as a person's line may reach the real client a moment late).
`exit_after_prompt` (exits 3 right after writing the task's prompt row, before answering); `pre_row` (writes a
meta row into its transcript and reads `idle` for 5 s before the task's prompt row); `short_idle` (after its first
`turn_duration` it reads `idle` for 1 s, then starts a turn of its own with its own `turn_duration`);
`exit_after_end` (exits 0 by itself 1.5 s after its `turn_duration`, inside the quiet window); `registry_gone`
(after its `turn_duration` it reads `idle` for 1 s, then removes its registry file for 5 s, then starts a turn of its own with its own
`turn_duration`). When it exits it writes `kit/tui-exit-<name>.json`: the number of `turn_duration` rows it wrote by then (`ends`) and
its exit time (`at`, Unix seconds).
"""
import json
import os
from pathlib import Path
import re
import select
import signal
import sys
import time
import uuid

STEP = 0.3
argv = sys.argv[1:]
model, prompt = argv[argv.index("--model") + 1], argv[-1]
mode = os.environ.get("STAND_IN_MODE", "ok")
release = Path(os.environ["STAND_IN_KIT"]) / f"release-{os.environ['STAND_IN_NAME']}"
home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path(os.environ["HOME"]) / ".claude")
project = home / "projects" / re.sub(r"[^A-Za-z0-9]", "-", os.getcwd())
registry = home / "sessions" / f"{os.getpid()}.json"
state = {"sid": argv[argv.index("--session-id") + 1], "parent": None, "status": None, "ends": 0}


def set_status(status):
    state["status"] = status
    if mode == "no_registry":
        return
    registry.parent.mkdir(parents=True, exist_ok=True)
    temporary = registry.with_suffix(".tmp")
    temporary.write_text(json.dumps({"pid": os.getpid(), "sessionId": state["sid"], "status": status}))
    temporary.replace(registry)


def write(line, torn=False):
    project.mkdir(parents=True, exist_ok=True)
    data = line if isinstance(line, bytes) else (json.dumps(line) + "\n").encode()
    with open(project / f"{state['sid']}.jsonl", "ab") as transcript:
        if torn:
            transcript.write(data[: len(data) // 2])
            transcript.flush()
            time.sleep(1)
            data = data[len(data) // 2:]
        transcript.write(data)


def stamp():
    return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())


def row(kind, torn=False, **fields):
    identity = str(uuid.uuid4())
    write({"type": kind, "uuid": identity, "parentUuid": state["parent"], "sessionId": state["sid"],
           "isSidechain": False, "timestamp": stamp(), **fields}, torn)
    state["parent"] = identity


def queue(operation, **fields):
    write({"type": "queue-operation", "operation": operation, "sessionId": state["sid"], "timestamp": stamp(),
           **fields})


def user(text, origin="human"):
    row("user", message={"role": "user", "content": text}, promptId=str(uuid.uuid4()), turnOrigin=origin)


def answer():
    message = {"id": f"msg_{uuid.uuid4().hex}", "type": "message", "role": "assistant", "model": model,
               "stop_reason": "end_turn", "usage": {"input_tokens": 3, "output_tokens": 2,
                                                    "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}}
    for block in ({"type": "thinking", "thinking": "", "signature": ""}, {"type": "text", "text": "stand-in"}):
        row("assistant", message={**message, "content": [block]})
    time.sleep(STEP)


def pending():
    return bool(select.select([sys.stdin], [], [], 0)[0])


def end(status="idle", torn=False):
    """The turn's `turn_duration`: `idle` 0.1 s before it, or `status` (background work) from it."""
    if status != "idle":
        set_status(status)
    elif not pending():
        set_status("idle")
        time.sleep(0.1)
    row("system", torn, subtype="turn_duration", durationMs=int(STEP * 3000), isMeta=False)
    state["ends"] += 1


def block():
    while not release.exists():
        time.sleep(0.05)
    answer()
    end()


def notices():
    while not release.exists():
        time.sleep(0.05)
    row("user", message={"role": "user", "content": "a meta row's text"}, isMeta=True)
    user("<task-notification><status>completed</status></task-notification>", origin="task_notification")
    answer()
    end()


def exit_early():
    answer()
    raise SystemExit(3)


def interrupted():
    answer()
    row("user", message={"role": "user", "content": [{"type": "text", "text": "[Request interrupted by user]"}]})
    set_status("idle")


def peer():
    answer()
    user("a message from another Claude session", origin="peer")
    answer()
    end()


def bg_during_turn():
    answer()
    report = "<task-notification><status>completed</status></task-notification>"
    queue("enqueue", content=report)
    time.sleep(1.5)
    queue("remove", content=report)
    row("attachment", attachment={"type": "queued_command", "prompt": report})
    answer()
    end()


def bg_after_end():
    answer()
    end("shell")
    time.sleep(5)
    queue("enqueue", content="<task-notification><status>completed</status></task-notification>")
    queue("dequeue")
    set_status("busy")
    user("<task-notification><status>completed</status></task-notification>", origin="task_notification")
    answer()
    end()


FIRST = {"block": block, "notices": notices, "exit_early": exit_early, "interrupted": interrupted, "peer": peer,
         "bg_during_turn": bg_during_turn, "bg_after_end": bg_after_end,
         "bg_never": lambda: (answer(), end("shell")), "unknown_status": lambda: (answer(), end("stand-in-unknown")),
         "torn": lambda: (answer(), end(torn=True)), "garbled": lambda: (write(b"{not json\n"), answer(), end())}


def short_idle():
    answer()
    end()
    time.sleep(1.0)
    set_status("busy")
    user("<task-notification><status>completed</status></task-notification>", origin="task_notification")
    answer()
    end()


def exit_after_end():
    answer()
    end()
    time.sleep(1.5)
    raise SystemExit(0)


def registry_gone():
    answer()
    end()
    time.sleep(1.0)
    registry.unlink(missing_ok=True)
    time.sleep(5.0)
    set_status("busy")
    user("<task-notification><status>completed</status></task-notification>", origin="task_notification")
    answer()
    end()


FIRST.update(short_idle=short_idle, exit_after_end=exit_after_end, registry_gone=registry_gone)


def turn(text, first=False):
    if mode == "slow_busy" and not first:
        time.sleep(1.5)
    set_status("busy")
    user(text)
    time.sleep(STEP)
    if first and mode == "exit_after_prompt":
        raise SystemExit(3)
    special = FIRST.get(mode) if first else None
    if special is not None:
        special()
    else:
        answer()
        end()


def clear():
    """`/clear` in `switch` mode: a new session id, in the registry file and a new transcript."""
    state["sid"], state["parent"] = str(uuid.uuid4()), None
    row("user", message={"role": "user", "content": "<command-name>/clear</command-name>"})
    set_status("idle")


def read_line():
    """A line typed into the terminal; once the terminal is gone, a hang-up (`ignore_hup`: wait for a signal)."""
    try:
        line = sys.stdin.readline()
    except OSError:
        line = ""
    if line:
        return line
    while mode == "ignore_hup":
        signal.pause()
    leave()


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
    global model
    if mode == "exit_unstarted":
        raise SystemExit(1)
    signal.signal(signal.SIGHUP, signal.SIG_IGN if mode == "ignore_hup" else hang_up)
    signal.signal(signal.SIGTERM, hang_up)          # the cleanup's SIGTERM: exit through `finally` too
    if mode == "dialog":
        print("Do you trust the files in this folder? Type a line to go on.", flush=True)
        read_line()
    print("stand-in claude ready", flush=True)
    set_status("idle")
    time.sleep(0.5)
    if mode == "pre_row":
        row("system", subtype="informational", isMeta=True)
        time.sleep(5)
    turn(prompt, first=True)
    while True:
        line = read_line()
        if mode == "switch" and line.strip() == "/clear":
            clear()
        elif line.startswith("/model "):
            model = line.split(None, 1)[1].strip()
        elif line.strip():
            turn(line.rstrip("\n"))


try:
    main()
finally:
    for ending in (signal.SIGHUP, signal.SIGTERM):      # a late hang-up must not cut the exit's writes short
        signal.signal(ending, signal.SIG_IGN)
    registry.unlink(missing_ok=True)
    (Path(os.environ["STAND_IN_KIT"]) / f"tui-exit-{os.environ['STAND_IN_NAME']}.json").write_text(
        json.dumps({"ends": state["ends"], "at": time.time()}))
