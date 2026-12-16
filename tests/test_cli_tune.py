"""`orchestrator tune`: per provider site, the cheaper settings that keep the pipeline's own check passing, screened
on forks and confirmed as whole runs (design run_fork_and_tune, T1 to T9), on the stand-ins of
`tests/fork_tune_kit.py`. Tests read `tune.jsonl` and the report's line structure (its first word and its
figures), never its wording."""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from tests import fork_tune_kit
from tests.fork_tune_kit import PARENT_MODEL, SITE, SLEEPY, build, in_another_namespace_at, tree_digest, wait_for

HAIKU = {"provider": "providers.claude", "model": "claude-haiku-5-5", "effort": "high"}
LUNA = {"provider": "providers.codex", "model": "gpt-6-luna", "effort": "high"}
# Design probe P7: the cheap Claude model writes a wrong file at `change`; the cheap Codex model breaks it at `docs`.
P7_FLAWS = {"claude-haiku-5-5": {"change": "wrong"}, "gpt-6-luna": {"docs": "break"}}
# A figure of the report: a count, a ratio, an amount or a percentage, not a digit inside a model name.
FIGURE = re.compile(r"(?<![\w.\-/])-?\d+(?:\.\d+)?(?:%|/\d+)?(?![\w\-])")

if shutil.which("bwrap") is None or subprocess.run(["bwrap", "--dev-bind", "/", "/", "true"]).returncode:
    pytest.skip("tune forks need bubblewrap: `bwrap --dev-bind / / true` fails here", allow_module_level=True)


def _parent(tmp_path: Path, source: str = fork_tune_kit.PIPE, *, flaws=None, tokens=None, **options):
    kit = build(tmp_path / "k", source, **options)
    kit.flaws(flaws or {})
    if tokens:
        kit.tokens(tokens)
    result = kit.run("--snapshots", str(tmp_path / "snaps"))
    assert result.returncode == 0, result.stderr
    (run_id,) = kit.run_ids()
    return kit, run_id


def _tune(kit, run_id: str, tmp_path: Path, candidates: list[dict], *extra: str):
    (tmp_path / "candidates.json").write_text(json.dumps(candidates))
    return kit.orc("tune", run_id, "--snapshots", str(tmp_path / "snaps"), "--candidates",
                   str(tmp_path / "candidates.json"), "--out", str(tmp_path / "out"), *extra)


def _log(tmp_path: Path) -> list[dict]:
    path = tmp_path / "out" / "tune.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def _lines(result, word: str) -> list[str]:
    """The report's lines whose first word is `word`."""
    return [line for line in result.stdout.splitlines() if line.split(None, 1)[:1] == [word]]


def _forks(rows: list[dict], site: str) -> list[dict]:
    return [row for row in rows if row["tag"] == "inherited" and row["site"] == site]


def test_the_check_is_found_by_type_and_refused_when_ambiguous(tmp_path):
    kit, run_id = _parent(tmp_path / "renamed", fork_tune_kit.RENAMED)
    found = _tune(kit, run_id, tmp_path / "renamed", [HAIKU], "--max-calls", "0")
    assert (found.returncode, [line.split()[1:] for line in _lines(found, "check")][0][:4]) == (
        1, ["workflow:pipe::run", "/", "gate", ".passed"]), found.stderr
    assert "[tune_provider_host_access]" not in found.stderr
    kit, run_id = _parent(tmp_path / "two", fork_tune_kit.TWO_CHECKS)
    ambiguous = _tune(kit, run_id, tmp_path / "two", [HAIKU])
    named = _tune(kit, run_id, tmp_path / "two", [HAIKU], "--max-calls", "0", "--check", SITE.format("again"))
    assert (ambiguous.returncode, "[tune_check_ambiguous]" in ambiguous.stderr, named.returncode,
            _lines(named, "check")[0].split()[1:4]) == (2, True, 1, ["workflow:pipe::run", "/", "again"]), named.stderr
    kit, run_id = _parent(tmp_path / "none", fork_tune_kit.NO_CHECK)
    missing = _tune(kit, run_id, tmp_path / "none", [HAIKU])
    assert (missing.returncode, "[tune_check_missing]" in missing.stderr, _log(tmp_path / "none")) == (2, True, [])


def test_sites_are_ordered_by_the_parents_priced_cost(tmp_path):
    """Equal costs would order `docs`, `change`, `plan` (later first); these token counts order them the other way."""
    kit, run_id = _parent(tmp_path, tokens={"plan": (9000, 900), "change": (5000, 500), "docs": (1000, 100)})
    result = _tune(kit, run_id, tmp_path, [])
    notice, = [line for line in result.stderr.splitlines() if line.startswith("[tune_provider_host_access]")]
    assert "'claude_unrestricted_workspace'" in notice
    assert [row["site"] for row in _log(tmp_path) if row["tag"] == "inherited"] == [
        SITE.format("plan"), SITE.format("change"), SITE.format("docs")], result.stderr


