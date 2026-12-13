"""Task P2 of the staged-workflow authoring plan, run: a call through a wrapper with `Prompt[T]` and `Provider`
parameters is the call written in place (design §4.2, "Measured on the prototype").

Each program is run through `orchestrator run` with the stand-in CLIs of the provider usage tests (a metered
`claude` template), once with every provider call written through the library wrapper `lib::wrap` and once with
the same calls written in place. No provider is reached: the stand-ins are the only CLIs on `PATH`.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

from tests.test_workflow_evaluated_provider_usage import _env, _memo, _orchestrator, _workspace
from tests.stand_in_kit import kill_processes_under
from tests.agent_session_shims import install_agent_shims, shim_requests
from tests.test_workflow_evaluated_agent_turns import fixture as _agent_fixture, memo_of as _agent_memo, turns as _agent_turns
from tests.test_workflow_evaluated_invalidate import _cli

LIB = '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule lib) (export wrap)
  (defproc wrap :forall (T) ((who Provider) (model String) (effort String) (timeout Int) (prompt Prompt[T])) -> T
    (provider-result who :model model :effort effort :timeout-sec timeout :prompt prompt)))
'''
MAIN = '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule main) (import lib :only (wrap)) (export run)
  (defrecord Result (ok Bool))
  (defprompt work (:fills (task :text)) -> Result "Do {task}.")
  (defworkflow run ((message String)) -> Int
    BODY))'''
WRAPPED = '(wrap providers.review "claude-haiku-5-5" "high" 60 (work :task TASK))'
IN_PLACE = ('(provider-result providers.review :model "claude-haiku-5-5" :effort "high" :timeout-sec 60 '
            ':prompt (work :task TASK))')
# Three calls in sequence, two map items, four calls in two loop rounds.
NINE = '''(let* ((a C[message]) (b C["b"]) (c C["c"])
           (mapped (list/map-effect ((x (list "m1" "m2"))) :max 2 C[x]))
           (rounds (loop/recur ((round 0)) :max 2 :on-exhausted 0
                     (let* ((p C["p"]) (q C["q"])) (if (> round 0) (done round) (continue (+ round 1)))))))
      (+ (list/length mapped) rounds))'''
TWO = '(let* ((a C[message]) (b C["b"])) 1)'
FRAME = "=procedure:lib::wrap<main::work@providers.review>["


def _program(root: Path, body: str, call: str) -> Path:
    spelled = body
    while "C[" in spelled:
        head, rest = spelled.split("C[", 1)
        task, tail = rest.split("]", 1)
        spelled = head + call.replace("TASK", task) + tail
    (root / "lib.orc").write_text(LIB, encoding="utf-8")
    (root / "main.orc").write_text(MAIN.replace("BODY", spelled), encoding="utf-8")
    return root


def _spellings(tmp_path: Path, body: str, template: str = "claude_metered") -> dict[str, Path]:
    return {label: _program(_workspace(tmp_path / label, template), body, call)
            for label, call in (("wrapped", WRAPPED), ("in-place", IN_PLACE))}


def _run(root: Path, *extra: str, **standin):
    return _orchestrator(root, "run", "main.orc", "--source-root", ".", "--provider-externs-file", "providers.json",
                         "--input", "message=hi", *extra, **standin)


def _committed(root: Path) -> list[dict]:
    return [row for row in _memo(root) if row.get("record") == "committed"]


def _prompt_text(root: Path, row: dict) -> str:
    """The attempt's prompt, with its own directory (named in the output contract) written `ATTEMPT`."""
    (run,) = (root / ".orchestrate" / "runs").iterdir()
    attempt = (run / row["result_path"]).parent
    text = (attempt / "prompt.txt").read_text(encoding="utf-8")
    return text.replace(str(attempt), "ATTEMPT").replace(str(attempt.relative_to(root)), "ATTEMPT")


def test_wrapper_calls_have_the_policy_parts_and_prompt_texts_of_calls_written_in_place(tmp_path):
    roots = _spellings(tmp_path, NINE)
    for root in roots.values():
        done = _run(root)
        assert done.returncode == 0, done.stderr
    wrapped, in_place = (_committed(roots[label]) for label in ("wrapped", "in-place"))

    assert len({row["identity"] for row in wrapped}) == len(in_place) == 9
    for through, written in zip(wrapped, in_place, strict=True):
        assert through["identity"].startswith(written["identity"] + FRAME), (through["identity"], written["identity"])
        assert through["input_parts"]["policy"] == written["input_parts"]["policy"]
        assert _prompt_text(roots["wrapped"], through) == _prompt_text(roots["in-place"], written)


PAIR_LIB = '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule lib) (export pair)
  (defproc pair :forall (T) ((p__x Prompt[T]) (p Prompt[T])) -> T
    (let* ((first (provider-result providers.review :model "claude-haiku-5-5" :prompt p__x)))
      (provider-result providers.review :model "claude-haiku-5-5" :prompt p))))
