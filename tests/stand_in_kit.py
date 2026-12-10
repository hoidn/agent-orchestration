"""A stand-in workflow kit: a parallel map of provider calls over the `claude`, `codex` and `agy` externs, then one
serial `claude` call, run through the public command line on a closed PATH.

`build_kit(root, clis)` writes `root/ws` (the workflow, manifests, inputs) and `root/bin` (one stand-in script
installed as `claude`, `codex` and `agy`). Item `i` of the map runs in `ws/reviews/item<i>` with the CLI `clis[i]`;
the serial call runs in `ws` and is named `serial`. `Kit.plan({name: mode})` selects each call's behavior; the plan
file is read at every launch, so a test can change it before `resume`. Modes:

- `ok` (default): write `reviews/<name>.md` and the result bundle naming it, exit 0; installed as `agy`, the
  bundle goes where the prompt's `- path:` line says, a relative path resolved against the launch directory, as
  `agy` 1.5.27 did in the review panel's first live check (the others use `ORCHESTRATOR_OUTPUT_BUNDLE_PATH`);
- `fail`: print to stderr and exit 3;
- `fail_escaped`: start a child in a session of its own, with no standard streams, that keeps the result locator
  (it waits for `Kit.release(name)`, at most 60 s), then fail as `fail`;
- `fail_locked`: remove every permission from its attempt directory, then fail as `fail` (a test restores the mode);
- `fail_first:<k>`: each of the call's first `k` launches behaves as `fail` (with open input, as
  `converse_exit_early`), later ones as `ok` (the launch number is
  the line count of `kit/argvs-<name>.jsonl`; `Kit.launches(name)` reads it);
- `missing`: write a result bundle naming `reviews/<name>-missing.md`, which it does not create, and exit 0;
- `block`: wait until `Kit.release(name)`, then succeed;
- `lines`: print two stdout lines, then block as above;
- `replay`: print the bytes `Kit.stream(name, data)` stored (a captured transport stream), then block as above;
- `descendant`: start a child that inherits stdout and stderr and outlives the leader (it waits for the same release,
  at most 60 s), then block as above;
- `stubborn`: as `descendant`, with the leader and the descendant ignoring SIGTERM (only SIGKILL ends them);
- `interrupt`: send SIGINT to its parent (the process running the orchestrator, for an in-process `main()`),
  then block;
- `converse`: Claude's stream input as gate G1a captured it (`tests/fixtures/providers/claude_stream_input/`): it
  prints a `system/init` line, then for each input line, as a turn, re-emits it with `isReplay`, answers in one
  `assistant` line and prints a `result` line (the fixture's key order) whose `user_message_uuids` list the lines the
  turn took up. It appends each input line it receives to `kit/received-<name>.jsonl`; at end of input it writes
  `kit/eof-<name>` (the number of `result` lines printed before it) and `kit/closed-at-eof-<name>` (`yes` when
  `messages/closed` exists beside its result locator), the report and the result bundle, and exits 0.
  Variants: `converse_block` (the first turn waits for `Kit.release(name)` and takes up the lines written meanwhile:
  one `result` for all of them), `converse_ignore_later` (answers the first line only), `converse_garbled` (prints
  an undecodable line for each input line and answers none), `converse_ignore_eof` (waits for the release after end
  of input), `converse_no_uuids` (its `result` lines carry no `user_message_uuids`), `converse_after_eof` (prints a line every 0.25 s for 2 s after end of input, then exits 0),
  `converse_exit_early` (exits 3 at its first input line, before any `result`), `converse_block_fail` (as
  `converse_block`, then exits 3 when released, before any `result`).
  Installed as `agy`, `converse` follows `agy`'s stream input as gate G2 captured it
  (`tests/fixtures/providers/agy_stream_input/`): an `init` line, then each input line runs a turn of its own (a
  `user_input` step, the reply as an `agent_response` step with its usage, a `result` whose `num_turns` and usage are
  cumulative over the launch), so a line written while `converse_block`'s first turn waits runs as the next turn
  with a `result` of its own; that second turn waits for `Kit.release(name)` too (`second=False` releases the
  first turn only). `converse_block_self` is `converse_block` with a turn the CLI starts by itself (a `result` with
  no `user_input` step) printed after the first turn, while the next line waits. A launch without input flags (a two-turn call's resumed launch) answers its one
  prompt (`agy`'s `-p` value, else stdin) in the session it resumes (`--resume`, `--conversation`), and writes
  `kit/closed-at-start-<name>` as above. Under input flags (`--input-format`), `ok` behaves as `converse`.

`claude --session-id ID` without `-p` is Claude's TUI: it runs `tests/fixtures/providers/fake_interactive_claude.py` (its modes are in
that module's docstring) with the call's name and mode (a mode it does not know is `ok`). A `-p` launch in a mode only the TUI has, or with `--resume ID`
in `ok` or after the call's TUI ran (`kit/tui-<name>`), runs as `converse`, whose stream names the resumed ID. Every launch also appends its arguments to
`kit/argvs-<name>.jsonl`, and the names of its environment's variables that begin `AGY_` to `kit/envs-<name>.jsonl`.

`agy -i PROMPT` without `--conversation` is `agy`'s TUI: the wrapper runs `tests/fixtures/providers/fake_agy.py` by `exec`
(its modes are in its `Tui` docstring; it reads and writes `$HOME/.gemini/antigravity-cli`), so the TUI is the pane
wrapper's one child; `agy --version` is answered by the same file, before any log. An `agy -p` launch after the call's
TUI ran, or with `--conversation` in `ok`, converses, its stream naming the conversation it resumes.

`codex` whose first argument is not `exec` is Codex's TUI: it runs `tests/fixtures/providers/fake_interactive_codex.py`
(its modes are in that module's docstring; it writes its rollouts under `CODEX_HOME`, else `$HOME/.codex`). A
`codex exec ... --json` launch in `ok`, in a mode only that TUI has, or after the call's TUI ran, reads its prompt from
stdin and prints a Codex-shaped stream: `thread.started` with a new id (or the id after `exec resume`),
`turn.started`, an `agent_message` item and `turn.completed`, whose `usage` is cumulative over the launches of one
thread (`kit/codex-usage-<id>.json`); then it writes the report and the result bundle, and exits 0.

Every launch writes its arguments to `kit/argv-<name>.json` first, and `kit/started-<name>` (its pid) after reading
stdin to EOF (a `converse` launch: after its `system/init` line) and after starting its descendant, so
`Kit.wait_started(name)` proves the call is running; `Kit.attempt_dir(name)` is the attempt directory of its latest launch. `start_cli(kit, *args)` starts `python -m orchestrator ARGS` in `ws` with `closed_path(bin)` and
returns the process; `resume_args(stderr)` reads the run's `resume` line back. `call_processes(kit)` lists the pids whose environment carries a result locator under `ws`
(the scan `orchestrator/workflow/evaluated/attempt_processes.py` uses); `kill_processes_under(workspace)` ends
those a killed run left under any workspace (a command's workspace-relative locator too).
"""
from __future__ import annotations