def test_tune_chooses_per_site_the_cheapest_setting_that_passes(tmp_path):
    from orchestrator.cli.commands.tune import decide

    kit, run_id = _parent(tmp_path, flaws=P7_FLAWS)
    parent_calls, before = len(kit.calls()), (tree_digest(kit.ws), tree_digest(tmp_path / "snaps"))
    result = _tune(kit, run_id, tmp_path, [HAIKU, LUNA])
    notices = [line for line in result.stderr.splitlines() if line.startswith("[tune_provider_host_access]")]
    names = ("claude_unrestricted_workspace", "codex_unrestricted_workspace")
    assert len(notices) == 2 and all(any(repr(name) in line for line in notices) for name in names)
    assert "[provider_host_access]" not in result.stderr and "[tune_provider_host_access]" not in result.stdout
    assert any(b"[provider_host_access]" in log.read_bytes() for log in (tmp_path / "out" / "forks").glob("*.log"))
    rows = _log(tmp_path)
    assert (tree_digest(kit.ws), tree_digest(tmp_path / "snaps")) == before
    choices = {site: decide(rows, site, 1)[1] for site in (SITE.format(name) for name in ("plan", "change", "docs"))}
    assert choices == {SITE.format("plan"): HAIKU, SITE.format("change"): LUNA, SITE.format("docs"): HAIKU}, \
        result.stderr
    assert [(row["setting"], row["pass"]) for row in _forks(rows, SITE.format("change"))] == [
        ("control", True), (HAIKU, False), (LUNA, True)]
    # The cross-vendor candidate ran on the other CLI, like any other candidate.
    assert ("codex", "change", "gpt-6-luna") in [(call["tool"], call["role"], call["model"])
                                                for call in kit.calls()[parent_calls:]]


def test_tune_child_log_preserves_raw_merged_streams(tmp_path, capsys):
    from orchestrator.cli.commands.tune import _logged_run
    from orchestrator.providers.host_access import HostProviderWarnings

    HostProviderWarnings().before_launch("codex")
    warning = capsys.readouterr().err.encode()
    program = f"import os; os.write(2, bytes([255, 13, 10])); os.write(1, {warning!r}); os.write(2, b'end\\r')"
    path = tmp_path / "merged.log"
    with path.open("wb") as log:
        assert _logged_run([sys.executable, "-c", program], log=log) == 0

    assert path.read_bytes() == b"\xff\r\n" + warning + b"end\r"
    assert capsys.readouterr() == ("", "")


def test_a_failing_control_keeps_the_parents_setting_and_tries_no_candidate(tmp_path):
    from orchestrator.cli.commands.tune import decide

    kit, run_id = _parent(tmp_path, flaws={PARENT_MODEL: {"docs": "flaky"}})
    result = _tune(kit, run_id, tmp_path, [HAIKU])
    docs = _forks(_log(tmp_path), SITE.format("docs"))
    assert ([(row["setting"], row["pass"]) for row in docs], decide(_log(tmp_path), SITE.format("docs"), 1)) == (
        [("control", False)], ("unstable", None)), result.stderr


def test_a_cap_stops_before_the_next_fork(tmp_path):
    """Sites in order `docs` (a fork makes 1 call), `change` (2), `plan` (3): three forks at `docs` make 3 calls;
    the next fork would pass the cap of 3."""
    kit, run_id = _parent(tmp_path)
    result = _tune(kit, run_id, tmp_path, [HAIKU, LUNA], "--max-calls", "3")
    rows = _log(tmp_path)
    assert (result.returncode, "[tune_cap_reached]" in result.stderr, len(rows),
            sum(row["own_calls"] for row in rows)) == (1, True, 3, 3), result.stderr


def test_a_site_fork_refuses_is_refused_by_name_before_any_fork_runs(tmp_path):
    """`change` rewrites the prompt `plan` bound, so a fork at `docs` is refused (`fork_cut_moved`)."""
    kit, run_id = _parent(tmp_path, flaws={PARENT_MODEL: {"change": "rewrite_plan_prompt"}})
    parent_calls = len(kit.calls())
    result = _tune(kit, run_id, tmp_path, [HAIKU])
    assert (result.returncode, "[tune_site_refused]" in result.stderr, SITE.format("docs") in result.stderr,
            "fork_cut_moved" in result.stderr, _log(tmp_path), len(kit.calls())) == (
        2, True, True, True, [], parent_calls), result.stderr


def test_a_site_whose_setting_is_not_a_literal_is_listed_not_tunable(tmp_path):
    kit, run_id = _parent(tmp_path, fork_tune_kit.INPUT_MODEL)
    result = _tune(kit, run_id, tmp_path, [HAIKU])
    skipped = _lines(result, "skip")
    assert (result.returncode, len(skipped), SITE.format("change") in skipped[0], "fork_setting_not_literal" in skipped[0],
            SITE.format("change") in {row["site"] for row in _log(tmp_path)}) == (0, 1, True, True, False), result.stderr


def test_a_parent_that_does_not_pass_its_check_is_refused(tmp_path):
    kit, run_id = _parent(tmp_path, flaws={PARENT_MODEL: {"change": "nothing"}})
    result = _tune(kit, run_id, tmp_path, [HAIKU])
    assert (result.returncode, "[tune_parent_not_passing]" in result.stderr) == (2, True), result.stderr


