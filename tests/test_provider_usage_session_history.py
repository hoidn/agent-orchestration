"""Usage of a launch that starts from a session with history: a fork, or an agent turn's resume.

Defect backlog plan, ledger of 2026-11-30: Claude reports a resumed or forked launch's `result.modelUsage` and
`total_cost_usd` as the session's totals and its `result.usage` as the launch's own; Codex reports
`turn.completed.usage` as the thread's total. The figures below are the probes' own records (zero spend):
the fork probes in `/tmp/psc-probe.i7JOkw` (provider-session-context plan, P1, P1b) and the two-turn probes T-C
and T-X2 (two-turn contract delivery plan). Codex forks ran live (seed `01a22b1b`, forks 97,323 / 80,640 / 654
and 97,551 / 80,640 / 647), but whether their totals are cumulative is not measured: their stream has no own figure
to compare with, and the figures fit the cumulative pattern the resume probe showed. Runs go through the public `orchestrator run` with stand-ins: the
fork tests' and the agent-session shims, wrapped so that their usage lines carry the probes' figures.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys

from orchestrator.providers.pricing import cap_cost, load_price_table
from orchestrator.providers.types import ProviderSessionMetadataMode
from orchestrator.providers.usage import spent, usage_from_stdout

CLAUDE = ProviderSessionMetadataMode.CLAUDE_STREAM_JSON_STDOUT.value
CODEX = ProviderSessionMetadataMode.CODEX_EXEC_JSONL_STDOUT.value
HAIKU = "claude-haiku-5-5"


def claude_result(own: tuple, session: tuple, cost: float) -> dict:
    """A Claude `result` line's usage fields: `own` is `result.usage`, `session` is `modelUsage` (input, output,
    cache read, cache write)."""
    keys = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
    model_keys = ("inputTokens", "outputTokens", "cacheReadInputTokens", "cacheCreationInputTokens")
    return {"usage": dict(zip(keys, own)), "total_cost_usd": cost,
            "modelUsage": {HAIKU: {**dict(zip(model_keys, session)), "costUSD": cost}}}


def codex_completed(total: tuple) -> dict:
    """A Codex `turn.completed` usage: input, cached input, output."""
    return {"usage": {"input_tokens": total[0], "cached_input_tokens": total[1], "cache_write_input_tokens": 0,
                      "output_tokens": total[2], "reasoning_output_tokens": 0}}


def tokens(input_tokens, output, cache_read, cache_write=0) -> dict:
    return {"input": input_tokens, "output": output, "cache_read": cache_read, "cache_write": cache_write}


# Fork probe P1: the seed `580a6c1a` reported 2 / 27 / 11,846 / 19,164; its fork `e854ca02` reported its own
# `result.usage` and, in `modelUsage`, that plus the seed's, field by field.
CLAUDE_FORK = claude_result((4, 750, 47550, 19047), (6, 777, 59396, 38211), 0.008625260000000001)
CLAUDE_FORK_OWN = tokens(4, 750, 47550, 19047)
CLAUDE_FORK_UPPER = {"status": "reported", "source": "result.modelUsage", "reported_cost_usd": 0.008625260000000001,
                     "complete": False, "reason": "includes_session_history",
                     "rows": [{"model": HAIKU, "tokens": tokens(6, 777, 59396, 38211)}]}
# Codex fork, by the cumulative pattern (not measured live): seed `01a22b1b` 57,648 / 49,408 / 407, its fork
# `01a22b1c` 97,323 / 80,640 / 654.
CODEX_FORK = codex_completed((97323, 80640, 654))
# Without a baseline the fork records what the CLI reported, the thread's total, as an upper bound.
CODEX_FORK_UPPER = {"status": "reported", "source": "turn.completed.usage", "reported_cost_usd": None,
                    "complete": False, "reason": "includes_session_history",
                    "rows": [{"model": "gpt-6-luna", "tokens": tokens(16683, 654, 80640)}]}
# Probe T-C: one Claude session, the first launch fresh, the second resumed.
CLAUDE_TURNS = [claude_result((2, 2159, 11837, 21948), (2, 2159, 11837, 21948), 0.0055876699999999994),
                claude_result((4, 563, 70007, 2923), (6, 2722, 81844, 24871), 0.007154239999999999)]
# Probe T-X2: one Codex thread, the first launch fresh, the second resumed.
CODEX_TURNS = [codex_completed((18751, 11648, 1122)), codex_completed((103303, 92544, 1450))]


def _stream(*events: dict) -> bytes:
    return b"".join(json.dumps(event).encode() + b"\n" for event in events)


def _claude_stream(result: dict, models=(HAIKU,)) -> bytes:
    messages = [{"type": "assistant", "message": {"id": f"m{n}", "model": model, "usage": {
        "input_tokens": 1, "output_tokens": 1, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}}}
        for n, model in enumerate(models)]
    return _stream({"type": "system", "subtype": "init", "session_id": "s"}, *messages,
                   {"type": "result", "subtype": "success", "is_error": False, "session_id": "s", **result})


def _codex_stream(completed: dict) -> bytes:
    return _stream({"type": "thread.started", "thread_id": "t"}, {"type": "turn.completed", **completed})


# ---- the reader ----------------------------------------------------------------------------------------------------

def test_claude_launch_with_history_records_its_own_result_usage():
    usage = usage_from_stdout(CLAUDE, _claude_stream(CLAUDE_FORK), model=None, continued=True)
    assert usage == {"status": "reported", "source": "result.usage", "reported_cost_usd": None, "complete": True,
                     "rows": [{"model": HAIKU, "tokens": CLAUDE_FORK_OWN}]}


def test_claude_fresh_launch_keeps_model_usage_and_cost():
    usage = usage_from_stdout(CLAUDE, _claude_stream(CLAUDE_TURNS[0]), model=None)
    assert (usage["source"], usage["rows"], usage["reported_cost_usd"]) == (
        "result.modelUsage", [{"model": HAIKU, "tokens": tokens(2, 2159, 11837, 21948)}], 0.0055876699999999994)


def test_claude_launch_with_history_over_two_models_falls_back_to_its_messages():
    # `result.usage` is not split by model, and `modelUsage` is the session's: the launch's own messages, a lower bound.
    two = {**CLAUDE_FORK, "modelUsage": {**CLAUDE_FORK["modelUsage"], "claude-sonnet-5-5": {
        "inputTokens": 1, "outputTokens": 1, "cacheReadInputTokens": 0, "cacheCreationInputTokens": 0}}}
    usage = usage_from_stdout(CLAUDE, _claude_stream(two, (HAIKU, "claude-sonnet-5-5")), model=None, continued=True)
    assert (usage["source"], usage["complete"], [row["model"] for row in usage["rows"]]) == (
        "assistant.message.usage", False, [HAIKU, "claude-sonnet-5-5"])


def test_claude_launch_with_history_and_a_subagent_records_the_session_total_as_an_upper_bound():
    # Whether `result.usage` covers a subagent's requests is not measured: the session total, marked.
    subagent = {"type": "assistant", "parent_tool_use_id": "toolu_1", "message": {"id": "sub", "model": HAIKU}}
    raw = _claude_stream(CLAUDE_FORK).replace(b'{"type": "result"', json.dumps(subagent).encode() + b'\n{"type": "result"')
    assert usage_from_stdout(CLAUDE, raw, model=None, continued=True) == CLAUDE_FORK_UPPER


def test_claude_launch_with_history_over_two_models_with_one_model_answering_records_its_result_usage():
    two = {**CLAUDE_FORK, "modelUsage": {**CLAUDE_FORK["modelUsage"], "claude-sonnet-5-5": {
        "inputTokens": 1, "outputTokens": 1, "cacheReadInputTokens": 0, "cacheCreationInputTokens": 0}}}
    usage = usage_from_stdout(CLAUDE, _claude_stream(two), model=None, continued=True)
    assert (usage["source"], usage["complete"], usage["rows"]) == (
        "result.usage", True, [{"model": HAIKU, "tokens": CLAUDE_FORK_OWN}])


def test_codex_launch_with_history_records_the_difference_from_its_baseline():
    usage = usage_from_stdout(CODEX, _codex_stream(CODEX_TURNS[1]), model="gpt-6-luna", continued=True,
                              baseline=_codex_stream(CODEX_TURNS[0]))
    # Own: input 84,552, cached 80,896, output 328; charged input is input minus cached.
    assert usage == {"status": "reported", "source": "turn.completed.usage-baseline", "reported_cost_usd": None,
                     "complete": True, "rows": [{"model": "gpt-6-luna", "tokens": tokens(3656, 328, 80896)}]}


def test_codex_launch_with_history_and_no_baseline_records_the_session_total_as_an_upper_bound():
    usage = usage_from_stdout(CODEX, _codex_stream(CODEX_FORK), model="gpt-6-luna", continued=True)
    assert usage == CODEX_FORK_UPPER


def test_codex_baseline_above_the_total_is_unknown_not_a_lower_bound():
    usage = usage_from_stdout(CODEX, _codex_stream(CODEX_TURNS[0]), model="m", continued=True,
                              baseline=_codex_stream(CODEX_TURNS[1]))
    assert usage == {"status": "unknown", "reason": "baseline_above_total"}


def test_claude_launch_with_history_and_no_own_figure_records_the_session_total_as_an_upper_bound():
    # No `result.usage` and no assistant usage: only the session's `modelUsage` and cost were reported.
    result = {key: value for key, value in CLAUDE_FORK.items() if key != "usage"}
    raw = _stream({"type": "system", "subtype": "init", "session_id": "s"},
                  {"type": "result", "subtype": "success", "is_error": False, "session_id": "s", **result})
    assert usage_from_stdout(CLAUDE, raw, model=None, continued=True) == {
        "status": "reported", "source": "result.modelUsage", "reported_cost_usd": 0.008625260000000001,
        "complete": False, "reason": "includes_session_history",
        "rows": [{"model": HAIKU, "tokens": tokens(6, 777, 59396, 38211)}]}


def test_an_upper_bound_beside_an_unknown_attempt_is_marked_and_noted_alike_in_report_and_dashboard():
    from orchestrator.dashboard.run_page import usage_line
    from orchestrator.observability.report import _usage_text
    from orchestrator.providers.usage import summed_usage, usage_bound

    summary = summed_usage([CODEX_FORK_UPPER, {"status": "unknown", "reason": "no_transport"}], load_price_table())
    note = "includes a forked or resumed session's earlier history"
    assert (usage_bound(summary), _usage_text(summary).startswith("~ "), note in _usage_text(summary),
            usage_line(summary).startswith("~ "), note in usage_line(summary)) == ("~ ", True, True, True, True)


def test_the_cap_counts_an_upper_bound_and_report_marks_it():
    from orchestrator.providers.usage import summed_usage

    table = load_price_table()
    summary = summed_usage([CODEX_FORK_UPPER], table)
    assert (cap_cost(CODEX_FORK_UPPER, table) is not None, summary["partial"], summary["upper_bound"]) == (
        True, False, True)


# ---- runs: a wrapper gives a stand-in's usage lines the probes' figures --------------------------------------------

WRAPPER = r'''import json, os, subprocess, sys
from pathlib import Path
here, tool = Path(sys.argv[0]).parent, Path(sys.argv[0]).name
counter = here / f".{tool}.usage"
call = len(counter.read_text()) if counter.exists() else 0
counter.write_text("." * (call + 1))
figures = json.loads(os.environ["USAGE_FIGURES"])[tool][call]
done = subprocess.run([sys.executable, str(here / "real" / tool), *sys.argv[1:]], stdout=subprocess.PIPE)
for raw in done.stdout.decode().splitlines():
    event = json.loads(raw)
    if event.get("type") in ("result", "turn.completed"):
        event.update(figures)
    sys.stdout.write(json.dumps(event) + "\n")
sys.stdout.flush()
sys.exit(done.returncode)
'''


def wrap(bin_dir: Path, figures: dict, monkeypatch) -> None:
    """Move each stand-in named in `figures` to `bin/real/` and put a wrapper in its place."""
    (bin_dir / "real").mkdir()
    for tool in figures:
        (bin_dir / tool).rename(bin_dir / "real" / tool)
        (bin_dir / tool).write_text(f"#!{sys.executable}\n" + WRAPPER, encoding="utf-8")
        (bin_dir / tool).chmod(0o700)
    monkeypatch.setenv("USAGE_FIGURES", json.dumps(figures))


def _usage(attempt: Path) -> dict:
    """The attempt's `usage.json` without `requested_model` (the call's policy model, not what this module pins)."""
    usage = json.loads((attempt / "usage.json").read_text())
    usage.pop("requested_model", None)
    return usage


def test_claude_fork_run_records_its_own_usage_and_the_cap_counts_only_it(tmp_path, monkeypatch):
    from tests.test_provider_fork_session import CLAUDE_ID, FORK, attempts, run, run_root, seed_claude, workspace

    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude-home"))
    seed_claude(tmp_path / "claude-home")
    root = workspace(tmp_path / "w", FORK, "claude_metered")
    wrap(root / "bin", {"claude": [CLAUDE_FORK]}, monkeypatch)
    done = run(root, CLAUDE_ID)
    assert done.returncode == 0, done.stderr
    (attempt,) = attempts(root)
    own = {"status": "reported", "source": "result.usage", "reported_cost_usd": None, "complete": True,
           "rows": [{"model": HAIKU, "tokens": CLAUDE_FORK_OWN}]}
    table = load_price_table()
    assert (_usage(attempt), spent(run_root(root), table)) == (own, (cap_cost(own, table), []))


FORK_THEN_CALL = '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule main) (export run)
  (defrecord Result (ok Bool))
  (defworkflow run ((message String) (session String)) -> Result
    (let* ((forked (provider-result providers.review :prompt prompts.base :inputs (message) :fork-session session
                     :model "gpt-6-luna" :returns Result))
           (after (provider-result providers.review :prompt prompts.base :inputs (message) :model "gpt-6-luna"
                    :returns Result)))
      after)))'''


def test_capped_codex_fork_run_counts_the_session_total_as_an_upper_bound(tmp_path, monkeypatch):
    """Not measured live: the fork's figures follow the cumulative pattern of a resumed Codex launch. Under a cap
    the next call still launches, `spent` counts the upper bound, and `report` marks it."""
    from tests.test_provider_fork_session import CODEX_ID, attempts, cli, run, run_root, seed_codex, workspace

    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex-home"))
    seed_codex(tmp_path / "codex-home")
    root = workspace(tmp_path / "w", FORK_THEN_CALL, "codex_metered")
    wrap(root / "bin", {"codex": [CODEX_FORK, codex_completed((18751, 11648, 1122))]}, monkeypatch)
    done = run(root, CODEX_ID, "--max-cost-usd", "1")
    assert done.returncode == 0, done.stderr
    usages = [_usage(attempt) for attempt in attempts(root)]
    fork = next(usage for usage in usages if usage["complete"] is False)
    table = load_price_table()
    report = cli(root, "report", "--format", "json")
    text = cli(root, "report")
    assert (len(usages), fork, spent(run_root(root), table),
            json.loads(report.stdout)["run"]["usage"]["upper_bound"], "≤" in text.stdout) == (
        2, CODEX_FORK_UPPER, (sum(cap_cost(usage, table) for usage in usages), []), True, True)


def test_edit_plan_marks_a_cancelled_steps_upper_bound_cost(tmp_path):
    from tests.test_workflow_evaluated_edit_resume_plan import edit
    from tests.test_workflow_evaluated_provider_usage import _orchestrator
    from tests.test_workflow_evaluated_spend_cap import _capped, _run, _run_id

    root = _capped(tmp_path)
    assert _run(root).returncode == 0
    first = sorted(root.glob(".orchestrate/runs/*/effects/*/attempt-1/usage.json"))[0]
    first.write_text(json.dumps({**CLAUDE_FORK_UPPER, "requested_model": HAIKU}), encoding="utf-8")
    edit(root, '(message) :model "claude-haiku-5-5" :effort "high"', '(message) :model "claude-haiku-5-5" :effort "low"',
         "main.orc")
    done = _orchestrator(root, "resume", _run_id(root))
    costs = [line for line in done.stderr.splitlines() if "(provider cost USD " in line]
    assert (done.returncode, len(costs), sum("USD ≤ " in line for line in costs)) == (2, 2, 1), done.stderr


def test_resumed_agent_turns_record_their_own_usage(tmp_path, monkeypatch):
    from tests.agent_session_shims import install_agent_shims
    from tests.test_workflow_evaluated_agent_turns import PLAN, fixture, memo_of, turns
    from tests.test_workflow_evaluated_invalidate import _cli

    install_agent_shims(tmp_path / "bin", monkeypatch, codex_home=tmp_path / "codex",
                        claude_home=tmp_path / "claude", plan=PLAN)
    wrap(tmp_path / "bin", {"claude": CLAUDE_TURNS, "codex": CODEX_TURNS}, monkeypatch)
    done = _cli(tmp_path, "run", *fixture(tmp_path))
    assert done.returncode == 0, done.stderr
    run_root, _authority, classes, memo = memo_of(tmp_path)
    usage = {turn: _usage(run_root / Path(data["result_path"]).parent)
             for turn, data in turns(memo, classes).items()}
    rows = {turn: (value["source"], value["rows"], value["reported_cost_usd"]) for turn, value in usage.items()}
    assert rows == {
        "a1": ("result.modelUsage", [{"model": HAIKU, "tokens": tokens(2, 2159, 11837, 21948)}], 0.0055876699999999994),
        "a2": ("result.usage", [{"model": HAIKU, "tokens": tokens(4, 563, 70007, 2923)}], None),
        "b1": ("turn.completed.usage", [{"model": "reviewer", "tokens": tokens(7103, 1122, 11648)}], None),
        "b2": ("turn.completed.usage-baseline", [{"model": "reviewer", "tokens": tokens(3656, 328, 80896)}], None)}
