"""Provider calls from an existing session: `:fork-session` (Claude, Codex) and `:continue-session` (agy).

Design `docs/design/provider_call_fork_session.md`, plan `docs/plans/2026-11-29-provider-session-context-plan.md`
(Task T1; item numbers in the test names' docstrings). Every run goes through the public `orchestrator run`,
`resume` and `invalidate` with stand-in `claude`, `codex` and `agy` on a closed `PATH`; the session homes are
seeded temporary directories (autouse fixture), so no test reads a real home or reaches a real CLI.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

import pytest

from orchestrator.contracts.closed_program.node_walk import _ast_nodes
from orchestrator.contracts.closed_program.program import ClosedProgram, ClosedProgramInvalid
from orchestrator.contracts.closed_program.sites import assign_sites
from orchestrator.providers.executor import ProviderExecutor
from orchestrator.providers.registry import ProviderRegistry, ProviderSessionRefusal
from orchestrator.providers.types import InputMode, ProviderParams, ProviderTemplate
from orchestrator.workflow_lisp.build import FrontendBuildRequest
from orchestrator.workflow_lisp.closed.artifact import build_closed_program_bundle
from tests.agent_session_shims import closed_path
from tests.source_edits import replace_exact
from tests.workflow_lisp_closed_program_helpers import build_outcome

ROOT = Path(__file__).resolve().parents[1]
CLAUDE_ID = "11111111-1111-4111-8111-111111111111"
CODEX_ID = "22222222-2222-4222-8222-222222222222"
AGY_ID = "aa0d3579-2329-4902-b84b-f1f8a44d179b"
UNKNOWN_ID = "99999999-9999-4999-8999-999999999999"

HEAD = '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule main) (export run)
  (defrecord Result (ok Bool))
  (defprompt work (:fills (task :text)) -> Result "Do {task}.")
'''
ONE = HEAD + '''  (defworkflow run ((message String) (session String)) -> Result
    (provider-result providers.review :prompt prompts.base :inputs (message) OPERAND :returns Result)))'''
FORK, APPEND = (ONE.replace("OPERAND", f":{kind}-session session") for kind in ("fork", "continue"))
PLAIN = ONE.replace(" OPERAND", "")
# Recorded on the base commit `32fda738` with `PLAIN` (no session operand): the program does not move.
PLAIN_DIGEST = "sha256:7055e825a4fdee6c4c4ed0df06061b802c54667b621542a9867397d76aa58971"

# One stand-in for `claude`, `codex` and `agy`, by its file name. It logs argv and stdin; a Claude or Codex
# fork writes a new session file and never opens the source; an agy call by `--conversation` appends one line
# to that conversation's file and names it (or STANDIN_NAME) in its stream.
STANDIN = r'''import json, os, sys, time, uuid
from pathlib import Path
argv, tool = sys.argv[1:], Path(sys.argv[0]).name
stdin = sys.stdin.read()
mode = os.environ.get("STANDIN_MODE", "ok")
with open(os.environ["STANDIN_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps({"tool": tool, "argv": argv, "stdin": stdin}) + "\n")
def line(row):
    sys.stdout.write(json.dumps(row) + "\n")
failed = Path(os.environ["STANDIN_LOG"] + ".failed")
if mode == "fail-once" and not failed.exists():
    failed.touch()
    sys.exit(1)
new = str(uuid.uuid4())
if tool == "claude":
    if "--fork-session" in argv:
        store = Path(os.environ["CLAUDE_CONFIG_DIR"]) / "projects" / "-fork"
        store.mkdir(parents=True, exist_ok=True)
        (store / f"{new}.jsonl").write_text('{"type":"user"}\n')
    if "stream-json" in argv:
        line({"type": "system", "subtype": "init", "session_id": new})
        line({"type": "assistant", "session_id": new, "message": {"id": "m0", "model": "claude-haiku-5-5",
              "content": [{"type": "text", "text": "done"}], "usage": {"input_tokens": 3, "output_tokens": 1}}})
        # `usage` is the launch's own, as the real CLI's result line carries it (a fork's usage reads it).
        line({"type": "result", "subtype": "success", "is_error": False, "result": "done", "session_id": new,
              "usage": {"input_tokens": 3, "output_tokens": 1, "cache_read_input_tokens": 0,
                        "cache_creation_input_tokens": 0},
              "modelUsage": {"claude-haiku-5-5": {"inputTokens": 3, "outputTokens": 1, "cacheReadInputTokens": 0,
              "cacheCreationInputTokens": 0, "costUSD": 0.01}}})
elif tool == "codex":
    if argv[:2] == ["exec", "fork"]:
        store = Path(os.environ["CODEX_HOME"]) / "sessions" / "fork"
        store.mkdir(parents=True, exist_ok=True)
        (store / f"rollout-{new}.jsonl").write_text(json.dumps({"type": "session_meta", "payload": {"id": new}}) + "\n")
    if "--json" in argv:
        line({"type": "thread.started", "thread_id": new})
        line({"type": "turn.started"})
        line({"type": "item.completed", "item": {"id": "item_0", "type": "agent_message", "text": "done"}})
        line({"type": "turn.completed", "usage": {"input_tokens": 3, "cached_input_tokens": 0,
              "cache_write_input_tokens": 0, "output_tokens": 1, "reasoning_output_tokens": 0}})
elif tool == "agy" and "--conversation" in argv:
    target = argv[argv.index("--conversation") + 1]
    with open(Path(os.environ["STANDIN_STORE"]) / f"{target}.jsonl", "a", encoding="utf-8") as conversation:
        conversation.write(json.dumps({"prompt": argv[-1]}) + "\n")
    named = os.environ.get("STANDIN_NAME", target)
    line({"event": "init", "conversation_id": named, "init": {"model": "gemini-3.8-flash"}})
    line({"event": "step_update", "step_update": {"conversation_id": named, "step_index": 1, "state": "DONE",
          "step_type": "agent_response", "text_delta": "done",
          "usage": {"input_tokens": 3, "output_tokens": 1, "thinking_tokens": 0, "cache_read_tokens": 0}}})
    line({"event": "result", "result": {"conversation_id": named, "status": "SUCCESS", "response": "done"}})
sys.stdout.flush()
if mode == "hang":
    Path(os.environ["STANDIN_LOG"] + ".pid").write_text(str(os.getpid()))
    time.sleep(120)
if mode == "fail":
    sys.exit(1)
if mode != "no-result":
    Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text('{"ok": true}', encoding="utf-8")
'''


@pytest.fixture(autouse=True)
def homes(tmp_path, monkeypatch):
    """Seeded private homes for every test: the source sessions live here and nowhere else."""
    claude, codex = tmp_path / "claude-home", tmp_path / "codex-home"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude))
    monkeypatch.setenv("CODEX_HOME", str(codex))
    return claude, codex


def seed_claude(home: Path, sid: str = CLAUDE_ID, project: str = "-work-source") -> Path:
    path = home / "projects" / project / f"{sid}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"type": "user", "sessionId": sid, "message": "remember NONCE"}) + "\n")
    return path


def seed_codex(home: Path, sid: str = CODEX_ID) -> Path:
    path = home / "sessions" / "2026" / "11" / "29" / f"rollout-2026-11-29T00-00-00-{sid}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"type": "session_meta", "payload": {"id": sid}}) + "\n")
    return path


def workspace(root: Path, source: str, template: str) -> Path:
    root.mkdir(parents=True)
    (root / "main.orc").write_text(source, encoding="utf-8")
    (root / "prompt.md").write_text("Answer.\n", encoding="utf-8")
    (root / "providers.json").write_text(json.dumps({"providers.review": template}), encoding="utf-8")
    (root / "prompts.json").write_text(json.dumps({"prompts.base": {"asset_file": "prompt.md"}}), encoding="utf-8")
    (root / "store").mkdir()
    (root / "bin").mkdir()
    for tool in ("claude", "codex", "agy"):
        (root / "bin" / tool).write_text(f"#!{sys.executable}\n" + STANDIN, encoding="utf-8")
        (root / "bin" / tool).chmod(0o700)
    return root


def _env(root: Path, standin: dict) -> dict:
    return {**os.environ, "PATH": closed_path(root / "bin"), "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1",
            "STANDIN_LOG": str(root / "requests.jsonl"), "STANDIN_STORE": str(root / "store"),
            **{f"STANDIN_{key.upper()}": value for key, value in standin.items()}}


def cli(root: Path, *argv: str, **standin) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-m", "orchestrator", *argv], cwd=root, env=_env(root, standin),
                          capture_output=True, text=True, check=False, timeout=180)


RUN = ("run", "main.orc", "--source-root", ".", "--provider-externs-file", "providers.json",
       "--prompt-externs-file", "prompts.json")


def run(root: Path, session: str, *extra: str, **standin) -> subprocess.CompletedProcess[str]:
    return cli(root, *RUN, "--input", "message=hi", "--input", f"session={session}", *extra, **standin)


def requests(root: Path) -> list[dict]:
    path = root / "requests.jsonl"
    return [json.loads(row) for row in path.read_text().splitlines()] if path.exists() else []


def appends(root: Path, conversation: str = AGY_ID) -> int:
    path = root / "store" / f"{conversation}.jsonl"
    return len(path.read_text().splitlines()) if path.exists() else 0


def run_root(root: Path) -> Path:
    (only,) = (root / ".orchestrate" / "runs").iterdir()
    return only


def memo(root: Path) -> list[dict]:
    return [json.loads(row) for row in (run_root(root) / "memo.jsonl").read_text().splitlines()]


def records(root: Path) -> list[str]:
    path = run_root(root) / "memo.jsonl" if (root / ".orchestrate" / "runs").exists() else None
    return [row["record"] for row in memo(root)] if path is not None and path.exists() else []


def attempts(root: Path) -> list[Path]:
    return sorted(path.parent for path in root.glob(".orchestrate/runs/*/effects/*/attempt-*/prompt.txt"))


def first_code(done: subprocess.CompletedProcess[str]) -> str:
    return next(line[1:].split("]", 1)[0] for line in done.stderr.splitlines() if line.startswith("["))


def plan_refusal(done: subprocess.CompletedProcess[str]) -> str:
    """The code of an edited program's refused plan (`no plan can be accepted: [code] ...`)."""
    return done.stderr.split("no plan can be accepted: [", 1)[1].split("]", 1)[0]