def test_every_figure_of_the_report_is_in_the_log(tmp_path):
    kit, run_id = _parent(tmp_path, flaws=P7_FLAWS)
    result = _tune(kit, run_id, tmp_path, [HAIKU, LUNA])
    rows = [row for row in _log(tmp_path) if row["tag"] == "inherited"]
    logged = set()
    for row in rows:
        logged |= {f"{int(row['pass'])}/1", str(row["own_calls"]), f"{row['own_cost_usd']:.4f}",
                   f"{row['run_equivalent_usd']:.4f}", f"{row['run_equivalent_neutral_usd']:.4f}",
                   f"{row['cache_read']}/{row['cache_write']}"}
    table = result.stdout.split("\nsite ", 1)[1].split("\nscreen ", 1)[0].splitlines()[1:]
    figures = [figure for line in table for figure in FIGURE.findall(line) if not figure.endswith("%")]
    assert figures and set(figures) <= logged, result.stdout
    screen = _lines(result, "screen")[0]
    assert FIGURE.findall(screen)[:3] == [str(len(rows)), str(sum(row["own_calls"] for row in rows)),
                                          f"{sum(row['own_cost_usd'] for row in rows):.4f}"], result.stdout
    whole = result.stdout.split("\nscreen ", 1)[1].splitlines()[1]
    assert FIGURE.findall(whole)[:3] == [str(len(rows)), str(sum(row["run_equivalent_calls"] for row in rows)),
                                         f"{sum(row['run_equivalent_usd'] for row in rows):.4f}"], result.stdout


# ---- T4: the combined choice, run whole ------------------------------------------------------------------------

VERIFY = '''import sys
from pathlib import Path
sys.exit(0 if Path("docs.md").read_text() == "docs\\n" else 1)
'''


def _whole(rows: list[dict]) -> list[dict]:
    return [row for row in rows if row["tag"] == "whole"]


def test_the_patch_applies_to_the_parents_source_and_compiles(tmp_path):
    kit, run_id = _parent(tmp_path, flaws=P7_FLAWS)
    source = (kit.ws / "pipe.orc").read_text()
    result = _tune(kit, run_id, tmp_path, [HAIKU, LUNA])
    copy = tmp_path / "copy"
    shutil.copytree(kit.ws, copy, ignore=shutil.ignore_patterns(".orchestrate"))
    applied = subprocess.run(["patch", "-p1", "-i", str(tmp_path / "out" / "tuned.patch")], cwd=copy,
                             capture_output=True, text=True)
    compiled = kit.orc("compile", "pipe.orc", *fork_tune_kit.MANIFESTS[:6], cwd=copy)
    assert (applied.returncode, compiled.returncode, (kit.ws / "pipe.orc").read_text() == source) == (0, 0, True), (
        result.stderr, applied.stdout, compiled.stderr)
    patched = (copy / "pipe.orc").read_text()
    assert (patched.count('"claude-haiku-5-5"'), patched.count('"gpt-6-luna"'), patched.count("providers.codex"),
            patched.count(f'"{PARENT_MODEL}"')) == (2, 1, 1, 0)
    assert FIGURE.findall(_lines(result, "tuned")[0])[:1] == ["3"]


def test_confirm_runs_the_patched_program_whole_under_new_run_ids(tmp_path):
    kit, run_id = _parent(tmp_path, flaws=P7_FLAWS)
    result = _tune(kit, run_id, tmp_path, [HAIKU, LUNA], "--confirm", "2")
    whole = _whole(_log(tmp_path))
    assert (result.returncode, len(whole), len({row["run_id"] for row in whole} | {run_id}), [row["pass"] for row in whole],
            [row["own_calls"] for row in whole]) == (0, 2, 3, [True, True], [3, 3]), result.stderr
    for row in whole:
        rows = [json.loads(line) for line in (Path(row["run_root"]) / "memo.jsonl").read_text().splitlines()]
        assert ([entry["identity"] for entry in rows if entry["record"] == "started"],
                [entry for entry in rows if entry["record"] in ("rebased", "invalidated")]) == (
            [SITE.format(name) for name in ("plan", "change", "docs", "report")], [])
    confirm_calls = [(call["tool"], call["role"], call["model"]) for call in kit.calls()[-6:]]
    assert confirm_calls == [("claude", "plan", "claude-haiku-5-5"), ("codex", "change", "gpt-6-luna"),
                             ("claude", "docs", "claude-haiku-5-5")] * 2
    fork = Path(_forks(_log(tmp_path), SITE.format("docs"))[0]["fork"])
    assert ([path.name for path in (fork / "workspace").iterdir()], (fork / "fork.json").exists(),
            [path.name for path in (fork / "workspace" / ".orchestrate" / "runs").iterdir()]) == (
        [".orchestrate"], True, [run_id])


def test_choices_that_fail_together_fail_the_confirmation(tmp_path):
    """The cheap planner marks its plan; the cheap coder writes a wrong file after a marked plan: each passes at its
    own site, and together they fail."""
    from orchestrator.cli.commands.tune import decide

    kit, run_id = _parent(tmp_path, flaws={"claude-haiku-5-5": {"plan": "mark", "change": "wrong_if_marked"}})
    result = _tune(kit, run_id, tmp_path, [HAIKU])
    rows = _log(tmp_path)
    assert [decide(rows, SITE.format(name), 1)[1] for name in ("plan", "change")] == [HAIKU, HAIKU], result.stderr
    assert [row["pass"] for row in _whole(rows)] == [False]
    assert (FIGURE.findall(_lines(result, "result")[0])[:2], FIGURE.findall(_lines(result, "combined")[0])[:2]) == (
        ["0", "1"], ["1", "1"]), result.stdout
    assert (result.returncode, "[tune_not_confirmed]" in result.stderr) == (1, True), result.stderr


