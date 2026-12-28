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

import pytest

from tests.test_workflow_evaluated_provider_usage import _env, _memo, _orchestrator, _workspace
from tests.stand_in_kit import kill_processes_under
from tests.agent_session_shims import install_agent_shims, shim_requests
from tests.test_workflow_evaluated_agent_turns import fixture as _agent_fixture, memo_of as _agent_memo, turns as _agent_turns
from tests.test_workflow_evaluated_invalidate import _cli

LIB = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule lib) (export wrap)
  (defproc wrap :forall (T) ((who Provider) (model String) (effort String) (timeout Int) (prompt Prompt[T])) -> T
    (provider-result who :model model :effort effort :timeout-sec timeout :prompt prompt)))
'''
MAIN = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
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


PAIR_LIB = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule lib) (export pair)
  (defproc pair :forall (T) ((p__x Prompt[T]) (p Prompt[T])) -> T
    (let* ((first (provider-result providers.review :model "claude-haiku-5-5" :prompt p__x)))
      (provider-result providers.review :model "claude-haiku-5-5" :prompt p))))
'''
PAIR_MAIN = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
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


SPELLED_LIB = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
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


CALLABLE_AGENT_SOURCE = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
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


CALLABLE_LITERAL_SOURCE = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run)
  (defprompt literal (:fills) -> String "Literal {{value}}.")
  (defworkflow run ((task String)) -> String
    (let* ((reviewer (agent providers.codex)) (answer CALL)) answer)))'''


@pytest.mark.parametrize(("call", "step", "expected_mode", "expected"), [
    ('(reviewer "Literal {value}.")', {"text": '"yes"'}, "text", '"yes"'),
    ('(provider-result reviewer :prompt (literal))', {"result": "yes"}, "checked", "yes"),
])
def test_callable_agent_literal_and_declared_string_have_distinct_delivery(
        tmp_path, monkeypatch, call, step, expected_mode, expected):
    install_agent_shims(
        tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex", claude_home=tmp_path / "claude",
        plan={"codex": [step]},
    )
    run = _cli(tmp_path, "run", *_agent_fixture(tmp_path, CALLABLE_LITERAL_SOURCE.replace("CALL", call)))
    assert run.returncode == 0, run.stderr
    run_root, authority, classes, memo = _agent_memo(tmp_path)
    (node,) = [node for node in _json_nodes(authority.program.tree) if node.get("class") == "agent_turn"]
    (turn,) = _agent_turns(memo, classes).values()

    assert node["result_mode"] == expected_mode
    assert (run_root / turn["result_path"]).is_file() == (expected_mode == "checked")
    assert turn["value"] == memo.terminal.data["value"] == expected
    assert _cli(tmp_path, "resume", run_root.name).returncode == 0
    assert len(shim_requests(tmp_path)) == 1


_MODE_SOURCE = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (import lib :only (wrap)) (export run)
  (defprompt answer (:fills (task :text)) DECLARATION "Reply to {task}.")
  (defworkflow run ((task String)) -> RESULT BODY))'''
_MODE_CALL = '(wrap providers.codex "gpt-6-luna" "low" 30 (answer :task task))'
_MODE_LIB = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule lib) (export wrap)
  (defproc wrap :forall (T) ((who Provider) (model String) (effort String) (timeout Int) (prompt Prompt[T])) -> T
    (let* ((text1 (provider-result who :model model :effort effort :timeout-sec timeout :prompt prompt))) text1)))
