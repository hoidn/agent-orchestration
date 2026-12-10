"""Two-turn contract delivery: `:delivery :two-turn` on `provider-result`.

Design `docs/design/provider_two_turn_contract_delivery.md`, plan
`docs/plans/2026-11-29-two-turn-contract-delivery-plan.md` (Task T1; item numbers in the docstrings). Runs go
through the public `orchestrator run` and `resume` with one stand-in for `claude`, `codex` and `agy` on a closed
`PATH`, following a per-launch plan; the session homes are scratch directories (autouse fixture), so no test reads
a real home or reaches a real CLI. Prompt bytes are checked as equalities between what the stand-in received and
the attempt's `prompt.txt`, never against wording.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time

import pytest

from orchestrator.contracts.closed_program.node_walk import _ast_nodes
from orchestrator.contracts.closed_program.program import ClosedProgram, ClosedProgramInvalid
from orchestrator.contracts.closed_program.sites import assign_sites
from orchestrator.providers.pricing import cap_cost, load_price_table
from orchestrator.providers.types import (InputMode, ProviderSessionMetadataMode, ProviderSessionSupport,
                                          ProviderTemplate)
from orchestrator.providers.usage import spent
from orchestrator.workflow_lisp.build import FrontendBuildRequest
from orchestrator.workflow_lisp.closed.artifact import build_closed_program_bundle
from tests.agent_session_shims import closed_path
from tests.workflow_lisp_closed_program_helpers import build_outcome

ROOT = Path(__file__).resolve().parents[1]
TASK = "Answer the question."
CLAUDE_ID = "11111111-1111-4111-8111-111111111111"

# One stand-in for `claude`, `codex` and `agy`, by its file name. Launch n follows entry n of the JSON list in
# STANDIN_PLAN (missing entries take the defaults): `result` valid / invalid / none (default: valid for a resumed
# or plain launch, none for a fresh session launch, which has no contract), `exit`, `sleep` seconds, `session`
# "other" (a resumed launch names another session), `no_session`, `error` (the stream ends in an error), `usage`
# false (no usage reported), `out` (output tokens), `kill_run` (kill the parent run as the launch ends), `hang`.
# It logs one row per launch: tool, argv, the prompt it received, the session it was asked to resume, its own.
STANDIN = r'''import json, os, signal, sys, time, uuid
from pathlib import Path
argv, tool = sys.argv[1:], Path(sys.argv[0]).name
prompt = argv[argv.index("-p") + 1] if tool == "agy" else sys.stdin.read()
log = Path(os.environ["STANDIN_LOG"])
n = len(log.read_text().splitlines()) if log.exists() else 0
plan = json.loads(os.environ.get("STANDIN_PLAN", "[]"))
step = plan[n] if n < len(plan) else {}
if tool == "claude":
    given, session_command = (argv[argv.index("--resume") + 1] if "--resume" in argv else None), "stream-json" in argv
elif tool == "codex":
    given, session_command = (argv[2] if argv[:2] == ["exec", "resume"] else None), "--json" in argv
else:
    given = argv[argv.index("--conversation") + 1] if "--conversation" in argv else None
    session_command = "--output-format" in argv
sid = given if given is not None and step.get("session") != "other" else str(uuid.uuid4())
with log.open("a", encoding="utf-8") as rows:
    rows.write(json.dumps({"tool": tool, "argv": argv, "prompt": prompt, "resumed": given, "sid": sid}) + "\n")
def line(row):
    sys.stdout.write(json.dumps(row) + "\n")
ids = {} if step.get("no_session") else {"session_id": sid}
out = step.get("out", 1)
if tool in ("claude", "codex") and session_command and step.get("die"):    # cut off before any usage line
    line({"type": "system", "subtype": "init", **ids} if tool == "claude" else {"type": "thread.started", "thread_id": sid})
    sys.stdout.flush()
    sys.exit(1)
if tool == "claude" and session_command:
    # As Claude Code 2.1.332 reports (probe T-C): `result.usage` is the launch's own, while `modelUsage` and
    # `total_cost_usd` are the session's totals, so a resumed launch's figures include every earlier launch's.
    totals_path = Path(f"{log}.claude-{sid}.json")      # one file per session: map items run at once
    before = json.loads(totals_path.read_text()) if totals_path.exists() else {}
    own = {"inputTokens": 3, "outputTokens": out, "cacheReadInputTokens": 0, "cacheCreationInputTokens": 0}
    session = {key: before.get(key, 0) + value for key, value in own.items()}
    session_cost = before.get("cost", 0) + out / 1000
    totals_path.write_text(json.dumps({**session, "cost": session_cost}))
    line({"type": "system", "subtype": "init", **ids})
    line({"type": "assistant", **ids, "message": {"id": f"m{n}", "model": "claude-haiku-5-5",
          "content": [{"type": "text", "text": "done"}], "usage": {"input_tokens": 3, "output_tokens": out}}})
    line({"type": "result", "subtype": "success", "is_error": bool(step.get("error")), "result": "done", **ids,
          "usage": {"input_tokens": 3, "output_tokens": out}, "total_cost_usd": session_cost,
          "modelUsage": {"claude-haiku-5-5": {**session, "costUSD": session_cost}}})
elif tool == "codex" and session_command:
    if not step.get("no_session"):
        line({"type": "thread.started", "thread_id": sid})
    line({"type": "turn.started"})
    line({"type": "item.completed", "item": {"id": "item_0", "type": "agent_message", "text": "done"}})
    # As codex-cli 0.172.0 reports (probe T-X2): a resumed launch's `turn.completed.usage` is the thread's total.
    totals_path = Path(f"{log}.codex-{sid}.json")
    before = json.loads(totals_path.read_text()) if totals_path.exists() else {}
    own = {"input_tokens": 3, "cached_input_tokens": 0, "cache_write_input_tokens": 0, "output_tokens": out,
           "reasoning_output_tokens": 0}
    usage = {key: before.get(key, 0) + value for key, value in own.items()}
    totals_path.write_text(json.dumps(usage))
    line({"type": "turn.failed", "error": {"message": "boom"}} if step.get("error")
         else {"type": "turn.completed", **({"usage": usage} if step.get("usage", True) else {})})
elif tool == "agy" and session_command:
    named = "" if step.get("no_session") else sid
    line({"event": "init", "conversation_id": named, "init": {"model": "gemini-3.8-flash"}})
    usage = {"input_tokens": 3, "output_tokens": out, "thinking_tokens": 0, "cache_read_tokens": 0,
             "total_tokens": 3 + out}
    line({"event": "step_update", "step_update": {"conversation_id": named, "step_index": 1, "state": "DONE",
          "step_type": "agent_response", "text_delta": "done", "usage": usage}})
    line({"event": "result", "result": {"conversation_id": named, "status": "ERROR" if step.get("error") else "SUCCESS",
          "response": "done", "usage": usage, "num_turns": 1}})
else:
    sys.stdout.write("done\n")
sys.stdout.flush()
time.sleep(step.get("sleep", 0))
if step.get("hang"):
    Path(str(log) + ".pid").write_text(str(os.getpid()))
    time.sleep(120)
result = step.get("result", "valid" if given is not None or not session_command else "none")
if result != "none":
    Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(
        '{"ok": true}' if result == "valid" else '{"ok": "no"}', encoding="utf-8")
if step.get("kill_run"):
    os.kill(os.getppid(), signal.SIGKILL)
sys.exit(step.get("exit", 0))
'''

HEAD = '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule main) (export run)
  (defrecord Result (ok Bool))
  (defprompt work (:fills (task :text)) -> Result "{task}")
'''
POLICY = ':model "claude-haiku-5-5" :effort "low"'
ONE = HEAD + f'''  (defworkflow run ((task String)) -> Result
    (provider-result providers.review :prompt (work :task task) {POLICY} :timeout-sec 600 DELIVERY)))'''
TWO_TURN, COMPOSED = ONE.replace("DELIVERY", ":delivery :two-turn"), ONE.replace(" DELIVERY", "")
TIMED = HEAD + f'''  (defworkflow run ((task String) (timeout Int)) -> Result
    (provider-result providers.review :prompt (work :task task) {POLICY} :timeout-sec TIMEOUT :delivery :two-turn)))'''


@pytest.fixture(autouse=True)
def homes(tmp_path, monkeypatch):
    """Scratch session homes for every test and every run it starts."""
    claude, codex = tmp_path / "claude-home", tmp_path / "codex-home"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude))
    monkeypatch.setenv("CODEX_HOME", str(codex))
    return claude, codex


def workspace(root: Path, source: str, template: str) -> Path:
    root.mkdir(parents=True)
    (root / "main.orc").write_text(source, encoding="utf-8")
    (root / "prompt.md").write_text(TASK + "\n", encoding="utf-8")
    (root / "providers.json").write_text(json.dumps({"providers.review": template}), encoding="utf-8")
    (root / "prompts.json").write_text(json.dumps({"prompts.base": {"asset_file": "prompt.md"}}), encoding="utf-8")
    (root / "bin").mkdir()
    for tool in ("claude", "codex", "agy"):
        (root / "bin" / tool).write_text(f"#!{sys.executable}\n" + STANDIN, encoding="utf-8")
        (root / "bin" / tool).chmod(0o700)
    return root


def _env(root: Path, plan: list) -> dict:
    return {**os.environ, "PATH": closed_path(root / "bin"), "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1",
            "STANDIN_LOG": str(root / "requests.jsonl"), "STANDIN_PLAN": json.dumps(plan)}


RUN = ("run", "main.orc", "--source-root", ".", "--provider-externs-file", "providers.json",
       "--prompt-externs-file", "prompts.json")


def cli(root: Path, *argv: str, plan: list = ()) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-m", "orchestrator", *argv], cwd=root, env=_env(root, list(plan)),
                          capture_output=True, text=True, check=False, timeout=300)


def run(root: Path, *extra: str, plan: list = ()) -> subprocess.CompletedProcess[str]:
    return cli(root, *RUN, "--no-chat", "--input", f"task={TASK}", *extra, plan=plan)


def resume(root: Path, plan: list = ()) -> subprocess.CompletedProcess[str]:
    return cli(root, "resume", run_root(root).name, "--no-chat", plan=plan)


def requests(root: Path) -> list[dict]:
    path = root / "requests.jsonl"
    return [json.loads(row) for row in path.read_text().splitlines()] if path.exists() else []


def run_root(root: Path) -> Path:
    (only,) = (root / ".orchestrate" / "runs").iterdir()
    return only


def memo(root: Path) -> list[dict]:
    return [json.loads(row) for row in (run_root(root) / "memo.jsonl").read_text().splitlines()]


def records(root: Path) -> list[str]:
    runs = root / ".orchestrate" / "runs"
    return [row["record"] for row in memo(root)] if runs.exists() and any(runs.iterdir()) else []


def failed_codes(root: Path) -> list[str]:
    return [row["code"] for row in memo(root) if row["record"] == "failed"]


def attempts(root: Path) -> list[Path]:
    return sorted(path.parent for path in root.glob(".orchestrate/runs/*/effects/*/attempt-*/prompt.txt"))


def as_digested(root: Path, attempt: Path) -> str:
    """The attempt's `prompt.txt` (as sent, its result path absolute) with that path put back in the workspace-relative
    form the run digested; checked against the attempt's `started` row."""
    absolute = str(attempt / "result.json")
    digested = (attempt / "prompt.txt").read_text().replace(absolute, os.path.relpath(absolute, root))
    run = attempt.parents[2]
    (started,) = [row for row in map(json.loads, (run / "memo.jsonl").read_text().splitlines())
                  if row["record"] == "started" and run / row["result_path"] == attempt / "result.json"]
    assert "sha256:" + hashlib.sha256(digested.encode()).hexdigest() == started["input_parts"]["prompt"]
    return digested


