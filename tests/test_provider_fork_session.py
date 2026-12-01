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
            "AGY_KIT": str(root / "kit"),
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
    ("gemini", None, "gemini"),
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
    """4. `gemini` cannot fork (`agy` forks through its TUI, design D9); a workflow Codex template with an option `codex exec fork` does not take,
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
    "gemini-fork": (FORK, "gemini", AGY_ID, "provider_session_fork_unsupported"),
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


# ---- D9: the agy fork through the TUI's `/fork` (plan docs/plans/2026-11-30-agy-fork-session-plan.md, A1) --------

# The `agy` stand-in of the D9 tests: a fake of `agy 1.5.20`'s TUI, run in real tmux, and of its headless mode, over a
# store of JSON-lines `<id>.db` files in `$HOME/.gemini/antigravity-cli/conversations` (the test's own HOME; the first
# line names the conversation's workspace). Its mode and the plan of its headless launches are read at start from
# `$AGY_KIT/plan.json`. Each TUI logs its argv, environment, every character it received and its end to
# `tui.jsonl`; each headless launch its argv to `headless.jsonl`. Its screens follow the real TUI's pane captures
# (`tests/fixtures/agy_fork_screens/`): the transcript (a line `SOURCE-TRANSCRIPT-MARK` stands for the source's
# turns), the promotional box, the input line between two rules, the status line; the completion row and hint after the characters `/fork`; the confirmation after Enter; the
# exit pair after `/exit` and Enter. A headless launch writes the result to the prompt's `- path:` line resolved
# against the conversation's workspace, as probes P3 and P3b showed the real CLI do.
AGY_FORK = r'''import json, os, signal, sys, time, uuid
from pathlib import Path
argv = sys.argv[1:]
kit = Path(os.environ["AGY_KIT"])
plan = json.loads((kit / "plan.json").read_text()) if (kit / "plan.json").exists() else {}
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
        if mode == "trust" or (mode == "late_trust" and state["typed"]):
            return ["Do you trust the contents of this project?", "> Yes, I trust this folder", "  No, exit"]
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

if argv == ["--version"]:
    print(version)
elif "-p" in argv:
    headless()
else:
    tui()
'''


@pytest.fixture(autouse=True)
def agy_home_dir(tmp_path, monkeypatch):
    """Every test's `HOME`, where the stand-in and the fork step find the agy store: never the owner's `~/.gemini`."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    return tmp_path / "home"


def agy_store() -> Path:
    return Path(os.environ["HOME"]) / ".gemini" / "antigravity-cli" / "conversations"


def _usage(n_in: int, n_out: int, cached: int) -> dict:
    return {"input_tokens": n_in, "output_tokens": n_out, "thinking_tokens": 0, "cache_read_tokens": cached,
            "total_tokens": n_in + n_out}


def seed_agy(workspace_dir: Path, sid: str = AGY_ID) -> Path:
    """An agy conversation of two steps with their usage, started in `workspace_dir`."""
    store = agy_store()
    store.mkdir(parents=True, exist_ok=True)
    rows = [{"workspace": str(workspace_dir)}, {"turn": "remember HERON-7Q"},
            {"step": 1, "usage": _usage(100, 10, 0)}, {"step": 2, "usage": _usage(50, 5, 40)}]
    (store / f"{sid}.db").write_text("".join(json.dumps(row) + "\n" for row in rows))
    return store / f"{sid}.db"


def agy_workspace(root: Path, source: str, template: str = "agy_metered", **plan) -> Path:
    """A run's workspace with the D9 `agy` stand-in and its kit; the directories `a` and `b` are a parallel map's."""
    workspace(root, source, template)
    for item in ("a", "b"):
        (root / item).mkdir()
    (root / "bin" / "agy").write_text(f"#!{sys.executable}\n" + AGY_FORK, encoding="utf-8")
    (root / "kit").mkdir()
    set_plan(root, **plan)
    return root


def set_plan(root: Path, **plan) -> None:
    (root / "kit" / "plan.json").write_text(json.dumps(plan), encoding="utf-8")


def _kit_rows(root: Path, name: str) -> list[dict]:
    path = root / "kit" / name
    return [json.loads(row) for row in path.read_text().splitlines()] if path.exists() else []


def tuis(root: Path) -> list[dict]:
    """Each TUI the stand-in ran, in start order: argv, environment, the characters received, its end."""
    found: dict[int, dict] = {}
    for row in _kit_rows(root, "tui.jsonl"):
        tui = found.setdefault(row["pid"], {"keys": "", "status": None})
        if "start" in row:
            tui.update(argv=row["argv"], env=row["env"], cwd=row["cwd"])
        elif "key" in row:
            tui["keys"] += row["key"]
        else:
            tui["status"] = row["status"]
        tui["pid"] = row["pid"]
    return list(found.values())


def headless_launches(root: Path) -> list[list[str]]:
    return [row["argv"] for row in _kit_rows(root, "headless.jsonl")]


