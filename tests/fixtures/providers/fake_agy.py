"""The `agy` stand-in: no model, no network. Installed as `bin/agy` (`#!python` and this file) on a closed `PATH`.

It reads and writes a store under `$HOME/.gemini/antigravity-cli`, so every test that starts it sets `HOME` to a
scratch directory. It has three parts, chosen by its argv:

- `--version`: prints its version.
- `-p PROMPT` (headless) and `--conversation S` without `-p` (the TUI the fork step drives): the stand-in of the D9
  fork tests (design provider_call_fork_session D9, plan 2026-11-30-agy-fork-session). A fake of `agy 1.5.20`'s TUI,
  run in real tmux, and of its headless mode, over a store of JSON-lines `<id>.db` files in `conversations/` (the
  first line names the conversation's workspace). Its mode and the plan of its headless launches are read at start
  from `$AGY_KIT/plan.json`. Each TUI logs its argv, environment, every character it received and its end to
  `tui.jsonl`; each headless launch its argv to `headless.jsonl`. Its screens follow the real TUI's pane captures
  (`tests/fixtures/agy_fork_screens/`): the transcript (a line `SOURCE-TRANSCRIPT-MARK` stands for the source's
  turns), the promotional box, the input line between two rules, the status line; the completion row and hint after
  the characters `/fork`; the confirmation after Enter; the exit pair after `/exit` and Enter. A headless launch
  writes the result to the prompt's `- path:` line resolved against the conversation's workspace, as probes P3 and
  P3b showed the real CLI do.
- `-i PROMPT` without `--conversation`: the TUI of an interactive task turn (interactive provider calls plan T5.1;
  design provider_interactive_calls, "The `agy` Client", as L3 recorded it). See `Tui` below.
"""
import base64, fcntl, json, os, select, signal, sqlite3, subprocess, sys, time, uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

argv = sys.argv[1:]
kit = Path(os.environ["AGY_KIT"]) if "AGY_KIT" in os.environ else None
plan = json.loads((kit / "plan.json").read_text()) if kit and (kit / "plan.json").exists() else {}
mode = plan.get("mode", "default")
store = Path(os.environ["HOME"]) / ".gemini" / "antigravity-cli" / "conversations"
version = "1.6.0" if mode.startswith("new_version") else "1.5.20"
RULE = "─" * 160        # the rules above and below the input line, as wide as the pane
PAD = 150               # the real TUI pads its input and menu rows with spaces
ROW = ("> /fork  Create a branch of the current conversation at this point, optionally specifying a project ID "
       "to fork into")
HINT = "  ↑/↓ Navigate · enter Select · tab Complete"
USER_FORK = "> /fork  Fork this repository into a new project (user command)"
MENUS = {"user_fork": [USER_FORK, "", HINT], "no_hint": [ROW],
         "quoted_menu": [USER_FORK, "  /fork  Create a branch of the current conversation at this point", "", HINT]}
EXIT_MENUS = {"exit_user_cmd": ["> /exit-plan  Save the plan, then exit (user command)", "  /exit  Exit the CLI", "",
                                HINT],
              "no_exit_menu": [],
              "exit_dialog": ["Messages are queued. Exit anyway?", "> Yes", "  No"]}
EXIT_PAIR = "Resume with -c (or command below):"
TRUST_DIALOG = ["Do you trust the contents of this project?", "> Yes, I trust this folder", "  No, exit"]

def log(name, row):
    with open(kit / name, "a", encoding="utf-8") as out:
        out.write(json.dumps({"pid": os.getpid(), **row}) + "\n")

def usage(n_in, n_out, cached):
    return {"input_tokens": n_in, "output_tokens": n_out, "thinking_tokens": 0, "cache_read_tokens": cached,
            "total_tokens": n_in + n_out}