'''
PAIR_MAIN = '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule main) (import lib :only (pair)) (export run)
  (defrecord Result (ok Bool))
  (defprompt work (:fills (task :text)) -> Result "Do {task}.")
  (defprompt work2 (:fills (x__task :text)) -> Result "Do {x__task} too.")
  (defworkflow run ((message String)) -> Result
    BODY))'''
PAIR_CALLS = {
    "wrapped": '(pair (work :task message) (work2 :x__task "y"))',
    "in-place": ('(let* ((first (provider-result providers.review :model "claude-haiku-5-5" :prompt (work :task message))))'
                 ' (provider-result providers.review :model "claude-haiku-5-5" :prompt (work2 :x__task "y")))'),
}


def test_each_prompt_argument_reads_its_own_fills_whatever_the_parameter_and_slot_names(tmp_path):
    """Review of P2: the parameter `p__x` with slot `task` and the parameter `p` with slot `x__task` once named one
    fill parameter, and the first call was sent the second prompt's fill."""
    texts = {}
    for label, body in PAIR_CALLS.items():
        root = _workspace(tmp_path / label, "claude_metered")
        (root / "lib.orc").write_text(PAIR_LIB, encoding="utf-8")
        (root / "main.orc").write_text(PAIR_MAIN.replace("BODY", body), encoding="utf-8")
        done = _run(root)
        assert done.returncode == 0, done.stderr
        texts[label] = [_prompt_text(root, row) for row in _committed(root)]

    assert texts["wrapped"] == texts["in-place"] and len(texts["wrapped"]) == 2


ROLES = '''(let* ((planner (bind-proc (proc-ref wrap) :who providers.review :model "claude-haiku-5-5" :effort "high"
                      :timeout 60))
           (coder (bind-proc (proc-ref wrap) :who providers.review :model "claude-haiku-5-5" :effort "EFFORT"
                    :timeout 60))
           (a (planner (work :task "a"))) (b (coder (work :task "b"))) (c (planner (work :task "c"))))
      1)'''


def test_edited_role_literal_plans_a_cut_at_that_roles_first_step(tmp_path):
    """Task P3 (design §4.2, the last rows of "Measured on the prototype"): an edited role literal moves no identity;
    plain `resume` prints a plan whose cut is that role's first committed step, keeping the commits before it."""
    root = _workspace(tmp_path / "w", "claude_metered")
    (root / "lib.orc").write_text(LIB, encoding="utf-8")
    (root / "main.orc").write_text(MAIN.replace("BODY", ROLES.replace("EFFORT", "high")), encoding="utf-8")
    assert _run(root).returncode == 0
    first, second, third = (row["identity"] for row in _committed(root))
    (run,) = (root / ".orchestrate" / "runs").iterdir()
    (root / "main.orc").write_text(MAIN.replace("BODY", ROLES.replace("EFFORT", "low")), encoding="utf-8")

    resumed = _orchestrator(root, "resume", run.name)

    lines = [line.strip() for line in resumed.stderr.splitlines()]
    kept, cancelled = lines.index("kept      1 committed step:"), lines.index(
        "cancelled 2 committed steps, which run again when reached:")
    assert (resumed.returncode, lines[kept + 1:cancelled], [line.split("   (")[0] for line in lines[cancelled + 1:][:2]]) == (
        2, [first], [second, third]), resumed.stderr
    assert f"the cut is at {second}: its input changed (parts: policy, values; files: none)" in lines


SPELLED_LIB = '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule lib) (export spelled)
  (defproc spelled :forall (T) ((p Prompt[T]) (%prompt__0__0 String)) -> T
    (provider-result providers.review :model %prompt__0__0 :prompt p)))