def conversation(argv: list[str]) -> str | None:
    return argv[argv.index("--conversation") + 1] if "--conversation" in argv else None


def namespace(tui: dict) -> Path:
    """The private tmux namespace the TUI ran in, from the `TMUX` its pane was given."""
    return Path(tui["env"]["TMUX"].split(",")[0]).parent


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return Path(f"/proc/{pid}/stat").read_text().split(")")[-1].split()[0] != "Z"


def no_leftovers(root: Path) -> tuple:
    """What the cleanup must leave: no process carrying a result locator of the run, every TUI ended, every
    namespace (its socket included) removed."""
    from orchestrator.workflow.evaluated.attempt_processes import attempt_processes

    found = attempt_processes(run_root(root).name, ["effects"])
    return (found, [tui["pid"] for tui in tuis(root) if alive(tui["pid"])],
            [str(namespace(tui)) for tui in tuis(root) if namespace(tui).exists()])


CLEAN = ({"effects": []}, [], [])
KEYS = "/fork\n/exit\n"
TWO_TURN_FORK = FORK.replace(":returns Result", ":returns Result :delivery :two-turn")
PARALLEL_FORK = HEAD + '''  (defworkflow run ((message String) (session String)) -> List[Result]
    (list/map-effect ((item (list "a" "b"))) :max 2 :parallel 2 :workspace item
      (provider-result providers.review :prompt prompts.base :inputs (item) :fork-session session :returns Result))))'''


def failure(root: Path) -> dict:
    (row,) = [row for row in memo(root) if row["record"] == "failed"]
    return row


# ---- D9, A1 item 1: preflight -------------------------------------------------------------------------------------

def test_agy_fork_of_a_missing_conversation_is_refused_naming_the_home(tmp_path):
    """1. No `<S>.db`: `provider_session_not_found` before `started`, naming the home and not the file; once seeded,
    `resume` completes."""
    root = agy_workspace(tmp_path / "w", FORK)
    done = run(root, AGY_ID)
    home = agy_store().parent
    assert (done.returncode, first_code(done), records(root), tuis(root), str(home) in done.stderr,
            ".db" in done.stderr) == (1, "provider_session_not_found", [], [], True, False), done.stderr
    seed_agy(root)
    resumed = _refused_resume(root)
    assert (resumed.returncode, memo(root)[-1]["value"]) == (0, {"ok": True}), resumed.stderr


def test_agy_fork_of_a_malformed_id_is_refused(tmp_path):
    """1. A session id that is not agy's id form: `provider_session_id_invalid` before `started`."""
    root = agy_workspace(tmp_path / "w", FORK)
    done = run(root, "-p")
    assert (done.returncode, first_code(done), records(root), tuis(root)) == (
        1, "provider_session_id_invalid", [], []), done.stderr


def test_agy_fork_without_tmux_is_refused_and_resumes_with_it(tmp_path):
    """1. A run whose `PATH` holds no `tmux` (the stand-ins' and Python's directories only, never `closed_path`,
    which holds `/usr/bin`): `provider_session_fork_unsupported` naming tmux; with tmux, `resume` completes."""
    root = agy_workspace(tmp_path / "w", FORK)
    seed_agy(root)
    no_tmux = os.pathsep.join([str(root / "bin"), os.path.dirname(sys.executable)])
    assert shutil_which("tmux", no_tmux) is None
    done = subprocess.run([sys.executable, "-m", "orchestrator", *RUN, "--input", "message=hi", "--input",
                           f"session={AGY_ID}"], cwd=root, env={**_env(root, {}), "PATH": no_tmux},
                          capture_output=True, text=True, check=False, timeout=180)
    assert (done.returncode, first_code(done), "tmux" in done.stderr, records(root), tuis(root)) == (
        1, "provider_session_fork_unsupported", True, [], []), done.stderr
    resumed = _refused_resume(root)
    assert (resumed.returncode, memo(root)[-1]["value"]) == (0, {"ok": True}), resumed.stderr


def shutil_which(name: str, path: str) -> str | None:
    import shutil

    return shutil.which(name, path=path)


@pytest.mark.parametrize("template", ["claude_unrestricted_workspace", "codex_unrestricted_workspace"])
def test_claude_or_codex_two_turn_fork_is_refused_at_preflight(tmp_path, homes, template):
    """1. `:fork-session` with `:delivery :two-turn` compiles; bound to Claude or Codex it is refused
    `provider_session_fork_unsupported` before `started`, the message naming two-turn; the stand-in is not called."""
    seed_claude(homes[0])
    seed_codex(homes[1])
    root = workspace(tmp_path / "w", TWO_TURN_FORK, template)
    done = run(root, CLAUDE_ID if template.startswith("claude") else CODEX_ID)
    assert (done.returncode, first_code(done), "two-turn" in done.stderr, records(root), requests(root)) == (
        1, "provider_session_fork_unsupported", True, [], []), done.stderr