import hashlib
import json
import os
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from tests.agent_session_shims import closed_path

REPO = Path(__file__).parents[1]
TUI = REPO / "tests/fixtures/providers/fake_interactive_claude.py"
CODEX_TUI = REPO / "tests/fixtures/providers/fake_interactive_codex.py"
AGY_TUI = REPO / "tests/fixtures/providers/fake_agy.py"
CLIS = ("claude", "codex", "agy")
TEMPLATES = {"claude": "claude_unrestricted_workspace", "codex": "codex_unrestricted_workspace", "agy": "agy"}

WORKFLOW = '''\
(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule main) (export run)
  (defpath Report :kind relpath :under "reviews" :must-exist true)
  (defrecord Item (dir String) (cli String))
  (defworkflow run ((task String) (items List[Item])) -> Report
    (let* ((reports
             (list/map-effect ((r items)) :max 8 :parallel 4 :workspace r.dir
               (if (= r.cli "claude")
                 (provider-result providers.claude :prompt prompts.item :inputs (task r.dir)
                   :model "stand-in" :effort "low" :returns Report{timeout})
                 (if (= r.cli "codex")
                   (provider-result providers.codex :prompt prompts.item :inputs (task r.dir)
                     :model "stand-in" :effort "low" :returns Report{timeout})
                   (provider-result providers.agy :prompt prompts.item :inputs (task r.dir)
                     :model "stand-in" :effort "low" :returns Report{timeout}))))))
      (provider-result providers.claude :prompt prompts.serial :inputs (task reports)
        :model "stand-in" :effort "low" :returns Report{timeout}))))
'''

