"""Local writer and CLI fixtures for the guarded-body contract."""

import json
from dataclasses import replace
from base64 import b64decode
from pathlib import Path
from uuid import uuid4

import pytest

from orchestrator.workflow.evaluated import machine, runtime, timing
from orchestrator.workflow.evaluated.memo import MemoError, reduce_memo, _encode_record
from orchestrator.workflow_lisp.command_boundaries import ExternalToolBinding
from orchestrator.workflow_lisp.diagnostics import LispFrontendCompileError
from tests.test_live_pi import captures, install_live_pi
from tests.test_workflow_evaluated_command_lifecycle import _publish as _publish_lifecycle
from tests.workflow_lisp_closed_program_helpers import build


AGENT = '(agent pi :model "gpt-6-luna" :effort "low")'
CHECK = '(reviewer "Ready?" :show ((path guide)) :every "5ms" :max 3)'
GUARD = f'(when-ready {CHECK} (publish (build-docs)))'
PROCS = """
  (defpath Guide :kind relpath :under "out/public" :must-exist false)
  (defproc path ((g Guide)) -> Guide
    (let* ((first (command-result read :argv ("python" "read.py") :returns Bool))) g))
  (defproc build-docs () -> String
    (command-result build :argv ("python" "build.py") :returns String))
  (defproc publish ((x String)) -> Bool
    (command-result publish :argv ("python" "publish.py" x) :returns Bool))
  (defproc h () -> Bool (command-result h :argv ("python" "h.py") :returns Bool))
  (defproc f ((a Bool) (b Bool)) -> Bool a)
  (defproc consume ((value String)) -> Bool
    (command-result consume :argv ("python" "consume.py" value) :returns Bool))
  (defproc sibling () -> Bool (command-result sibling :argv ("python" "sibling.py") :returns Bool))
"""
SCRIPT = """import json, os, sys
from pathlib import Path
root = Path(__file__).resolve().parent
name = Path(__file__).stem
if root.name in {"out", "review"}:
    root = root.parent
with (root / "calls").open("a") as handle:
    handle.write(name + "\\n")
if name == "sibling":
    from time import monotonic, sleep
    deadline = monotonic() + 10
    while not (root / "first").exists():
        assert monotonic() < deadline
        sleep(.005)
    (root / "out/public/next").write_text("guide2")
    (root / "out/public/next").replace(root / "out/public/guide")
    (root / "out/private").write_text("private")
if name == "build" and (root / "fail").exists():
    sys.exit(4)
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps("built" if name == "build" else False))
"""


def source(body, *, allocation=AGENT):
    return f"""(workflow-lisp (:language "0.1") (:target-dsl "2.40")
      (defmodule live) (import std/timing :only (when-ready)) (export run)
      {PROCS}
      (defworkflow run ((guide Guide)) -> Bool
        (let* ((reviewer {allocation})) {body})))"""


def install(root, monkeypatch, decisions):
    root.mkdir(exist_ok=True)
    (root / "out/public").mkdir(parents=True)
    (root / "out/public/guide").write_text("guide1")
    (root / "calls").touch()
    (root / "review").mkdir()
    shim = install_live_pi(root, monkeypatch)
    text = shim.read_text().replace('config = Path(PLAN_FILE)', 'config = Path(os.environ["ORC_LIVE_PI_LOG"]).with_name(PLAN_FILE)')
    shim.write_text(text.replace('prompt = sys.stdin.read()', '''prompt = sys.stdin.read()
    log = Path(os.environ["ORC_LIVE_PI_LOG"])
    index = len(log.read_text().splitlines()) if log.exists() else 0
    plan["terminal"] = plan["decisions"][index]'''))
    (root / ".orc-live-pi.json").write_text(json.dumps({"decisions": decisions}))
    boundaries = {}
    for name in ("build", "publish", "h", "consume", "sibling", "read"):
        script = f"{name}.py"
        (root / script).write_text(SCRIPT)
        for folder in ("out", "review"):
            (root / folder / script).write_text(SCRIPT)
        boundaries[name] = ExternalToolBinding(name=name, stable_command=("python", script), closure=(script,))
    return boundaries


def install_public_guard(tmp_path, monkeypatch):
    install(tmp_path, monkeypatch, [False, True])
    guard = CHECK.replace("((path guide))", "(guide)")
    source_text = source(f"(when-ready {guard} false)").split("(defproc path", 1)[0]
    source_text += f'''(defworkflow run ((guide Guide)) -> Bool
            (let* ((reviewer {AGENT}))
              (when-ready {guard} false))))'''
    (tmp_path / "live.orc").write_text(source_text)
    (tmp_path / "providers.json").write_text('{"pi":"pi"}')
    return ("run", "live.orc", "--source-root", ".", "--input", "guide=out/public/guide", "--provider-slots", "1")


def _publish(root, program, *, inputs, run_id=None):
    # Resume checks unfinished attempts across workspaces by run ID and effect identity.
    return _publish_lifecycle(root, program, inputs=inputs, run_id=run_id or f"timing-{uuid4().hex}")