def test_plain_claude_two_turn_fork_is_refused_by_the_two_turn_check_first(tmp_path, homes):
    """1. Plain `claude` has no session support: `provider_two_turn_unsupported`, the preflight's first check."""
    seed_claude(homes[0])
    root = workspace(tmp_path / "w", TWO_TURN_FORK, "claude")
    done = run(root, CLAUDE_ID)
    assert (done.returncode, first_code(done), records(root), requests(root)) == (
        1, "provider_two_turn_unsupported", [], []), done.stderr


# ---- D9, A1 items 3 to 7: one fork, its environment, records, two-turn and a parallel map --------------------------

@pytest.mark.parametrize("mode", ["default", "long_transcript", "open_notice", "no_promo"])
def test_agy_fork_types_only_the_fork_keys_and_resumes_the_new_fork(tmp_path, mode):
    """3. The TUI's argv is exactly `agy --conversation S`; it received exactly `/fork`, Enter, `/exit`, Enter; the one
    headless launch names a new `F` and none names `S`; `<S>.db` is byte-identical; the result is committed;
    `session_source.json` holds exactly its keys and no path; `usage.json` is the launch's own steps, complete;
    nothing is left running and the namespace is gone."""
    root = agy_workspace(tmp_path / "w", FORK, mode=mode)
    source = seed_agy(root)
    before = source.read_bytes()
    done = run(root, AGY_ID)
    assert done.returncode == 0, done.stderr
    (tui,) = tuis(root)
    (launch,) = headless_launches(root)
    fork_id = conversation(launch)
    (attempt,) = attempts(root)
    evidence = (attempt / "session_source.json").read_text()
    record = json.loads(evidence)
    usage = json.loads((attempt / "usage.json").read_text())
    assert (tui["argv"], tui["keys"], fork_id != AGY_ID, (agy_store() / f"{fork_id}.db").exists(),
            source.read_bytes() == before, memo(root)[-1]["value"]) == (
        ["--conversation", AGY_ID], KEYS, True, True, True, {"ok": True})
    assert (sorted(record), record["agy_version"], record["fork_id"], record["session_id"], str(source) in evidence,
            sorted(record["source_before"])) == (
        ["agy_version", "cli", "fork_id", "home", "session_id", "source_after", "source_before"], "1.5.20", fork_id,
        AGY_ID, False, ["db", "wal"])
    assert (usage["rows"], usage["complete"]) == (
        [{"model": "gemini-4-hydrogen", "tokens": {"input": 5, "output": 2, "cache_read": 7, "cache_write": 0}}], True)
    assert no_leftovers(root) == CLEAN


def test_agy_fork_tui_gets_the_launch_environment(tmp_path, monkeypatch):
    """4. The TUI's environment holds the attempt's result locator and none of `AGY_ENV_UNSET`, set in the parent."""
    from orchestrator.providers.registry import AGY_ENV_UNSET

    for name in AGY_ENV_UNSET:
        monkeypatch.setenv(name, "parent-secret")
    root = agy_workspace(tmp_path / "w", FORK)
    seed_agy(root)
    assert run(root, AGY_ID).returncode == 0
    (tui,) = tuis(root)
    (attempt,) = attempts(root)
    assert (tui["env"]["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"], sorted(set(AGY_ENV_UNSET) & set(tui["env"]))) == (
        str(attempt / "result.json"), [])


def test_agy_fork_records_no_screen(tmp_path):
    """5. No file under the run root holds the source's transcript."""
    root = agy_workspace(tmp_path / "w", FORK)
    seed_agy(root)
    assert run(root, AGY_ID).returncode == 0
    files = [path for path in run_root(root).rglob("*") if path.is_file()]
    assert (len(files) > 0, [str(path) for path in files if b"SOURCE-TRANSCRIPT-MARK" in path.read_bytes()]) == (
        True, [])


def test_two_turn_agy_fork_resumes_the_fork_in_every_launch(tmp_path):
    """6. Task, contract and a correction after an invalid first result all name `--conversation F`; `usage.json`
    merges the three launches' own steps by `sum`."""
    root = agy_workspace(tmp_path / "w", TWO_TURN_FORK, headless=[{}, {"result": "invalid"}, {}])
    seed_agy(root)
    done = run(root, AGY_ID)
    assert done.returncode == 0, done.stderr
    launches = headless_launches(root)
    (attempt,) = attempts(root)
    usage = json.loads((attempt / "usage.json").read_text())
    own = {"model": "gemini-4-hydrogen", "tokens": {"input": 5, "output": 2, "cache_read": 7, "cache_write": 0}}
    assert (len(launches), len({conversation(argv) for argv in launches}), conversation(launches[0]) != AGY_ID,
            usage["rows"], usage["complete"], memo(root)[-1]["value"]) == (3, 1, True, [own] * 3, True, {"ok": True})