'''


def _wrapper_source(arrow, result, body=_MODE_CALL):
    return _MODE_SOURCE.replace("DECLARATION", arrow).replace("RESULT", result).replace("BODY", body)


def _install_mode_wrapper(root, monkeypatch, plan, arrow, result="String"):
    install_agent_shims(root / "bin", monkeypatch, codex_home=root / "codex", claude_home=root / "claude",
                        plan={"codex": plan})
    (root / "lib.orc").write_text(_MODE_LIB)
    return _agent_fixture(root, _wrapper_source(arrow, result))


@pytest.mark.parametrize(("arrow", "result", "bundle", "expected"), [
    ("", "String", {"decoy": True}, '"yes"'),
    ("-> String", "String", "yes", "yes"),
    ("-> Value", "Value", {"ok": True}, {"ok": True}),
])
def test_wrapper_modes(tmp_path, monkeypatch, arrow, result, bundle, expected):
    args = _install_mode_wrapper(tmp_path, monkeypatch, [{"exec_text": '"yes"', "result": bundle}], arrow, result)
    dry = _cli(tmp_path, "run", *args, "--dry-run")
    mode = "checked" if arrow else "text"
    lines = [line for line in dry.stderr.splitlines() if line.startswith("[provider_result_mode]")]
    assert dry.returncode == 0 and [line.split(" | ")[1] for line in lines] == [mode], dry.stderr
    assert not shim_requests(tmp_path)

    run = _cli(tmp_path, "run", *args)
    assert run.returncode == 0, run.stderr
    run_root, authority, _classes, memo = _agent_memo(tmp_path)
    (node,) = [node for node in _json_nodes(authority.program.tree) if node.get("class") == "provider"]
    (commit,) = [entry.data for entry in memo.active_commits.values()]
    (request,) = shim_requests(tmp_path)

    assert node["result_mode"] == mode and ("contract" in node) == bool(arrow)
    assert request["has_bundle"] is bool(arrow)
    locator = run_root / commit["result_path"]
    assert locator.is_file() == bool(arrow)
    if arrow:
        assert json.loads(locator.read_bytes()) == bundle
    assert commit["value"] == memo.terminal.data["value"] == expected
    assert _cli(tmp_path, "resume", run_root.name).returncode == 0
    assert shim_requests(tmp_path) == [request]


def test_checked_wrapper_requires_a_bundle_despite_terminal_text(tmp_path, monkeypatch):
    args = _install_mode_wrapper(tmp_path, monkeypatch, [{"exec_text": '"yes"'}], "-> String")

    run = _cli(tmp_path, "run", *args)

    assert run.returncode != 0
    _, _, _, memo = _agent_memo(tmp_path)
    assert not memo.active_commits and memo.terminal.data["code"] == "provider_result_missing"


@pytest.mark.parametrize(("old_arrow", "new_arrow"), [("", "-> String"), ("-> String", "")])
@pytest.mark.parametrize("editable", [False, True])
def test_wrapper_mode_only_edit_changes_delivery_and_cannot_reuse(tmp_path, monkeypatch, old_arrow, new_arrow, editable):
    from orchestrator.workflow.evaluated.rebase import PlanRefusal, compute_plan, plan_resume
    from orchestrator.workflow.run_ref.contracts import canonical_sha256
    from orchestrator.workflow_lisp.build import FrontendBuildRequest
    from orchestrator.workflow_lisp.closed.artifact import build_closed_program_bundle

    args = _install_mode_wrapper(tmp_path, monkeypatch, [{"exec_text": "same", "result": "same"}], old_arrow)
    if editable:
        from tests.test_workflow_evaluated_provider_delivery import _text_cli

        original = _text_cli(tmp_path, "run", *args, "--editable", STOP_AFTER_TEXT="1")
        assert original.returncode == 75, original.stderr
    else:
        original = _cli(tmp_path, "run", *args)
        assert original.returncode == 0, original.stderr
    run_root, authority, _, memo = _agent_memo(tmp_path)
    (commit,) = memo.active_commits.values()
    identity = commit.data["identity"]
    assert commit.data["value"] == "same"
    assert commit.data["input_parts"]["delivery"] == canonical_sha256("file/2" if old_arrow else "text/1")
    journal = authority.memo_path.read_bytes()
    source_path = tmp_path / "main.orc"
    source_path.write_text(_wrapper_source(new_arrow, "String"))

    if editable:
        candidate = build_closed_program_bundle(FrontendBuildRequest(
            source_path=source_path, source_roots=(tmp_path,), workspace_root=tmp_path,
            provider_externs_path=tmp_path / "providers.json",
        ))
        from orchestrator.workflow.evaluated.authority import RunAuthorityError
        from orchestrator.workflow.evaluated.live_source import check_program_transition

        with pytest.raises(RunAuthorityError):
            check_program_transition(authority.program, candidate.program)
        with pytest.raises(PlanRefusal) as stopped:
            compute_plan(authority, candidate.program, {"task": "t"}, workspace=tmp_path,
                         provider_io=candidate.provider_io.bind(candidate.program), full_reuse=True)
        assert stopped.value.code == "effect_input_diverged"
        assert stopped.value.identity == identity and stopped.value.changed_parts == ["delivery"]
    else:
        plan = plan_resume(run_root, tmp_path)

        assert plan.program.digest != authority.program.digest and plan.program.sites == authority.program.sites
        assert plan.runs_first == (identity,)
        assert not plan.kept and [entry.data["identity"] for entry in plan.cancelled] == [identity]
        assert "delivery" in plan.cut_reason
        assert plan.divergence.changed_parts == ["delivery"]
    assert authority.memo_path.read_bytes() == journal and len(shim_requests(tmp_path)) == 1


def _json_nodes(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _json_nodes(child)
    elif isinstance(value, list):
        for child in value:
            yield from _json_nodes(child)


@pytest.mark.parametrize("managed", [False, True])
def test_wrapper_edit_to_unavailable_text_has_no_plan_or_write(tmp_path, monkeypatch, managed):
    from orchestrator.workflow.evaluated.rebase import plan_resume

    args = _install_mode_wrapper(tmp_path, monkeypatch, [{"result": "same"}], "-> String")
    providers = tmp_path / "providers.json"
    providers.write_text(json.dumps({"providers.codex": "codex" if managed else "codex_plain", "responder": "pi"}))
    initial = _cli(tmp_path, "run", *args)
    assert initial.returncode == 0, initial.stderr
    run_root, authority, _, memo = _agent_memo(tmp_path)
    assert memo.terminal.data["value"] == "same"
    journal = authority.memo_path.read_bytes()
    body = (f'(let* ((lead (agent responder :model "m" :effort "low"))) '
            f'(with-lead lead (let* ((selected {_MODE_CALL})) selected)))' if managed else _MODE_CALL)
    (tmp_path / "main.orc").write_text(_wrapper_source("", "String", body))

    with pytest.raises(ValueError) as refused:
        plan_resume(run_root, tmp_path)
    assert refused.value.code == "provider_final_text_unsupported"
    assert ("invocation mode 'managed'" if managed else "codex_plain") in str(refused.value)
    for flag in ("--accept-changes", "--accept-changes=plan-00000000-00000000-00000000-00000000"):
        result = _cli(tmp_path, "resume", run_root.name, flag)
        assert result.returncode != 0 and "provider_final_text_unsupported" in result.stderr
        assert "orchestrator resume --accept-changes=" not in result.stderr
    assert authority.memo_path.read_bytes() == journal and len(shim_requests(tmp_path)) == 1


@pytest.mark.parametrize("text_first", [False, True])
@pytest.mark.parametrize("receiver", ["alias", "separate"])
def test_text_turn_refuses_the_managed_worker_allocation(tmp_path, monkeypatch, text_first, receiver):
    checked = "(parallel ((work (expose (worker (exact))))) work)"
    text = f"(read-brief {receiver})"
    first, second = (text, checked) if text_first else (checked, text)
    source = f'''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
      (defmodule main) (export run)
      (defprompt exact (:fills) -> String "Check.")
      (defprompt brief (:fills) "Reply.")
      (defproc read-brief ((recipient Agent)) -> String (recipient (brief)))
      (defworkflow run ((task String)) -> String
        (let* ((worker (agent providers.codex :model "gpt-6-luna" :effort "low"))
               (separate (agent providers.codex :model "gpt-6-luna" :effort "low"))
               (alias worker)
               (first {first}))
          {second})))'''
    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex",
                        claude_home=tmp_path / "claude", plan={})
    args = _agent_fixture(tmp_path, source)
    (tmp_path / "providers.json").write_text(json.dumps({"providers.codex": "codex"}))

    dry = _cli(tmp_path, "run", *args, "--dry-run")

    if receiver == "alias":
        assert dry.returncode == 2 and "[provider_final_text_unsupported]" in dry.stderr, dry.stderr
        assert "invocation mode 'managed'" in dry.stderr
        run = _cli(tmp_path, "run", *args)
        assert run.returncode == 2 and "[provider_final_text_unsupported]" in run.stderr, run.stderr
    else:
        assert dry.returncode == 0, dry.stderr
        assert " | text" in dry.stderr and " | checked" in dry.stderr
    assert not list((tmp_path / "bin").glob(".*.calls"))
    assert not (tmp_path / ".orchestrate" / "runs").exists()