CONVERSE = r'''
import queue, re, threading, uuid
CLI = Path(sys.argv[0]).name
def strings(value):
    if isinstance(value, str):
        return [value]
    items = value.values() if isinstance(value, dict) else value if isinstance(value, list) else []
    return [text for item in items for text in strings(item)]
def result_locator(texts):
    """`agy` writes its result where its prompt's `- path:` line says, a relative path resolved against its own
    working directory (agy 1.5.27, review panel L1); the others use ORCHESTRATOR_OUTPUT_BUNDLE_PATH."""
    named = [path for text in texts for path in re.findall(r"^- path: (.+)$", text, re.M)]
    if CLI != "agy" or not named:
        return Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"])
    (Path.cwd() / named[-1]).parent.mkdir(parents=True, exist_ok=True)
    return Path.cwd() / named[-1]
def resumed(flag, default):
    return sys.argv[sys.argv.index(flag) + 1] if flag in sys.argv else default
SID = resumed("--resume", "00000000-0000-4000-8000-00000000c0de")
CID = resumed("--conversation", "stand-in-conversation-c0de")         # `agy`'s conversation id
USAGE = {"input_tokens": 3, "output_tokens": 1, "thinking_tokens": 0, "cache_read_tokens": 0, "total_tokens": 4}
printed = []        # the result lines printed so far
def emit(event):
    sys.stdout.write(json.dumps(event) + "\n")
    sys.stdout.flush()
steps = []          # the `agy` step indices printed so far
def agy_step(kind, **fields):
    steps.append(len(steps))
    emit({"event": "step_update", "step_update": {"conversation_id": CID, "step_index": steps[-1], "state": "DONE",
          "step_type": kind, **fields}})
def answer_agy(self_started=False):
    """One `agy` turn, as G2 captured it: its `result` covers the launch (`num_turns`, usage). A turn the CLI starts
    by itself has no `user_input` step."""
    if not self_started:
        agy_step("user_input")
    turn = len(printed) + 1
    text = f"{name}: {'own turn' if self_started else 'reply'} {turn}"
    agy_step("agent_response", text_delta=text + "\n", duration_seconds=0.1, usage=USAGE)
    printed.append(text)        # before the line: a reader of the line may close the input at once
    emit({"event": "result", "result": {"conversation_id": CID, "status": "SUCCESS", "response": text + "\n",
          "duration_seconds": 0.1, "num_turns": turn, "usage": {key: value * turn for key, value in USAGE.items()}}})
def answer(batch, turn):
    if CLI == "agy":
        return answer_agy()
    for line in batch:
        emit({"type": "user", "message": line["message"], "session_id": SID, "parent_tool_use_id": None,
              "uuid": line["uuid"], "isReplay": True})
    text = f"{name}: reply {turn}"
    emit({"type": "assistant", "message": {"model": "stand-in", "id": f"msg_{turn}", "type": "message",
          "role": "assistant", "content": [{"type": "text", "text": text}], "usage": {"input_tokens": 1,
          "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0, "output_tokens": 1}},
          "parent_tool_use_id": None, "session_id": SID, "uuid": str(uuid.uuid4()),
          "user_message_uuid": batch[0]["uuid"], "user_message_uuids": [line["uuid"] for line in batch]})
    printed.append(text)        # before the line: a reader of the line may close the input at once
    result = {"duration_api_ms": 1, "session_id": SID, "total_cost_usd": 0.0, "modelUsage": {"stand-in": {
              "inputTokens": 1, "outputTokens": 1, "cacheReadInputTokens": 0, "cacheCreationInputTokens": 0}},
              "is_error": False, "subtype": "success", "result": text, "type": "result", "uuid": str(uuid.uuid4()),
              "user_message_uuids": [line["uuid"] for line in batch]}
    if mode == "converse_no_uuids":
        del result["user_message_uuids"]
    emit(result)
def converse():
    """Claude's stream input as G1a captured it, by `mode`: see the module docstring."""
    lines, received = queue.Queue(), kit / f"received-{name}.jsonl"
    def read():
        for raw in iter(sys.stdin.buffer.readline, b""):
            with received.open("ab") as log:
                log.write(raw)
            lines.put(raw)
        (kit / f"eof-{name}").write_text(str(len(printed)))     # the result lines printed before end of input
        closed = Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).parent / "messages" / "closed"
        (kit / f"closed-at-eof-{name}").write_text("yes" if closed.exists() else "no")
        lines.put(None)
    if "--input-format" in sys.argv:
        threading.Thread(target=read, daemon=True).start()
    else:       # a one-shot launch (a two-turn call's resumed launch): its prompt, from argv or stdin, is one line
        closed = Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).parent / "messages" / "closed"
        (kit / f"closed-at-start-{name}").write_text("yes" if closed.exists() else "no")
        text = resumed("-p", "") if CLI == "agy" else sys.stdin.read()
        lines.put(json.dumps({"type": "user", "message": {"role": "user", "content": text},
                              "uuid": str(uuid.uuid4())}).encode())
        lines.put(None)
    (kit / f"attempt-{name}").write_text(os.path.abspath(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]))
    if CLI == "agy":
        emit({"event": "init", "conversation_id": CID, "init": {"model": "stand-in", "permission_mode": "always-proceed"}})
    else:
        emit({"type": "system", "subtype": "init", "session_id": SID, "uuid": str(uuid.uuid4())})
    (kit / f"started-{name}").write_text(str(os.getpid()))
    turns, raw, texts = 0, lines.get(), []
    while raw is not None:
        texts.extend(strings(json.loads(raw)) if raw.strip().startswith(b"{") else [])
        if mode == "converse_exit_early":
            os._exit(3)         # the reader thread still holds stdin
        if mode == "converse_garbled":
            print("not json", flush=True)
        batch = [json.loads(raw)]
        turns += 1
        blocking = mode in ("converse_block", "converse_block_self", "converse_block_fail")
        if CLI == "agy" and blocking and turns == 2:    # the queued line's own turn waits for the second release
            wait_release(3600, release2)
        if blocking and turns == 1:     # Claude: the lines written meanwhile join this turn
            wait_release(3600)
            while CLI != "agy" and not lines.empty():
                more = lines.get()
                if more is None:
                    lines.put(None)
                    break
                batch.append(json.loads(more))
            if mode == "converse_block_fail":   # the turn the operator wrote into ends in a failure
                os._exit(3)
        if not (mode == "converse_garbled" or (mode == "converse_ignore_later" and turns > 1)):
            answer(batch, turns)
        if CLI == "agy" and mode == "converse_block_self" and turns == 1:
            answer_agy(self_started=True)       # a turn of its own while the next line waits
        raw = lines.get()
    if mode == "converse_ignore_eof":
        wait_release(3600)
    for turn in range(8 if mode == "converse_after_eof" else 0):     # turns of its own, as a background task's
        time.sleep(0.25)
        emit({"type": "assistant", "message": {"model": "stand-in", "id": f"msg_after_{turn}", "type": "message",
              "role": "assistant", "content": [{"type": "text", "text": f"{name}: after {turn}"}]},
              "parent_tool_use_id": None, "session_id": SID, "uuid": str(uuid.uuid4())})
    report = Path("reviews") / f"{name}.md"
    (root / report).write_text(f"{name} done\n")
    result_locator(texts).write_text(json.dumps(str(report)))
    sys.exit(0)
'''