def headless():
    prompt = argv[argv.index("-p") + 1]
    target = argv[argv.index("--conversation") + 1] if "--conversation" in argv else None
    launches = (kit / "headless.jsonl").read_text().splitlines() if (kit / "headless.jsonl").exists() else []
    log("headless.jsonl", {"argv": argv, "cwd": os.getcwd()})
    steps = plan.get("headless", [])
    step = steps[len(launches)] if len(launches) < len(steps) else {}
    if target is None:
        target = str(uuid.uuid4())
        store.mkdir(parents=True, exist_ok=True)
        (store / f"{target}.db").write_text(json.dumps({"workspace": os.getcwd()}) + "\n")
    elif not (store / f"{target}.db").exists():
        sys.stderr.write(f'conversation "{target}" not found\n')
        sys.exit(1)
    if step.get("exit"):
        sys.exit(step["exit"])
    rows = [json.loads(line) for line in (store / f"{target}.db").read_text().splitlines()]
    index = sum(1 for row in rows if "usage" in row) + 1
    own = usage(5, 2, 7)
    rows += [{"turn": "headless"}, {"step": index, "usage": own}]
    (store / f"{target}.db").write_text("".join(json.dumps(row) + "\n" for row in rows))
    total = {key: sum(row["usage"][key] for row in rows if "usage" in row) for key in own}
    for row in ({"event": "init", "conversation_id": target, "init": {"model": "gemini-4-hydrogen"}},
                {"event": "step_update", "step_update": {"conversation_id": target, "step_index": index,
                 "state": "DONE", "step_type": "agent_response", "text_delta": "done", "usage": own}},
                {"event": "result", "result": {"conversation_id": target, "status": "SUCCESS", "response": "done",
                 "usage": total, "num_turns": sum(1 for row in rows if "turn" in row)}}):
        print(json.dumps(row))
    paths = [line[len("- path: "):].strip() for line in prompt.splitlines() if line.startswith("- path: ")]
    if paths:
        result = Path(rows[0]["workspace"]) / paths[-1]
        result.parent.mkdir(parents=True, exist_ok=True)
        value = {"ok": "no"} if step.get("result") == "invalid" else plan.get("value", {"ok": True})
        result.write_text(json.dumps(value), encoding="utf-8")

def trusted_here():
    """Whether the launch's `--settings` trusts this directory for the session, as the real CLI honours it (E11): no
    dialog, and nothing written to `settings.json`. Every scratch directory is one the CLI never trusted."""
    if "--settings" not in argv:
        return False
    try:
        settings = json.loads(argv[argv.index("--settings") + 1])
    except (IndexError, ValueError):
        return False
    return os.getcwd() in {os.path.realpath(path) for path in settings.get("trustedWorkspaces", [])}