'''
SPELLED_CALLS = {
    "wrapped": '(spelled (work :task message) "claude-haiku-5-5")',
    "in-place": '(provider-result providers.review :model "claude-haiku-5-5" :prompt (work :task message))',
}


def test_an_authored_parameter_spelled_like_a_fill_parameter_keeps_its_own_value(tmp_path):
    """Review of P3, finding 3: a fill parameter's name holds a character no authored name can, so a parameter
    written `%prompt__0__0` is not the fill of the prompt bound to parameter 0."""
    launched = {}
    for label, body in SPELLED_CALLS.items():
        root = _workspace(tmp_path / label, "claude_metered")
        (root / "lib.orc").write_text(SPELLED_LIB, encoding="utf-8")
        (root / "main.orc").write_text(MAIN.replace("(import lib :only (wrap))", "(import lib :only (spelled))")
                                       .replace("-> Int", "-> Result").replace("BODY", body), encoding="utf-8")
        done = _run(root)
        assert done.returncode == 0, done.stderr
        (row,) = _committed(root)
        argv = json.loads((root / "argv.jsonl").read_text(encoding="utf-8").splitlines()[0])["argv"]
        launched[label] = (_prompt_text(root, row), argv[argv.index("--model") + 1])

    assert launched["wrapped"] == launched["in-place"]


def _launches(root: Path) -> int:
    path = root / "argv.jsonl"
    return len(path.read_text(encoding="utf-8").splitlines()) if path.exists() else 0


def test_kill_inside_a_wrapper_call_resumes_with_one_dispatch(tmp_path):
    root = _spellings(tmp_path, TWO)["wrapped"]
    process = subprocess.Popen([sys.executable, "-m", "orchestrator", "run", "main.orc", "--source-root", ".",
                                "--provider-externs-file", "providers.json", "--input", "message=hi"],
                               cwd=root, env=_env(root, mode="hang"), stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        deadline = time.monotonic() + 60
        while _launches(root) < 1 and time.monotonic() < deadline:
            time.sleep(0.05)
    finally:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait()
        assert kill_processes_under(root) == []     # the call runs in its own process group
    (run,) = (root / ".orchestrate" / "runs").iterdir()
    killed = _memo(root)[-1]
    assert (_launches(root), killed["record"]) == (1, "started")

    resumed = _orchestrator(root, "resume", run.name)

    assert resumed.returncode == 0, resumed.stderr
    starts = [row for row in _memo(root) if row.get("record") == "started" and row["identity"] == killed["identity"]]
    assert (len(starts), _launches(root), _memo(root)[-1]["outcome"]) == (2, 3, "completed")


CALLABLE_AGENT_SOURCE = '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule main) (export run)
  (defrecord Response (ok Bool))
  (defprompt review (:fills (doc :text)) -> (result Response :description "Return a structured response.")
    "Inspect: {doc}.")
  (defworkflow run ((task String)) -> Response
    (let* ((reviewer (agent providers.codex)) (answer CALL)) answer)))'''


def test_callable_agent_matches_provider_result(tmp_path, monkeypatch):
    spellings = {
        "callable": '(reviewer (review :doc task))',
        "provider-result": '(provider-result reviewer :prompt (review :doc task))',
    }
    observed = {}
    for label, call in spellings.items():
        root = tmp_path / label
        root.mkdir()
        install_agent_shims(
            root / "bin", monkeypatch, codex_home=root / "codex", claude_home=root / "claude",
            plan={"codex": [{"mode": "success", "result": {"ok": True}}]},
        )
        run = _cli(root, "run", *_agent_fixture(root, CALLABLE_AGENT_SOURCE.replace("CALL", call)))
        assert run.returncode == 0, run.stderr
        run_root, authority, classes, memo = _agent_memo(root)
        (turn,) = _agent_turns(memo, classes).values()
        (request,) = shim_requests(root)
        assert turn["identity"].endswith("/ answer")

        resumed = _cli(root, "resume", run_root.name)
        assert resumed.returncode == 0, resumed.stderr
        assert len(shim_requests(root)) == 1
        observed[label] = (authority.program.tree, _prompt_text(root, turn))

    def without_spans(value):
        if isinstance(value, dict):
            return {key: without_spans(child) for key, child in value.items() if key != "@"}
        if isinstance(value, list):
            return [without_spans(child) for child in value]
        return value

    callable_tree, callable_rendered = observed["callable"]
    explicit_tree, explicit_rendered = observed["provider-result"]
    (callable_turn,) = [node for node in _json_nodes(callable_tree) if node.get("class") == "agent_turn"]
    (explicit_turn,) = [node for node in _json_nodes(explicit_tree) if node.get("class") == "agent_turn"]
    assert callable_tree["result"] == explicit_tree["result"]
    assert callable_turn["site"] == explicit_turn["site"] == "answer"
    assert without_spans(callable_turn) == without_spans(explicit_turn)
    assert callable_rendered == explicit_rendered


CALLABLE_LITERAL_SOURCE = '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule main) (export run)
  (defprompt literal (:fills) -> String "Literal {{value}}.")
  (defworkflow run ((task String)) -> String
    (let* ((reviewer (agent providers.codex)) (answer CALL)) answer)))'''


def test_callable_agent_literal_prompt_matches_a_zero_fill_prompt(tmp_path, monkeypatch):
    spellings = {
        "literal": '(reviewer "Literal {value}.")',
        "zero-fill": '(provider-result reviewer :prompt (literal))',
    }
    prompts = {}
    for label, call in spellings.items():
        root = tmp_path / label
        root.mkdir()
        install_agent_shims(
            root / "bin", monkeypatch, codex_home=root / "codex", claude_home=root / "claude",
            plan={"codex": [{"mode": "success", "result": "done"}]},
        )
        run = _cli(root, "run", *_agent_fixture(root, CALLABLE_LITERAL_SOURCE.replace("CALL", call)))
        assert run.returncode == 0, run.stderr
        _run_root, _authority, classes, memo = _agent_memo(root)
        (turn,) = _agent_turns(memo, classes).values()
        prompts[label] = _prompt_text(root, turn)

    assert prompts["literal"] == prompts["zero-fill"]


def _json_nodes(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _json_nodes(child)
    elif isinstance(value, list):
        for child in value:
            yield from _json_nodes(child)