def test_verify_decides_and_no_step_can_read_it(tmp_path):
    """The cheap model writes a wrong `docs.md` at `docs`: the pipeline's check passes, `--verify` does not."""
    from orchestrator.cli.commands.tune import decide

    kit, run_id = _parent(tmp_path, flaws={"claude-haiku-5-5": {"docs": "wrong"}})
    verifier = tmp_path / "hidden" / "verify_docs.py"
    verifier.parent.mkdir()
    verifier.write_text(VERIFY)
    result = _tune(kit, run_id, tmp_path, [HAIKU], "--verify", f"python {verifier}")
    rows = _log(tmp_path)
    docs = [row for row in _forks(rows, SITE.format("docs")) if row["setting"] == HAIKU]
    assert ([(row["check"], row["verify"], row["pass"]) for row in docs], decide(rows, SITE.format("docs"), 1)[0],
            [row["verify"] for row in _whole(rows)]) == ([(True, False, False)], "kept", [True]), result.stderr
    seen = [path for root in (tmp_path / "out", kit.ws) for path in root.rglob("*")
            if path.is_file() and "verify_docs" in path.read_text(errors="replace")]
    assert seen == []


def test_only_whole_runs_reach_the_result_line(tmp_path):
    kit, run_id = _parent(tmp_path, flaws=P7_FLAWS)
    result = _tune(kit, run_id, tmp_path, [HAIKU, LUNA], "--confirm", "2")
    rows = _log(tmp_path)
    whole, forks = _whole(rows), [row for row in rows if row["tag"] == "inherited"]
    parent_cost = sum(row["own_cost_usd"] for row in forks if row["setting"] == "control" and row["site"] == SITE.format("plan"))
    share = sum(row["own_cost_usd"] for row in whole) / len(whole) / parent_cost * 100
    assert (FIGURE.findall(_lines(result, "result")[0])[:3], FIGURE.findall(_lines(result, "confirm")[0])[:2],
            _lines(result, "combined"), len(forks)) == (
        ["2", "2", f"{share:.1f}%"], ["2", "2/2"], [], 9), result.stdout


def test_repeats_require_every_fork_of_a_setting_to_pass():
    from orchestrator.cli.commands.tune import decide

    def row(setting, passed, cost):
        return {"tag": "inherited", "site": "s", "setting": setting, "pass": passed, "run_equivalent_neutral_usd": cost}

    rows = [row("control", True, 1.0), row("control", True, 1.0), row(HAIKU, True, 0.1), row(HAIKU, False, 0.1),
            row(LUNA, True, 0.3), row(LUNA, True, 0.5)]
    assert (decide(rows, "s", 2), decide(rows[:4], "s", 2), decide(rows[:1], "s", 2)) == (
        ("chosen", LUNA), ("kept", None), ("not screened", None))


# ---- caps, repeats and an outside source through the command ---------------------------------------------------

def test_a_cost_cap_stops_once_the_priced_cost_is_reached(tmp_path):
    """The first fork (the control at `docs`) costs USD 0.004 priced, which reaches a cap of 0.004."""
    kit, run_id = _parent(tmp_path)
    result = _tune(kit, run_id, tmp_path, [HAIKU], "--max-cost-usd", "0.004")
    rows = _log(tmp_path)
    assert (result.returncode, "[tune_cap_reached]" in result.stderr, [row["setting"] for row in rows],
            round(rows[0]["own_cost_usd"], 9)) == (1, True, ["control"], 0.004), result.stderr


def test_an_attempt_without_priced_usage_stops_the_tune(tmp_path):
    """The cheap model's attempts record no usage: the first fork on it stops the tune after its row."""
    kit, run_id = _parent(tmp_path)
    kit.stand_in('if tool == "claude" and "stream-json" in argv:',
                 'if model == "claude-haiku-5-5":\n    sys.stdout.write(role + "\\n")\n'
                 'elif tool == "claude" and "stream-json" in argv:')
    result = _tune(kit, run_id, tmp_path, [HAIKU])
    rows = _log(tmp_path)
    unmetered = [line for line in result.stdout.splitlines() if HAIKU["model"] in line and "  " in line.strip()]
    assert (result.returncode, "[tune_unmetered]" in result.stderr, [row["setting"] for row in rows],
            len(_lines(result, "stopped")), [row["metered"] for row in rows]) == (
        1, True, ["control", HAIKU], 1, [True, False]), result.stderr
    # the unmetered row shows its pass count and calls, and no priced figure or percentage
    assert [FIGURE.findall(line) for line in unmetered] == [["1/1", "1"]], result.stdout


def test_repeats_run_every_setting_k_times_through_the_command(tmp_path):
    from orchestrator.cli.commands.tune import decide

    kit, run_id = _parent(tmp_path, flaws={"claude-haiku-5-5": {"change": "wrong"}})
    result = _tune(kit, run_id, tmp_path, [HAIKU], "--repeats", "2", "--confirm", "0")
    rows = _log(tmp_path)
    per_site = {name: [(row["setting"], row["pass"]) for row in _forks(rows, SITE.format(name))]
                for name in ("docs", "change", "plan")}
    assert per_site == {"docs": [("control", True)] * 2 + [(HAIKU, True)] * 2,
                        "change": [("control", True)] * 2 + [(HAIKU, False)],
                        "plan": [("control", True)] * 2 + [(HAIKU, True)] * 2}, result.stderr
    assert ([decide(rows, SITE.format(name), 2)[0] for name in ("docs", "change", "plan")],
            FIGURE.findall(_lines(result, "order")[0])[:1]) == (["chosen", "kept", "chosen"], ["2"])