def first_code(done: subprocess.CompletedProcess[str]) -> str:
    return next(line[1:].split("]", 1)[0] for line in done.stderr.splitlines() if line.startswith("["))


def committed_value(root: Path):
    return next(row["value"] for row in memo(root) if row["record"] == "committed")


def stream_session(attempt: Path) -> str | None:
    """The session the attempt's first launch printed, or None for a plain launch."""
    first = (attempt / "stdout.txt").read_text().splitlines()[0]
    return json.loads(first).get("session_id") if first.startswith("{") else None


def without_result_path(prompt: str) -> str:
    """The prompt with its run-specific result path replaced, so two runs' prompts compare."""
    return re.sub(r"\.orchestrate/runs/[^\s`'\"]+/result\.json", "RESULT", prompt)


def build(root: Path, source: str, template: str = "claude_unrestricted_workspace"):
    workspace(root, source, template)
    return build_closed_program_bundle(FrontendBuildRequest(source_path=root / "main.orc", source_roots=(root,),
        entry_workflow="main::run", provider_externs_path=root / "providers.json",
        prompt_externs_path=root / "prompts.json", workspace_root=root))


def provider_nodes(tree) -> list[dict]:
    bodies = [tree["body"], *(definition["body"] for definition in tree["definitions"].values())]
    return [node for body in bodies for node in _ast_nodes(body) if node.get("class") in {"provider", "provider_phased"}]