def call(root, authority, inputs, resume=False, provider_slots=1, **options):
    errors = []
    execute = runtime.execute_pure_resume if resume else runtime.execute_pure_run
    result = execute(authority, inputs, run_id=authority.header["run_id"], workspace=root, on_error=errors.append,
                     provider_slots=provider_slots, public_live=True, **options)
    return result, errors


def exercise(root: Path, scenario: str) -> dict:
    with pytest.MonkeyPatch.context() as patch:
        if scenario == "skills":
            from tests.test_live_every import skill_modes
            return skill_modes(root, patch)
        return _exercise(root, scenario, patch)


def _exercise(root, scenario, patch):
    decisions = {"exhaust": [False] * 3, "malformed": ["true"]}.get(scenario, [True])
    if scenario in ("release", "guard_first", "guard_last"):
        decisions = [False, False, True]
    boundaries = install(root, patch, decisions)
    body = _body(scenario)
    inputs = {"guide": "out/public/guide"}
    if scenario in ("used", "aliased"):
        with pytest.raises(LispFrontendCompileError) as exc:
            build(root, source(body), providers={"pi": "pi"}, boundaries=boundaries)
        assert any(d.code == 'timing_ownership' for d in exc.value.diagnostics)
        return {"publish_count": count(root, "publish")}
    allocation = AGENT.replace("agent pi", "agent codex") if scenario == "tools" else AGENT
    program = build(root, source(body, allocation=allocation), providers={"pi": "pi", "codex": "codex"},
                    boundaries=boundaries)
    guide = root / inputs["guide"]
    if scenario in ("missing", "unsafe"):
        guide.unlink()
    if scenario == "unsafe":
        guide.symlink_to(root / "calls")
    if scenario == "oversized":
        guide.write_bytes(b"x" * 16385)
    if scenario == "body_failure":
        (root / "fail").touch()
    return _run(root, scenario, patch, program, inputs)


def _body(scenario):
    guarded = f"(let* ((reviewer {AGENT})) {GUARD})"
    group = f'(parallel ((checked :workspace "review" {guarded}) (other :workspace "out" (sibling))) false)'
    nested = f'(when-ready {CHECK} (let* ((x (build-docs))) (parallel ((one (h)) (two false)) x)))'
    scoped = f'(parallel ((checked :workspace "review" (let* ((reviewer {AGENT})) (consume {nested}))) (other :workspace "out" (h))) "after")'
    return {
        "guard_first": f"(f {GUARD} (h))",
        "guard_last": f"(f (h) {GUARD})",
        "untaken": f"(if false {GUARD} false)",
        "ordinal_gap": GUARD.replace("(publish (build-docs))", "false"),
        "forged_digest": GUARD.replace("(publish (build-docs))", "false"),
        "release": f"(let* ((ignored {group})) false)",
        "discarded_result": f'(let* ((unused {scoped}) (after (publish unused))) after)',
        "used": f'(let* ((previous (reviewer "first"))) {GUARD})',
        "aliased": f'(let* ((alias reviewer)) {GUARD.replace("reviewer", "alias")})',
    }.get(scenario, GUARD)


def count(root, name):
    return (root / "calls").read_text().splitlines().count(name)


class Interrupted(BaseException):
    pass


def _run(root, scenario, patch, program, inputs):
    now = 100
    counts = []
    interruptions = []

    def clock():
        nonlocal now
        if scenario != "release" or (root / "sibling-committed").exists():
            now += 20
        return "test-boot", now

    def observe(row):
        if row["record"] == "committed" and "procedure:live::sibling" in row["identity"]:
            (root / "sibling-committed").touch()
        if row["record"] == "timing_decided":
            counts.append([count(root, name) for name in ("build", "publish", "h")])
            (root / "first").touch()
        if scenario == "cancel" and row["record"] == "timing_captured":
            raise Interrupted
        if scenario == "release":
            if row["record"] == "timing_captured" and len(counts) == 1 and not interruptions:
                interruptions.append("capture")
                raise Interrupted
            if row["record"] == "timing_decided" and row["value"] is True and len(interruptions) == 1:
                interruptions.append("release")
                raise Interrupted

    patch.setattr(timing, "clock", clock)
    with _publish(root, program, inputs=inputs) as authority:
        authority = replace(authority, observer=observe)
        if scenario in ("cancel", "release"):
            with pytest.raises(Interrupted):
                call(root, authority, inputs)
            if scenario == "cancel":
                return {"publish_count": count(root, "publish")}
            (root / inputs["guide"]).write_text("guide3")
            now += 1000
            with pytest.raises(Interrupted):
                call(root, authority, inputs, resume=True)
            assert interruptions == ["capture", "release"]
        result, errors = call(root, authority, inputs, resume=bool(interruptions))
        return _measure(root, scenario, authority, inputs, counts, result, errors)