def test_two_turn_agy_fork_under_chat_runs_headless_with_its_input_closed(tmp_path):
    """6. Under `run --chat` a two-turn agy fork is not an interactive call: the fork step, then a headless task launch
    and the contract launch, both resuming the fork, with no open input (no `messages/`, no stream input) and one
    console line naming why the task turn is not interactive."""
    root = agy_workspace(tmp_path / "w", TWO_TURN_FORK)
    seed_agy(root)
    done = run(root, AGY_ID, "--chat")
    launches = headless_launches(root)
    (attempt,) = attempts(root)
    lines = [line for line in done.stderr.splitlines() if "two-turn task turn:" in line]
    assert (done.returncode, len(launches), {conversation(argv) for argv in launches} - {AGY_ID} != set(),
            AGY_ID in {conversation(argv) for argv in launches}, any("--input-format" in argv for argv in launches),
            (attempt / "messages").exists(), [tui["keys"] for tui in tuis(root)], len(lines),
            "headless [interactive_unsupported_template]" in "".join(lines)) == (
        0, 2, True, False, False, False, [KEYS], 1, True), done.stderr


def test_parallel_map_of_agy_forks_forks_once_per_item(tmp_path):
    """7. Two items fork the one source: two new forks, both committed, the source unchanged."""
    root = agy_workspace(tmp_path / "w", PARALLEL_FORK)
    source = seed_agy(root)
    before = source.read_bytes()
    done = run(root, AGY_ID)
    assert done.returncode == 0, done.stderr
    forks = {conversation(argv) for argv in headless_launches(root)}
    committed = [row for row in memo(root) if row["record"] == "committed"]
    assert (len(forks), AGY_ID in forks, all((agy_store() / f"{fork}.db").exists() for fork in forks),
            len(committed), source.read_bytes() == before, no_leftovers(root)) == (2, False, True, 2, True, CLEAN)


# ---- D9, A1 items 8 and 9: never the source, and the version ------------------------------------------------------

NEVER = {
    "trust": ("trust_dialog", ""),
    "user_fork": ("unexpected_screen", "/fork"),
    "no_hint": ("unexpected_screen", "/fork"),
    "quoted_menu": ("unexpected_screen", "/fork"),
    "late_trust": ("trust_dialog", "/fork"),
    "exit_user_cmd": ("unexpected_screen", "/fork\n/exit"),
    "exit_dialog": ("unexpected_screen", "/fork\n/exit"),
    "no_confirm": ("fork_not_confirmed", "/fork\n"),
    "exit_source": ("fork_is_source", KEYS),
    # The residual case: the source's own last screen holds a confirmation block for it, and the fork did nothing.
    # The block is read as this step's; only the vendor's `/exit` follows, and the id check refuses the launch.
    "stale_confirm": ("fork_is_source", KEYS),
    "exit_old": ("fork_not_new", KEYS),
    "no_exit_line": ("no_fork_id", KEYS),
    "stale_exit_only": ("no_fork_id", KEYS),
    "bad_exit": ("exit_not_seen", KEYS),
}
OLD_ID = "01d00000-0000-4000-8000-000000000000"


@pytest.mark.parametrize("mode", sorted(NEVER))
def test_agy_fork_refusal_launches_nothing(tmp_path, mode):
    """8. Each case fails the attempt `provider_preparation_failed` with `exit_info.error.reason`; the TUI received
    only the keys its screens allowed; there is no headless launch, `<S>.db` is unchanged and the cleanup ran. The
    trust dialog is refused on sight, well within the ready bound, the message naming the directory."""
    reason, keys = NEVER[mode]
    root = agy_workspace(tmp_path / "w", FORK, mode=mode, old=OLD_ID, stale=OLD_ID)
    source = seed_agy(root)
    seed_agy(root, OLD_ID)
    before = source.read_bytes()
    started = time.monotonic()
    done = run(root, AGY_ID)
    elapsed = time.monotonic() - started
    (tui,) = tuis(root)
    row = failure(root)
    assert (done.returncode, row["code"], row["exit_info"]["error"], tui["keys"], headless_launches(root),
            source.read_bytes() == before, no_leftovers(root)) == (
        1, "provider_preparation_failed", {"type": "agy_fork_failed", "reason": reason}, keys, [], True, CLEAN), \
        done.stderr
    if mode == "trust":
        assert (elapsed < 45, str(root) in done.stderr) == (True, True), done.stderr


def test_agy_fork_ignores_a_stale_exit_pair(tmp_path):
    """8. An earlier exit pair naming another id in the transcript: the fork is the real pair's."""
    root = agy_workspace(tmp_path / "w", FORK, mode="stale_exit", stale=OLD_ID)
    seed_agy(root)
    done = run(root, AGY_ID)
    assert done.returncode == 0, done.stderr
    (launch,) = headless_launches(root)
    assert (conversation(launch) not in (OLD_ID, AGY_ID), (agy_store() / f"{conversation(launch)}.db").exists()) == (
        True, True)


def test_agy_fork_confirms_while_an_older_block_scrolls_off(tmp_path):
    """8. An older `> /fork` block on the screen scrolls off as this step's confirmation is added: the fork is
    confirmed by its own block at the bottom."""
    root = agy_workspace(tmp_path / "w", FORK, mode="old_fork_scrolls")
    seed_agy(root)
    done = run(root, AGY_ID)
    (tui,) = tuis(root)
    assert (done.returncode, tui["keys"], len(headless_launches(root))) == (0, KEYS, 1), done.stderr