def build(root: Path, source: str, template: str = "claude_metered"):
    workspace(root, source, template)
    return build_closed_program_bundle(FrontendBuildRequest(source_path=root / "main.orc", source_roots=(root,),
        entry_workflow="main::run", provider_externs_path=root / "providers.json",
        prompt_externs_path=root / "prompts.json", workspace_root=root))


def provider_nodes(tree) -> list[dict]:
    bodies = [tree["body"], *(definition["body"] for definition in tree["definitions"].values())]
    return [node for body in bodies for node in _ast_nodes(body) if node.get("class") == "provider"]


# ---- 1 to 3: the frontend and the closed program ------------------------------------------------------------------

@pytest.mark.parametrize("spelling", ["literal", "input"])
@pytest.mark.parametrize("kind", ["fork", "continue"])
def test_operand_compiles_into_the_node_policy(tmp_path, kind, spelling):
    """1. Each operand, as a literal and as a workflow input, lands in the closed node's `policy`;
    `:continue-session` makes the node `repeat: never`."""
    source = (FORK if kind == "fork" else APPEND)
    if spelling == "literal":
        source = source.replace(f":{kind}-session session", f':{kind}-session "{CLAUDE_ID}"')
    (node,) = provider_nodes(build(tmp_path / "w", source).program.tree)
    assert (sorted(node["policy"]), node["policy"][f"{kind}_session"]["k"], node["repeat"]) == (
        [f"{kind}_session"], "lit" if spelling == "literal" else "name", "never" if kind == "continue" else "rerun")