# ---- 1 to 4: the frontend and the closed program ------------------------------------------------------------------

def test_keyword_compiles_into_a_provider_node_with_the_delivery_literal(tmp_path):
    """1. `:delivery :two-turn` builds an ordinary `provider` node whose policy carries the delivery literal."""
    (node,) = provider_nodes(build(tmp_path / "w", TWO_TURN).program.tree)
    delivery = node["policy"]["delivery"]
    assert (node["class"], delivery["k"], delivery["v"]) == ("provider", "lit", "two-turn")


PARALLEL = HEAD + f'''  (defworkflow run ((task String)) -> List[Result]
    (list/map-effect ((item (list "a" "b"))) :max 2 :parallel 2 :workspace (string/concat item "/w")
      (provider-result providers.review :prompt (work :task item) {POLICY} :delivery :two-turn))))'''
ROLE = HEAD + '''  (defproc ask2 :forall (T)
      ((who Provider) (model String) (effort String) (timeout Int) (prompt Prompt[T])) -> T
    (provider-result who :model model :effort effort :timeout-sec timeout :delivery :two-turn :prompt prompt))
  (defworkflow run ((task String)) -> Result
    (let* ((reviewer (bind-proc (proc-ref ask2) :who providers.review :model "claude-haiku-5-5" :effort "low"
                       :timeout 600))
           (x (reviewer (work :task task)))
           (y (reviewer (work :task "again"))))
      y)))'''