def tui():
    import tty
    source = argv[argv.index("--conversation") + 1]
    log("tui.jsonl", {"start": time.time(), "argv": argv, "env": dict(os.environ), "cwd": os.getcwd()})
    while mode == "slow_start" and not (kit / "release").exists():
        time.sleep(0.1)
    tty.setcbreak(0)
    transcript = [f"Antigravity CLI {version}", "Gemini 4 Hydrogen (Low)", os.getcwd(), "> Remember the code word.",
                  "SOURCE-TRANSCRIPT-MARK"]
    transcript += [f"  transcript line {i}" for i in range(240 if mode == "long_transcript" else 0)]
    block = ["> /fork", "  ⎿  Forked conversation.", f"     To go back, use: /resume {source}"]
    if mode == "stale_confirm":
        transcript += block
    # Sized for the 45-row pane: an older block that scrolls off when this step's block is added, and an older block,
    # followed by a later turn, that a redraw (the promotional box gone) brings back into view.
    if mode == "old_fork_scrolls":
        transcript += [f"  older line {i}" for i in range(200)] + block + [f"  later line {i}" for i in range(33)]
    if mode == "redraw_reveals":
        transcript += [f"  older line {i}" for i in range(200)] + block + ["> A later question", "  A later answer"]
        transcript += [f"  later line {i}" for i in range(34)]
    if mode in ("stale_exit", "stale_exit_only"):
        transcript += ["Resume with -c (or command below):", f"agy --conversation={plan['stale']}"]
    if mode == "quoted_menu":       # a reply quoting the vendor's menu, as this repository's conversations do
        transcript += ["  The completion menu reads:", ROW, HINT.strip()]
    state = {"typed": "", "fork": None, "promo": mode != "no_promo"}

    def screen():
        if mode == "trust" or not trusted_here() or (mode == "late_trust" and state["typed"]):
            return list(TRUST_DIALOG)
        rows = list(transcript)
        if mode == "open_notice":
            rows += ["⚠ Conversation already open", "  ⎿  When you opened this conversation it was already "
                     "open in another CLI instance on this machine."]
        if state["promo"]:
            rows += [" ┃ Introducing Gemini 4 Neon", " ┃ Our best balance of intelligence, cost, and latency.",
                     " ┃ esc to dismiss"]
        rows += [RULE, ("> " + state["typed"]).rstrip().ljust(PAD), RULE]
        menu = []
        if state["typed"] == "/fork":
            menu = MENUS.get(mode, [ROW, "", HINT])
        if state["typed"] == "/exit":
            menu = EXIT_MENUS.get(mode, ["> /exit  Exit the CLI", "", HINT])
        rows += [row.ljust(PAD) if row else row for row in menu]
        status = "esc to cancel" if menu or mode == "new_version_screen" else "? for shortcuts"
        return rows + [status + " " * 120 + "Gemini 4 Neon · low"]

    def draw(rows):
        sys.stdout.write("\x1b[H\x1b[2J" + "\n".join(rows))
        sys.stdout.flush()

    def finish(code):
        log("tui.jsonl", {"end": time.time(), "status": code})
        sys.exit(code)

    def enter():
        typed, state["typed"] = state["typed"], ""
        if typed == "/fork" and mode == "no_confirm":
            finish(1)
        if typed == "/fork" and mode in ("user_fork", "quoted_menu"):
            transcript.extend(["> /fork", "  Running the user command fork"])
            return
        if typed == "/fork" and mode == "redraw_reveals":
            state["promo"] = False
            return
        if typed == "/fork" and mode not in ("no_confirm_wait", "stale_confirm"):
            state["fork"] = str(uuid.uuid4())
            (store / f"{state['fork']}.db").write_text(
                (store / f"{source}.db").read_text() + json.dumps({"parent": source}) + "\n")
            transcript.extend(["> /fork", "  ⎿  Forked conversation.", f"     To go back, use: /resume {source}"])
        if typed == "/exit" and mode == "exit_user_cmd":
            transcript.extend(["> /exit-plan", "  Running the user command exit-plan"])
            return
        if typed == "/exit":
            if mode == "bad_exit":
                finish(1)
            if mode in ("no_exit_line", "stale_exit_only"):     # exits leaving its last screen as it was
                finish(0)
            named = {"exit_source": source, "stale_confirm": source, "exit_old": plan.get("old")}
            pair = [EXIT_PAIR, f"agy --conversation={named.get(mode, state['fork'])}"]
            draw(screen()[:-1] + [""] + pair + [""])    # the status row gives way to a blank row and the pair
            finish(0)

    signal.signal(signal.SIGWINCH, lambda *_: draw(screen()))
    draw(screen())
    while True:
        key = os.read(0, 1).decode()
        log("tui.jsonl", {"key": key})
        if key == "\n":
            enter()
        else:
            state["typed"] += key
        draw(screen())


# ---- The TUI of an interactive task turn: `agy --model M --effort E --dangerously-skip-permissions -i PROMPT` ----

STEP = 0.3          # seconds between two steps of a turn
WAIT = 5.0          # seconds of outstanding work (a background command, a timer, a subagent) and of a held end
APP = "app=antigravity"

def _b64(text):
    return base64.b64encode(text.encode()).decode()

AUTH = f"state=blocked:kind=auth:{APP}:msg={_b64('Sign in required')}"
IDLE = f"state=idle:{APP}"
WORKING = f"state=working:{APP}"
DONE = f"state=done:{APP}:msg={_b64('Task complete')}"
QUESTION = f"state=blocked:kind=question:{APP}:msg={_b64('Answer question')}"
UNKNOWN = f"state=stand-in-unknown:{APP}"
RUNNING_ROW, IDLE_ROW = "CASCADE_RUN_STATUS_RUNNING", "CASCADE_RUN_STATUS_IDLE"
ADDED = ("\n</USER_REQUEST>\n<ADDITIONAL_METADATA>\nThe current local time is the stand-in's. "
         "This text stands for what the CLI adds after the prompt.\n</ADDITIONAL_METADATA>")
SCHEMA = ("CREATE TABLE IF NOT EXISTS conversation_summaries (conversation_id TEXT PRIMARY KEY, status TEXT, "
          "not_fully_idle INTEGER, killed INTEGER, step_count INTEGER, last_user_input_step_index INTEGER, "
          "workspace_uris TEXT, parent_conversation_id TEXT, nesting_depth INTEGER)")
UPSERT = ("INSERT INTO conversation_summaries VALUES (?, ?, ?, 0, ?, -1, ?, ?, ?) ON CONFLICT(conversation_id) DO "
          "UPDATE SET status = excluded.status, not_fully_idle = excluded.not_fully_idle, "
          "step_count = excluded.step_count")