def test_agy_fork_presses_enter_on_exit_with_no_completion_row(tmp_path):
    """8. After `/exit`, a screen with no completion row below the input line, the other screen the step accepts
    (every other mode shows the real TUI's row `> /exit  Exit the CLI`), is pressed."""
    root = agy_workspace(tmp_path / "w", FORK, mode="no_exit_menu")
    seed_agy(root)
    done = run(root, AGY_ID)
    (tui,) = tuis(root)
    assert (done.returncode, tui["keys"], len(headless_launches(root))) == (0, KEYS, 1), done.stderr


def test_agy_fork_records_a_new_version_whose_screens_match(tmp_path):
    """9. `--version` prints `1.6.0` and the screens are unchanged: the fork succeeds and records `1.6.0`."""
    root = agy_workspace(tmp_path / "w", FORK, mode="new_version")
    seed_agy(root)
    done = run(root, AGY_ID)
    assert done.returncode == 0, done.stderr
    (attempt,) = attempts(root)
    assert json.loads((attempt / "session_source.json").read_text())["agy_version"] == "1.6.0"


# ---- D9, A1 items 8 to 10 in process: the step with short bounds in real tmux -------------------------------------

@pytest.fixture
def transport_root():
    """A short private root for the step's tmux namespace (the socket path must stay under 104 bytes)."""
    import shutil
    import tempfile

    root = Path(tempfile.mkdtemp(prefix="af-", dir="/tmp"))
    yield root
    shutil.rmtree(root, ignore_errors=True)


def fork_step(tmp_path: Path, transport: Path, mode: str, **bounds):
    """Run the step function directly on a seeded source; returns (the refusal or the record, elapsed, the root)."""
    from orchestrator.providers import agy_fork

    root = tmp_path / "w"
    (root / "bin").mkdir(parents=True)
    (root / "bin" / "agy").write_text(f"#!{sys.executable}\n" + AGY_FORK, encoding="utf-8")
    (root / "bin" / "agy").chmod(0o700)
    (root / "kit").mkdir()
    set_plan(root, mode=mode)
    seed_agy(root)
    env = {"PATH": closed_path(root / "bin"), "HOME": os.environ["HOME"], "AGY_KIT": str(root / "kit"),
           "ORCHESTRATOR_OUTPUT_BUNDLE_PATH": str(root / "result.json")}
    started = time.monotonic()
    try:
        outcome = agy_fork.fork(AGY_ID, home=agy_fork.agy_home(), cwd=root, env=env, transport_root=transport,
                                bounds=agy_fork.Bounds(**bounds))
    except agy_fork.AgyForkFailed as refused:
        outcome = refused
    return outcome, time.monotonic() - started, root


@pytest.mark.parametrize(("mode", "bound", "reason", "keys"), [
    ("slow_start", "ready", "unexpected_screen", ""),
    ("no_confirm_wait", "confirm", "fork_not_confirmed", "/fork\n"),
    ("redraw_reveals", "confirm", "fork_not_confirmed", "/fork\n"),
])
def test_step_refuses_after_its_bound_and_cleans_up(tmp_path, transport_root, mode, bound, reason, keys):
    """10 and 8. A TUI never ready, a fork never confirmed, and an older confirmation block, followed by a later turn,
    that a redraw brings back into view: refused after the bound; the TUI ended and the namespace removed. The TUI
    ran with the step's own `PATH`, not this process's (which leads to the suite's blocking stubs): tmux would give
    the pane its creating client's."""
    outcome, elapsed, root = fork_step(tmp_path, transport_root, mode, **{bound: 2.0})
    (tui,) = tuis(root)
    assert (getattr(outcome, "reason", outcome), tui["keys"], elapsed >= 2.0, alive(tui["pid"]),
            list(transport_root.iterdir()), tui["env"]["PATH"]) == (
        reason, keys, True, False, [], closed_path(root / "bin"))


def _failing_once(original, error, when=lambda *args: True):
    fired = []

    def call(*args, **kwargs):
        if not fired and when(*args):
            fired.append(True)
            raise error
        return original(*args, **kwargs)
    return call


def _tmux_failures():
    from orchestrator.providers import agy_fork
    from orchestrator.providers.interactive_terminal import InteractiveTerminalError

    adapter, backend = agy_fork.InteractiveTerminalTurnQueueAdapter, agy_fork._TmuxInteractiveTerminalBackend
    timeout = subprocess.TimeoutExpired(["tmux"], 1.0)
    reads = []      # the first status read is the pane start's own; the second is the step's first look
    return {
        "reservation": (adapter, "reserve_recoverable", InteractiveTerminalError("no namespace"), None),
        "pane_status": (backend, "pane_process_status", timeout, lambda *_: reads.append(1) or len(reads) == 2),
        "offer_keys": (backend, "offer_keys", InteractiveTerminalError("keys refused"), None),
        "tmux_command": (subprocess, "run", timeout, lambda argv, *_: "send-keys" in argv and "-l" in argv),
    }


