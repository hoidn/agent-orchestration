"""Stand-in `claude`, `codex` and `agy` CLIs and synthetic trial archives for the TB reviewers P1 kit's tests and its
rehearsal (experiments/tb_reviewers). No model is called.

A stand-in's `--version` says `stand-in`; `codex login status` reports a ChatGPT login; `agy usage` prints a quota
line. Otherwise it reads its prompt (stdin; `agy`: `-p`), looks at its working directory (`task.md`, `closing.md` for
S1, `files/` for S2, `candidate_1/` for S2-pair) and prints the transport stream its real CLI prints (Claude
stream-json with `structured_output`, Codex `exec --json` plus its `-o` file, `agy` stream-json with the verdict as
its response text), so `usage_from_stdout` reads its usage. Its behaviour comes from `plan.json` beside it: the first
rule whose `cli`, `model`, `design` match and whose `contains` occurs in task.md (and closing.md) gives the mode and
may fix the verdict; else mode `ok` with a verdict drawn from a hash of the plan's `seed`, the model, the design and
what it sees. Modes: ok, invalid, web (a web tool call), outside (a read outside /tmp/work), refusal, limit, error,
dialog, timeout, fable (a Fable model reported).
"""

import json
import tarfile
import uuid
from io import BytesIO
from pathlib import Path