def test_a_source_outside_the_workspace_is_patched_and_confirmed_at_its_path(tmp_path):
    kit, run_id = _parent(tmp_path, flaws={"claude-haiku-5-5": {"change": "wrong"}}, outside=True)
    source = kit.source.read_bytes()
    result = _tune(kit, run_id, tmp_path, [HAIKU, LUNA])
    patch = (tmp_path / "out" / "tuned.patch").read_text()
    whole = _whole(_log(tmp_path))
    assert (result.returncode, kit.source.read_bytes() == source, patch.splitlines()[0], [row["pass"] for row in whole],
            [(call["tool"], call["model"]) for call in kit.calls()[-3:]]) == (
        0, True, f"--- {kit.source}", [True],
        [("claude", "claude-haiku-5-5"), ("codex", "gpt-6-luna"), ("claude", "claude-haiku-5-5")]), result.stderr


# ---- the pitch note's demo ---------------------------------------------------------------------------------------

def test_the_demo_commands_run_as_written(tmp_path):
    """The four commands of the pitch note (`.tmp/pitch-2026-12-09/pivot-fork-tune.md`), run as written in the
    stand-in pipeline's workspace: the run passes, the first fork fails the check, the second passes on the other
    vendor, and `tune` prints its table, a patch and one result line for the patched pipeline run whole."""
    kit = build(tmp_path / "k")
    kit.flaws({"claude-haiku-5-5": {"change": "nothing"}})
    (tmp_path / "k" / "cheap.json").write_text(json.dumps([HAIKU, LUNA]))
    shutil.copy(tmp_path / "k" / "cheap.json", kit.ws / "cheap.json")
    ran = kit.orc("run", "pipe.orc", "--snapshots", "../snaps")
    (run_id,) = kit.run_ids()
    first = kit.orc("fork", run_id, "--at", "workflow:pipe::run / change", "--model", "claude-haiku-5-5",
                    "--snapshots", "../snaps", "--into", "../f1")
    second = kit.orc("fork", run_id, "--at", "workflow:pipe::run / change", "--provider", "providers.codex",
                     "--model", "gpt-6-luna", "--snapshots", "../snaps", "--into", "../f2")
    tuned = kit.orc("tune", run_id, "--snapshots", "../snaps", "--candidates", "cheap.json", "--out", "../t1")
    assert [ran.returncode, first.returncode, second.returncode, tuned.returncode] == [0, 0, 0, 0], (
        ran.stderr, first.stderr, second.stderr, tuned.stderr)
    assert [fork_tune_kit.outcome(ran, kit.ws), fork_tune_kit.outcome(first, tmp_path / "k" / "f1" / "workspace"),
            fork_tune_kit.outcome(second, tmp_path / "k" / "f2" / "workspace")] == ["DONE", "FAILED", "DONE"]
    assert ([len(_lines(tuned, word)) for word in ("site", "screen", "tuned", "confirm", "result", "combined")],
            (tmp_path / "k" / "t1" / "tuned.patch").exists()) == ([1, 1, 1, 1, 1, 0], True), tuned.stdout


# ---- a fork passes only on a check it ran itself (review finding 2) -----------------------------------------------

GATED = '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule pipe) (export run)
  (defrecord Note (summary String))
  (defrecord Gate (go Bool))
  (defrecord Check (passed Bool) (excerpt String))
  (defunion Outcome (DONE (summary String)) (FAILED (excerpt String)))
  (defworkflow run ((task String)) -> Outcome
    (let* ((plan (provider-result providers.claude :prompt prompts.plan :inputs (task)
                   :model "claude-sonnet-5-5" :effort "high" :returns Gate)))
      (if plan.go
        (let* ((change (provider-result providers.claude :prompt prompts.change :inputs (task)
                         :model "claude-sonnet-5-5" :effort "high" :returns Note))
               (report (command-result check :argv ("python" "check.py") :returns Check)))
          (if report.passed
            (variant Outcome DONE :summary change.summary)
            (variant Outcome FAILED :excerpt report.excerpt)))
        (variant Outcome FAILED :excerpt "the planner said stop")))))