ADMITTED = {
    "timeout-by-name": TIMED.replace("TIMEOUT", "timeout"),
    "no-timeout": TWO_TURN.replace(" :timeout-sec 600", ""),
    "prompt-extern": HEAD + f'''  (defworkflow run ((task String)) -> Result
    (provider-result providers.review :prompt prompts.base :inputs (task) :returns Result {POLICY}
      :delivery :two-turn)))''',
    "role-procedure": ROLE,
    "parallel-map": PARALLEL,
    # A fork is decided at preflight by the bound template (fork design D9): agy forks, Claude and Codex are refused.
    "fork-session": TWO_TURN.replace(":delivery", f':fork-session "{CLAUDE_ID}" :delivery'),
}


@pytest.mark.parametrize("case", sorted(ADMITTED))
def test_admitted_form_compiles_to_a_two_turn_step(tmp_path, case):
    """2. Each admitted form builds, and every provider node it holds is a two-turn `provider` node."""
    nodes = provider_nodes(build(tmp_path / "w", ADMITTED[case]).program.tree)
    assert {(node["class"], node["policy"]["delivery"]["v"]) for node in nodes} == {("provider", "two-turn")}


AGENT_TURN = HEAD + '''  (defworkflow run ((task String)) -> Result
    (let* ((a (agent providers.review))) (provider-result a :prompt (work :task "t") :delivery :two-turn))))'''
REFUSALS = {
    "agent-turn": (AGENT_TURN, "agent_turn_option_unsupported"),
    "continue-session": (TWO_TURN.replace(":delivery", f':continue-session "{CLAUDE_ID}" :delivery'),
                         "provider_result_session_two_turn_unsupported"),
    "materialization-attempts": (TWO_TURN.replace(":delivery", ":materialization-attempts 2 :delivery"),
                                 "provider_phased_delivery_policy_invalid"),
    "unknown-value": (TWO_TURN.replace(":two-turn", ":three-turn"), "provider_phased_delivery_policy_invalid"),
}


@pytest.mark.parametrize("case", sorted(REFUSALS))
def test_compile_refusal(tmp_path, case):
    """3. Compile refusals by code."""
    source, code = REFUSALS[case]
    assert build_outcome(lambda: build(tmp_path / "w", source)) == ("refused", code)


PHASED = HEAD + '''  (defworkflow run ((task String)) -> Result
    (provider-result providers.review :prompt (work :task task) :delivery :phased :timeout-sec 60)))'''


def _edited(tmp_path, source, edit):
    tree = json.loads(json.dumps(build(tmp_path / "w", source).program.tree))
    (node,) = provider_nodes(tree)
    edit(node)
    tree["sites"] = [list(row) for row in assign_sites(tree)]
    return json.dumps(tree)


@pytest.mark.parametrize("case", ["phased", "continue_session"])
def test_checker_refuses_a_hand_edited_two_turn_node(tmp_path, case):
    """4. The independent checker refuses `two-turn` on `provider_phased`, and beside `continue_session`."""
    if case == "phased":
        artifact = _edited(tmp_path, PHASED, lambda node: node["policy"]["delivery"].update(v="two-turn"))
    else:
        def edit(node):
            node["policy"][case] = {**node["policy"]["delivery"], "v": CLAUDE_ID}
            node["repeat"] = "never" if case == "continue_session" else node["repeat"]
        artifact = _edited(tmp_path, TWO_TURN, edit)
    with pytest.raises(ClosedProgramInvalid, match="delivery"):
        ClosedProgram.from_artifact(artifact)


def test_checker_admits_a_hand_edited_two_turn_fork(tmp_path):
    """4. A fork with two turns is decided at preflight by the bound template (fork design D9): the checker admits
    `fork_session` beside two-turn delivery."""
    artifact = _edited(tmp_path, TWO_TURN, lambda node: node["policy"].update(
        fork_session={**node["policy"]["delivery"], "v": CLAUDE_ID}))
    assert provider_nodes(ClosedProgram.from_artifact(artifact).tree)[0]["policy"]["fork_session"]["v"] == CLAUDE_ID


# ---- 5: capability ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("template", ["claude", "gemini", "omp"])
def test_template_without_resumable_sessions_is_refused_before_started(tmp_path, template):
    """5. Refused `provider_two_turn_unsupported` naming the template: no memo row, no launch, no fallback."""
    root = workspace(tmp_path / "w", TWO_TURN, template)
    done = run(root)
    assert (done.returncode, first_code(done), template in done.stderr, records(root), requests(root)) == (
        1, "provider_two_turn_unsupported", True, [], []), done.stderr


def test_capability_is_refused_before_the_spend_cap(tmp_path):
    """5. Under a cap, a two-turn call on a template without session support is refused for that, not as
    unmetered: binding the built-in name a cap refusal would suggest cannot help a two-turn call."""
    root = workspace(tmp_path / "w", TWO_TURN, "claude_plain")
    done = run(root, "--max-cost-usd", "5")
    assert (done.returncode, first_code(done), records(root), requests(root)) == (
        1, "provider_two_turn_unsupported", [], []), done.stderr