@pytest.mark.parametrize("point", ["reservation", "pane_status", "offer_keys", "tmux_command"])
def test_step_turns_a_tmux_error_into_tmux_failed_and_cleans_up(tmp_path, transport_root, monkeypatch, point):
    """8. A tmux error or timeout inside the step (the reservation, a pane status read, the Enter, a tmux command)
    refuses `tmux_failed`, which the call fails as `provider_preparation_failed`; the TUI is ended and the namespace
    removed."""
    owner, name, error, when = _tmux_failures()[point]
    monkeypatch.setattr(owner, name, _failing_once(getattr(owner, name), error, when or (lambda *args: True)))
    outcome, _elapsed, root = fork_step(tmp_path, transport_root, "default")
    assert (getattr(outcome, "reason", outcome), [alive(tui["pid"]) for tui in tuis(root) if alive(tui["pid"])],
            list(transport_root.iterdir())) == ("tmux_failed", [], [])


def test_a_cleanup_cut_short_by_a_signal_runs_again_while_registered(tmp_path, transport_root, monkeypatch):
    """8 and 11. A run-ending signal that cuts the cleanup short: the cleanup runs once more before the step's control
    is unregistered (so a third signal still reaches the TUI's group), the signal passes through, and nothing is
    left."""
    from orchestrator.providers import agy_fork, control

    adapter = agy_fork.InteractiveTerminalTurnQueueAdapter
    registered = []
    original = adapter.recover_failed

    def recover(self, *args, **kwargs):
        registered.append(bool(control._live_invocations))
        if len(registered) == 1:
            raise control.RunSignal(signal.SIGINT)
        return original(self, *args, **kwargs)
    monkeypatch.setattr(adapter, "recover_failed", recover)
    with pytest.raises(control.RunSignal):
        fork_step(tmp_path, transport_root, "default")
    (tui,) = tuis(tmp_path / "w")
    assert (registered, alive(tui["pid"]), list(transport_root.iterdir())) == ([True, True], False, [])


SCREENS = ROOT / "tests" / "fixtures" / "agy_fork_screens"
L1_SOURCE, L1_FORK = "6072ceee-9993-4d71-b08d-eb1088cb086f", "cc5dcd93-04ce-4e29-bc58-422614c96f87"


@pytest.mark.parametrize(("screen", "predicate", "state", "expected"), [
    ("ready.txt", "ready", "running", True),
    ("menu.txt", "menu", "running", True),
    ("confirmed-45-rows.txt", "confirmed", "running", True),
    ("confirmed-10-rows.txt", "confirmed", "running", None),
    ("exit-typed.txt", "exit_typed", "running", True),
    ("exited.txt", "exited", "exited", True),
    ("exited.txt", "pair", "exited", L1_FORK),
])
def test_real_agy_screens_meet_their_predicates(screen, predicate, state, expected):
    """D9 steps 3 to 7 against the real `agy 1.5.20` TUI's own screens (`capture-pane -p -J`, from the live check's
    hand-driven launch and probe P3b): each meets the predicate of its step. The 10-row capture of the confirmation
    has scrolled the `> /fork` block off, so it keeps the step waiting (and then refuses `fork_not_confirmed`); the
    step's own pane is 45 rows. `exit_typed` needs the same screen on two reads."""
    from orchestrator.providers import agy_fork

    rows = agy_fork._rows((SCREENS / screen).read_bytes().decode("utf-8", "replace"))
    look = agy_fork._Look(rows, state, 0 if state == "exited" else None)
    check = getattr(agy_fork._Screen(L1_SOURCE, "1.5.20", ROOT), predicate)
    if predicate == "exit_typed":
        check(look)
    assert check(look) == expected


def test_step_refuses_a_new_screen_naming_both_versions(tmp_path, transport_root):
    """9. `--version` prints `1.6.0` and there is no status line: `unexpected_screen`, the message naming the version
    seen, the version last verified and the live check; nothing was typed."""
    outcome, _elapsed, root = fork_step(tmp_path, transport_root, "new_version_screen", ready=2.0)
    (tui,) = tuis(root)
    assert (outcome.reason, "1.6.0" in str(outcome), "1.5.20" in str(outcome), "live check" in str(outcome),
            tui["keys"], list(transport_root.iterdir())) == ("unexpected_screen", True, True, True, "", [])


# ---- D9, A1 items 11 to 14: signals, retry, reuse, the result path ------------------------------------------------

def start_run(root: Path, session: str = AGY_ID) -> subprocess.Popen:
    return subprocess.Popen([sys.executable, "-m", "orchestrator", *RUN, "--input", "message=hi", "--input",
                             f"session={session}"], cwd=root, env=_env(root, {}), stdout=subprocess.DEVNULL,
                            stderr=subprocess.PIPE, text=True, start_new_session=True)