# Another `agy` start's reconciliation (`reconciled`): the row rewritten to idle and fully idle.
RECONCILE = ("import sqlite3, sys\nc = sqlite3.connect(sys.argv[1], timeout=5)\n"
             "c.execute(\"UPDATE conversation_summaries SET status = 'CASCADE_RUN_STATUS_IDLE', not_fully_idle = 0 "
             "WHERE conversation_id = ?\", (sys.argv[2],))\nc.commit()\nc.close()")
# `written_done`: a process in a session of its own writes a done sequence to the pane's terminal.
WRITE_TTY = "import os, sys\nfd = os.open(sys.argv[1], os.O_WRONLY)\nos.write(fd, sys.argv[2].encode())"
# `child_lock`: a child holds a new conversation's lock until its parent is gone.
HOLD_LOCK = ("import fcntl, os, sys, time\nparent = os.getppid()\nfd = os.open(sys.argv[1], os.O_RDWR | os.O_CREAT)\n"
             "fcntl.flock(fd, fcntl.LOCK_EX)\nwhile os.getppid() == parent: time.sleep(0.1)")


class Tui:
    """The TUI of an interactive task turn, as L3 recorded the real CLI (design, "The `agy` Client", *Live*).

    Read from the environment: `HOME` (the store is `$HOME/.gemini/antigravity-cli`), `STAND_IN_KIT` (a directory;
    the log `agy-tui-<name>.jsonl` and the release file `release-<name>`, which `Kit.release(name)` writes),
    `STAND_IN_NAME` (default `agy`), `STAND_IN_MODE` (default `ok`), `AGY_CLI_OSC7501`.

    - Status: with `AGY_CLI_OSC7501=on` it writes ESC `]7501;` value BEL to its terminal: blocked for sign-in for
      about a second at its start, then idle; working from the prompt on; done when nothing is outstanding; idle at
      the first key typed at its prompt after a done. Without the variable it writes none. Each status it sets is
      also logged (`{"status": value}`), so a test can tell its own from one written by another process.
    - Store: `conversations/<id>.db` (JSON lines, the first naming the workspace), `presence/<id>.lock` held open
      under an exclusive `flock` from half a second before the prompt is stored, and the transcript pair
      `brain/<id>/.system_generated/logs/transcript.jsonl` and `transcript_full.jsonl`, the same rows in each.
    - Index: `conversation_summaries.db`, SQLite in WAL mode, opened and closed for every write: `RUNNING` and
      `not_fully_idle` 1 while a turn runs, `IDLE` and 0 after it; `last_user_input_step_index` stays -1.
    - Terminal: a line typed during a turn runs as a turn of its own when the current one ends (with no done
      between); `/fork` moves its lock to a new conversation, `/resume <id>` moves it back (each logged as
      `{"holds": id}`); it stays alive until it is hung up (SIGHUP, SIGTERM or
      the loss of its terminal: exit 0); ended so while it asks a question, it first appends that call's result row
      with status `CANCELED` and writes the row idle.

    Trust: the trust dialog is shown, and nothing written, unless the launch's `--settings` trusts the directory for
    the session (`trusted_here`), as the real CLI does; `trust` shows it regardless, as a release that ignored the
    setting would.

    Modes (the first turn unless stated): `ok`; `block` (the reply waits for the release); `trust` (the trust dialog
    whatever the settings, no store write); `quote_trust` (the reply prints the dialog's sentence); `auth` (the
    status stays blocked for sign-in, no conversation); `exit_unstarted` (exits 1 before any write); `no_prompt` (the conversation and its lock,
    no input stored); `no_lock` (holds no lock); `child_lock` (holds none; a child it starts holds a new
    conversation's); `bg_after_end` (a background command in a session of its own: after the reply the status stays
    working, the row idle with `not_fully_idle` 1 and the screen shows `1 task(s)` for 5 s; then a `SYSTEM_MESSAGE`
    report, a turn of its own, done); `reconciled` (as `bg_after_end`, and 1 s into the wait another process rewrites
    the row to idle and fully idle); `timer` (as `bg_after_end`, the work a timer of its own, no process);
    `subagent` (as `timer`, the work a subagent's conversation at depth 1 naming its parent, with a database, an index
    row, a transcript starting on a system row, and no presence file); `daemon` (a child in a session of its own,
    300 s, that outlives it; done and fully idle while it runs); `early_done` (done after the reply while the row
    reads `not_fully_idle` 1 for 5 s, then a turn of its own); `written_done` (during a 5 s tool step a process in
    a session of its own writes a done value to the terminal); `no_status`; `unknown_state` (a state on no list after
    the reply); `bg_never` (working for ever after the reply, the row idle and not fully idle); `question` (the turn
    ends on a call of the ask tool, the status blocked with `kind=question`); `finish` (the turn ends on a reply whose
    only call is `finish` and that call's `DONE` result row); `no_row` (the index table and no row); `queued` (a line
    queued during the first turn, as if typed; done for 1 s before its turn); `index_replaced` (after the reply, done,
    and the index replaced coherently, its old log checkpointed and its `-wal` and `-shm` removed first, by a new
    file whose row reads running, the old file's staying idle; 5 s later a turn of its own); `compacted` (mid-turn
    `transcript.jsonl` is replaced by a shorter one, a `CHECKPOINT` row, then appended to); `exit_early` (exits 3
    after storing the input); `ignore_hup` (ignores SIGHUP and the loss of its terminal); `late_rows` (the store as the
    live CLI was seen to write it: the index row 1 s after the conversation's database and its lock, the transcript's
    input row 3 s after the lock).
    """

    def __init__(self):
        self.mode = os.environ.get("STAND_IN_MODE", "ok")
        self.kit = Path(os.environ["STAND_IN_KIT"])
        self.name = os.environ.get("STAND_IN_NAME", "agy")
        self.home = Path(os.environ["HOME"]) / ".gemini" / "antigravity-cli"
        self.index_path = self.home / "conversation_summaries.db"
        self.model = argv[argv.index("--model") + 1] if "--model" in argv else "stand-in"
        self.prompt = argv[argv.index("-i") + 1]
        self.on = os.environ.get("AGY_CLI_OSC7501") == "on" and self.mode != "no_status"
        self.cid, self.lock, self.status = None, None, None
        self.steps, self.lines, self.typed = 0, [], ""
        self.busy, self.tasks, self.asking = False, 0, False
        self.ending = False         # set before the first exit is raised: a later SIGHUP or SIGTERM changes nothing
        self.shown = [f"Antigravity CLI {version}", "Gemini 4 Hydrogen (Low)", os.getcwd()]

    # ---- the terminal ----

    def log(self, row):
        with open(self.kit / f"agy-tui-{self.name}.jsonl", "a", encoding="utf-8") as out:
            out.write(json.dumps({"pid": os.getpid(), **row}) + "\n")

    def out(self, text):
        try:
            os.write(1, text.encode())
        except OSError:
            self.hang_up()

    def emit(self, value):
        """Set the status; written to the terminal only when it changes and the variable is on."""
        if value == self.status:
            return
        self.status = value
        self.log({"status": value})
        if self.on:
            self.out(f"\x1b]7501;{value}\x07")

    def draw(self, rows=None):
        if rows is None:
            line = "esc to cancel" if self.busy else "? for shortcuts" + ("  1 task(s) · /tasks" if self.tasks else "")
            rows = self.shown[-36:] + [RULE, ("> " + self.typed).rstrip().ljust(PAD), RULE,
                                       line + " " * 100 + "Gemini 4 Neon · low"]
        self.out("\x1b[H\x1b[2J" + "\n".join(rows))

    def show(self, *rows):
        self.shown.extend(rows)
        self.draw()

    def hang_up(self):
        """The terminal is gone: exit 0 (`ignore_hup`: wait for a signal that ends it)."""
        while self.mode == "ignore_hup":
            signal.pause()
        self.exit(0)

    def key(self, char):
        self.log({"key": char})
        if self.status == DONE and not self.busy:
            self.emit(IDLE)             # the first key at the prompt after a done
        if char in "\r\n":
            line, self.typed = self.typed, ""
            if line.strip():
                self.lines.append(line)
        elif char in "\x7f\b":
            self.typed = self.typed[:-1]
        else:
            self.typed += char
        self.draw()

    def pause(self, seconds=None):
        """Read keys for `seconds`; with None, until a line is submitted."""
        deadline = None if seconds is None else time.monotonic() + seconds
        while seconds is not None or not self.lines:
            left = None if deadline is None else deadline - time.monotonic()
            if left is not None and left <= 0:
                return
            if not select.select([0], [], [], left)[0]:
                continue
            try:
                data = os.read(0, 64)
            except OSError:
                data = b""
            if not data:
                self.hang_up()
            for char in data.decode("utf-8", "replace"):
                self.key(char)

    # ---- the store and the index ----

    def logs(self, cid):
        return self.home / "brain" / cid / ".system_generated" / "logs"

    def index(self, status, not_fully_idle, cid=None, path=None, parent=None, depth=0):
        """One write of the index, on a connection opened and closed for it; `no_row` creates the table only."""
        connection = sqlite3.connect(path or self.index_path, timeout=5)
        try:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute(SCHEMA)
            if self.mode != "no_row":
                uris = json.dumps(["file://" + quote(os.getcwd())])
                connection.execute(UPSERT, (cid or self.cid, status, not_fully_idle, self.steps, uris, parent, depth))
            connection.commit()
        finally:
            connection.close()

    def record(self, kind, status="DONE", source="MODEL", cid=None, **fields):
        """Append a row to the conversation's transcript pair."""
        row = {"step_index": self.steps, "type": kind, "status": status, "source": source,
               "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"), **fields}
        self.steps += 1
        folder = self.logs(cid or self.cid)
        folder.mkdir(parents=True, exist_ok=True)
        for name in ("transcript.jsonl", "transcript_full.jsonl"):
            with open(folder / name, "a", encoding="utf-8") as out:
                out.write(json.dumps(row) + "\n")

    def create(self, cid, first=None):
        (self.home / "conversations").mkdir(parents=True, exist_ok=True)
        (self.home / "conversations" / f"{cid}.db").write_text(json.dumps(first or {"workspace": os.getcwd()}) + "\n")

    def hold(self, cid):
        """Hold `presence/<cid>.lock` open under an exclusive `flock`; the lock held before is released."""
        (self.home / "presence").mkdir(parents=True, exist_ok=True)
        fd = os.open(self.home / "presence" / f"{cid}.lock", os.O_RDWR | os.O_CREAT, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX)
        if self.lock is not None:
            os.close(self.lock)
        self.lock = fd
        self.log({"holds": cid})

    def start_conversation(self):
        self.cid = str(uuid.uuid4())
        self.create(self.cid)
        if self.mode == "child_lock":
            other = str(uuid.uuid4())
            self.create(other)
            (self.home / "presence").mkdir(parents=True, exist_ok=True)
            subprocess.Popen([sys.executable, "-c", HOLD_LOCK, str(self.home / "presence" / f"{other}.lock")])
        elif self.mode != "no_lock":
            self.hold(self.cid)

    # ---- turns ----

    def turn(self, text, first=False):
        self.busy = True
        self.emit(WORKING)
        self.show("> " + text)
        self.index(RUNNING_ROW, 1)
        self.record("USER_INPUT", source="USER_EXPLICIT", content=f"<USER_REQUEST>\n{text}{ADDED}")
        self.pause(STEP)
        if first and self.mode == "exit_early":
            self.exit(3)
        while first and self.mode == "block" and not (self.kit / f"release-{self.name}").exists():
            self.pause(0.05)
        special = FIRST.get(self.mode) if first else None
        (special or Tui.reply)(self)

    def answer(self, text="stand-in reply", calls=()):
        """A `PLANNER_RESPONSE` row; with `calls`, one that calls those tools."""
        fields = {"tool_calls": [{"name": name} for name in calls]} if calls else {}
        self.record("PLANNER_RESPONSE", model=self.model, input_tokens=12, output_tokens=3, cache_read_tokens=0,
                    **fields)
        self.show(f"  {text}" if not calls else f"  ● {', '.join(calls)}")
        self.pause(STEP)

    def tool(self, name):
        self.answer(calls=(name,))
        self.record("GENERIC")
        self.pause(STEP)

    def settle(self):
        """The end of a turn: the row idle and fully idle, then done, unless a typed line waits (`queued`: done for
        1 s first)."""
        self.busy = False
        self.index(IDLE_ROW, 0)
        if self.lines and self.mode != "queued":
            return
        self.emit(DONE)
        self.draw()
        if self.lines:
            self.pause(1.0)

    def reply(self):
        self.answer()
        self.settle()

    def outstanding(self, until):
        """After the reply: working, the row idle and not fully idle, the task line, until `until()` is true."""
        self.busy, self.tasks = False, 1
        self.index(IDLE_ROW, 1)
        self.draw()
        while not until():
            self.pause(0.1)
        self.tasks = 0

    def own_turn(self):
        """A report arrives as a `SYSTEM_MESSAGE` row and starts a turn of the session's own."""
        self.busy = True
        self.emit(WORKING)
        self.record("SYSTEM_MESSAGE", source="SYSTEM")
        self.index(RUNNING_ROW, 1)
        self.pause(STEP)
        self.reply()

    def serve(self):
        while True:
            self.pause()
            line = self.lines.pop(0).strip()
            if line == "/fork":
                self.fork()
            elif line.startswith("/resume "):
                self.cid = line.split(None, 1)[1]
                self.hold(self.cid)
                self.show("> " + line, "  ⎿  Resumed conversation.")
            else:
                self.turn(line)

    def fork(self):
        """`/fork`: a new conversation with the source's rows; the lock moves to it."""
        source, self.cid = self.cid, str(uuid.uuid4())
        self.create(self.cid, {"workspace": os.getcwd(), "parent": source})
        self.logs(self.cid).mkdir(parents=True, exist_ok=True)
        for name in ("transcript.jsonl", "transcript_full.jsonl"):
            (self.logs(self.cid) / name).write_bytes((self.logs(source) / name).read_bytes())
        self.index(IDLE_ROW, 0)
        self.hold(self.cid)
        self.show("> /fork", "  ⎿  Forked conversation.", f"     To go back, use: /resume {source}")

    def wait_forever(self):
        while True:
            self.pause()
            self.lines.clear()

    def main(self):
        if self.mode == "exit_unstarted":
            raise SystemExit(1)
        import tty
        signal.signal(signal.SIGHUP, signal.SIG_IGN if self.mode == "ignore_hup" else self.signalled)
        signal.signal(signal.SIGTERM, self.signalled)
        signal.signal(signal.SIGWINCH, lambda *_: self.draw())
        tty.setcbreak(0)
        self.log({"start": time.time(), "argv": argv, "env": dict(os.environ), "cwd": os.getcwd()})
        self.emit(AUTH)
        self.draw()
        if self.mode == "auth":
            self.wait_forever()
        self.pause(1.0)
        self.emit(IDLE)
        untrusted = self.mode == "trust" or not trusted_here()
        self.draw(TRUST_DIALOG if untrusted else None)
        if untrusted:
            self.wait_forever()
        self.start_conversation()
        if self.mode == "late_rows":
            self.pause(1.0)
            self.index(RUNNING_ROW, 1)
            self.pause(2.0)
        else:
            self.pause(0.5)         # the lock is held about half a second before the prompt is stored
        if self.mode == "no_prompt":
            self.index(IDLE_ROW, 0)
            self.wait_forever()
        self.turn(self.prompt, first=True)
        self.serve()

    def signalled(self, *_):
        if not self.ending:
            self.exit(0)

    def exit(self, code):
        """Exit with `code` through `end`. A hang-up loses the terminal first (the read sees its end) and the kernel's
        SIGHUP follows a moment later: once an exit is under way, that signal must not raise a second exit inside
        `end`, which would leave no end row."""
        self.ending = True
        raise SystemExit(code)

    def end(self):
        """On every exit: a question's call gets its `CANCELED` result row and the row reads idle."""
        for ending in (signal.SIGHUP, signal.SIGTERM):
            signal.signal(ending, signal.SIG_IGN)
        if self.asking:
            self.record("GENERIC", status="CANCELED")
            self.index(IDLE_ROW, 0)
        self.log({"end": time.time()})