CODEX_EXEC = r'''
CODEX_TUI_MODES = {"dialog", "exit_unstarted", "exit_early", "abort", "self_start", "late_item", "settings_only",
                   "unknown_after_end", "work_after_end", "subagent", "subagent_late", "subagent_never",
                   "foreign_thread", "switch", "decoy", "child_writer", "handed_off", "ignore_hup", "torn", "garbled"}
CODEX_OWN = {"input_tokens": 3, "cached_input_tokens": 0, "cache_write_input_tokens": 0, "output_tokens": 1,
             "reasoning_output_tokens": 0}
def codex_exec():
    """`codex exec [resume ID] --json`: the prompt from stdin; a Codex-shaped stream for a new thread or the resumed
    one, whose `turn.completed.usage` is cumulative over the thread's launches (as codex-cli 0.172.0 reports it);
    then the report and the result bundle."""
    sys.stdin.read()
    thread = sys.argv[3] if sys.argv[2:3] == ["resume"] else str(uuid.uuid4())
    totals = kit / f"codex-usage-{thread}.json"
    before = json.loads(totals.read_text()) if totals.exists() else {}
    usage = {key: before.get(key, 0) + value for key, value in CODEX_OWN.items()}
    totals.write_text(json.dumps(usage))
    (kit / f"attempt-{name}").write_text(os.path.abspath(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]))
    (kit / f"started-{name}").write_text(str(os.getpid()))
    for event in ({"type": "thread.started", "thread_id": thread}, {"type": "turn.started"},
                  {"type": "item.completed", "item": {"id": "item_0", "type": "agent_message", "text": f"{name}: done"}},
                  {"type": "turn.completed", "usage": usage}):
        emit(event)
    report = Path("reviews") / f"{name}.md"
    (root / report).write_text(f"{name} done\n")
    Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps(str(report)))
    sys.exit(0)
'''