'''
# `plan` returns a Gate: the parent's model says go, the cheap model says stop.
BUNDLE = ('Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps({"summary": '
          'f"{role} by {model}"}))')
GATE_BUNDLE = ('Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps('
               '{"go": model != "claude-haiku-5-5"} if role == "plan" else {"summary": f"{role} by {model}"}))')
PRE = fork_tune_kit.PIPE.replace("    (let* ((plan ", '''    (let* ((pre (command-result check :argv ("python" "check.py") :returns Check))
           (plan ''')


def test_a_fork_that_never_reaches_the_check_does_not_pass(tmp_path):
    from orchestrator.cli.commands.tune import decide

    kit = build(tmp_path / "k", GATED)
    kit.stand_in(BUNDLE, GATE_BUNDLE)
    assert kit.run("--snapshots", str(tmp_path / "snaps")).returncode == 0
    (run_id,) = kit.run_ids()
    result = _tune(kit, run_id, tmp_path, [HAIKU])
    plan = SITE.format("plan")
    cheap = [row for row in _log(tmp_path) if row["site"] == plan and row["setting"] == HAIKU]
    assert ([(row["check"], row["pass"]) for row in cheap], decide(_log(tmp_path), plan, 1)[0]) == (
        [(False, False)], "kept"), result.stdout


def test_a_check_committed_before_the_fork_is_not_the_forks_answer(tmp_path):
    """The check `pre` runs before every provider site, so its commit is in every fork's kept journal: no fork
    reaches it, and every row is a fail whose check was not reached."""
    kit = build(tmp_path / "k", PRE)
    (kit.ws / "src" / "app.txt").write_text("correct\n")         # so `pre` passes in the parent
    assert kit.run("--snapshots", str(tmp_path / "snaps")).returncode == 0
    (run_id,) = kit.run_ids()
    result = _tune(kit, run_id, tmp_path, [HAIKU], "--check", SITE.format("pre"))
    forks = [row for row in _log(tmp_path) if row["tag"] == "inherited"]
    assert ({(row["check"], row["check_reached"], row["pass"]) for row in forks}, len(_lines(result, "tuned"))) == (
        {(False, False, False)}, 1), result.stdout


# ---- a stopped tune leaves no process and prints what it did (review finding 6) ----------------------------------

def _stopped_tune(tmp_path: Path, signum: int):
    """A tune stopped by `signum`, sent to its process group as a terminal sends Ctrl-C, while the first fork runs
    `docs`: (exit status, stdout, stderr, processes left in a fork's namespace)."""
    kit = build(tmp_path / "k")
    kit.stand_in('if flaw == "break":', SLEEPY)
    assert kit.run("--snapshots", str(tmp_path / "snaps")).returncode == 0
    (run_id,) = kit.run_ids()
    (kit.control / "sleep").write_text("")
    (tmp_path / "candidates.json").write_text(json.dumps([HAIKU]))
    with open(tmp_path / "stdout", "w") as stdout, open(tmp_path / "stderr", "w") as stderr:
        tune = subprocess.Popen([sys.executable, "-B", "-m", "orchestrator", "tune", run_id, "--snapshots",
                                 str(tmp_path / "snaps"), "--candidates", str(tmp_path / "candidates.json"), "--out",
                                 str(tmp_path / "out")], cwd=kit.ws, env=kit.env(), stdout=stdout, stderr=stderr,
                                start_new_session=True)
        try:
            wait_for(kit.control / "started-docs", tune, "the first fork's docs step")
            os.killpg(tune.pid, signum) if signum == signal.SIGINT else tune.send_signal(signum)
            status = tune.wait(timeout=60)
            time.sleep(2)
            left = in_another_namespace_at(kit.ws)
        finally:
            for pid in in_another_namespace_at(kit.ws):
                os.kill(pid, signal.SIGKILL)
    return status, (tmp_path / "stdout").read_text(), (tmp_path / "stderr").read_text(), left


@pytest.mark.parametrize("signum", [signal.SIGTERM, signal.SIGKILL])
def test_a_terminated_tune_leaves_no_process_running(tmp_path, signum):
    status, stdout, stderr, left = _stopped_tune(tmp_path, signum)
    assert left == [], stderr[-400:]


def test_ctrl_c_stops_the_fork_removes_its_workspace_and_prints_the_report(tmp_path):
    status, stdout, stderr, left = _stopped_tune(tmp_path, signal.SIGINT)
    assert (status, "Traceback" in stderr, "[tune_interrupted]" in stderr, left,
            (tmp_path / "out" / "forks" / "001" / "workspace").exists(),
            [line.split(None, 1)[:1] for line in stdout.splitlines()][:1]) == (
        130, False, True, [], False, [["tune"]]), (stdout[-600:], stderr[-600:])


def test_tune_deletes_fork_workspaces_that_hold_a_read_only_directory(tmp_path):
    kit = build(tmp_path / "k")
    (kit.ws / "vendor").mkdir()
    (kit.ws / "vendor" / "lib.txt").write_text("v\n")
    (kit.ws / "vendor").chmod(0o555)
    try:
        assert kit.run("--snapshots", str(tmp_path / "snaps")).returncode == 0
        (run_id,) = kit.run_ids()
        result = _tune(kit, run_id, tmp_path, [HAIKU], "--verify", "true")
        forks = _forks(_log(tmp_path), SITE.format("change")) + _forks(_log(tmp_path), SITE.format("docs"))
        assert (result.returncode, "Traceback" in result.stderr, len(_log(tmp_path)) >= 6, len(forks) >= 4,
                any((Path(row["fork"]) / "workspace" / "vendor").exists() for row in forks)) == (
            0, False, True, True, False), result.stderr[-400:]
    finally:
        subprocess.run(["chmod", "-R", "u+rwx", str(tmp_path)], check=False)     # so pytest can delete its basetemp


def test_tune_refuses_before_any_fork_when_the_first_snapshot_is_missing(tmp_path):
    """The run's first effect (the command `pre`) started in an invocation without `--snapshots`: every provider
    site has a snapshot, the run's start has none, and the combined choice cannot be confirmed from it."""
    kit = build(tmp_path / "k", PRE)
    (kit.ws / "src" / "app.txt").rename(kit.ws / "src" / "app.bak")      # the first command fails once
    assert kit.run().returncode == 1
    (run_id,) = kit.run_ids()
    (kit.ws / "src" / "app.bak").rename(kit.ws / "src" / "app.txt")
    assert kit.orc("resume", run_id, "--no-chat", "--snapshots", str(tmp_path / "snaps")).returncode == 0
    calls = len(kit.calls())
    result = _tune(kit, run_id, tmp_path, [HAIKU], "--check", SITE.format("report"))
    assert (result.returncode, "[tune_first_snapshot_missing]" in result.stderr, "Traceback" in result.stderr,
            len(kit.calls()) - calls) == (2, True, False, 0), result.stderr[-600:]


# ---- the report says what was not done (review findings 8 and 10) ------------------------------------------------

def test_a_stopped_tune_names_the_stop_and_no_patch(tmp_path):
    kit, run_id = _parent(tmp_path)
    result = _tune(kit, run_id, tmp_path, [HAIKU], "--max-calls", "4")
    stopped = _lines(result, "stopped")
    assert (result.returncode, (tmp_path / "out" / "tuned.patch").exists(), _lines(result, "tuned"),
            [FIGURE.findall(line)[:2] for line in stopped]) == (1, False, [], [["2", "3"]]), result.stdout


def test_a_parent_without_priced_usage_is_refused_as_unmetered(tmp_path):
    kit = build(tmp_path / "k")
    kit.stand_in('if tool == "claude" and "stream-json" in argv:',
                 'if (kit / "no-usage").exists():\n    sys.stdout.write(role + "\\n")\n'
                 'elif tool == "claude" and "stream-json" in argv:')
    (kit.control / "no-usage").write_text("")
    assert kit.run("--snapshots", str(tmp_path / "snaps")).returncode == 0
    (kit.control / "no-usage").unlink()
    (run_id,) = kit.run_ids()
    calls = len(kit.calls())
    result = _tune(kit, run_id, tmp_path, [HAIKU])
    assert (result.returncode, "[tune_unmetered]" in result.stderr, len(kit.calls()) - calls) == (2, True, 0), (
        result.stdout[-400:], result.stderr[-400:])


def test_a_candidate_the_price_table_does_not_price_is_refused_as_unmetered(tmp_path):
    kit, run_id = _parent(tmp_path)
    calls = len(kit.calls())
    result = _tune(kit, run_id, tmp_path, [HAIKU, {**HAIKU, "model": "claude-unpriced-1"}])
    assert (result.returncode, "[tune_unmetered]" in result.stderr, len(kit.calls()) - calls) == (2, True, 0), (
        result.stderr[-400:])


def test_the_cheaper_of_two_passing_candidates_is_chosen_wherever_it_stands_in_the_file(tmp_path):
    """Both candidates pass everywhere; the second one in FILE makes a tenth of the tokens."""
    from orchestrator.cli.commands.tune import decide

    low = {**HAIKU, "effort": "low"}
    kit, run_id = _parent(tmp_path)
    kit.stand_in("tokens_in, tokens_out = TOKENS.get(model, (1000, 200))",
                 'tokens_in, tokens_out = (100, 20) if effort == "low" else TOKENS.get(model, (1000, 200))')
    result = _tune(kit, run_id, tmp_path, [HAIKU, low], "--confirm", "0")
    rows = _log(tmp_path)
    assert ({row["pass"] for row in rows}, [decide(rows, SITE.format(name), 1) for name in ("plan", "change", "docs")]) == (
        {True}, [("chosen", low)] * 3), result.stdout


# ---- a candidate is chosen only when it is cheaper than the control (coordinator's ruling) -----------------------

def test_a_passing_candidate_that_costs_more_than_the_control_is_not_chosen(tmp_path):
    from orchestrator.cli.commands.tune import decide

    dear = {**HAIKU, "effort": "max"}
    kit, run_id = _parent(tmp_path)
    kit.stand_in("tokens_in, tokens_out = TOKENS.get(model, (1000, 200))",
                 'tokens_in, tokens_out = (100000, 20000) if effort == "max" else TOKENS.get(model, (1000, 200))')
    result = _tune(kit, run_id, tmp_path, [dear], "--confirm", "0")
    rows = _log(tmp_path)
    dearer = [min(row["run_equivalent_usd"] for row in _forks(rows, SITE.format(name)) if row["setting"] == dear)
              > max(row["run_equivalent_usd"] for row in _forks(rows, SITE.format(name)) if row["setting"] == "control")
              for name in ("plan", "change", "docs")]
    assert ({row["pass"] for row in rows}, [decide(rows, SITE.format(name), 1) for name in ("plan", "change", "docs")],
            dearer, result.returncode) == ({True}, [("kept", None)] * 3, [True] * 3, 0), result.stdout


# ---- a step in a tune fork cannot read another fork or write the log (second review, finding 1) -------------------

PEEK_OUT = '''if role == "docs" and os.environ.get("PEEK_OUT"):
    out = Path(os.environ["PEEK_OUT"])
    try:
        listed = sorted(os.listdir(out / "forks"))
    except OSError:
        listed = []
    try:
        with open(out / "tune.jsonl", "a") as log:
            log.write(json.dumps({"forged": True}) + "\\n")
    except OSError:
        pass
    with (kit / "peeks.jsonl").open("a") as peeks:
        peeks.write(json.dumps(listed) + "\\n")
if flaw == "break":'''


def test_a_step_in_a_tune_fork_cannot_list_another_fork_or_write_the_log(tmp_path, monkeypatch):
    kit, run_id = _parent(tmp_path)
    kit.stand_in('if flaw == "break":', PEEK_OUT)
    monkeypatch.setenv("PEEK_OUT", str(tmp_path / "out"))
    result = _tune(kit, run_id, tmp_path, [HAIKU], "--confirm", "0")
    peeks = [json.loads(line) for line in (kit.control / "peeks.jsonl").read_text().splitlines()]
    lines = (tmp_path / "out" / "tune.jsonl").read_text().splitlines()
    assert (len(peeks) > 2, max(len(listed) for listed in peeks), all("tag" in json.loads(line) for line in lines)) == (
        True, 1, True), (peeks, result.stderr[-400:])


# ---- an unconfirmed patch is never reported as a result (second review, item 4) ----------------------------------

@pytest.mark.parametrize("limit", [("--confirm", "0"), ("--max-calls", "13")])
def test_a_patch_that_was_not_confirmed_does_not_exit_0(tmp_path, limit):
    """The screen makes 12 calls; `--confirm 0` runs no whole run, and a cap of 13 stops before the first one."""
    kit, run_id = _parent(tmp_path)
    result = _tune(kit, run_id, tmp_path, [HAIKU], *limit)
    assert (result.returncode, (tmp_path / "out" / "tuned.patch").exists(), _whole(_log(tmp_path)),
            _lines(result, "result"), "[tune_not_confirmed]" in result.stderr) == (1, True, [], [], True), (
        result.stdout[-600:], result.stderr[-300:])


# ---- the patch is confirmed on whole runs for both halves of the choice, passing and cheaper ---------------------

# The cheap coder spends far more after a plan the cheap planner marked: cheaper at each site alone, dearer together.
DEAR_TOGETHER = '''tokens_in, tokens_out = TOKENS.get(model, (1000, 200))
if role == "change" and model == "claude-haiku-5-5" and (root / "plan.md").read_text() == "cheap\\n":
    tokens_in, tokens_out = 10_000_000, 2_000_000'''


def test_a_tuned_program_that_costs_more_whole_than_the_parent_is_not_confirmed(tmp_path):
    """Each chosen setting is cheaper at its own site, on forks (inherited rows); the whole run of all of them
    passes the check and costs more than the parent, so the patch is not confirmed (boundary invariant 1: no
    selecting read-out rests on inherited rows)."""
    from orchestrator.cli.commands.tune import decide

    kit, run_id = _parent(tmp_path, flaws={"claude-haiku-5-5": {"plan": "mark"}})
    kit.stand_in("tokens_in, tokens_out = TOKENS.get(model, (1000, 200))", DEAR_TOGETHER)
    result = _tune(kit, run_id, tmp_path, [HAIKU])
    rows = _log(tmp_path)
    parent_cost = sum(row["own_cost_usd"] for row in _forks(rows, SITE.format("plan")) if row["setting"] == "control")
    assert ([decide(rows, SITE.format(name), 1)[0] for name in ("plan", "change", "docs")],
            [(row["pass"], row["own_cost_usd"] > parent_cost > 0) for row in _whole(rows)], result.returncode,
            "[tune_not_confirmed]" in result.stderr) == (["chosen"] * 3, [(True, True)], 1, True), (
        result.stdout[-600:], result.stderr[-300:])


def test_sighup_stops_tune_as_sigterm_does(tmp_path):
    status, stdout, stderr, left = _stopped_tune(tmp_path, signal.SIGHUP)
    assert (status, "[tune_interrupted]" in stderr, left, [line.split(None, 1)[:1] for line in stdout.splitlines()][:1]
            ) == (130, True, [], [["tune"]]), (stdout[-400:], stderr[-400:])


# ---- tune compares cache-neutral costs (coordinator's ruling on the live check's cache skew) ----------------------

def _cached(kit, control: tuple[int, int], candidate: tuple[int, int]) -> None:
    """The stand-in reports (cache read, cache write) tokens of `control` at effort high (the parent's and the
    control's setting) and of `candidate` at effort low, with the same input and output tokens."""
    kit.stand_in("def line(row):", f"CR, CW = {control!r} if effort == 'high' else {candidate!r}\ndef line(row):",
                 '"cache_read_input_tokens": 0, "cache_creation_input_tokens": 0',
                 '"cache_read_input_tokens": CR, "cache_creation_input_tokens": CW',
                 '"cacheReadInputTokens": 0, "cacheCreationInputTokens": 0',
                 '"cacheReadInputTokens": CR, "cacheCreationInputTokens": CW')


@pytest.mark.parametrize("case, control, candidate, decision", [
    # the control reads a warm cache, the candidate writes it: metered, the candidate costs more; at the plain input
    # rate it reads 21,000 input tokens to the control's 51,000 and is cheaper
    ("warm control", (50_000, 0), (0, 20_000), "chosen"),
    # the converse: metered, the candidate's cache reads make it cheaper; cache-neutral, it costs more
    ("warm candidate", (0, 20_000), (50_000, 0), "kept"),
])
def test_tune_compares_cache_neutral_costs(tmp_path, case, control, candidate, decision):
    from orchestrator.cli.commands.tune import decide

    low = {"provider": "providers.claude", "model": PARENT_MODEL, "effort": "low"}
    kit = build(tmp_path / "k")
    _cached(kit, control, candidate)
    assert kit.run("--snapshots", str(tmp_path / "snaps")).returncode == 0
    (run_id,) = kit.run_ids()
    result = _tune(kit, run_id, tmp_path, [low], "--confirm", "0")
    rows = _forks(_log(tmp_path), SITE.format("docs"))
    assert decide(_log(tmp_path), SITE.format("docs"), 1)[0] == decision, result.stdout
    assert [(row["setting"], row["cache_read"], row["cache_write"]) for row in rows] == [
        ("control", *control), (low, *candidate)]