def _measure(root, scenario, authority, inputs, counts, result, errors):
    launches = captures(root) if (root / "pi-launches.jsonl").exists() else []
    calls = (root / "calls").read_text().splitlines()
    rows = [json.loads(line) for line in authority.memo_path.read_text().splitlines()]
    if scenario in ("malformed", "missing", "exhaust", "unsafe", "oversized", "tools", "body_failure"):
        assert result[0] and errors, (result, errors)
        if scenario == "missing":
            assert len(counts) == 3 and not launches
            assert sum(row["record"] == "timing_woken" for row in rows) == 2
        if scenario == "body_failure":
            (root / "fail").unlink()
            assert call(root, authority, inputs, resume=True)[0] == (0, False)
            return {"repolls": len(captures(root)) - 1}
        return {"publish_count": calls.count("publish")}
    assert not errors, errors
    assert result == (0, False)
    if scenario in ("ordinal_gap", "forged_digest"):
        return _forged(root, authority, rows, scenario)
    if scenario == "release":
        return _released(root, authority, inputs, rows, launches, counts)
    if scenario == "discarded_result":
        return _scope(root, authority, rows)
    return {"result": result[1], "attempts": len(launches), "body_entries": calls.count("build"),
            "snapshots_and_launches": launches + calls + _records(rows, "timing_reserved"),
            "h_before_release": counts[-1][-1] if counts else 0}


def _records(rows, kind):
    return [row for row in rows if row["record"] == kind]


def _replay(authority, rows):
    data = b"".join(_encode_record(row) for row in rows)
    return reduce_memo(data, machine.site_classes(authority.program), run=authority.header["run_id"], authority=authority)


def _forged(root, authority, rows, scenario):
    assert _replay(authority, rows).raw == authority.memo_path.read_bytes()
    if scenario == "ordinal_gap":
        row, = _records(rows, "timing_reserved")
        row["activation"] = row["activation"].replace("[1]", "[2]")
        reason = "missing previous wake"
    else:
        row, = _records(rows, "timing_captured")
        row["contents"][0]["data"] = "YWJj"
        reason = "snapshot digest or size differs"
    with pytest.raises(MemoError, match=reason):
        _replay(authority, rows)
    return {"publish_count": count(root, "publish")}


def _released(root, authority, inputs, rows, launches, counts):
    contents = [b64decode(row["contents"][0]["data"]).decode() for row in _records(rows, "timing_captured")]
    predicates = []
    for launch in launches:
        assert "--no-tools" in launch["argv"]
        assert "--tools" not in launch["argv"]
    session, = {item["path"] for item in launches}
    for line in Path(session).read_text().splitlines():
        message = json.loads(line).get("message", {})
        if message.get("role") != "user":
            continue
        for part in message["content"][0]["text"].splitlines():
            if part.startswith('[{"path"'):
                predicates.append(json.loads(part)[0]["text"])
    before = authority.memo_path.read_bytes()
    calls = (root / "calls").read_bytes()
    assert call(root, authority, inputs, resume=True) == ((0, False), [])
    assert authority.memo_path.read_bytes() == before
    commits = _records(rows, "committed")
    published, = [row for row in commits if "procedure:live::publish" in row["identity"]]
    decisions = _records(rows, "timing_decided")
    return dict(decisions=[row["value"] for row in decisions], captures=contents, predicate_bytes=predicates,
                sibling_progress=count(root, "sibling") == 1 and contents[1] == "guide2",
                publish_counts=[row[1] for row in counts[:-1]] + [count(root, "publish")],
                build_counts=[row[0] for row in counts[:-1]] + [count(root, "build")],
                argument_reads=count(root, "read"),
                positive_commit=decisions[-1]["activation"], publish_dependencies=published["depends_on"],
                replay_calls=len(captures(root)) - len(launches) + int(calls != (root / "calls").read_bytes()))


def _scope(root, authority, rows):
    assert _replay(authority, rows).raw == authority.memo_path.read_bytes()
    release, = _records(rows, "timing_decided")
    identity = release["activation"]
    commits = _records(rows, "committed")
    build, = [row for row in commits if "procedure:live::build-docs" in row["identity"]]
    consume, = [row for row in commits if "procedure:live::consume" in row["identity"]]
    inner, sibling = sorted((row for row in commits if "procedure:live::h" in row["identity"]),
                            key=lambda row: row["identity"])
    after, = [row for row in commits if "procedure:live::publish" in row["identity"]]
    result = dict(release=identity, zero_arg_helper=list(build["depends_on"]), inside_group=inner["depends_on"],
                  result_consumer=consume["depends_on"], sibling=sibling["depends_on"],
                  after_discard=after["depends_on"], unrelated_join=after["depends_on"],
                  body_finished_before_next=commits.index(consume) < commits.index(after))
    build["depends_on"].remove(identity)
    with pytest.raises(MemoError, match="committed dependencies differ from reached operands"):
        _replay(authority, rows)
    return dict(result, omitted_release_refused=True)
