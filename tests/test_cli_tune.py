"""`orchestrator tune`: per provider site, the cheaper settings that keep the pipeline's own check passing, screened
on forks and confirmed as whole runs (design run_fork_and_tune, T1 to T9), on the stand-ins of
`tests/fork_tune_kit.py`. Tests read `tune.jsonl` and the report's line structure (its first word and its
figures), never its wording."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tests import fork_tune_kit
from tests.fork_tune_kit import PARENT_MODEL, SITE, build, tree_digest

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
    assert [row["site"] for row in _log(tmp_path) if row["tag"] == "inherited"] == [
        SITE.format("plan"), SITE.format("change"), SITE.format("docs")], result.stderr


def test_tune_chooses_per_site_the_cheapest_setting_that_passes(tmp_path):
    from orchestrator.cli.commands.tune import decide

    kit, run_id = _parent(tmp_path, flaws=P7_FLAWS)
    parent_calls, before = len(kit.calls()), (tree_digest(kit.ws), tree_digest(tmp_path / "snaps"))
    result = _tune(kit, run_id, tmp_path, [HAIKU, LUNA])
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
                   f"{row['run_equivalent_usd']:.4f}"}
    table = result.stdout.split("\nsite ", 1)[1].split("\nscreen ", 1)[0].splitlines()[1:]
    figures = [figure for line in table for figure in FIGURE.findall(line) if not figure.endswith("%")]
    assert figures and set(figures) <= logged, result.stdout
    screen = _lines(result, "screen")[0]
    assert FIGURE.findall(screen)[:3] == [str(len(rows)), str(sum(row["own_calls"] for row in rows)),
                                          f"{sum(row['own_cost_usd'] for row in rows):.4f}"], result.stdout
    whole = result.stdout.split("\nscreen ", 1)[1].splitlines()[1]
    assert FIGURE.findall(whole)[:3] == [str(len(rows)), str(sum(row["run_equivalent_calls"] for row in rows)),
                                         f"{sum(row['run_equivalent_usd'] for row in rows):.4f}"], result.stdout