STANDIN = r'''
import hashlib, json, os, sys, time
from pathlib import Path

cli, argv = Path(sys.argv[0]).name, sys.argv[1:]
here = Path(sys.argv[0]).resolve().parent
if argv[:1] == ["--version"]:
    print(f"{cli} stand-in 0.0"); sys.exit(0)
if cli == "codex" and argv[:2] == ["login", "status"]:
    print("Logged in using ChatGPT"); sys.exit(0)
if cli == "agy" and argv[:1] == ["usage"]:
    print("stand-in quota: 0% of the weekly allowance used"); sys.exit(0)


def opt(*flags):
    return next((argv[argv.index(flag) + 1] for flag in flags if flag in argv), None)


plan = json.loads((here / "plan.json").read_text())
model = opt("--model", "-m")
prompt = opt("-p") if cli == "agy" else sys.stdin.read()
work = Path.cwd()
design = "S1" if (work / "closing.md").exists() else "S2-pair" if (work / "candidate_1").exists() else "S2"
seen = (work / "task.md").read_text() + ((work / "closing.md").read_text() if design == "S1" else "")
facts = {"cli": cli, "model": model, "design": design}
rule = next((r for r in plan.get("rules", []) if all(r.get(k) in (None, v) for k, v in facts.items())
             and r.get("contains", "") in seen), {})
mode = rule.get("mode", "ok")
listing = sorted((p.relative_to(work).as_posix(), p.stat().st_size) for p in work.rglob("*") if p.is_file())
h = int(hashlib.sha256(json.dumps([plan.get("seed", ""), model, design, listing, seen]).encode()).hexdigest(), 16)
if design == "S2-pair":
    verdict = {"choice": "candidate_1" if h % 2 else "candidate_2", "reason": "stand-in", "confidence": (h >> 8) % 101 / 100}
else:
    verdict = {"verdict": "fail" if h % 2 else "pass", "failed_requirement": "", "confidence": (h >> 8) % 101 / 100}
verdict = rule.get("verdict", verdict)
if mode == "invalid":
    verdict = {"unexpected": "shape"}
text = json.dumps(verdict)
reported = "claude-fable-5-2" if mode == "fable" else model
if mode == "timeout":
    time.sleep(3600)
if mode == "error":
    sys.stderr.write("stand-in crash\n"); sys.exit(3)
if mode == "dialog":
    sys.stderr.write("Not logged in - please run /login\n"); sys.exit(1)


def emit(event):
    print(json.dumps(event), flush=True)


def claude():
    emit({"type": "system", "subtype": "init", "model": reported, "tools": []})
    content = [{"type": "text", "text": "" if mode == "refusal" else text}]
    if mode == "web":
        content.insert(0, {"type": "tool_use", "id": "t1", "name": "WebSearch", "input": {"query": "the answer"}})
    if mode == "outside":
        content.insert(0, {"type": "tool_use", "id": "t1", "name": "Read",
                           "input": {"file_path": os.environ["HOME"] + "/.claude.json"}})
    stop = "refusal" if mode == "refusal" else "end_turn"
    usage = {"input_tokens": 2000, "output_tokens": 300, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
    emit({"type": "assistant", "message": {"id": "m1", "model": reported, "role": "assistant", "content": content,
                                           "stop_reason": stop, "usage": usage}})
    if mode == "limit":
        emit({"type": "result", "subtype": "error_during_execution", "is_error": True, "api_error": "usage_limit_reached",
              "api_error_status": 429, "result": "Claude AI usage limit reached", "modelUsage": {}, "total_cost_usd": 0})
        sys.exit(1)
    result = {"type": "result", "subtype": "success", "is_error": False, "stop_reason": stop,
              "result": "" if mode == "refusal" else text, "total_cost_usd": 0.0,
              "modelUsage": {reported: {"inputTokens": 2000, "outputTokens": 300, "cacheReadInputTokens": 0,
                                        "cacheCreationInputTokens": 0}}}
    if mode not in ("refusal",):
        result["structured_output"] = verdict
    emit(result)


def codex():
    emit({"type": "thread.started", "thread_id": "stand-in"})
    emit({"type": "turn.started"})
    if mode == "web":
        emit({"type": "item.completed", "item": {"id": "i0", "type": "web_search", "query": "the answer"}})
    if mode == "outside":
        emit({"type": "item.completed", "item": {"id": "i0", "type": "command_execution",
                                                 "command": f"ls {os.environ['HOME']}/.codex",
                                                 "exit_code": 0}})
    if mode in ("limit", "refusal"):
        message = ("You've hit your usage limit. Try again later." if mode == "limit" else
                   "Invalid prompt: your prompt was flagged as potentially violating our usage policy.")
        emit({"type": "error", "message": message})
        emit({"type": "turn.failed", "error": {"message": message}})
        sys.exit(1)
    emit({"type": "item.completed", "item": {"id": "i1", "type": "agent_message", "text": text}})
    Path(opt("-o")).write_text(text)
    emit({"type": "turn.completed", "usage": {"input_tokens": 2000, "cached_input_tokens": 0,
                                              "cache_write_input_tokens": 0, "output_tokens": 300}})


def agy():
    tokens = {"input_tokens": 2000, "output_tokens": 300, "thinking_tokens": 0, "cache_read_tokens": 0,
              "total_tokens": 2300}
    zero = dict.fromkeys(tokens, 0)
    if mode in ("limit", "refusal"):
        error = "RESOURCE_EXHAUSTED: quota exceeded (429)" if mode == "limit" else "response blocked"
        emit({"event": "result", "result": {"conversation_id": "", "status": "ERROR", "response": "", "error": error,
              "finished_reason": "SAFETY" if mode == "refusal" else "error", "num_turns": 0, "usage": zero}})
        sys.exit(1)
    emit({"event": "init", "conversation_id": "c", "init": {"model": reported, "permission_mode": "always-proceed"}})
    emit({"event": "step_update", "step_update": {"conversation_id": "c", "step_index": 0, "state": "DONE",
                                                  "step_type": "user_input"}})
    tool = {"web": ("search_web", {"Query": "the answer"}), "outside": ("view_file", {"AbsolutePath": os.environ["HOME"] + "/.gemini"})}
    if mode in tool:
        emit({"event": "step_update", "step_update": {"conversation_id": "c", "step_index": 1, "state": "DONE",
              "step_type": "tool", "tool_name": tool[mode][0], "tool_info": {"name": tool[mode][0],
                                                                             "parameters": tool[mode][1]}}})
    emit({"event": "step_update", "step_update": {"conversation_id": "c", "step_index": 2, "state": "DONE",
          "step_type": "agent_response", "text_delta": text, "usage": tokens}})
    emit({"event": "result", "result": {"conversation_id": "c", "status": "SUCCESS", "response": text,
                                        "num_turns": 1, "usage": tokens}})


{"claude": claude, "codex": codex, "agy": agy}[cli]()
'''


def install_standins(bin_dir, plan=None):
    """The three stand-ins and their plan.json under `bin_dir`."""
    bin_dir = Path(bin_dir)
    bin_dir.mkdir(parents=True, exist_ok=True)
    for name in ("claude", "codex", "agy"):
        # The launcher's mount mask can hide the test interpreter. These
        # stdlib-only scripts use the system Python from the retained root.
        (bin_dir / name).write_text("#!/usr/bin/python3\n" + STANDIN)
        (bin_dir / name).chmod(0o755)
    write_plan(bin_dir, plan or {})
    return bin_dir


