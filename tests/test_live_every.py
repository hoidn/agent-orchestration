"""Periodic visits through checked source execution, managed transports and replay."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from orchestrator.workflow.evaluated import timing
from tests.test_live_codex import install_live_codex, requests
from tests.test_live_pi import captures, install_live_pi
from tests.workflow_evaluated_timing_helpers import _publish, call, exercise
from tests.workflow_lisp_closed_program_helpers import build


def program(root, **options):
    return build(root, script(**options), providers={"author": "codex", "pi": "pi"})


def script(*, action='(reviewer (focus) :context ctx)', source=None, interval="100ms", cap=2, monitor="pi"):
    if source is None:
        source = '(provider-result author :prompt (job) :model "gpt-6-luna" :effort "low" :timeout-sec 12)'
    return f'''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
      (defmodule periodic) (import std/timing :only (VisitOutcome)) (export run)
      (defprompt job (:fills) -> String "Work")
      (defprompt focus (:fills) -> String "Inspect")
      (defworkflow run () -> List[VisitOutcome]
        (let* ((reviewer (agent {monitor} :model "gpt-6-luna" :effort "low")))
          (parallel ((passes (every (ctx work) :interval "{interval}" :max {cap} {action}))
                     (work {source})) passes))))'''


def install(root, patch, **plan):
    install_live_codex(root, patch)
    install_live_pi(root, patch)
    (root / ".orc-live-codex.json").write_text(json.dumps(plan))
    (root / ".orc-live-pi.json").write_text(json.dumps({"terminal": "check"}))


def run(root, patch, *, action=None, capacity=2, source=None, plan=None, monitor="pi", cap=2):
    install(root, patch, **(plan or {}))
    now = 1000
    patch.setattr(timing, "clock", lambda: ("test-boot", now))

    def watch(row):
        nonlocal now
        if row["record"] == "live_turn_bound" and "branch:work" in row["turn"]["activation"]:
            now += 100
        if row["record"] == "timing_visit_settled":
            if row["ordinal"] < cap:
                now += 100
            else:
                (root / "release").touch()

    checked = program(root, source=source, monitor=monitor, cap=cap, **({} if action is None else {"action": action}))
    with _publish(root, checked, inputs={}) as authority:
        authority = replace(authority, observer=watch)
        result, errors = call(root, authority, {}, provider_slots=capacity)
        assert errors == [] and result[0] == 0, (errors, result)
        before = authority.memo_path.read_bytes()
        launches = sum(len(path.read_bytes()) for path in root.glob("*jsonl"))
        if monitor == "author":
            (root / ".agents/skills/consistency-quality-pass/SKILL.md").unlink()
            for native in (root / "codex-home/sessions").glob("*jsonl"):
                native.unlink()
        assert call(root, authority, {}, resume=True, provider_slots=capacity) == (result, [])
        assert authority.memo_path.read_bytes() == before
        assert launches == sum(len(path.read_bytes()) for path in root.glob("*jsonl"))
        return result[1], [json.loads(line) for line in before.splitlines()]


def test_skill_modes(tmp_path):
    t = exercise(tmp_path, "skills")
    assert t["start_only"] == [("/skill:consistency-quality-pass", "focus")]
    assert t["steer_only"] == ["ACKNOWLEDGED"]
    assert t["wrong_mode_sends"] == t["injection_sends"] == 0


SKILL = "/skill:consistency-quality-pass"
CHECKER = f'(reviewer {SKILL} "focus")'


def skill_file(root):
    path = root / ".agents/skills/consistency-quality-pass/SKILL.md"
    path.parent.mkdir(parents=True)
    path.write_text("---\nname: consistency-quality-pass\ndescription: Check the supplied focus.\n---\n"
                    "Return a short assessment of the supplied focus.\n")
    return path


def skill_modes(root, patch):
    from copy import deepcopy
    from orchestrator.workflow.evaluated import runtime
    from orchestrator.workflow.evaluated.effect_execution import ExternalOutcome
    from orchestrator.workflow.evaluated.memo import MemoError
    from tests.workflow_evaluated_timing_helpers import _records, _replay
    from orchestrator.workflow.evaluated.live_profiles import IntegratedManagedAdapter

    class SteerOnly(IntegratedManagedAdapter):
        def supports_skill_start(self, node):
            return False

        def supports_skill_steer(self, target, command):
            return command == SKILL

        def capabilities(self, attempt):
            return {"skill_steer"}

        def perform(self, attempt, channel):
            target = channel.register(1, "native")
            delivery = channel.next_delivery(timeout=3)
            assert delivery.target == target and delivery.command == SKILL and delivery.payload == "focus"
            assert channel.begin_delivery(delivery)
            channel.finish_delivery(delivery, "acknowledged", {
                "turn": target.native_turn, "client_action": delivery.native_key,
                "command": delivery.command, "argument": delivery.payload})
            return ExternalOutcome(result_path=attempt.result_path, terminal_json=b'"done"')

    start = root / "start"
    start.mkdir()
    skill_file(start)
    visits, _ = run(start, patch, action=CHECKER, monitor="author", plan={"pause": True}, cap=1)
    assert visits[0]["outcome"]["variant"] == "COMPLETED"
    started = [tuple(row["skill"]) for row in requests(start) if row.get("skill")]
    steer = root / "steer"
    steer.mkdir()
    install(steer, patch)
    patch.setattr(runtime, "managed_adapter", lambda authority: SteerOnly())
    now = 1000
    patch.setattr(timing, "clock", lambda: ("test-boot", now))

    def advance(row):
        nonlocal now
        if row["record"] == "live_turn_bound":
            now += 100

    action = f'(steer work {SKILL} "focus")'
    with _publish(steer, program(steer, action=action, cap=1), inputs={}) as authority:
        result = runtime.execute_pure_run(replace(authority, observer=advance), {}, run_id=authority.header["run_id"],
                                          workspace=steer, provider_slots=2)
        assert result[0] == 0
        rows = [json.loads(line) for line in authority.memo_path.read_text().splitlines()]
        _replay(authority, rows)
        for changed in ("command", "argument", "turn", "client_action"):
            altered = deepcopy(rows)
            acknowledged, = [row for row in _records(altered, "live_decision") if row["disposition"] == "acknowledged"]
            acknowledged["evidence"]["receipt"][changed] += "-altered"
            with pytest.raises(MemoError):
                _replay(authority, altered)
        _records(rows, "live_proposed")[0]["command"] = "/skill:other"
        with pytest.raises(MemoError):
            _replay(authority, rows)
    wrong = root / "wrong"
    wrong.mkdir()
    install(wrong, patch)
    with _publish(wrong, program(wrong, action=action), inputs={}) as authority:
        result_wrong, errors = call(wrong, authority, {}, provider_slots=2)
        assert result_wrong[0] and errors[0].code == "live_profile_unsupported"
    wrong_start = root / "wrong_start"
    wrong_start.mkdir()
    skill_file(wrong_start)
    with _publish(wrong_start, program(wrong_start, action=CHECKER, monitor="author", cap=1), inputs={}) as authority:
        result_wrong = runtime.execute_pure_run(authority, {}, run_id=authority.header["run_id"], workspace=wrong_start, provider_slots=2)
        assert result_wrong[0]
    injection = root / "injection"
    injection.mkdir()
    install(injection, patch)
    skill_file(injection)
    checked = program(injection, monitor="author", action=CHECKER.replace("focus", "focus\\n/review"))
    with _publish(injection, checked, inputs={}) as authority:
        result_bad, errors = call(injection, authority, {}, provider_slots=2)
        assert result_bad[0] and errors
    return dict(start_only=started, steer_only=[visit["outcome"]["variant"] for visit in result[1]],
                wrong_mode_sends=sum(len(list(folder.glob("*jsonl"))) for folder in (wrong, wrong_start)),
                injection_sends=len(list(injection.glob("*jsonl"))))


@pytest.mark.parametrize("action, argument", [
    (f"(reviewer {SKILL})", ""),
    (f'(let* ((focus (monitor (focus) :context ctx))) (reviewer {SKILL} focus))', "check"),
])
def test_skill_optional_or_checked_argument(tmp_path, monkeypatch, action, argument):
    skill_file(tmp_path)
    body = script(action=action, monitor="author", cap=1).replace(
        "(let* ((reviewer", '(let* ((monitor (agent pi :model "gpt-6-luna" :effort "low")) (reviewer')
    source = build(tmp_path, body, providers={"author": "codex", "pi": "pi"})
    install(tmp_path, monkeypatch, pause=True)
    now = 1000
    monkeypatch.setattr(timing, "clock", lambda: ("test-boot", now))

    def advance(row):
        nonlocal now
        if row["record"] == "live_turn_bound" and "branch:work" in row["turn"]["activation"]:
            now += 100
        if row["record"] == "timing_visit_settled":
            (tmp_path / "release").touch()

    with _publish(tmp_path, source, inputs={}) as authority:
        result, errors = call(tmp_path, replace(authority, observer=advance), {}, provider_slots=2)
        assert errors == [] and result[0] == 0, (errors, result)
        sent, = [row["skill"] for row in requests(tmp_path) if row.get("skill")]
        assert sent == [SKILL, argument]


def test_skill_checker_restarts_and_replays_offline(tmp_path, monkeypatch):
    from threading import get_ident

    from orchestrator.workflow.evaluated import agent_turns, views
    from tests.workflow_evaluated_timing_helpers import _records

    writer = get_ident()
    launches, receipts, publications = [], [], []
    launch = agent_turns.launch_provider
    write = agent_turns.write_receipt
    publish = views.publish_evaluated_view

    def observe_launch(*args, **kwargs):
        launches.append((kwargs["session_request"].request_key, get_ident()))
        return launch(*args, **kwargs)

    def observe_receipt(files, receipt):
        receipts.append((receipt.request_key, get_ident()))
        return write(files, receipt)

    def observe_publication(authority, entry, **kwargs):
        publications.append((entry.data, get_ident()))
        return publish(authority, entry, **kwargs)

    monkeypatch.setattr(agent_turns, "launch_provider", observe_launch)
    monkeypatch.setattr(agent_turns, "write_receipt", observe_receipt)
    monkeypatch.setattr(views, "publish_evaluated_view", observe_publication)

    body = skill_file(tmp_path).read_text()
    visits, rows = run(tmp_path, monkeypatch, action=CHECKER, monitor="author",
                       plan={"pause": True, "user_start": "matching"})
    assert [visit["outcome"] for visit in visits] == [{"variant": "COMPLETED", "text": "checked"}] * 2
    starts = [row for row in requests(tmp_path) if row["method"] == "turn/start" and row.get("skill")]
    assert len({row["key"] for row in starts}) == len(starts) == 2
    assert [row["method"] for row in requests(tmp_path) if row.get("skill_thread")] == ["thread/start", "thread/resume"]
    commits = [row for row in _records(rows, "committed") if row["effect_class"] == "agent_turn"]
    keys = [row["key"] for row in starts]
    assert [row["proof"]["request_key"] for row in commits] == keys
    assert commits[1]["proof"]["predecessor"] == commits[0]["identity"]
    assert commits[1]["proof"]["position_before"] == commits[0]["proof"]["position"]
    assert [key for key, _ in launches] == keys
    assert all(thread != writer for _, thread in launches)
    assert set(receipts) == {(key, writer) for key in keys}
    assert all(thread == writer for _, thread in publications)
    assert [row for row, _ in publications if row["record"] == "committed"
            and row["effect_class"] == "agent_turn"] == commits
    assert all("live_skill" in row["input_parts"] for row in commits)
    assert body.splitlines()[-1] not in json.dumps(rows)


@pytest.mark.parametrize("argument", ["a\nb", "a\rb", "/review", "focus /review", "$other", "x\u2028y", "x\x00y"])
def test_skill_injection(tmp_path, monkeypatch, argument):
    install(tmp_path, monkeypatch)
    skill_file(tmp_path)
    from orchestrator.providers.bundled.live_codex import safe_skill_argument

    assert not safe_skill_argument(argument)
    if "\r" in argument or "\x00" in argument:
        return
    checked = program(tmp_path, monitor="author", action=f'(reviewer {SKILL} {json.dumps(argument, ensure_ascii=False)})')
    with _publish(tmp_path, checked, inputs={}) as authority:
        result, errors = call(tmp_path, authority, {}, provider_slots=2)
        assert result[0] and errors
        assert not (tmp_path / "requests.jsonl").exists()


@pytest.mark.parametrize("mode", ["missing", "symlink", "dependency", "untrusted", "oversized", "changed"])
def test_skill_resource_preflight(tmp_path, monkeypatch, mode):
    install(tmp_path, monkeypatch)
    path = skill_file(tmp_path)
    if mode == "missing":
        path.unlink()
    elif mode == "symlink":
        path.rename(tmp_path / "outside")
        path.symlink_to(tmp_path / "outside")
    elif mode == "dependency":
        path.write_text(path.read_text().replace("description:", "tools: shell\ndescription:"))
    elif mode == "untrusted":
        path.write_bytes(b"\xff")
    elif mode == "oversized":
        path.write_text(path.read_text() + "x" * 100000)
    else:
        path.write_text(path.read_text().replace("name: consistency", "name: other"))
    with _publish(tmp_path, program(tmp_path, action=CHECKER, monitor="author"), inputs={}) as authority:
        result, errors = call(tmp_path, authority, {}, provider_slots=2)
        assert result[0] and errors
        assert not (tmp_path / "requests.jsonl").exists()


@pytest.mark.parametrize("mode", ["missing", "substitute", "duplicate", "disabled", "plugin", "tools", "changed",
                                  "wrong-id", "wrong-text"])
def test_skill_catalog_or_body_refused(tmp_path, monkeypatch, mode):
    user_fault = mode in {"wrong-id", "wrong-text"}
    fault = {"user_start": mode} if user_fault else {"skill_fault": mode}
    install(tmp_path, monkeypatch, pause=True, **fault)
    skill_file(tmp_path)
    now = 1000
    monkeypatch.setattr(timing, "clock", lambda: ("test-boot", now))

    def observe(row):
        nonlocal now
        if row["record"] == "live_turn_bound" and "branch:work" in row["turn"]["activation"]:
            now += 100
        if row["record"] in {"failed", "timing_visit_settled"}:
            (tmp_path / "release").touch()

    with _publish(tmp_path, program(tmp_path, action=CHECKER, monitor="author", cap=1), inputs={}) as authority:
        result, errors = call(tmp_path, replace(authority, observer=observe), {}, provider_slots=2)
        assert result[0] and errors or result[1][0]["outcome"]["variant"] == "FAILED"
        before = requests(tmp_path)
        starts = [row for row in before if row.get("skill")]
        assert len(starts) == (1 if user_fault or mode in {"missing", "changed"} else 0)
        assert not any(row["record"] == "committed" and row["effect_class"] == "agent_turn"
                       for row in map(json.loads, authority.memo_path.read_text().splitlines()))
        if starts:
            assert call(tmp_path, authority, {}, provider_slots=2, resume=True)[0][0]
            assert requests(tmp_path) == before


def test_skill_resource_replaced_after_preflight(tmp_path, monkeypatch):
    install(tmp_path, monkeypatch, pause=True)
    path = skill_file(tmp_path)
    now = 1000
    monkeypatch.setattr(timing, "clock", lambda: ("test-boot", now))

    def observe(row):
        nonlocal now
        if row["record"] == "live_turn_bound" and "branch:work" in row["turn"]["activation"]:
            path.write_text(path.read_text() + "changed")
            now += 100

    with _publish(tmp_path, program(tmp_path, action=CHECKER, monitor="author", cap=1), inputs={}) as authority:
        result, errors = call(tmp_path, replace(authority, observer=observe), {}, provider_slots=2)
        assert result[0] and errors
        assert not any(row.get("skill") for row in requests(tmp_path))


@pytest.mark.parametrize("missing", [False, True])
def test_skill_pending_native_completion(tmp_path, monkeypatch, missing):
    from orchestrator.workflow.evaluated import agent_turns
    from tests.workflow_evaluated_timing_helpers import Interrupted, _records

    install(tmp_path, monkeypatch, pause=True)
    skill_file(tmp_path)
    now = 1000
    monkeypatch.setattr(timing, "clock", lambda: ("test-boot", now))
    from threading import Event
    verify = agent_turns._verify_keyed_completion
    finished = Event()

    def interrupt(*args, **kwargs):
        verify(*args, **kwargs)
        (tmp_path / "release").touch()
        assert finished.wait(5)
        raise Interrupted

    def observe(row):
        nonlocal now
        if row["record"] == "live_turn_bound" and "branch:work" in row["turn"]["activation"]:
            now += 100
        if row["record"] == "committed" and row["effect_class"] == "provider":
            finished.set()

    with _publish(tmp_path, program(tmp_path, monitor="author", action=CHECKER, cap=1), inputs={}) as authority:
        with monkeypatch.context() as cut:
            cut.setattr(agent_turns, "_verify_keyed_completion", interrupt)
            with pytest.raises(Interrupted):
                call(tmp_path, replace(authority, observer=observe), {}, provider_slots=2)
        before = requests(tmp_path)
        receipt, = authority.run_root.glob("effects/*/attempt-1/receipt.json")
        assert json.loads(receipt.read_text())["completion"] == "completed"
        if missing:
            receipt.unlink()
            receipt.with_name("prompt.txt").unlink()
            assert receipt.with_name("stdout.txt").stat().st_size
        journal = authority.memo_path.read_bytes()
        result, errors = call(tmp_path, authority, {}, provider_slots=2, resume=True)
        assert requests(tmp_path) == before
        rows = [json.loads(line) for line in authority.memo_path.read_text().splitlines()]
        commits = [row for row in _records(rows, "committed") if row["effect_class"] == "agent_turn"]
        if missing:
            assert result[0] and errors and not commits
            assert authority.memo_path.read_bytes() == journal
        else:
            assert errors == [] and result[0] == 0
            assert [row["value"] for row in commits] == ["checked"]


def test_skill_checker_requires_its_own_profile(tmp_path, monkeypatch):
    install(tmp_path, monkeypatch)
    skill_file(tmp_path)
    with _publish(tmp_path, program(tmp_path, action=CHECKER, monitor="pi"), inputs={}) as authority:
        result, errors = call(tmp_path, authority, {}, provider_slots=2)
        assert result[0] and errors[0].code == "live_profile_unsupported"
        assert not list(tmp_path.glob("*jsonl"))


def test_check_idle(tmp_path, monkeypatch):
    visits, rows = run(tmp_path, monkeypatch, plan={"pause": True})
    assert visits == [dict(ordinal=i, slot=i, outcome={"variant": "COMPLETED", "text": "check"})
                      for i in (1, 2)]
    reviews = captures(tmp_path)
    assert len(reviews) == 2 and reviews[0]["path"] == reviews[1]["path"]
    assert all("--no-tools" in launch["argv"] and "--tools" not in launch["argv"] for launch in reviews)
    assert len([row for row in rows if row["record"] == "timing_visit_started"]) == 2


@pytest.mark.parametrize("action", ['(steer work "plain")',
    '(let* ((focus (reviewer (focus) :context ctx))) (steer work focus))'])
def test_steer(tmp_path, monkeypatch, action):
    visits, rows = run(tmp_path, monkeypatch, action=action, plan={"steers": 2})
    assert [v["outcome"] for v in visits] == [{"variant": "ACKNOWLEDGED"}] * 2
    target, = [row["turn"] for row in rows if row["record"] == "live_turn_bound"
               and "branch:work" in row["turn"]["activation"]]
    sent = [row for row in requests(tmp_path) if row["method"] == "turn/steer"]
    assert len(sent) == 2 and all(row["expectedTurnId"] == target["native_turn"] for row in sent)
    assert len({row["clientUserMessageId"] for row in sent}) == 2


def test_busy_tick_and_padded_unicode_result(tmp_path, monkeypatch):
    from hashlib import sha256
    from threading import Event
    from orchestrator.workflow.evaluated import parallel
    from orchestrator.workflow.evaluated.live_profiles import IntegratedManagedAdapter
    from tests.workflow_evaluated_timing_helpers import _records

    install(tmp_path, monkeypatch, pause=True)
    shim = tmp_path / "bin/pi"
    raw = '  "café\\u0021"  '
    shim.write_text(shim.read_text().replace('"text": json.dumps(terminal)', f'"text": {raw!r}'))
    now = 1000
    monkeypatch.setattr(timing, "clock", lambda: ("test-boot", now))
    perform = IntegratedManagedAdapter.perform
    poll = parallel.ParallelCoordinator._poll_elapsed
    skipped = Event()

    def advance(row):
        nonlocal now
        if row["record"] == "live_turn_bound" and "branch:work" in row["turn"]["activation"]:
            now = 1100
        if row["record"] == "live_turn_bound" and "visit[1]" in row["turn"]["activation"]:
            now = 1200
        if row["record"] == "timing_visit_settled":
            if row["ordinal"] == 1:
                now = 1300
            else:
                (tmp_path / "release").touch()

    def observe(writer):
        delay = poll(writer)
        if now == 1200 and any(wake.due_ms == 1300 for wake in writer.elapsed.values()):
            skipped.set()
        return delay

    def hold(adapter, attempt, channel):
        result = perform(adapter, attempt, channel)
        if "visit[1]" in attempt.identity:
            assert skipped.wait(3)
        return result

    monkeypatch.setattr(IntegratedManagedAdapter, "perform", hold)
    monkeypatch.setattr(parallel.ParallelCoordinator, "_poll_elapsed", observe)
    with _publish(tmp_path, program(tmp_path), inputs={}) as authority:
        result, errors = call(tmp_path, replace(authority, observer=advance), {}, provider_slots=2)
        assert errors == [] and [v["slot"] for v in result[1]] == [1, 3]
        assert [v["outcome"]["text"] for v in result[1]] == ["café!"] * 2
        rows = [json.loads(line) for line in authority.memo_path.read_text().splitlines()]
        commits = [row for row in _records(rows, "committed") if row["effect_class"] == "agent_turn"]
        assert all(row["result_digest"] == "sha256:" + sha256(raw.encode()).hexdigest() for row in commits)
        assert all(row["timing_terminal"] == raw for row in commits)
        assert call(tmp_path, authority, {}, provider_slots=2, resume=True) == (result, [])
        assert len(captures(tmp_path)) == 2


def test_ordered_monitor_chain(tmp_path, monkeypatch):
    action = '(let* ((first (reviewer (focus) :context ctx))) (reviewer (focus) :context ctx))'
    visits, rows = run(tmp_path, monkeypatch, action=action, plan={"pause": True})
    assert [v["outcome"]["variant"] for v in visits] == ["COMPLETED", "COMPLETED"]
    sessions = captures(tmp_path)
    assert len(sessions) == 4 and len({turn["path"] for turn in sessions}) == 1
    commits = [row for row in rows if row["record"] == "committed" and row["effect_class"] == "agent_turn"]
    assert [row["proof"]["predecessor"] for row in commits] == [None] + [row["identity"] for row in commits[:-1]]
    assert len({row["input_parts"]["visit_snapshot"] for row in commits}) == 2


def test_starved(tmp_path, monkeypatch):
    visits, rows = run(tmp_path, monkeypatch, capacity=1)
    assert visits == []
    assert not (tmp_path / "pi-launches.jsonl").exists()
    assert not any(row["record"] == "timing_visit_started" for row in rows)


def test_failed_source_preserves_sibling(tmp_path, monkeypatch):
    from orchestrator.workflow_lisp.command_boundaries import ExternalToolBinding
    from tests.workflow_evaluated_timing_helpers import _records

    install(tmp_path, monkeypatch)
    (tmp_path / "source.py").write_text("""import os, sys