STAND_IN = r'''import json, os, signal, subprocess, sys, time
from pathlib import Path
root = Path(os.environ.get("ORCHESTRATOR_WORKSPACE_ROOT") or os.getcwd())
name = "serial" if Path.cwd() == root else Path.cwd().name
kit = Path(os.environ["STAND_IN_KIT"])
mode = json.loads((kit / "plan.json").read_text()).get(name, "ok")
AGY = Path(sys.argv[0]).name == "agy"
if AGY and sys.argv[1:] == ["--version"]:
    if mode == "signal_at_version":     # the run's signal arrives while `agy --version` runs (its parent: the run)
        (kit / f"version-{name}").write_text(str(os.getppid()))
        os.kill(os.getppid(), signal.SIGINT)
        time.sleep(10)
    os.execv(sys.executable, [sys.executable, AGY_TUI, "--version"])
(kit / f"argv-{name}.json").write_text(json.dumps(sys.argv[1:]))
with (kit / f"argvs-{name}.jsonl").open("a") as argvs:
    argvs.write(json.dumps(sys.argv[1:]) + "\n")
if mode.startswith("fail_first:"):     # the first k launches of the call fail, later ones succeed
    launch = len((kit / f"argvs-{name}.jsonl").read_text().splitlines())
    failing = "converse_exit_early" if "--input-format" in sys.argv else "fail"     # open input: exit at its prompt
    mode = failing if launch <= int(mode.split(":", 1)[1]) else "ok"
with (kit / f"envs-{name}.jsonl").open("a") as envs:     # the `AGY_` names each launch's environment holds
    envs.write(json.dumps(sorted(key for key in os.environ if key.startswith("AGY_"))) + "\n")
TUI_MODES = {"dialog", "exit_unstarted", "interrupted", "bg_after_end", "bg_during_turn", "bg_never", "no_registry",
             "unknown_status", "peer", "switch", "exit_early", "ignore_hup", "torn", "garbled", "slow_busy",
             "exit_after_prompt", "pre_row", "short_idle", "exit_after_end", "registry_gone"}
tui_ran = (kit / f"tui-{name}").exists()       # the call's task turn ran in the TUI: its resumed launch converses
if "-p" in sys.argv[1:] and (mode in TUI_MODES or ((mode == "ok" or tui_ran) and "--resume" in sys.argv)
                             or (AGY and (tui_ran or (mode == "ok" and "--conversation" in sys.argv)))):
    mode = "converse"       # a headless launch of a TUI call, or a resumed one: an answered stream
release, release2 = kit / f"release-{name}", kit / f"release2-{name}"
def wait_release(limit, path=release):
    deadline = time.monotonic() + limit
    while not path.exists() and time.monotonic() < deadline:
        time.sleep(0.05)
''' + CONVERSE + CODEX_EXEC + r'''
tui = {"claude": TUI if "--session-id" in sys.argv and "-p" not in sys.argv else None,
       "codex": CODEX_TUI if sys.argv[1:2] != ["exec"] else None,
       "agy": AGY_TUI if "-i" in sys.argv and "--conversation" not in sys.argv else None}.get(CLI)
if tui is not None:     # the CLI's TUI, any mode
    (kit / f"tui-{name}").write_text(str(os.getpid()))
    os.environ.update(STAND_IN_NAME=name, STAND_IN_MODE=mode)
    os.execv(sys.executable, [sys.executable, tui, *sys.argv[1:]])
if CLI == "codex" and "--json" in sys.argv and (mode in CODEX_TUI_MODES or mode == "ok" or tui_ran):
    codex_exec()
if mode.startswith("converse") or (mode == "ok" and "--input-format" in sys.argv):
    converse()
sys.stdin.read()
if mode == "stubborn":      # the leader and its descendant (which inherits the disposition) ignore SIGTERM
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
child = None
if mode in {"descendant", "stubborn"}:
    child = subprocess.Popen([sys.executable, "-c", "import sys, time\n"
        "from pathlib import Path\n"
        "deadline = time.monotonic() + 60\n"
        "while not Path(sys.argv[1]).exists() and time.monotonic() < deadline: time.sleep(0.05)", str(release)])
(kit / f"attempt-{name}").write_text(os.path.abspath(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]))
(kit / f"started-{name}").write_text(str(os.getpid()))      # after the descendant exists
if mode == "interrupt":     # an in-process caller's Ctrl-C: SIGINT to the process that runs the orchestrator
    os.kill(os.getppid(), signal.SIGINT)
if mode == "fail_escaped":     # a child in a session of its own keeps the result locator; the leader exits 3
    subprocess.Popen([sys.executable, "-c", "import sys, time\nfrom pathlib import Path\n"
        "deadline = time.monotonic() + 60\n"
        "while not Path(sys.argv[1]).exists() and time.monotonic() < deadline: time.sleep(0.05)", str(release)],
        start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
if mode == "fail_locked":       # the agent took every permission from its attempt directory, then its CLI failed
    os.chmod(Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).parent, 0)
if mode in {"fail", "fail_escaped", "fail_locked"}:
    print(f"{name}: stand-in failure", file=sys.stderr, flush=True)
    sys.exit(3)
if mode == "lines":
    print(f"{name}: line one", flush=True)
    print(f"{name}: line two", flush=True)
if mode == "replay":
    sys.stdout.buffer.write((kit / f"stream-{name}").read_bytes())
    sys.stdout.flush()
if mode in {"block", "lines", "replay", "descendant", "stubborn", "interrupt"}:
    wait_release(3600)
if child is not None:
    child.wait()
if mode == "missing":
    Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps(f"reviews/{name}-missing.md"))
    sys.exit(0)
report = Path("reviews") / f"{name}.md"
(root / report).write_text(f"{name} done\n")
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps(str(report)))
'''