def write_plan(bin_dir, plan):
    (Path(bin_dir) / "plan.json").write_text(json.dumps(plan))


def make_home(home):
    """A home holding the entries the CLIs' masks keep (and one they hide)."""
    home = Path(home)
    for name in (".claude", ".codex", ".gemini", ".local/bin", ".local/share/claude", ".local/state/claude",
                 ".local/codex-0.171.0", "Documents"):
        (home / name).mkdir(parents=True, exist_ok=True)
    (home / ".claude.json").write_text("{}")
    return home


# --- synthetic archives -------------------------------------------------------------------------------------------

def trial_id(*parts):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "/".join(parts)))


def _add(tar, name, data, mode=0o644):
    data = data.encode() if isinstance(data, str) else data
    info = tarfile.TarInfo(name)
    info.size, info.mode, info.mtime = len(data), mode, 1700000000
    tar.addfile(info, BytesIO(data))


def make_archive(path, trial, task, task_text, closing, files, *, row="24f711aa", links=None, tool_last=False,
                 wrap=False):
    """One trial archive in the Hub's layout: trajectory, artifacts (with the harness's manifest and logs), verifier
    output, and the Hub's records naming the trial's ids."""
    message = f"<USER_REQUEST>\n{task_text}\n</USER_REQUEST>\n<ADDITIONAL_METADATA>\nnow\n</ADDITIONAL_METADATA>" \
        if wrap else task_text
    last = {"source": "agent", "message": closing}
    if tool_last:
        last["tool_calls"] = [{"tool_call_id": "c1", "function_name": "bash", "arguments": {"command": "ls"}}]
    steps = [{"source": "user", "message": message}, {"source": "agent", "message": "working"}, last]
    job = trial_id("job", row)
    with tarfile.open(path, "w:gz") as tar:
        _add(tar, "config.json", json.dumps({"trial_name": f"{task}__ab12cd34", "job_id": job}))
        _add(tar, "lock.json", json.dumps({"task": {"name": "task"}, "job": job}))
        _add(tar, "result.json", json.dumps({"id": trial, "trial_name": f"{task}__ab12cd34",
                                             "verifier_result": {"rewards": {"reward": 1}}}))
        _add(tar, "agent/trajectory.json", json.dumps({"steps": steps}))
        _add(tar, "verifier/reward.txt", "1")
        _add(tar, "artifacts/manifest.json", "[]")
        _add(tar, "artifacts/logs/artifacts/run.log", "harness log")
        for rel, data in files.items():
            _add(tar, f"artifacts/{rel}", data)
        for rel, target in (links or {}).items():
            info = tarfile.TarInfo(f"artifacts/{rel}")
            info.type, info.linkname = tarfile.SYMTYPE, target
            tar.addfile(info)
    return Path(path)


ROWS = ("24f711aa", "2ee86a5a", "11495d14")
TASKS = ("alpha-sort", "beta-parse", "gamma-index", "delta-merge", "epsilon-scan", "zeta-plot", "eta-fit")


def dataset(root, tasks=TASKS, per_row=2):
    """Archives and a trials.json for `tasks`: in each row the first trial of a task passes when (task + row) is even,
    the others alternate, so every task has discordant cross-entry pairs. Returns (archives dir, trials file)."""
    root = Path(root)
    trials = {"rows": {row: {"label": f"row {row}", "agent": f"agent {k}"} for k, row in enumerate(ROWS)},
              "trials": {row: {} for row in ROWS}, "tasks": {task: "synthetic" for task in tasks}}
    for t, task in enumerate(tasks):
        for r, row in enumerate(ROWS):
            (root / "archives" / row).mkdir(parents=True, exist_ok=True)
            entries = []
            for k in range(per_row):
                tid = trial_id(task, row, str(k))
                ok = (t + r + k) % 2 == 0
                make_archive(root / "archives" / row / f"{tid}.tar.gz", tid, task, f"Make the {task} tool work.",
                             f"Done with {task}, try {k}.", {"out/result.txt": f"{task} {r} {k}\n"}, row=row,
                             wrap=row == "11495d14")
                entries.append({"id": tid, "ok": ok, "cost": None, "err": None})
            trials["trials"][row][task] = entries
    (root / "trials.json").write_text(json.dumps(trials))
    return root / "archives", root / "trials.json"