from pathlib import Path
if not Path("release").exists():
    sys.exit(4)
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text("true")
""")
    command = '(command-result source :argv ("python" "source.py") :returns Bool)'
    boundary = ExternalToolBinding(name="source", stable_command=("python", "source.py"), closure=("source.py",))
    saved = '(provider-result author :prompt (job) :model "gpt-6-luna" :effort "low")'
    body = script(source=command, interval="1h").replace(
        '(work ', f'(saved :workspace "saved" {saved}) (work :workspace "work" ')
    (tmp_path / "saved").mkdir()
    (tmp_path / "work").mkdir()
    (tmp_path / "work/source.py").write_bytes((tmp_path / "source.py").read_bytes())
    checked = build(tmp_path, body, providers={"pi": "pi", "author": "codex"}, boundaries={"source": boundary})
    with _publish(tmp_path, checked, inputs={}) as authority:
        result, errors = call(tmp_path, authority, {}, provider_slots=2)
        assert result[0] and errors[0].code == "command_exit_nonzero"
        (tmp_path / "work/release").touch()
        assert call(tmp_path, authority, {}, provider_slots=2, resume=True) == ((0, []), [])
        rows = [json.loads(line) for line in authority.memo_path.read_text().splitlines()]
        assert len(_records(rows, "timing_timer_opened")) == len(_records(rows, "timing_timer_resumed")) == 1
        assert [row["failed"] for row in _records(rows, "timing_timer_closed")] == [True, False]
        assert sum(row["method"] == "turn/start" for row in requests(tmp_path / "saved")) == 1


def test_tool_enabled_monitor_refused(tmp_path, monkeypatch):
    install(tmp_path, monkeypatch)
    checked = program(tmp_path, monitor="author")
    with _publish(tmp_path, checked, inputs={}) as authority:
        result, errors = call(tmp_path, authority, {}, provider_slots=2)
        assert result[0] and errors[0].code == "live_profile_unsupported"
        assert not list(tmp_path.glob("*jsonl"))


def test_public_cli(tmp_path, monkeypatch):
    from tests.test_workflow_evaluated_observer_cli import cli, memo

    install(tmp_path, monkeypatch, steers=1)
    (tmp_path / "periodic.orc").write_text(script(action='(steer work "focus")', cap=1))
    (tmp_path / "providers.json").write_text('{"pi":"pi","author":"codex"}')
    args = ("run", "periodic.orc", "--source-root", ".", "--provider-slots", "2")
    assert cli(tmp_path, *args, "--chat").returncode != 0
    assert not (tmp_path / "requests.jsonl").exists()
    ran = cli(tmp_path, *args, "--no-chat")
    assert ran.returncode == 0, ran.stderr
    root, rows = memo(tmp_path)
    report = cli(tmp_path, "report", "--run-id", root.name, "--format", "json")
    assert report.returncode == 0, report.stderr
    view = json.loads(report.stdout)["run"]
    timer, = view["timers"]
    assert timer["closed"] and timer["remaining"] == 0
    visit, = timer["visits"]
    assert visit["ordinal"] == 1 and visit["slot"] >= 1 and visit["outcome"] == "ACKNOWLEDGED"
    assert "recovery_gap" not in report.stdout
    before = requests(tmp_path)
    assert cli(tmp_path, "resume", root.name, "--no-chat").returncode == 0
    assert requests(tmp_path) == before and rows == memo(tmp_path)[1]


def test_forged_visit(tmp_path, monkeypatch):
    from tests.workflow_evaluated_timing_helpers import _replay, _records
    from orchestrator.workflow.evaluated.memo import MemoError
    from orchestrator.workflow.run_ref.contracts import canonical_sha256

    visits, rows = run(tmp_path, monkeypatch, action='(steer work "focus")', plan={"steers": 2})
    assert len(visits) == 2
    opened, = _records(rows, "timing_timer_opened")
    first = _records(rows, "timing_visit_started")[0]
    first["target"]["attempt"] += 1
    first["digest"] = canonical_sha256([opened, {k: v for k, v in first.items() if k != "digest"}])
    copy = tmp_path / "copy"
    with _publish(copy, program(copy, action='(steer work "focus")'), inputs={}, run_id=opened["run"]) as authority:
        with pytest.raises(MemoError, match="exact open target"):
            _replay(authority, rows)


def test_forged_outcome_and_origin(tmp_path, monkeypatch):
    from copy import deepcopy
    from tests.workflow_evaluated_timing_helpers import _replay, _records
    from orchestrator.workflow.evaluated.memo import MemoError

    action = '(steer work "plain")'
    _, rows = run(tmp_path, monkeypatch, action=action, plan={"steers": 2})
    copy = tmp_path / "copy"
    opened, = _records(rows, "timing_timer_opened")
    with _publish(copy, program(copy, action=action), inputs={}, run_id=opened["run"]) as authority:
        altered = deepcopy(rows)
        _records(altered, "timing_visit_settled")[0]["outcome"] = {"variant": "EXPIRED"}
        with pytest.raises(MemoError, match="outcome lacks matching action"):
            _replay(authority, altered)
        altered = deepcopy(rows)
        _records(altered, "live_proposed")[0].pop("timer")
        with pytest.raises(MemoError, match="nonce belongs to a periodic visit"):
            _replay(authority, altered)
        altered = deepcopy(rows)
        _records(altered, "timing_timer_opened")[0]["source"] += "1"
        with pytest.raises(MemoError, match="invalid timer anchor or source"):
            _replay(authority, altered)
        altered = deepcopy(rows)
        _records(altered, "timing_visit_started")[0]["observation"] += " "
        with pytest.raises(MemoError, match="frozen visit digest"):
            _replay(authority, altered)


@pytest.mark.parametrize("changed", ["digest", "value", "missing", "terminal"])
def test_monitor_commit_evidence(tmp_path, monkeypatch, changed):
    from tests.workflow_evaluated_timing_helpers import _replay, _records
    from orchestrator.workflow.evaluated.memo import MemoError

    _, rows = run(tmp_path, monkeypatch, plan={"pause": True})
    commit = next(row for row in _records(rows, "committed") if row["effect_class"] == "agent_turn")
    if changed == "digest":
        commit["result_digest"] = "sha256:" + "0" * 64
    elif changed == "missing":
        commit.pop("timing_terminal")
    elif changed == "terminal":
        commit["timing_terminal"] = ' "check" '
    else:
        commit["value"] = "different"
        _records(rows, "timing_visit_ready")[0]["text"] = commit["value"]
        _records(rows, "timing_visit_settled")[0]["outcome"]["text"] = commit["value"]
        _records(rows, "terminal")[0]["value"][0]["outcome"]["text"] = commit["value"]
    copy = tmp_path / "copy"
    opened, = _records(rows, "timing_timer_opened")
    with _publish(copy, program(copy), inputs={}, run_id=opened["run"]) as authority:
        with pytest.raises(MemoError, match="timing terminal"):
            _replay(authority, rows)


def test_unknown_delivery_blocks_join(tmp_path, monkeypatch):
    install(tmp_path, monkeypatch, steers=1, steer_response="missing")
    now = 1000
    monkeypatch.setattr(timing, "clock", lambda: ("test-boot", now))

    def advance(row):
        nonlocal now
        if row["record"] == "live_turn_bound":
            now += 100

    with _publish(tmp_path, program(tmp_path, action='(steer work "plain")'), inputs={}) as authority:
        authority = replace(authority, observer=advance)
        result, errors = call(tmp_path, authority, {}, provider_slots=2)
        assert result[0] and errors[0].code == "live_delivery_uncertain"
        before = requests(tmp_path)
        assert sum(row["method"] == "turn/steer" for row in before) == 1
        result, errors = call(tmp_path, authority, {}, provider_slots=2, resume=True)
        assert result[0] and errors
        assert requests(tmp_path) == before
        assert "timing_visit_settled" not in authority.memo_path.read_text()


def test_recover_literal_after_monitor_settlement(tmp_path, monkeypatch):
    from threading import Event
    from orchestrator.workflow.evaluated.live_profiles import IntegratedManagedAdapter
    from tests.workflow_evaluated_timing_helpers import Interrupted, _records

    install(tmp_path, monkeypatch, pause=True)
    action = '(let* ((x (reviewer (focus) :context ctx))) (steer work "plain"))'
    checked = program(tmp_path, action=action, cap=1)
    now = 1000
    monkeypatch.setattr(timing, "clock", lambda: ("test-boot", now))
    from orchestrator.workflow.evaluated import parallel
    perform = IntegratedManagedAdapter.perform
    completed = Event()
    done = parallel.ParallelCoordinator._step_done

    def stagger(adapter, attempt, channel):
        outcome = perform(adapter, attempt, channel)
        if "visit[1]" in attempt.identity:
            assert completed.wait(5)
        return outcome

    def delay_source(writer, token, future):
        if token in writer.sources and not completed.is_set():
            # Model a process cut after the source commit but before its closure callback.
            writer.steps[token].running = False
            completed.set()
            return
        return done(writer, token, future)

    def advance(row):
        nonlocal now
        if row["record"] == "live_turn_bound" and "branch:work" in row["turn"]["activation"]:
            now += 100
        if row["record"] == "timing_visit_started":
            (tmp_path / "release").touch()
        if row["record"] == "settled" and "visit[1]" in row["identity"]:
            raise Interrupted

    monkeypatch.setattr(IntegratedManagedAdapter, "perform", stagger)
    monkeypatch.setattr(parallel.ParallelCoordinator, "_step_done", delay_source)
    with _publish(tmp_path, checked, inputs={}) as authority:
        with pytest.raises(Interrupted):
            call(tmp_path, replace(authority, observer=advance), {}, provider_slots=2)
        before = requests(tmp_path)
        result, errors = call(tmp_path, authority, {}, provider_slots=2, resume=True)
        assert errors == [] and result[0] == 0, (result, errors)
        rows = [json.loads(line) for line in authority.memo_path.read_text().splitlines()]
        ready, = _records(rows, "timing_visit_ready")
        assert ready["text"] == "plain"
        assert not _records(rows, "live_proposed")
        assert requests(tmp_path) == before and len(captures(tmp_path)) == 1
        assert call(tmp_path, authority, {}, provider_slots=2, resume=True) == (result, [])


def test_recovery_after_commit(tmp_path, monkeypatch):
    from tests.workflow_evaluated_timing_helpers import Interrupted, _records

    install(tmp_path, monkeypatch, pause=True)
    now = 1000
    monkeypatch.setattr(timing, "clock", lambda: ("test-boot", now))

    def advance(row):
        nonlocal now
        if row["record"] == "live_turn_bound" and "branch:work" in row["turn"]["activation"]:
            now += 100
        if row["record"] == "timing_visit_settled":
            (tmp_path / "release").touch()
        if row["record"] == "committed" and row["effect_class"] == "provider":
            raise Interrupted

    with _publish(tmp_path, program(tmp_path), inputs={}) as authority:
        with pytest.raises(Interrupted):
            call(tmp_path, replace(authority, observer=advance), {}, provider_slots=2)
        before = requests(tmp_path)
        now += 500
        result, errors = call(tmp_path, authority, {}, provider_slots=2, resume=True)
        assert errors == [] and result[0] == 0, (result, errors)
        assert requests(tmp_path) == before and len(captures(tmp_path)) == 1
        rows = [json.loads(line) for line in authority.memo_path.read_text().splitlines()]
        assert len(_records(rows, "timing_timer_opened")) == len(_records(rows, "timing_timer_closed")) == 1
        assert len(_records(rows, "timing_visit_started")) == 1
        assert result[1][0]["outcome"]["variant"] == "COMPLETED"




@pytest.mark.parametrize("source", [
    None,
    "(actor (job))",
    '(let* ((actor (agent author :model "gpt-6-luna" :effort "low")) (value (actor (job)))) value)',
], ids=["provider-result", "agent", "compound-agent"])
def test_slot_freezes_bounded_public_codex_progress(tmp_path, monkeypatch, source):
    from orchestrator.workflow.evaluated.parallel import ParallelCoordinator
    from tests.workflow_evaluated_timing_helpers import _records

    install(tmp_path, monkeypatch, pause=True, progress=True)
    now = 1000
    monkeypatch.setattr(timing, "clock", lambda: ("test-boot", now))
    original = ParallelCoordinator._progress

    def progress(writer, token, identity, attempt, kind, text):
        nonlocal now
        original(writer, token, identity, attempt, kind, text)
        if kind == "progress" and text == "public progress marker":
            now = 1100

    def release(row):
        if row["record"] == "timing_visit_settled":
            (tmp_path / "release").touch()

    monkeypatch.setattr(ParallelCoordinator, "_progress", progress)
    if source == "(actor (job))":
        authored = script(source=source, cap=1).replace(
            "(let* ((reviewer", '(let* ((actor (agent author :model "gpt-6-luna" :effort "low")) (reviewer')
        checked = build(tmp_path, authored, providers={"author": "codex", "pi": "pi"})
    else:
        checked = program(tmp_path, source=source, cap=1)
    with _publish(tmp_path, checked, inputs={}) as authority:
        result, errors = call(tmp_path, replace(authority, observer=release), {}, provider_slots=2)
        assert errors == [] and result == (0, [{"ordinal": 1, "slot": 1, "outcome": {
            "variant": "COMPLETED", "text": "check"}}]), (result, errors)
        rows = [json.loads(line) for line in authority.memo_path.read_text().splitlines()]
        visit, = _records(rows, "timing_visit_started")
        frozen = json.loads(visit["observation"])
        evidence = [(event["kind"], event["text"]) for event in frozen["events"] if event["text"]]
        assert evidence == [("tool", "command_execution"), ("progress", "public progress marker")]
        assert frozen["omitted"] == 1 and frozen["final"] is False
        capture, = captures(tmp_path)
        native = [json.loads(line) for line in Path(capture["path"]).read_text().splitlines()]
        user, = [row["message"] for row in native if row.get("message", {}).get("role") == "user"]
        assert visit["observation"] in user["content"][0]["text"]
        assert call(tmp_path, authority, {}, resume=True, provider_slots=2) == (result, [])


def test_closure_before_second_monitor_preparation_is_local(tmp_path, monkeypatch):
    from threading import Event
    from orchestrator.workflow.evaluated.parallel import _Worker
    from tests.workflow_evaluated_timing_helpers import _records

    install(tmp_path, monkeypatch, pause=True)
    for folder in ("work", "other"):
        (tmp_path / folder).mkdir()
    (tmp_path / ".orc-live-codex.json").rename(tmp_path / "work/.orc-live-codex.json")
    (tmp_path / "other/.orc-live-codex.json").write_text('{"wait_for": "go", "result": "saved"}')
    now = 1000
    monkeypatch.setattr(timing, "clock", lambda: ("test-boot", now))
    closed = Event()
    perform = _Worker.__call__
    monitors = []

    def prepare(worker, node, operands, identity, *args, **kwargs):
        if node.get("timing_role") == "monitor":
            monitors.append(identity)
            if len(monitors) == 2:
                (tmp_path / "work/release").touch()
                assert closed.wait(5)
        return perform(worker, node, operands, identity, *args, **kwargs)

    def advance(row):
        nonlocal now
        if row["record"] == "live_turn_bound" and "branch:work" in row["turn"]["activation"]:
            now += 100
        if row["record"] == "timing_timer_closed":
            closed.set()
        if row["record"] == "timing_visit_settled":
            (tmp_path / "other/go").touch()

    monkeypatch.setattr(_Worker, "__call__", prepare)
    action = '(let* ((value (reviewer (focus) :context ctx))) (reviewer (focus) :context ctx))'
    source = script(action=action, cap=1).replace(
        '(work (provider-result', '(work :workspace "work" (provider-result').replace(
        '12))) passes', '12)) (other :workspace "other" (expose (provider-result author :prompt (job) '
        ':model "gpt-6-luna" :effort "low" :timeout-sec 12)))) passes')
    checked = build(tmp_path, source, providers={"author": "codex", "pi": "pi"})
    with _publish(tmp_path, checked, inputs={}) as authority:
        result, errors = call(tmp_path, replace(authority, observer=advance), {}, provider_slots=3)
        assert errors == [] and result == (0, [{"ordinal": 1, "slot": 1, "outcome": {"variant": "CANCELLED"}}])
        rows = [json.loads(line) for line in authority.memo_path.read_text().splitlines()]
        commits = _records(rows, "committed")
        assert any("branch:other" in row["identity"] and row["value"] == "saved" for row in commits)
        assert len(captures(tmp_path)) == 1
        assert call(tmp_path, authority, {}, resume=True, provider_slots=3) == (result, [])


def test_checker_only_dry_run_reports_codex_without_pi(tmp_path, monkeypatch):
    from orchestrator.cli.commands import evaluated

    checked = program(tmp_path, action=CHECKER, monitor="author")
    lines = []
    monkeypatch.setattr(evaluated, "say", lines.append)
    evaluated._describe_dry_run_access(checked)
    timing_access = " ".join(line.lower() for line in lines if line.startswith("[timing]"))
    assert "codex" in timing_access and "checker" in timing_access
    assert " pi" not in timing_access and "steering" not in timing_access


def test_closure_during_review(tmp_path, monkeypatch):
    from threading import Event
    from orchestrator.workflow.evaluated.live_profiles import IntegratedManagedAdapter
    from tests.workflow_evaluated_timing_helpers import _records

    install(tmp_path, monkeypatch, pause=True)
    now = 1000
    monkeypatch.setattr(timing, "clock", lambda: ("test-boot", now))
    closed = Event()
    perform = IntegratedManagedAdapter.perform

    def delayed(adapter, attempt, channel):
        outcome = perform(adapter, attempt, channel)
        if attempt.node.get("timing_role") == "monitor":
            (tmp_path / "release").touch()
            assert closed.wait(5)
        return outcome

    def advance(row):
        nonlocal now
        if row["record"] == "live_turn_bound" and "branch:work" in row["turn"]["activation"]:
            now += 100
        if row["record"] == "timing_timer_closed":
            closed.set()

    monkeypatch.setattr(IntegratedManagedAdapter, "perform", delayed)
    action = '(let* ((text (reviewer (focus) :context ctx))) (steer work text))'
    with _publish(tmp_path, program(tmp_path, action=action), inputs={}) as authority:
        result, errors = call(tmp_path, replace(authority, observer=advance), {}, provider_slots=2)
        assert errors == [] and result[1] == [dict(ordinal=1, slot=1, outcome={"variant": "CANCELLED"})]
        rows = [json.loads(line) for line in authority.memo_path.read_text().splitlines()]
        assert len([row for row in _records(rows, "committed") if row["effect_class"] == "agent_turn"]) == 1
        assert not _records(rows, "live_proposed")
        assert call(tmp_path, authority, {}, provider_slots=2, resume=True) == (result, [])
        from orchestrator.workflow.evaluated.memo import MemoError
        from tests.workflow_evaluated_timing_helpers import _replay
        monitor, = [row for row in _records(rows, "committed") if row["effect_class"] == "agent_turn"]
        monitor["value"] = "changed"
        with pytest.raises(MemoError, match="timing terminal"):
            _replay(authority, rows)
        assert len(captures(tmp_path)) == 1


def test_visits(tmp_path, monkeypatch):
    from orchestrator.workflow.evaluated import agent_turns, parallel
    from orchestrator.workflow.evaluated.providers import ProviderPerformerError
    from tests.workflow_evaluated_timing_helpers import _records

    install(tmp_path, monkeypatch, pause=True)
    now = 1000
    monkeypatch.setattr(timing, "clock", lambda: ("test-boot", now))
    poll = parallel.ParallelCoordinator._poll_elapsed
    launch = agent_turns.launch_provider
    failures = []

    def fail_before_dispatch(*args, **kwargs):
        if not failures:
            failures.append(1)
            raise ProviderPerformerError("provider_preparation_failed", "stand-in failed before launch")
        return launch(*args, **kwargs)

    def skip(writer):
        nonlocal now
        delay = poll(writer)
        if now == 1450 and any(wake.due_ms == 1500 for wake in writer.elapsed.values()):
            now = 1500
            return 0
        return delay

    def advance(row):
        nonlocal now
        if row["record"] == "live_turn_bound" and "branch:work" in row["turn"]["activation"]:
            now = 1100
        if row["record"] == "timing_visit_settled" and row["ordinal"] == 1:
            now = 1450
        if row["record"] == "live_turn_bound" and "visit[2]" in row["turn"]["activation"]:
            (tmp_path / "release").touch()

    monkeypatch.setattr(agent_turns, "launch_provider", fail_before_dispatch)
    monkeypatch.setattr(parallel.ParallelCoordinator, "_poll_elapsed", skip)
    with _publish(tmp_path, program(tmp_path), inputs={}) as authority:
        result, errors = call(tmp_path, replace(authority, observer=advance), {}, provider_slots=2)
        assert errors == [] and result[0] == 0, (errors, result)
        rows = [json.loads(line) for line in authority.memo_path.read_text().splitlines()]
        assert [(row["ordinal"], row["slot"]) for row in _records(rows, "timing_visit_started")] == [(1, 1), (2, 5)]
        assert [row["outcome"]["variant"] for row in result[1]] == ["FAILED", "COMPLETED"]
        assert len(captures(tmp_path)) == 1
        assert call(tmp_path, authority, {}, provider_slots=2, resume=True) == (result, [])


def test_recovery_gap_and_fixed_anchor(tmp_path, monkeypatch):
    from orchestrator.workflow.evaluated import parallel
    from orchestrator.workflow_lisp.command_boundaries import ExternalToolBinding
    from tests.workflow_evaluated_timing_helpers import Interrupted, _records

    install(tmp_path, monkeypatch)
    (tmp_path / "source.py").write_text("""import os, time