def wait_tuis(root: Path, count: int, timeout: float = 90) -> list[dict]:
    deadline = time.monotonic() + timeout
    while len(tuis(root)) < count and time.monotonic() < deadline:
        time.sleep(0.1)
    assert len(tuis(root)) >= count, "the TUI did not start"
    return tuis(root)


def finished(process: subprocess.Popen, timeout: float = 60) -> str:
    try:
        return process.communicate(timeout=timeout)[1]
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()
        raise AssertionError(f"the run did not exit within {timeout} s") from None


@pytest.mark.parametrize("source", [FORK, PARALLEL_FORK], ids=["main-thread", "worker-thread"])
def test_sigint_during_the_step_cleans_up_and_resume_forks_anew(tmp_path, source):
    """11. SIGINT while the TUI is not ready (on the main thread, and in a parallel item's worker thread): exit 130,
    nothing left running, the namespace gone; `resume` forks anew and commits."""
    root = agy_workspace(tmp_path / "w", source, mode="slow_start")
    seed_agy(root)
    process = start_run(root)
    wait_tuis(root, 1)
    process.send_signal(signal.SIGINT)
    stderr = finished(process)
    assert (process.returncode, no_leftovers(root)) == (130, CLEAN), stderr
    set_plan(root)
    resumed = _refused_resume(root)
    assert (resumed.returncode, len(headless_launches(root)) >= 1, no_leftovers(root)) == (0, True, CLEAN), \
        resumed.stderr


def test_sigint_during_the_confirmation_wait_leaves_nothing(tmp_path):
    """11. SIGINT after `/fork` and its Enter, while the step waits for the confirmation: exit 130; the tmux server,
    the namespace, the TUI and every process carrying the attempt's result locator are gone."""
    root = agy_workspace(tmp_path / "w", FORK, mode="no_confirm_wait")
    seed_agy(root)
    process = start_run(root)
    wait_tuis(root, 1)
    deadline = time.monotonic() + 60
    while tuis(root)[0]["keys"] != "/fork\n" and time.monotonic() < deadline:
        time.sleep(0.1)
    (tui,) = tuis(root)
    server = json.loads((namespace(tui) / "server.json").read_text())["server_pid"]
    process.send_signal(signal.SIGINT)
    stderr = finished(process)
    assert (process.returncode, tui["keys"], alive(server), no_leftovers(root)) == (130, "/fork\n", False, CLEAN), \
        stderr


def _recover_after_kill(root: Path) -> subprocess.CompletedProcess[str]:
    """`resume` beside the left tmux server is refused naming its pid; after `kill_processes_under` (and the
    namespace removed, which only the cleanup removes) `resume` forks anew and commits."""
    import shutil
    from tests.stand_in_kit import kill_processes_under

    servers = [json.loads((namespace(tui) / "server.json").read_text())["server_pid"]
               for tui in tuis(root) if (namespace(tui) / "server.json").exists()]
    refused = _refused_resume(root)
    assert (kill_processes_under(root), refused.returncode) == ([], 2), refused.stderr
    assert (first_code(refused), all(str(pid) in refused.stderr for pid in servers), len(servers)) == (
        "resume_attempt_process_alive", True, 1), refused.stderr
    for tui in tuis(root):
        shutil.rmtree(namespace(tui), ignore_errors=True)
    set_plan(root)
    return _refused_resume(root)


def test_sigkill_of_the_run_during_the_step_leaves_a_server_resume_refuses(tmp_path):
    """11. SIGKILL of the run while the TUI is not ready: `resume` is refused `resume_attempt_process_alive`, naming
    the tmux server; once it is killed, `resume` forks anew and commits."""
    root = agy_workspace(tmp_path / "w", FORK, mode="slow_start")
    seed_agy(root)
    process = start_run(root)
    wait_tuis(root, 1)
    os.kill(process.pid, signal.SIGKILL)
    finished(process)
    resumed = _recover_after_kill(root)
    assert (resumed.returncode, len(headless_launches(root)), no_leftovers(root)) == (0, 1, CLEAN), resumed.stderr


def test_three_sigints_during_the_step_end_the_run_at_once(tmp_path):
    """11. Three SIGINTs while the TUI is not ready: the run exits 130 at once and the TUI's group is ended. When the
    third lands before the cleanup has ended the tmux server, `resume` is refused `resume_attempt_process_alive`
    naming it (the SIGKILL test pins that refusal); either way `resume` then forks anew and commits."""
    from tests.stand_in_kit import kill_processes_under

    root = agy_workspace(tmp_path / "w", FORK, mode="slow_start")
    seed_agy(root)
    process = start_run(root)
    (tui,) = wait_tuis(root, 1)
    for _ in range(3):
        process.send_signal(signal.SIGINT)
        time.sleep(0.05)
    stderr = finished(process, timeout=30)
    assert (process.returncode, alive(tui["pid"])) == (130, False), stderr
    set_plan(root)
    resumed = _refused_resume(root)
    if resumed.returncode == 2:
        assert first_code(resumed) == "resume_attempt_process_alive", resumed.stderr
        resumed = _recover_after_kill(root)
    kill_processes_under(root, timeout=0)
    assert (resumed.returncode, len(headless_launches(root)), no_leftovers(root)) == (0, 1, CLEAN), resumed.stderr