def bg_after_end(tui, reconcile=False):
    """A background command in a session of its own; `reconcile`: another process rewrites the row 1 s into it."""
    tui.tool("run_command")
    tui.answer()
    command = subprocess.Popen([sys.executable, "-c", f"import time; time.sleep({WAIT})"], start_new_session=True)
    began, rewritten = time.monotonic(), []

    def over():
        if reconcile and not rewritten and time.monotonic() - began >= 1.0:
            subprocess.run([sys.executable, "-c", RECONCILE, str(tui.index_path), tui.cid], check=True)
            rewritten.append(True)
        return command.poll() is not None

    tui.outstanding(over)
    tui.own_turn()


def waited(tui, calls, before=lambda: None):
    """`timer` and `subagent`: a tool call, the reply, then work of its own outstanding for `WAIT` seconds."""
    tui.tool(calls)
    before()
    tui.answer()
    began = time.monotonic()
    tui.outstanding(lambda: time.monotonic() - began >= WAIT)
    tui.own_turn()


def subagent(tui):
    """A subagent's conversation at depth 1 naming its parent: a database, an index row, no presence file."""
    def start():
        sub = str(uuid.uuid4())
        tui.create(sub)
        tui.record("SYSTEM_MESSAGE", source="SYSTEM", cid=sub)
        tui.record("PLANNER_RESPONSE", cid=sub, model=tui.model, input_tokens=5, output_tokens=1, cache_read_tokens=0)
        tui.index(IDLE_ROW, 0, cid=sub, parent=tui.cid, depth=1)
    waited(tui, "invoke_subagent", start)