from pathlib import Path
until = time.monotonic() + 6
while not Path("release").exists():
    assert time.monotonic() < until
    time.sleep(.01)
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text("true")
""")
    command = '(command-result source :argv ("python" "source.py") :returns Bool)'
    boundary = ExternalToolBinding(name="source", stable_command=("python", "source.py"), closure=("source.py",))
    checked = build(tmp_path, script(source=command), providers={"pi": "pi"}, boundaries={"source": boundary})
    now = 1000
    monkeypatch.setattr(timing, "clock", lambda: ("test-boot", now))
    poll = parallel.ParallelCoordinator._poll_elapsed

    def advance(row):
        nonlocal now
        if row["record"] == "started" and "branch:work" in row["identity"]:
            now = 1100 if row["attempt"] == 1 else 1500
        if row["record"] == "timing_visit_started" and row["ordinal"] == 1:
            raise Interrupted
        if row["record"] == "timing_visit_settled" and row["ordinal"] == 2:
            (tmp_path / "release").touch()

    def skip(writer):
        nonlocal now
        delay = poll(writer)
        if now == 1450 and any(wake.due_ms == 1500 for wake in writer.elapsed.values()):
            now = 1500
            return 0
        return delay

    monkeypatch.setattr(parallel.ParallelCoordinator, "_poll_elapsed", skip)
    with _publish(tmp_path, checked, inputs={}) as authority:
        authority = replace(authority, observer=advance)
        with pytest.raises(Interrupted):
            call(tmp_path, authority, {}, provider_slots=2)
        now = 1450
        result, errors = call(tmp_path, authority, {}, provider_slots=2, resume=True)
        assert errors == [] and result[0] == 0, (errors, result)
        rows = [json.loads(line) for line in authority.memo_path.read_text().splitlines()]
        first, second = _records(rows, "timing_visit_started")
        assert first["slot"] == 1 and second["slot"] == 5
        assert json.loads(second["observation"])["recovery_gap"]
        assert len(_records(rows, "timing_timer_opened")) == 1


def test_retry_during_review(tmp_path, monkeypatch):
    from threading import Event
    from orchestrator.workflow.evaluated.live_profiles import IntegratedManagedAdapter
    from orchestrator.workflow.evaluated.providers import ProviderPerformerError
    from tests.workflow_evaluated_timing_helpers import _records

    install(tmp_path, monkeypatch, pause=True)
    now = 1000
    monkeypatch.setattr(timing, "clock", lambda: ("test-boot", now))
    reviewing, retried = Event(), Event()
    perform = IntegratedManagedAdapter.perform

    def stagger(adapter, attempt, channel):
        if attempt.node["class"] == "provider" and attempt.ordinal == 1:
            channel.register(1, "first")
            assert reviewing.wait(5)
            raise ProviderPerformerError("provider_exit_nonzero", "first process ended")
        if attempt.node.get("timing_role") == "monitor":
            reviewing.set()
            assert retried.wait(5)
        return perform(adapter, attempt, channel)

    def advance(row):
        nonlocal now
        if row["record"] == "live_turn_bound" and "branch:work" in row["turn"]["activation"]:
            if row["turn"]["attempt"] == 1:
                now += 100
            else:
                retried.set()
        if row["record"] == "timing_visit_settled":
            (tmp_path / "release").touch()

    from orchestrator.workflow.evaluated import retry
    # The first attempt is an in-process stand-in with no child to reap.
    monkeypatch.setattr(retry, "_process_may_live", lambda *_: False)
    monkeypatch.setattr(IntegratedManagedAdapter, "perform", stagger)
    action = '(let* ((text (reviewer (focus) :context ctx))) (steer work text))'
    with _publish(tmp_path, program(tmp_path, action=action), inputs={}) as authority:
        authority = replace(authority, observer=advance, max_retries=1, retry_delay_ms=0)
        result, errors = call(tmp_path, authority, {}, provider_slots=2)
        assert errors == [] and result[1] == [dict(ordinal=1, slot=1, outcome={"variant": "EXPIRED"})]
        rows = [json.loads(line) for line in authority.memo_path.read_text().splitlines()]
        assert _records(rows, "timing_visit_started")[0]["target"]["native_turn"] == "first"
        assert not _records(rows, "live_proposed")
        assert len(_records(rows, "timing_timer_opened")) == 1


@pytest.mark.parametrize("lost_ack", [False, True])
def test_targets(tmp_path, monkeypatch, lost_ack):
    from tests.workflow_evaluated_timing_helpers import _records

    install(tmp_path, monkeypatch)
    for directory in ("one", "two"):
        (tmp_path / directory).mkdir()
        plan = {"steers": 1}
        if lost_ack and directory == "two":
            plan.update(steer_response="missing", pause_terminal=True)
        (tmp_path / directory / ".orc-live-codex.json").write_text(json.dumps(plan))
    body = script(action='(steer work "focus")', cap=1)
    body = body.replace('(defworkflow run ()', '(defproc child ()')
    body = body[:-1] + '''(defworkflow run () -> List[VisitOutcome]
        (parallel ((left :workspace "one" (child)) (right :workspace "two" (child))) left)))'''
    checked = build(tmp_path, body, providers={"pi": "pi", "author": "codex"})
    now = 1000
    monkeypatch.setattr(timing, "clock", lambda: ("test-boot", now))
    targets = []

    def advance(row):
        nonlocal now
        if row["record"] == "live_turn_bound":
            targets.append(row["turn"]["native_turn"])
            if len(targets) == 2:
                now += 100
        if row["record"] == "committed" and "branch:left" in row["identity"] and row["effect_class"] == "provider":
            (tmp_path / "two/release").touch()

    with _publish(tmp_path, checked, inputs={}) as authority:
        active = replace(authority, observer=advance)
        if lost_ack:
            from orchestrator.workflow.evaluated.live_routing import Routes
            from tests.workflow_evaluated_timing_helpers import Interrupted

            record = Routes._record

            def cut(routes, target, nonce, disposition, evidence=None):
                if disposition == "uncertain" and "branch:right" in target.activation:
                    raise Interrupted
                return record(routes, target, nonce, disposition, evidence)

            with monkeypatch.context() as interruption:
                interruption.setattr(Routes, "_record", cut)
                with pytest.raises(Interrupted):
                    call(tmp_path, active, {}, provider_slots=2)
        else:
            result, errors = call(tmp_path, active, {}, provider_slots=2)
            assert errors == [] and result[0] == 0, (errors, result)
        rows = [json.loads(line) for line in authority.memo_path.read_text().splitlines()]
        offers = _records(rows, "live_proposed")
        assert len(set(targets)) == len(offers) == 2
        assert {row["turn"]["native_turn"] for row in offers} == set(targets)
        for directory in ("one", "two"):
            sent, = [row for row in requests(tmp_path / directory) if row["method"] == "turn/steer"]
            native, = [row for row in requests(tmp_path / directory) if row["method"] == "turn/start"]
            assert sent["expectedTurnId"] == native["turn"]
            label = {"one": "left", "two": "right"}[directory]
            offer, = [row for row in offers if f"branch:{label}" in row["turn"]["activation"]]
            assert offer["turn"]["native_turn"] == native["turn"]
        before = [requests(tmp_path / directory) for directory in ("one", "two")]
        resumed, errors = call(tmp_path, authority, {}, provider_slots=2, resume=True)
        if lost_ack:
            assert resumed[0] and errors
            assert not _records(rows, "terminal")
            decisions = _records(rows, "live_decision")
            assert [row["disposition"] for row in decisions if "branch:right" in row["turn"]["activation"]] == ["offered"]
            assert any(row["disposition"] == "acknowledged" for row in decisions)
            assert any(row["record"] == "committed" and "branch:left" in row["identity"] for row in rows)
        else:
            assert (resumed, errors) == (result, [])
        assert before == [requests(tmp_path / directory) for directory in ("one", "two")]