@dataclass(frozen=True)
class Kit:
    root: Path

    @property
    def ws(self) -> Path:
        return self.root / "ws"

    @property
    def bin(self) -> Path:
        return self.root / "bin"

    @property
    def control(self) -> Path:
        return self.root / "kit"

    def plan(self, modes: dict[str, str]) -> None:
        (self.control / "plan.json").write_text(json.dumps(modes), encoding="utf-8")

    def stream(self, name: str, data: bytes) -> None:
        (self.control / f"stream-{name}").write_bytes(data)

    def release(self, name: str, *, second: bool = True) -> None:
        """Release `name`'s wait; with `second`, also an `agy` blocking stand-in's second turn."""
        for marker in ("release", "release2") if second else ("release",):
            (self.control / f"{marker}-{name}").write_text("", encoding="utf-8")

    def wait_started(self, *names: str, process: subprocess.Popen | None = None, timeout: float = 60) -> None:
        deadline = time.monotonic() + timeout
        while not all((self.control / f"started-{name}").exists() for name in names):
            if process is not None and process.poll() is not None:
                raise AssertionError(f"the run exited {process.returncode} before {names} started")
            if time.monotonic() > deadline:
                raise AssertionError(f"{names} did not start within {timeout} s")
            time.sleep(0.05)

    def attempt_dir(self, name: str) -> Path:
        """The attempt directory of the latest launch of `name` (the directory of its result locator)."""
        return Path((self.control / f"attempt-{name}").read_text()).parent

    def sent_as_digested(self, name: str) -> bytes:
        """The prompt `name`'s latest attempt was sent (`prompt.txt`), with its absolute result path put back in the
        workspace-relative form the run digested; checked against the `prompt` input part of that attempt's
        `started` row, so the delivered prompt differs from the digested one in that path alone."""
        attempt = self.attempt_dir(name)
        absolute = str(attempt / "result.json")
        digested = (attempt / "prompt.txt").read_bytes().replace(
            absolute.encode(), os.path.relpath(absolute, self.ws).encode())
        (run,) = (self.ws / ".orchestrate" / "runs").iterdir()
        (started,) = [row for row in map(json.loads, (run / "memo.jsonl").read_text().splitlines())
                      if row["record"] == "started" and run / row["result_path"] == attempt / "result.json"]
        assert "sha256:" + hashlib.sha256(digested).hexdigest() == started["input_parts"]["prompt"]
        return digested

    def launches(self, name: str) -> int:
        """How many times `name` was launched (the lines of `kit/argvs-<name>.jsonl`)."""
        argvs = self.control / f"argvs-{name}.jsonl"
        return len(argvs.read_text().splitlines()) if argvs.exists() else 0

    def forget_starts(self) -> None:
        for marker in self.control.glob("started-*"):
            marker.unlink()