def test_a_failed_launch_forks_anew_on_resume(tmp_path):
    """12. The first headless launch exits 1; on `resume` attempt 2 forks again: `F2` differs from `F1`, attempt 1's
    `session_source.json` names `F1`, and no launch of attempt 2 names `F1`."""
    root = agy_workspace(tmp_path / "w", FORK, headless=[{"exit": 1}])
    seed_agy(root)
    assert run(root, AGY_ID).returncode == 1
    resumed = _refused_resume(root)
    assert resumed.returncode == 0, resumed.stderr
    first, second = attempts(root)
    f1, f2 = (json.loads((attempt / "session_source.json").read_text())["fork_id"] for attempt in (first, second))
    launches = headless_launches(root)
    assert (f1 != f2, [conversation(argv) for argv in launches], len(tuis(root))) == (True, [f1, f2], 2)


def test_committed_agy_fork_is_reused_without_its_source(tmp_path):
    """13. `<S>.db` deleted after the commit: `resume` launches nothing and reports no changed input."""
    root = agy_workspace(tmp_path / "w", FORK)
    source = seed_agy(root)
    assert run(root, AGY_ID).returncode == 0
    source.unlink()
    resumed = _refused_resume(root)
    assert (resumed.returncode, len(tuis(root)), len(headless_launches(root)), "changed" in resumed.stderr) == (
        0, 1, 1, False), resumed.stderr


def test_agy_fork_from_another_directory_commits_through_the_absolute_path(tmp_path):
    """14. The source's workspace is another directory: the fork's result path is absolute, so it commits."""
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    root = agy_workspace(tmp_path / "w", FORK)
    seed_agy(elsewhere)
    done = run(root, AGY_ID)
    assert (done.returncode, memo(root)[-1]["value"], list(elsewhere.iterdir())) == (0, {"ok": True}, []), done.stderr


def test_agy_append_from_another_directory_still_misses_its_result(tmp_path):
    """14. An agy append (D3 unchanged) launched outside the conversation's workspace: `provider_result_missing`."""
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    root = agy_workspace(tmp_path / "w", APPEND)
    seed_agy(elsewhere)
    done = run(root, AGY_ID)
    assert (done.returncode, failure(root)["code"]) == (1, "provider_result_missing"), done.stderr


@pytest.mark.parametrize(("source", "template", "session", "rendering"), [
    (FORK, "agy_metered", AGY_ID, "file/2-absolute"),
    (FORK, "claude_metered", CLAUDE_ID, "file/2"),
    (APPEND, "agy_metered", AGY_ID, "file/2"),
    (PLAIN, "agy_metered", AGY_ID, "file/2"),
], ids=["agy-fork", "claude-fork", "agy-append", "agy-plain"])
def test_only_an_agy_fork_renders_the_absolute_result_path(tmp_path, homes, source, template, session, rendering):
    """14. The step's `delivery` input part: `file/2-absolute` for an agy fork, `file/2` for every other call."""
    from orchestrator.workflow.run_ref.contracts import canonical_sha256

    seed_claude(homes[0])
    root = agy_workspace(tmp_path / "w", source, template)
    seed_agy(root)
    done = run(root, session)
    assert done.returncode == 0, done.stderr
    (committed,) = [row for row in memo(root) if row["record"] == "committed"]
    assert committed["input_parts"]["delivery"] == canonical_sha256(rendering)


def test_live_check_program_forks_once_in_each_directory(tmp_path):
    """A5. The live check's program (`experiments/provider_session_probe/fork_parallel.orc`), bound to agy, run with
    the stand-ins: its two items fork in the two directories, each launch runs where its item's TUI ran, and both
    commit."""
    probe = ROOT / "experiments" / "provider_session_probe"
    root = agy_workspace(tmp_path / "w", PLAIN, value={"word": "HERON-7Q"})
    dirs = [root / "A", root / "B"]
    for directory in dirs:
        directory.mkdir()
    seed_agy(dirs[0])
    done = cli(root, "run", str(probe / "fork_parallel.orc"), "--source-root", str(probe), "--provider-externs-file",
               str(probe / "agy.json"), "--input", f"source_session={AGY_ID}", "--input", f"dir_a={dirs[0]}",
               "--input", f"dir_b={dirs[1]}")
    assert done.returncode == 0, done.stderr
    launches = _kit_rows(root, "headless.jsonl")
    assert (sorted(tui["cwd"] for tui in tuis(root)), sorted({row["cwd"] for row in launches}), len(launches),
            len({conversation(row["argv"]) for row in launches}), memo(root)[-1]["value"]) == (
        [str(directory) for directory in dirs], [str(directory) for directory in dirs], 4, 2, [{"word": "HERON-7Q"}] * 2)