def test_program_without_the_operands_keeps_its_digest(tmp_path):
    """1. A program without the operands builds the closed program it built on the base commit."""
    assert build(tmp_path / "w", PLAIN).program.digest == PLAIN_DIGEST


PHASED = HEAD + '''  (defworkflow run ((session String)) -> Result
    (provider-result providers.review :prompt (work :task "t") :delivery :phased :timeout-sec 60 OPERAND)))'''
AGENT_TURN = HEAD + '''  (defworkflow run ((session String)) -> Result
    (let* ((a (agent providers.review))) (provider-result a :prompt (work :task "t") OPERAND))))'''
PARALLEL = HEAD + '''  WORKER
  (defworkflow run ((session String)) -> List[Result]
    (list/map-effect ((item (list "a" "b"))) :max 2 :parallel 2 :workspace (string/concat item "/w") BODY)))'''
DIRECT_BODY = '(provider-result providers.review :prompt prompts.base :inputs (item) OPERAND :returns Result)'
HELPER = ('(defproc helper ((item String) (session String)) -> Result '
          '(provider-result providers.review :prompt prompts.base :inputs (item) OPERAND :returns Result))')
REFUSALS = {
    "not-a-string": (FORK.replace(":fork-session session", ":fork-session 3"), "provider_result_fork_session_type_invalid"),
    "not-inline": (FORK.replace(":fork-session session", ':fork-session (string/concat "a" session)'),
                   "provider_result_policy_operand_not_inline_lowerable"),
    "effectful": (APPEND.replace(":continue-session session", ":continue-session (provider-result providers.review "
                                 ":prompt prompts.base :inputs () :returns String)"),
                  "provider_result_policy_operand_not_inline_lowerable"),
    "both": (FORK.replace(":fork-session session", ":fork-session session :continue-session session"),
             "provider_result_session_operands_exclusive"),
    "agent-turn-fork": (AGENT_TURN.replace("OPERAND", ":fork-session session"), "agent_turn_option_unsupported"),
    "agent-turn-continue": (AGENT_TURN.replace("OPERAND", ":continue-session session"), "agent_turn_option_unsupported"),
    "phased-fork": (PHASED.replace("OPERAND", ":fork-session session"), "provider_result_session_phased_unsupported"),
    "phased-continue": (PHASED.replace("OPERAND", ":continue-session session"),
                        "provider_result_session_phased_unsupported"),
    "parallel-direct": (PARALLEL.replace("WORKER", "").replace("BODY", DIRECT_BODY).replace(
        "OPERAND", ":continue-session session"), "parallel_session_append_boundary"),
    "parallel-helper": (PARALLEL.replace("WORKER", HELPER).replace("BODY", "(helper item session)").replace(
        "OPERAND", ":continue-session session"), "parallel_session_append_boundary"),
}