def build_kit(root: Path, clis: tuple[str, ...] = CLIS, *, metered: bool = False, plain: bool = False,
              timeout_sec: int | None = None) -> Kit:
    """The kit under `root`. Every extern binds the bare built-in name, which launches its metered twin (design M1);
    `metered` binds the explicit `<template>_metered` name, `plain` the unmetered `<template>_plain`."""
    kit = Kit(root)
    for directory in (kit.bin, kit.control, kit.ws / "reviews"):
        directory.mkdir(parents=True, exist_ok=True)
    for cli in CLIS:
        (kit.bin / cli).write_text(f"#!{sys.executable}\nTUI = {str(TUI)!r}\nCODEX_TUI = {str(CODEX_TUI)!r}\n"
                                   f"AGY_TUI = {str(AGY_TUI)!r}\n" + STAND_IN, encoding="utf-8")
        (kit.bin / cli).chmod(0o700)
    items = [{"dir": f"reviews/item{index}", "cli": cli} for index, cli in enumerate(clis)]
    for item in items:
        (kit.ws / item["dir"]).mkdir()
    timeout = "" if timeout_sec is None else f" :timeout-sec {timeout_sec}"
    (kit.ws / "main.orc").write_text(WORKFLOW.replace("{timeout}", timeout), encoding="utf-8")
    suffix = "_metered" if metered else "_plain" if plain else ""
    (kit.ws / "providers.json").write_text(json.dumps(
        {f"providers.{cli}": TEMPLATES[cli] + suffix for cli in CLIS}), encoding="utf-8")
    (kit.ws / "prompts.json").write_text(json.dumps(
        {"prompts.item": {"asset_file": "item.md"}, "prompts.serial": {"asset_file": "serial.md"}}), encoding="utf-8")
    (kit.ws / "item.md").write_text("Review one item.\n", encoding="utf-8")
    (kit.ws / "serial.md").write_text("Combine the reviews.\n", encoding="utf-8")
    (kit.ws / "inputs.json").write_text(json.dumps({"task": "stand-in", "items": items}), encoding="utf-8")
    kit.plan({})
    return kit