def daemon(tui):
    tui.tool("run_command")
    subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)"], start_new_session=True)
    tui.reply()


def held_end(tui):
    """`early_done`: done after the reply while the row reads not fully idle; then a turn of its own."""
    tui.answer()
    tui.busy = False
    tui.index(IDLE_ROW, 1)
    tui.emit(DONE)
    tui.pause(WAIT)
    tui.own_turn()


def written_done(tui):
    tui.answer(calls=("run_command",))
    subprocess.run([sys.executable, "-c", WRITE_TTY, os.ttyname(1), f"\x1b]7501;{DONE}\x07"],
                   start_new_session=True, check=True)
    tui.pause(WAIT)
    tui.record("GENERIC")
    tui.reply()


def unknown_state(tui):
    tui.answer()
    tui.busy = False
    tui.index(IDLE_ROW, 0)
    tui.emit(UNKNOWN)


def bg_never(tui):
    tui.answer()
    tui.outstanding(lambda: False)


def question(tui):
    tui.answer(calls=("ask_question",))
    tui.asking, tui.busy = True, False
    tui.emit(QUESTION)
    tui.show("? The agent asks a question")


def finish(tui):
    tui.answer(calls=("finish",))
    tui.record("GENERIC")
    tui.settle()


def queued(tui):
    tui.lines.append("a queued line")
    tui.reply()