@pytest.mark.parametrize("case", sorted(REFUSALS))
def test_compile_refusal(tmp_path, case):
    """2. Compile refusals by code."""
    source, code = REFUSALS[case]
    assert build_outcome(lambda: build(tmp_path / "w", source)) == ("refused", code)


def test_parallel_fork_compiles(tmp_path):
    """2. A fork is not an append: a parallel map of forks compiles."""
    source = PARALLEL.replace("WORKER", "").replace("BODY", DIRECT_BODY).replace("OPERAND", ":fork-session session")
    assert build_outcome(lambda: build(tmp_path / "w", source)) == ("builds",)


def test_checker_refuses_a_hand_edited_append_in_a_parallel_worker(tmp_path):
    """8 (j). The independent checker refuses `continue_session` in a parallel worker of a hand-edited program."""
    plain = PARALLEL.replace("WORKER", "").replace("BODY", DIRECT_BODY).replace("OPERAND", "")
    tree = json.loads(json.dumps(build(tmp_path / "w", plain).program.tree))
    (node,) = provider_nodes(tree)
    node["policy"]["continue_session"] = {"k": "name", "n": "session"}
    node["repeat"] = "never"
    tree["sites"] = [list(row) for row in assign_sites(tree)]
    with pytest.raises(ClosedProgramInvalid, match="parallel_session_append_boundary"):
        ClosedProgram.from_artifact(json.dumps(tree))


WRAPPER = HEAD + '''  (defproc ask-in-session :forall (T)
      ((who Provider) (model String) (session String) (prompt Prompt[T])) -> T
    (provider-result who :model model :fork-session session :prompt prompt))
  (defworkflow run ((message String) (session String)) -> Result
    (let* ((a (bind-proc (proc-ref ask-in-session) :who providers.review :model "m1" :session session))
           (b (bind-proc (proc-ref ask-in-session) :who providers.review :model "m2" :session session))
           (x (a (work :task "one")))
           (y (b (work :task "two"))))
      y)))'''


def test_wrapper_roles_fork_once_per_call(tmp_path, homes):
    """3. A user `defproc` with `Provider`, `String` and `Prompt[T]` parameters, bound into two roles and called
    twice: two provider steps with their own identities, each its own fork."""
    source = seed_claude(homes[0])
    root = workspace(tmp_path / "w", WRAPPER, "claude_metered")
    done = run(root, CLAUDE_ID)
    assert done.returncode == 0, done.stderr
    calls = requests(root)
    committed = {row["identity"] for row in memo(root) if row["record"] == "committed"}
    forks = list((homes[0] / "projects" / "-fork").iterdir())
    assert ([call["argv"][-3:] for call in calls], len(committed), len(forks), source.read_text().count("\n")) == (
        [["--resume", CLAUDE_ID, "--fork-session"]] * 2, 2, 2, 1)


# ---- 4: the executor ---------------------------------------------------------------------------------------------

BUILTINS = ProviderRegistry()._builtin_providers
FORKABLE = sorted(name for name, template in BUILTINS.items() if template.command[0] in {"claude", "codex"})


@pytest.mark.parametrize("name", FORKABLE)
def test_prepared_argv_holds_the_fork_fragment(tmp_path, name):
    """4. Every built-in `claude*` and `codex*` template and its `_metered` variant."""
    invocation, error = ProviderExecutor(tmp_path, ProviderRegistry()).prepare_invocation(
        name, ProviderParams(params={}), {}, prompt_content="P", fork_session=CLAUDE_ID,
        provider_call_policy={"model": "m", "effort": "low"})
    argv, plain = invocation.command, BUILTINS[name].command
    if plain[0] == "claude":
        assert (error, argv[-3:], argv.count(CLAUDE_ID)) == (None, ["--resume", CLAUDE_ID, "--fork-session"], 1)
    else:
        assert (error, argv[:4], argv[-1], argv.count("-"), invocation.input_mode) == (
            None, ["codex", "exec", "fork", CLAUDE_ID], "-", 1, InputMode.STDIN)