def test_capability_needs_a_resume_command_and_a_session_codec():
    """5. A workflow template's session support without `resume_command`, or with another codec, is not capable;
    every built-in the design names is."""
    from orchestrator.providers.registry import ProviderRegistry
    from orchestrator.workflow.evaluated.providers import two_turn_capable

    claude = ProviderSessionMetadataMode.CLAUDE_STREAM_JSON_STDOUT.value
    no_resume = ProviderTemplate(name="w", command=["claude", "-p"], defaults={}, input_mode=InputMode.STDIN,
                                 session_support=ProviderSessionSupport(metadata_mode=claude, fresh_command=["claude"]))
    omp = ProviderTemplate(name="o", command=["omp"], defaults={}, input_mode=InputMode.STDIN,
                           session_support=ProviderSessionSupport(
                               metadata_mode=ProviderSessionMetadataMode.OMP_JSON_STDOUT.value,
                               fresh_command=["omp"], resume_command=["omp", "${SESSION_ID}"]))
    registry = ProviderRegistry()
    capable = [name for name in ("claude_unrestricted_workspace", "agy", "codex", "codex_gpt55",
               "codex_unrestricted_workspace", "codex_gpt55_unrestricted_workspace")
               for name in (name, f"{name}_metered") if registry.get(name) is not None
               and two_turn_capable(registry.get(name))]
    assert (two_turn_capable(no_resume), two_turn_capable(omp), two_turn_capable(None), len(capable)) == (
        False, False, False, 12)


# ---- 6: the launch sequence, per CLI ------------------------------------------------------------------------------

CLIS = ["claude_unrestricted_workspace", "codex_unrestricted_workspace", "agy"]


@pytest.mark.parametrize("template", CLIS)
def test_two_launches_deliver_the_two_slices_of_the_composed_prompt(tmp_path, template):
    """6. The fresh command gets exactly the task, the resume command (with the id the first printed) exactly the
    contract; joined they are `prompt.txt`, the composed twin's prompt; the result commits; `usage.json` holds a
    row of each launch (agy), or the last launch's (Claude and Codex, whose resumed launch reports the session's
    totals)."""
    root = workspace(tmp_path / "w", TWO_TURN, template)
    done = run(root)
    assert done.returncode == 0, done.stderr
    task, contract = requests(root)
    (attempt,) = attempts(root)
    # The twin's one launch is the plain command: its built-in name would launch the metered command, which the
    # stand-in cannot tell from a fresh session launch (it carries the same flags), so it would write no result.
    twin = workspace(tmp_path / "twin", COMPOSED, f"{template}_plain")
    assert run(twin).returncode == 0
    (twin_attempt,) = attempts(twin)
    prompt = (attempt / "prompt.txt").read_text()
    usage = json.loads((attempt / "usage.json").read_text())
    assert (task["resumed"], contract["resumed"], task["prompt"], task["prompt"] + contract["prompt"],
            without_result_path(prompt), committed_value(root), len(usage["rows"]), usage["complete"]) == (
        None, task["sid"], TASK, prompt, without_result_path((twin_attempt / "prompt.txt").read_text()),
        {"ok": True}, 2 if template == "agy" else 1, True)


def test_codex_resume_reads_the_contract_from_stdin(tmp_path):
    """6. Codex: the resumed launch names the session, then `-`, and reads its prompt on stdin."""
    root = workspace(tmp_path / "w", TWO_TURN, "codex_unrestricted_workspace")
    assert run(root).returncode == 0
    task, contract = requests(root)
    assert (task["argv"][:2], contract["argv"][:4]) == (["exec", "--json"], ["exec", "resume", task["sid"], "-"])


# ---- 7 to 10: correction, sessions, failures, the deadline -----------------------------------------------------

def test_invalid_then_valid_result_commits_after_a_correction_launch(tmp_path):
    """7. The third launch resumes the session, ends with the contract and does not carry the task."""
    root = workspace(tmp_path / "w", TWO_TURN, "claude_unrestricted_workspace")
    done = run(root, plan=[{}, {"result": "invalid"}, {"result": "valid"}])
    assert done.returncode == 0, done.stderr
    task, contract, correction = requests(root)
    assert (correction["resumed"], correction["prompt"].endswith(contract["prompt"]),
            TASK in correction["prompt"], committed_value(root)) == (task["sid"], True, False, {"ok": True})


def test_two_invalid_results_fail_the_attempt_and_resume_runs_the_call_again(tmp_path):
    """7. Two invalid results: the validator's code after three launches and no fourth; `resume` runs a new
    attempt with a fresh session and the task again."""
    root = workspace(tmp_path / "w", TWO_TURN, "claude_unrestricted_workspace")
    done = run(root, plan=[{}, {"result": "invalid"}, {"result": "invalid"}])
    assert (done.returncode, len(requests(root)), failed_codes(root)) == (1, 3, ["provider_result_invalid"])
    again = resume(root)
    rows = requests(root)
    assert (again.returncode, rows[3]["resumed"], rows[3]["prompt"], rows[4]["resumed"], len(rows)) == (
        0, None, TASK, rows[3]["sid"], 5), again.stderr
    assert rows[3]["sid"] != rows[0]["sid"]