def index_replaced(tui):
    """After the reply: done, and the index replaced by a new file whose row reads running. The replacement is coherent:
    the old file's log is checkpointed into it, and its `-wal` and `-shm` are removed by name before the new database
    is written."""
    tui.answer()
    tui.busy = False
    tui.index(IDLE_ROW, 0)
    tui.emit(DONE)
    connection = sqlite3.connect(tui.index_path, timeout=5)
    try:
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
    finally:
        connection.close()
    for suffix in ("-wal", "-shm"):
        Path(f"{tui.index_path}{suffix}").unlink(missing_ok=True)
    fresh = tui.index_path.with_name("conversation_summaries.new")
    tui.index(RUNNING_ROW, 1, path=fresh)
    os.replace(fresh, tui.index_path)
    tui.pause(WAIT)
    tui.own_turn()


def compacted(tui):
    """Mid-turn `transcript.jsonl` is replaced by a shorter file (one `CHECKPOINT` row), then appended to."""
    tui.tool("run_command")
    path = tui.logs(tui.cid) / "transcript.jsonl"
    tui.record("CHECKPOINT")
    checkpoint = path.read_text().splitlines()[-1]
    path.with_suffix(".new").write_text(checkpoint + "\n")
    os.replace(path.with_suffix(".new"), path)
    tui.pause(STEP)
    tui.reply()


FIRST = {"quote_trust": lambda tui: (tui.answer(TRUST_DIALOG[0]), tui.settle()),
         "bg_after_end": bg_after_end, "reconciled": lambda tui: bg_after_end(tui, reconcile=True),
         "timer": lambda tui: waited(tui, "schedule"), "subagent": subagent, "daemon": daemon,
         "early_done": held_end, "written_done": written_done, "unknown_state": unknown_state, "bg_never": bg_never,
         "question": question, "finish": finish, "queued": queued, "index_replaced": index_replaced,
         "compacted": compacted}


def interactive():
    tui = Tui()
    try:
        tui.main()
    finally:
        if tui.mode != "exit_unstarted":
            tui.end()


if argv == ["--version"]:
    print(version)
elif "-p" in argv:
    headless()
elif "-i" in argv and "--conversation" not in argv:
    interactive()
else:
    tui()