@pytest.mark.parametrize(("name", "command", "named"), [
    ("agy", None, "agy"), ("gemini", None, "gemini"),
    ("codex_ro", ["codex", "exec", "-s", "read-only", "--json"], "-s"),
    ("codex_box", ["codex", "exec", "-c", 'sandbox_mode="read-only"', "--json"], "sandbox_mode"),
    ("codex_resume", ["codex", "exec", "resume", "--json"], "resume"),
    ("codex_profile", ["codex", "exec", "-c", "profile=locked", "--json"], "profile"),
    ("codex_profiles", ["codex", "exec", "--config=profiles.x.sandbox_mode=read-only"], "profiles.x"),
    *((f"claude_{flag}", ["claude", "-p", flag, CODEX_ID], flag)
      for flag in ("-r", "--resume", "-c", "--continue", "--session-id")),
    ("claude_resume_inline", ["claude", "-p", f"--resume={CODEX_ID}"], "--resume"),
])
def test_template_that_cannot_fork_is_refused_naming_it(tmp_path, name, command, named):
    """4. `agy` and `gemini` cannot fork; a workflow Codex template with an option `codex exec fork` does not take,
    or that asks for a sandbox or a profile through `-c` (not verified for a fork), is refused naming it; so is a
    Claude template that already names a session to resume or continue."""
    registry = ProviderRegistry()
    if command is not None:
        registry.register(ProviderTemplate(name=name, command=command, defaults={}, input_mode=InputMode.STDIN))
    with pytest.raises(ProviderSessionRefusal) as refused:
        ProviderExecutor(tmp_path, registry).session_preflight(name, fork_session=CLAUDE_ID)
    assert (refused.value.code, named in str(refused.value)) == ("provider_session_fork_unsupported", True)


# ---- 5 to 7: runs --------------------------------------------------------------------------------------------------

def test_claude_fork_run(tmp_path, homes):
    """5. `claude_metered`: `--resume <id> --fork-session`, the source unchanged, the result committed, usage
    reported, `session_source.json` with the source's size and digest and no path."""
    source = seed_claude(homes[0])
    before = source.read_bytes()
    root = workspace(tmp_path / "w", FORK, "claude_metered")
    done = run(root, CLAUDE_ID)
    assert done.returncode == 0, done.stderr
    (call,) = requests(root)
    (attempt,) = attempts(root)
    evidence = (attempt / "session_source.json").read_text()
    assert (call["argv"][-3:], source.read_bytes(), memo(root)[-1]["value"],
            json.loads((attempt / "usage.json").read_text())["status"], json.loads(evidence),
            str(source) in evidence) == (
        ["--resume", CLAUDE_ID, "--fork-session"], before, {"ok": True}, "reported",
        {"cli": "claude", "session_id": CLAUDE_ID, "home": str(homes[0]), "size": len(before),
         "sha256": "sha256:" + hashlib.sha256(before).hexdigest()}, False)


def test_codex_fork_run(tmp_path, homes):
    """6. `codex_metered`: `exec fork <id>`, `-` last, the prompt read on stdin."""
    source = seed_codex(homes[1])
    before = source.read_bytes()
    root = workspace(tmp_path / "w", FORK, "codex_metered")
    done = run(root, CODEX_ID)
    assert done.returncode == 0, done.stderr
    (call,) = requests(root)
    (attempt,) = attempts(root)
    assert (call["argv"][:3], call["argv"][-1], call["stdin"], source.read_bytes(), memo(root)[-1]["value"]) == (
        ["exec", "fork", CODEX_ID], "-", (attempt / "prompt.txt").read_text(), before, {"ok": True})


def test_agy_append_run(tmp_path):
    """7. `agy_metered` and `:continue-session`: one append, the stream names the same id, the result committed."""
    root = workspace(tmp_path / "w", APPEND, "agy_metered")
    done = run(root, AGY_ID)
    assert done.returncode == 0, done.stderr
    (call,) = requests(root)
    at = call["argv"].index("--conversation")
    assert (call["argv"][at + 1], appends(root), memo(root)[-1]["value"]) == (AGY_ID, 1, {"ok": True})


def test_agy_stream_naming_another_conversation_fails_the_call(tmp_path):
    """7. A stream naming another conversation fails the call."""
    root = workspace(tmp_path / "w", APPEND, "agy_metered")
    done = run(root, AGY_ID, name=UNKNOWN_ID)
    assert (done.returncode, records(root)[-2:], "committed" in records(root)) == (1, ["failed", "terminal"], False)


# ---- 8: an append never repeats ------------------------------------------------------------------------------------

def _refused_resume(root: Path, *flags: str, **standin) -> subprocess.CompletedProcess[str]:
    return cli(root, "resume", run_root(root).name, *flags, **standin)


@pytest.mark.parametrize("mode", ["fail", "no-result"])
def test_failed_append_is_not_resumed(tmp_path, mode):
    """8 (a) the launch exits nonzero, (b) the append succeeds but the typed result is missing: `resume` refused."""
    root = workspace(tmp_path / "w", APPEND, "agy_metered")
    assert run(root, AGY_ID, mode=mode).returncode == 1
    resumed = _refused_resume(root)
    assert (resumed.returncode, first_code(resumed), appends(root), len(requests(root))) == (
        2, "lexical_restore_pending_effect_unsafe", 1, 1), resumed.stderr