def test_resumed_launch_naming_another_session_fails_the_attempt(tmp_path):
    """8. No further launch after a resumed launch whose stream names another session."""
    root = workspace(tmp_path / "w", TWO_TURN, "claude_unrestricted_workspace")
    done = run(root, plan=[{}, {"session": "other"}])
    assert (done.returncode, len(requests(root)), "committed" in records(root), len(failed_codes(root))) == (
        1, 2, False, 1)


@pytest.mark.parametrize("step", [{"exit": 1}, {"no_session": True}, {"error": True}],
                         ids=["nonzero", "no-session-id", "stream-error"])
@pytest.mark.parametrize("template", CLIS)
def test_failed_task_launch_makes_no_contract_launch(tmp_path, template, step):
    """9. The task launch exiting nonzero, exiting 0 without a session id, or with an error at the end of its
    stream fails the attempt; no contract launch."""
    root = workspace(tmp_path / "w", TWO_TURN, template)
    done = run(root, plan=[step])
    assert (done.returncode, len(requests(root)), failed_codes(root)) == (1, 1, ["provider_exit_nonzero"])


def test_two_launches_longer_together_than_the_timeout_fail(tmp_path):
    """10. Each launch is shorter than the timeout; together they are longer: `provider_timeout`."""
    root = workspace(tmp_path / "w", TWO_TURN.replace(":timeout-sec 600", ":timeout-sec 6"),
                     "claude_unrestricted_workspace")
    done = run(root, plan=[{"sleep": 3.5}, {"sleep": 3.5}])
    assert (done.returncode, failed_codes(root)) == (1, ["provider_timeout"])


@pytest.mark.parametrize("spelling", ["literal", "name"])
def test_no_launch_starts_with_less_than_a_second_left(tmp_path, spelling):
    """10. A task launch that leaves less than a second of the timeout: no contract launch, `provider_timeout`;
    the same when the timeout is given by a name."""
    source = TIMED.replace("TIMEOUT", "3" if spelling == "literal" else "timeout")
    root = workspace(tmp_path / "w", source, "claude_unrestricted_workspace")
    done = run(root, "--input", "timeout=3", plan=[{"sleep": 2.5}])
    assert (done.returncode, len(requests(root)), failed_codes(root)) == (1, 1, ["provider_timeout"]), done.stderr


# ---- 11 and 12: kills and committed reuse -------------------------------------------------------------------------

def _rerun_after_kill(root: Path, first_sid: str):
    again = resume(root)
    rows = requests(root)
    fresh, contract = rows[-2:]
    assert (again.returncode, "[effect_rerun]" in again.stderr, fresh["resumed"], contract["resumed"],
            [row["resumed"] for row in rows].count(first_sid) <= 1, fresh["sid"] != first_sid) == (
        0, True, None, fresh["sid"], True, True), again.stderr


def test_run_killed_between_the_launches_runs_the_call_again(tmp_path):
    """11. The run is killed as the task launch ends: `resume` logs `effect_rerun`, runs attempt 2 in a new
    session, and never resumes attempt 1's session."""
    root = workspace(tmp_path / "w", TWO_TURN, "claude_unrestricted_workspace")
    killed = run(root, plan=[{"kill_run": True}])
    assert (killed.returncode, len(requests(root)), records(root)) == (-signal.SIGKILL, 1, ["started"]), killed.stderr
    _rerun_after_kill(root, requests(root)[0]["sid"])


def test_run_killed_during_the_contract_launch_runs_the_call_again(tmp_path):
    """11. The run is killed during the contract launch: the same."""
    root = workspace(tmp_path / "w", TWO_TURN, "claude_unrestricted_workspace")
    process = subprocess.Popen([sys.executable, "-m", "orchestrator", *RUN, "--no-chat", "--input", f"task={TASK}"],
                               cwd=root, env=_env(root, [{}, {"hang": True}]), stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, start_new_session=True)
    pid_file = root / "requests.jsonl.pid"
    deadline = time.monotonic() + 120
    while not pid_file.exists() and time.monotonic() < deadline:
        time.sleep(0.1)
    os.killpg(process.pid, signal.SIGKILL)
    process.wait()
    os.kill(int(pid_file.read_text()), signal.SIGKILL)
    assert (len(requests(root)), records(root)) == (2, ["started"])
    _rerun_after_kill(root, requests(root)[0]["sid"])


def test_committed_two_turn_step_makes_no_launch_on_resume(tmp_path):
    """12."""
    root = workspace(tmp_path / "w", TWO_TURN, "claude_unrestricted_workspace")
    assert run(root).returncode == 0
    again = resume(root)
    assert (again.returncode, len(requests(root))) == (0, 2), again.stderr