def start_cli(kit: Kit, *arguments: str, stdin=subprocess.DEVNULL) -> subprocess.Popen:
    """`python -m orchestrator ARGUMENTS` in the kit's workspace, on a PATH that reaches only the stand-ins."""
    env = {**os.environ, "PATH": closed_path(kit.bin), "PYTHONPATH": str(REPO), "PYTHONDONTWRITEBYTECODE": "1",
           "STAND_IN_KIT": str(kit.control)}
    return subprocess.Popen([sys.executable, "-B", "-m", "orchestrator", *arguments], cwd=kit.ws, env=env,
                            stdin=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


RUN = ("run", "main.orc", "--input-file", "inputs.json")


def resume_lines(stderr: str) -> list[str]:
    return [line for line in stderr.splitlines() if line.split(None, 1)[:1] == ["resume"]]


def resume_args(stderr: str) -> list[str]:
    """The arguments after the launcher in the one `resume` line of `stderr`: `resume RUN_ID [...]`."""
    (line,) = resume_lines(stderr)
    words = line.split()[1:]
    return words[words.index("resume"):]


def call_processes(kit: Kit) -> list[int]:
    """Live pids (not zombies) whose ORCHESTRATOR_OUTPUT_BUNDLE_PATH lies under the kit's workspace."""
    return processes_under(kit.ws)


def processes_under(workspace: Path) -> list[int]:
    """Live pids (not zombies) whose ORCHESTRATOR_OUTPUT_BUNDLE_PATH lies under `workspace`: an absolute locator
    there (a provider call's), or the workspace-relative `.orchestrate/runs/<run id>/effects/...` of a run of
    `workspace/.orchestrate/runs` (a command's, as `commands.launch_command` sets it)."""
    variable = b"ORCHESTRATOR_OUTPUT_BUNDLE_PATH="
    needle = variable + str(workspace).encode() + b"/"
    runs = [variable + f".orchestrate/runs/{run.name}/effects/".encode()
            for run in (workspace / ".orchestrate" / "runs").glob("*")]
    found = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            variables = (entry / "environ").read_bytes().split(b"\0")
        except OSError:
            continue
        if any(value.startswith((needle, *runs)) for value in variables):
            found.append(int(entry.name))
    return found


def kill_processes_under(workspace: Path, timeout: float = 10) -> list[int]:
    """SIGKILL the calls a killed run under `workspace` left running (a call runs in its own process group, so
    killing the run's group does not reach it); the pids still alive after `timeout` seconds (empty once ended)."""
    for pid in processes_under(workspace):
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    deadline = time.monotonic() + timeout
    while (alive := processes_under(workspace)) and time.monotonic() < deadline:
        time.sleep(0.1)
    return alive


def kill_call_processes(kit: Kit) -> None:
    """Test teardown: SIGKILL whatever a failed test left running."""
    kill_processes_under(kit.ws, timeout=0)


def wait_no_call_processes(kit: Kit, timeout: float = 10) -> list[int]:
    """The call processes still alive after `timeout` seconds (empty once they have all ended)."""
    deadline = time.monotonic() + timeout
    while (alive := call_processes(kit)) and time.monotonic() < deadline:
        time.sleep(0.1)
    return alive