def test_append_killed_before_its_commit_is_not_resumed(tmp_path):
    """8 (c) killed after the append and before the commit: `resume` neither re-dispatches nor adopts the attempt."""
    root = workspace(tmp_path / "w", APPEND, "agy_metered")
    process = subprocess.Popen([sys.executable, "-m", "orchestrator", *RUN, "--input", "message=hi",
                                "--input", f"session={AGY_ID}"], cwd=root, env=_env(root, {"mode": "hang"}),
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    pid_file = root / "requests.jsonl.pid"
    deadline = time.monotonic() + 60
    while not pid_file.exists() and time.monotonic() < deadline:
        time.sleep(0.1)
    os.killpg(process.pid, signal.SIGKILL)
    process.wait()
    os.kill(int(pid_file.read_text()), signal.SIGKILL)
    before = records(root)
    resumed = _refused_resume(root)
    assert (first_code(resumed), appends(root), len(requests(root)), records(root)[:len(before)], before) == (
        "lexical_restore_pending_effect_unsafe", 1, 1, before, ["started"]), resumed.stderr
    assert "started" not in records(root)[len(before):]


def test_failure_before_dispatch_is_not_resumed(tmp_path):
    """8 (d) a failure after `started` but before dispatch (no `agy` on the PATH): `resume` refused, no request."""
    root = workspace(tmp_path / "w", APPEND, "agy_metered")
    (root / "bin" / "agy").rename(root / "agy.away")
    assert run(root, AGY_ID).returncode == 1
    (root / "agy.away").rename(root / "bin" / "agy")
    resumed = _refused_resume(root)
    assert (first_code(resumed), requests(root), appends(root)) == ("lexical_restore_pending_effect_unsafe", [], 0)


EDITED = HEAD + '''  (defworkflow run ((message String) (session String)) -> Result
    (let* ((note "one")
           (s (provider-result providers.review :prompt prompts.base :inputs (note) :continue-session session
                :returns Result)))
      s)))'''
EDITS = {
    "cancels the commit": [('(note "one")', '(note "two")')],
    "moves the step": [("(s (provider-result", "(t (provider-result"), ("      s)))", "      t)))")],
    "removes the operand": [(" :continue-session session", "")],
}


@pytest.mark.parametrize("edit", [*sorted(EDITS), "after a failed attempt"])
def test_edited_program_plan_is_refused(tmp_path, edit):
    """8 (e) `resume --accept-changes` after an edit: every plan refused, nothing appended."""
    root = workspace(tmp_path / "w", EDITED, "agy_metered")
    failed = edit == "after a failed attempt"
    assert run(root, AGY_ID, **({"mode": "fail"} if failed else {})).returncode == (1 if failed else 0)
    source = (root / "main.orc").read_text()
    for old, new in EDITS.get(edit, EDITS["cancels the commit"]):
        source = replace_exact(source, old, new)
    (root / "main.orc").write_text(source)
    resumed = _refused_resume(root, "--accept-changes")
    assert (resumed.returncode, plan_refusal(resumed), appends(root)) == (
        2, "lexical_restore_pending_effect_unsafe", 1), resumed.stderr


TWO = HEAD + '''  (defworkflow run ((message String) (session String)) -> Result
    (let* ((first (provider-result providers.review :prompt prompts.base :inputs (message) :returns Result))
           (s (provider-result providers.review :prompt prompts.base :inputs (message) :continue-session session
                :returns Result)))
      s)))'''


def _committed(root: Path) -> list[str]:
    return [row["identity"] for row in memo(root) if row["record"] == "committed"]


def test_invalidate_of_the_append_itself_appends_once_more(tmp_path):
    """8 (f) `invalidate` of the step itself, then `resume`: exactly one more append."""
    root = workspace(tmp_path / "w", TWO, "agy_metered")
    assert run(root, AGY_ID).returncode == 0
    assert cli(root, "invalidate", run_root(root).name, _committed(root)[1]).returncode == 0
    resumed = _refused_resume(root)
    assert (resumed.returncode, appends(root)) == (0, 2), resumed.stderr
    assert (_refused_resume(root).returncode, appends(root)) == (0, 2)


def test_invalidate_of_an_earlier_step_is_refused(tmp_path):
    """8 (g) `invalidate` of an earlier step whose suffix holds the append: refused, naming it; nothing appended."""
    root = workspace(tmp_path / "w", TWO, "agy_metered")
    assert run(root, AGY_ID).returncode == 0
    first, append = _committed(root)
    refused = cli(root, "invalidate", run_root(root).name, first)
    resumed = _refused_resume(root)
    assert (refused.returncode, first_code(refused), append in refused.stderr, resumed.returncode, appends(root)) == (
        2, "invalidate_must_not_repeat_committed", True, 0, 1), refused.stderr


def printed_commands(stderr: str) -> list[list[str]]:
    """The `orchestrator` commands recovery lines print, in order, as argv after `-m orchestrator`."""
    import shlex

    words = (shlex.split(line) for line in stderr.splitlines() if line.startswith("    ") and " -m orchestrator " in line)
    return [argv[argv.index("orchestrator") + 1:] for argv in words]


def test_refused_invalidate_prints_the_way_to_run_both_steps_again(tmp_path):
    """8 (g) The refusal's printed commands, run in order, then `resume`: both steps run again, one more append."""
    root = workspace(tmp_path / "w", TWO, "agy_metered")
    assert run(root, AGY_ID).returncode == 0
    refused = cli(root, "invalidate", run_root(root).name, _committed(root)[0])
    for argv in printed_commands(refused.stderr):
        if argv[0] == "invalidate":
            assert cli(root, *argv).returncode == 0, refused.stderr
    assert (_refused_resume(root).returncode, len(requests(root)), appends(root)) == (0, 4, 2), refused.stderr


def test_edited_prompt_behind_an_append_offers_no_refused_invalidate(tmp_path):
    """An edit of the prompt asset of a step committed before an append: no plan can be accepted, and the only
    `invalidate` offered is of the append itself (an `invalidate` of the earlier step would be refused)."""
    root = workspace(tmp_path / "w", TWO, "agy_metered")
    assert run(root, AGY_ID).returncode == 0
    (root / "prompt.md").write_text("Answer differently.\n", encoding="utf-8")
    refused = _refused_resume(root)
    offered = [argv[-1] for argv in printed_commands(refused.stderr) if argv[0] == "invalidate"]
    assert (refused.returncode, offered) == (2, [_committed(root)[1]]), refused.stderr


ROUNDS = HEAD + '''  (defworkflow run ((message String) (session String)) -> Int
    (let* ((items (list/map-effect ((item (list "a" "b"))) :max 2
             (provider-result providers.review :prompt prompts.base :inputs (item) :continue-session session
               :returns Result)))
           (rounds (loop/recur :max 3 :state (loop-state (i Int 0)) :on-exhausted -1
             (fn (state)
               (let* ((r (provider-result providers.review :prompt prompts.base :inputs (message)
                           :continue-session session :returns Result)))
                 (if (>= state.i 1) (done state.i) (continue (loop-state :like state :i (+ state.i 1)))))))))
      (+ (list/length items) rounds))))'''


def test_loop_rounds_and_serial_map_items_append_once_each(tmp_path):
    """8 (h) two map items and two loop rounds append once each, and none on `resume`."""
    root = workspace(tmp_path / "w", ROUNDS, "agy_metered")
    done = run(root, AGY_ID)
    assert (done.returncode, appends(root)) == (0, 4), done.stderr
    assert (_refused_resume(root).returncode, appends(root)) == (0, 4)


def test_run_reference_child_holding_an_append_is_refused_before_any_request(tmp_path):
    """8 (i) a run-reference child holding `:continue-session` is refused before any request, and again when the
    parent is retried. A path child is compiled without provider externs and must be effect-free, so the
    existing admission refuses it (`trial_candidate_environment_not_admissible`) before its authority is
    published; a confined child refuses every provider effect before `started`."""
    from tests.test_workflow_evaluated_run_ref import _public_fixture

    call = ('(provider-result providers.review :prompt prompts.base :inputs () :continue-session '
            f'"{AGY_ID}" :returns Bool)')
    parent, source, refs = _public_fixture(tmp_path, child_body=call)
    workspace(tmp_path / "standins", PLAIN, "agy_metered")
    env = _env(tmp_path / "standins", {})
    argv = [sys.executable, "-m", "orchestrator", "run", str(source), "--run-ref-root", str(refs)]
    first = subprocess.run(argv, cwd=parent, env=env, capture_output=True, text=True, check=False, timeout=180)
    (run_id,) = [path.name for path in (parent / ".orchestrate" / "runs").iterdir()]
    again = subprocess.run([sys.executable, "-m", "orchestrator", "resume", run_id], cwd=parent, env=env,
                           capture_output=True, text=True, check=False, timeout=180)
    codes = ["trial_candidate_environment_not_admissible" in done.stderr for done in (first, again)]
    assert (first.returncode, codes, requests(tmp_path / "standins"), appends(tmp_path / "standins")) == (
        1, [True, True], [], 0), first.stderr + again.stderr


def test_a_second_run_appends_again(tmp_path):
    """8 (k) a second `orchestrator run` is a new set of effects: it appends again, by design."""
    root = workspace(tmp_path / "w", APPEND, "agy_metered")
    assert run(root, AGY_ID).returncode == 0
    assert run(root, AGY_ID).returncode == 0
    assert appends(root) == 2


# ---- 9 and 10: preflight and fork resume ---------------------------------------------------------------------------

PREFLIGHT = {
    "claude-short-id": (FORK, "claude_metered", "1111", "provider_session_id_invalid"),
    "claude-name": (FORK, "claude_metered", "my-session", "provider_session_id_invalid"),
    "codex-short-id": (FORK, "codex_metered", "2222", "provider_session_id_invalid"),
    "claude-unknown": (FORK, "claude_metered", UNKNOWN_ID, "provider_session_not_found"),
    "codex-id-to-claude": (FORK, "claude_metered", CODEX_ID, "provider_session_not_found"),
    "agy-fork": (FORK, "agy_metered", AGY_ID, "provider_session_fork_unsupported"),
    "claude-continue": (APPEND, "claude_metered", CLAUDE_ID, "provider_session_continue_unsupported"),
    "agy-flag-id": (APPEND, "agy_metered", "-p", "provider_session_id_invalid"),
}


@pytest.mark.parametrize("case", sorted(PREFLIGHT))
def test_preflight_refusal_writes_no_started_row(tmp_path, homes, case):
    """9. Refused before `started`, with the code; `not_found` names the home searched, not a file."""
    source, template, session, code = PREFLIGHT[case]
    seed_claude(homes[0])
    seed_codex(homes[1])
    root = workspace(tmp_path / "w", source, template)
    done = run(root, session)
    assert (done.returncode, first_code(done), records(root), requests(root)) == (1, code, [], []), done.stderr
    if code == "provider_session_not_found":
        assert str(homes[0]) in done.stderr and ".jsonl" not in done.stderr


def test_ambiguous_source_is_refused_and_resume_completes_once_seeded(tmp_path, homes):
    """9. A seeded duplicate under two Claude project directories is refused; with one, `resume` completes."""
    seed_claude(homes[0])
    duplicate = seed_claude(homes[0], project="-work-copy")
    root = workspace(tmp_path / "w", FORK, "claude_metered")
    done = run(root, CLAUDE_ID)
    assert (done.returncode, first_code(done), records(root)) == (1, "provider_session_ambiguous", []), done.stderr
    duplicate.unlink()
    resumed = _refused_resume(root)
    assert (resumed.returncode, memo(root)[-1]["value"], len(requests(root))) == (0, {"ok": True}, 1), resumed.stderr


def test_missing_source_then_seeded_resume_completes(tmp_path, homes):
    """9. After seeding the session, `resume` completes the run."""
    root = workspace(tmp_path / "w", FORK, "claude_metered")
    assert first_code(run(root, CLAUDE_ID)) == "provider_session_not_found"
    seed_claude(homes[0])
    resumed = _refused_resume(root)
    assert (resumed.returncode, len(requests(root))) == (0, 1), resumed.stderr


def test_unreadable_source_is_refused_naming_the_home_only(tmp_path, homes):
    """9. A source file that cannot be read is refused before `started`, naming the home, never the file."""
    source = seed_claude(homes[0])
    source.chmod(0)
    root = workspace(tmp_path / "w", FORK, "claude_metered")
    try:
        done = run(root, CLAUDE_ID)
    finally:
        source.chmod(0o600)
    assert (done.returncode, first_code(done), records(root), str(homes[0]) in done.stderr,
            ".jsonl" in done.stderr) == (1, "provider_session_not_found", [], True, False), done.stderr


def test_source_gone_at_launch_is_refused_with_the_preflight_code(tmp_path, homes):
    """7 of the review: the preflight locates; the launch reads the source, so a source that vanished in between is
    refused with the same code, naming the home only."""
    source = seed_claude(homes[0])
    executor = ProviderExecutor(tmp_path, ProviderRegistry())
    executor.session_preflight("claude_metered", fork_session=CLAUDE_ID)
    source.unlink()
    with pytest.raises(ProviderSessionRefusal) as refused:
        executor.session_source("claude_metered", CLAUDE_ID)
    assert (refused.value.code, ".jsonl" in str(refused.value)) == ("provider_session_not_found", False)


def test_committed_fork_is_reused_without_its_source(tmp_path, homes):
    """10. After commit the source is deleted: `resume` reuses the result and the stand-in is not called."""
    source = seed_claude(homes[0])
    root = workspace(tmp_path / "w", FORK, "claude_metered")
    assert run(root, CLAUDE_ID).returncode == 0
    source.unlink()
    resumed = _refused_resume(root)
    assert (resumed.returncode, len(requests(root))) == (0, 1), resumed.stderr


def test_failed_fork_attempt_forks_again_on_resume(tmp_path, homes):
    """10. A failed first attempt: the second attempt forks again; two requests, the source unchanged."""
    source = seed_claude(homes[0])
    before = source.read_bytes()
    root = workspace(tmp_path / "w", FORK, "claude_metered")
    assert run(root, CLAUDE_ID, mode="fail-once").returncode == 1
    resumed = _refused_resume(root, mode="fail-once")
    calls = requests(root)
    assert (resumed.returncode, [call["argv"][-3:] for call in calls], source.read_bytes()) == (
        0, [["--resume", CLAUDE_ID, "--fork-session"]] * 2, before), resumed.stderr