# ---- 13 to 16: maps, roles, the spend cap, the merge -------------------------------------------------------------

def _sessions(rows: list[dict]) -> dict[str, list]:
    """Each fresh launch's session and the sessions the resumed launches named, in launch order."""
    return {row["sid"]: [other["resumed"] for other in rows if other["resumed"] == row["sid"]]
            for row in rows if row["resumed"] is None}


def _committed_providers(root: Path) -> int:
    return sum(1 for row in memo(root) if row["record"] == "committed" and row["effect_class"] == "provider")


@pytest.mark.parametrize("case", ["parallel-map", "role-procedure"])
def test_each_call_is_its_own_step_with_its_own_session(tmp_path, case):
    """13 and 14. Two map items, or two calls of a role procedure: each its own commit, its own session, resumed
    once by its contract launch."""
    root = workspace(tmp_path / "w", ADMITTED[case], "claude_unrestricted_workspace")
    for item in ("a", "b"):
        (root / item / "w").mkdir(parents=True)
    done = run(root)
    assert done.returncode == 0, done.stderr
    sessions = _sessions(requests(root))
    assert (len(requests(root)), len(sessions), sorted(map(len, sessions.values())), _committed_providers(root)) == (
        4, 2, [1, 1], 2)


def _call_usage(root: Path) -> dict:
    (attempt,) = attempts(root)
    return json.loads((attempt / "usage.json").read_text())


def _tokens(usage: dict) -> list[tuple[int, int]]:
    return [(row["tokens"]["input"], row["tokens"]["output"]) for row in usage["rows"]]


SESSION_TOTALS = {"claude_unrestricted_workspace": 1.01, "codex_unrestricted_workspace": None}


@pytest.mark.parametrize("template", sorted(SESSION_TOTALS))
def test_capped_run_counts_a_session_once(tmp_path, template):
    """15. Under `--max-cost-usd` a plain template with session support is admitted (its launches are metered).
    A resumed Claude or Codex launch reports the session's totals (task 3 in / 1000 out, contract 3 in / 10 out,
    so the second reports 6 / 1010, and Claude USD 1.01): the call's usage is that last figure, and `spent` counts
    it once."""
    root = workspace(tmp_path / "w", TWO_TURN, template)
    done = run(root, "--max-cost-usd", "5", plan=[{"out": 1000}, {"out": 10}])
    assert done.returncode == 0, done.stderr
    usage = _call_usage(root)
    table = load_price_table()
    total, unmetered = spent(run_root(root), table)
    assert (_tokens(usage), usage["reported_cost_usd"], usage["complete"], unmetered, total) == (
        [(6, 1010)], pytest.approx(SESSION_TOTALS[template]), True, [], cap_cost(usage, table))


MERGED_TOKENS = {"claude_unrestricted_workspace": [(6, 1010)], "codex_unrestricted_workspace": [(6, 1010)],
                 "agy": [(3, 1000), (3, 10)]}


@pytest.mark.parametrize("suffix", ["", "_plain"], ids=["built-in-name", "plain-twin"])
@pytest.mark.parametrize("template", sorted(MERGED_TOKENS))
def test_a_two_turn_call_records_its_merged_usage_on_a_built_in_name_and_its_plain_twin(tmp_path, template, suffix):
    """A two-turn call launches the template's session commands, whose stream is metered, whether the step names the
    built-in or its `_plain` twin (which only changes the one-launch command): one usage for the call, merged by the
    codec's rule (Claude and Codex `last`, agy `sum`), with the requested model beside it (design M2)."""
    root = workspace(tmp_path / "w", TWO_TURN, template + suffix)
    done = run(root, plan=[{"out": 1000}, {"out": 10}])
    assert done.returncode == 0, done.stderr
    usage = _call_usage(root)
    assert (len(requests(root)), _tokens(usage), usage["requested_model"]) == (
        2, MERGED_TOKENS[template], "claude-haiku-5-5")


@pytest.mark.parametrize("template", sorted(SESSION_TOTALS))
def test_correction_that_dies_keeps_the_last_reported_totals(tmp_path, template):
    """15 and 16. A Claude or Codex correction launch cut off before it reports usage: the call's usage falls back
    to the contract launch's session totals (6 in / 1010 out), marked incomplete; never zero, never unknown."""
    root = workspace(tmp_path / "w", TWO_TURN, template)
    done = run(root, plan=[{"out": 1000}, {"out": 10, "result": "invalid"}, {"die": True}])
    usage = _call_usage(root)
    assert (done.returncode, len(requests(root)), usage["status"], _tokens(usage), usage["complete"]) == (
        1, 3, "reported", [(6, 1010)], False)


def test_launch_that_reported_nothing_makes_the_usage_incomplete(tmp_path):
    """16. A launch with no usage: the attempt's usage is reported and incomplete, not unknown."""
    root = workspace(tmp_path / "w", TWO_TURN, "codex_unrestricted_workspace")
    done = run(root, plan=[{"usage": False}, {}])
    assert done.returncode == 0, done.stderr
    (attempt,) = attempts(root)
    usage = json.loads((attempt / "usage.json").read_text())
    assert (usage["status"], usage["complete"], len(usage["rows"])) == ("reported", False, 1)


def _usage(output: int, cost=None, complete=True) -> dict:
    return {"status": "reported", "source": "result.modelUsage", "reported_cost_usd": cost, "complete": complete,
            "rows": [{"model": "m", "tokens": {"input": 1, "output": output, "cache_read": 0, "cache_write": 0}}]}


def test_merge_rules():
    """16. `sum` keeps every launch's rows and costs; `last` keeps the last reporting launch only; no launch
    reporting is unknown."""
    from orchestrator.providers.usage import merged_usage

    unknown = {"status": "unknown", "reason": "no_usage_event"}
    summed = merged_usage([_usage(5, 0.5), _usage(7, 0.25)], "sum")
    assert ([row["tokens"]["output"] for row in summed["rows"]], summed["reported_cost_usd"], summed["complete"],
            merged_usage([_usage(5), _usage(7), unknown], "last"), merged_usage([unknown, unknown], "sum")["status"],
            merged_usage([_usage(5)], "last")) == (
        [5, 7], 0.75, True, {**_usage(7), "complete": False}, "unknown", _usage(5))


# ---- 17: a launch workspace ---------------------------------------------------------------------------------------

MIXED = HEAD + f'''  (defworkflow run ((task String)) -> List[Result]
    (list/map-effect ((item (list "a" "b"))) :max 2 :parallel 2 :workspace (string/concat item "/w")
      (let* ((first (provider-result providers.review :prompt (work :task task) {POLICY} :delivery :two-turn))
             (second (provider-result providers.review :prompt (work :task task) {POLICY})))
        second))))'''
# What the composed call of `MIXED` is on the base commit, where the two-turn call cannot be written.
MIXED_BASE = HEAD + f'''  (defworkflow run ((task String)) -> List[Result]
    (list/map-effect ((item (list "a" "b"))) :max 2 :parallel 2 :workspace (string/concat item "/w")
      (provider-result providers.review :prompt (work :task task) {POLICY}))))'''
# Recorded on the base commit `c42221f3` from `MIXED_BASE` (SHA-256 of `prompt.txt` with its result path replaced,
# `without_result_path`): a composed call's bytes do not move.
COMPOSED_IN_WORKSPACE_SHA256 = "e6c72ad6fc699d14d8b0728f25080a35df5d0db77f67d62731b042dce683befb"


def test_launch_workspace_keeps_the_result_locator_out_of_the_task_launch(tmp_path):
    """17. In a map with `:workspace`, the task launch names neither the result path nor its variable, the
    contract launch names both, and the two joined are `prompt.txt`; the composed call sends what it sent before.
    `_plain`: the composed calls launch the plain command, which prints no session (a metered one would), while the
    two-turn calls still launch the session commands."""
    root = workspace(tmp_path / "w", MIXED, "claude_unrestricted_workspace_plain")
    for item in ("a", "b"):
        (root / item / "w").mkdir(parents=True)
    done = run(root)
    assert done.returncode == 0, done.stderr
    rows = requests(root)
    checked = []
    for attempt in attempts(root):
        prompt = (attempt / "prompt.txt").read_text()
        result = os.path.relpath(attempt / "result.json", root)
        session = stream_session(attempt)
        if session is None:
            checked.append(hashlib.sha256(without_result_path(as_digested(root, attempt)).encode()).hexdigest())
            continue
        (task,) = [row for row in rows if row["sid"] == session and row["resumed"] is None]
        (contract,) = [row for row in rows if row["resumed"] == session]
        variable = "ORCHESTRATOR_OUTPUT_BUNDLE_PATH"
        checked.append((result in task["prompt"], variable in task["prompt"], result in contract["prompt"],
                        variable in contract["prompt"], task["prompt"] + contract["prompt"] == prompt))
    assert sorted(checked, key=str) == sorted([(False, False, True, True, True)] * 2
                                              + [COMPOSED_IN_WORKSPACE_SHA256] * 2, key=str)


@pytest.mark.parametrize(("result", "code"), [("invalid", "provider_result_invalid"), ("none", "provider_result_missing")])
def test_a_two_turn_call_whose_result_is_still_wrong_after_the_correction_is_not_retried(tmp_path, result, code):
    """A two-turn call's contract failure is raised inside its attempt's launches, where the retry decision sees it;
    only the code set keeps it from a blind retry (run retry RT4, RT13)."""
    root = workspace(tmp_path / "w", TWO_TURN, "claude_unrestricted_workspace")

    done = run(root, "--max-retries", "2", "--retry-delay", "0", plan=[{}, {"result": result}, {"result": result}])

    assert (done.returncode, len(requests(root)), failed_codes(root)) == (1, 3, [code]), done.stderr
