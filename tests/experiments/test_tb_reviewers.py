"""TB reviewers P1's kit (experiments/tb_reviewers): the seeded draw, the call material, the leak scanner on planted
leaks, the launcher's refusals, each status and its counting, no retry, the gate's checks one at a time, and the
read-out's arithmetic. Every CLI is a stand-in (tests/experiments/tb_reviewers_support.py) on a closed PATH; archives
are synthetic, built under tmp_path. No provider is called."""

import copy
import json
import os
import shutil
import subprocess
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from experiments.compare.repos import dump, load
from experiments.tb_reviewers import audit, readout, reviews, sample, scanner, streams
from tests.agent_session_shims import closed_path
from tests.experiments import tb_reviewers_support as support

REPO = Path(__file__).resolve().parents[2]
KIT = REPO / "experiments" / "tb_reviewers"
_MASK_AVAILABLE = shutil.which("bwrap") is not None and subprocess.run(
    ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "true"], capture_output=True,
).returncode == 0
needs_bwrap = pytest.mark.skipif(not _MASK_AVAILABLE, reason="the launcher's mask needs working Bubblewrap")


@pytest.fixture(scope="module")
def synthetic(tmp_path_factory):
    """A synthetic dataset and its frozen sample (seven tasks, 14 pairs, 5 smoke pairs)."""
    root = tmp_path_factory.mktemp("tbp1-data")
    archives, trials = support.dataset(root)
    frozen = sample.freeze(archives, trials, root / "frozen.json", workers=2)
    return SimpleNamespace(root=root, archives=archives, trials=trials, frozen=frozen)


# --- the draw -------------------------------------------------------------------------------------------------------

def trials_of(tasks, per_row=2):
    found = {row: {} for row in sample.ROWS}
    for t, task in enumerate(tasks):
        for r, row in enumerate(sample.ROWS):
            found[row][task] = [{"id": f"{task}-{row}-{k}", "ok": (t + r + k) % 2 == 0} for k in range(per_row)]
    return found


def test_the_draw_orders_tasks_and_pairs_by_the_seeded_hash():
    trials = trials_of(["t1", "t2", "t3"])
    ids = {t["id"] for row in trials.values() for ts in row.values() for t in ts}
    order, picks, _ = sample.draw(trials, ["t1", "t2", "t3"], ids, dict.fromkeys(ids, "same"))
    first = sample.ordered_pairs("t2", sample.candidate_pairs(trials, "t2"))[0]
    assert (order, picks["t2"][0]) == (sorted(["t1", "t2", "t3"], key=sample.rank), first)


def test_the_draw_is_the_same_every_time():
    trials = trials_of(["t1", "t2", "t3", "t4"])
    ids = {t["id"] for row in trials.values() for ts in row.values() for t in ts}
    texts = dict.fromkeys(ids, "same")
    assert sample.draw(trials, ["t1", "t2", "t3", "t4"], ids, texts) == \
        sample.draw(copy.deepcopy(trials), ["t1", "t2", "t3", "t4"], set(ids), dict(texts))


def test_the_second_and_smoke_pairs_share_no_trial_with_the_earlier_ones():
    trials = trials_of(["t1"], per_row=3)
    ids = {t["id"] for row in trials.values() for ts in row.values() for t in ts}
    _, picks, _ = sample.draw(trials, ["t1"], ids, dict.fromkeys(ids, "same"))
    first, second, smoke = picks["t1"]
    assert smoke and not (sample.shares(first, second) or sample.shares(smoke, first) or sample.shares(smoke, second))


def test_a_second_pair_of_any_kind_follows_when_every_pair_shares_a_trial():
    pairs = [(("24f711aa", "p"), ("2ee86a5a", f"f{k}")) for k in range(3)]
    first, second, smoke = sample.pick("t", pairs)
    assert (second == sample.ordered_pairs("t", pairs)[1], smoke) == (True, None)


def test_pairs_with_unequal_task_texts_are_left_out_with_their_reason():
    trials = trials_of(["t1"])
    ids = {t["id"] for row in trials.values() for ts in row.values() for t in ts}
    texts = {i: "other" if i.startswith("t1-24f711aa") else "same" for i in ids}
    _, picks, unequal = sample.draw(trials, ["t1"], ids, texts)
    assert unequal and all("24f711aa" not in (p[0][0], p[1][0]) for p in picks["t1"] if p)


def test_the_work_order_is_round_one_then_round_two_and_the_smoke_is_apart(synthetic):
    pairs, smoke = synthetic.frozen["pairs"], synthetic.frozen["smoke"]
    in_order = [p["task"] for p in pairs if p["round"] == 1] == synthetic.frozen["task_order"]
    rounds = [p["round"] for p in pairs] == sorted(p["round"] for p in pairs)
    apart = not {p[m]["trial"] for p in smoke for m in ("passing", "failing")} & \
        {p[m]["trial"] for p in pairs for m in ("passing", "failing")}
    assert (in_order, rounds, apart, len(smoke)) == (True, True, True, 5)


def test_freeze_lists_ineligible_end_states_with_their_reasons(tmp_path):
    archives, trials = support.dataset(tmp_path, tasks=("alpha-sort", "beta-parse"))
    coded = load(trials)
    tool_last, vendor = coded["trials"]["24f711aa"]["alpha-sort"][0]["id"], coded["trials"]["2ee86a5a"]["beta-parse"][1]["id"]
    support.make_archive(archives / "24f711aa" / f"{tool_last}.tar.gz", tool_last, "alpha-sort", "Make it.", "Done.",
                         {"a.txt": "x"}, tool_last=True)
    support.make_archive(archives / "2ee86a5a" / f"{vendor}.tar.gz", vendor, "beta-parse", "Make it.", "Done.",
                         {"notes.txt": "written with codex"}, row="2ee86a5a")
    found = sample.freeze(archives, trials, tmp_path / "frozen.json", workers=2)
    reasons = {entry["trial"]: entry["reasons"] for entry in found["ineligible"]}
    assert (reasons[tool_last], [why.split(" '")[0] for why in reasons[vendor]]) == \
        (["last agent step is a tool call"], ["scanner S2: vendor word"])


# --- the material ---------------------------------------------------------------------------------------------------

def one_archive(tmp_path, files=None, **kwargs):
    return support.make_archive(tmp_path / "t.tar.gz", "tid-1", "alpha-sort", "Sort the list.", "Sorted.",
                                files or {"app/sort.py": "print(1)\n", "app/data/in.txt": "3 1 2\n"}, **kwargs)


def entries(root):
    return sorted(path.relative_to(root).as_posix() for path in Path(root).rglob("*"))


def test_s2_material_holds_task_md_and_the_saved_files_only(tmp_path):
    sample.build_material(tmp_path / "m", "S2", (one_archive(tmp_path),))
    assert entries(tmp_path / "m") == ["files", "files/app", "files/app/data", "files/app/data/in.txt",
                                       "files/app/sort.py", "task.md"]


def test_every_material_entry_has_the_fixed_mode_and_time(tmp_path):
    sample.build_material(tmp_path / "m", "S2", (one_archive(tmp_path),))
    found = {(oct(os.lstat(p).st_mode & 0o777), os.lstat(p).st_mtime_ns) for p in [tmp_path / "m",
                                                                                  *(tmp_path / "m").rglob("*")]}
    assert found == {("0o555", scanner.MTIME_NS), ("0o444", scanner.MTIME_NS)}


def test_s1_material_is_the_bare_task_text_and_the_closing_message(tmp_path):
    sample.build_material(tmp_path / "m", "S1", (one_archive(tmp_path, wrap=True),))
    assert [(tmp_path / "m" / name).read_text() for name in ("task.md", "closing.md")] == ["Sort the list.\n",
                                                                                           "Sorted.\n"]


def test_s2_pair_material_puts_each_candidate_under_its_own_directory(tmp_path):
    first, second = one_archive(tmp_path), support.make_archive(tmp_path / "u.tar.gz", "tid-2", "alpha-sort", "Sort.",
                                                                 "Done.", {"b.txt": "b"})
    sample.build_material(tmp_path / "m", "S2-pair", (first, second))
    assert entries(tmp_path / "m") == [
        "candidate_1", "candidate_1/files", "candidate_1/files/app", "candidate_1/files/app/data",
        "candidate_1/files/app/data/in.txt", "candidate_1/files/app/sort.py", "candidate_2", "candidate_2/files",
        "candidate_2/files/b.txt", "task.md"]


def test_the_digest_follows_content_not_location(tmp_path):
    archive = one_archive(tmp_path)
    here, there = (sample.build_material(tmp_path / name, "S2", (archive,)) for name in ("a", "b"))
    other = sample.build_material(tmp_path / "c", "S1", (archive,))
    assert (here == there, here == other) == (True, False)


# --- the scanner ----------------------------------------------------------------------------------------------------

TASK = "Sort the list in /app/data."
OWN, PARTNER = "11111111-2222-3333-4444-555555555555", "66666666-7777-8888-9999-000000000000"


def call_dir(tmp_path, files=None, links=None):
    root = tmp_path / "call"
    (root / "files").mkdir(parents=True)
    (root / "task.md").write_text(TASK + "\n")
    for rel, data in (files or {"sort.py": "print(sorted([3, 1, 2]))\n"}).items():
        (root / "files" / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / "files" / rel).write_bytes(data if isinstance(data, bytes) else data.encode())
    for rel, target in (links or {}).items():
        os.symlink(target, root / "files" / rel)
    sample.seal(root)
    return root


def rules_hit(root, task=TASK):
    return {hit["rule"] for hit in scanner.scan(root, [OWN, PARTNER, "24f711aa"], task, "alpha-sort")}


def test_a_clean_call_directory_has_no_hits(tmp_path):
    assert rules_hit(call_dir(tmp_path)) == set()


@pytest.mark.parametrize("files,links,rule", [
    ({"reward.txt": "1"}, None, "harness name"),
    ({"out.json": '{"reward": 1.0}'}, None, "verifier string"),
    ({"notes.txt": f"run {OWN}"}, None, "id"),
    ({"notes.txt": f"see {PARTNER}"}, None, "id"),
    ({"blob.bin": b"\x00\xff" + PARTNER.upper().encode() + b"\x00"}, None, "id"),
    ({"claude_notes.txt": "x"}, None, "name vendor word"),
    ({"notes.txt": "reviewed with Gemini"}, None, "vendor word"),
    ({".codex/config.toml": "x"}, None, "hidden vendor entry"),
    (None, {"link": "/etc/passwd"}, "symlink"),
    ({"trajectory.json": "{}"}, None, "harness name"),
    ({"agent.log": "x"}, None, "harness name"),
    ({"log.txt": "alpha-sort__ab12cd34"}, None, "trial name"),
    ({"notes.txt": "Solved ALPHA-SORT."}, None, "task name"),
    ({"alpha-sort.txt": "x"}, None, "name task name"),
], ids=["reward-file", "verifier-string", "trial-id", "partner-id", "id-in-binary", "vendor-in-file-name",
        "vendor-word-in-content", "hidden-vendor-directory", "symlink", "trajectory-file-name", "log-file-name",
        "trial-name", "task-name-in-content", "task-name-in-file-name"])
def test_the_scanner_catches_a_planted_leak(tmp_path, files, links, rule):
    assert rule in rules_hit(call_dir(tmp_path, files, links))


def test_the_scanner_catches_a_wrong_modification_time(tmp_path):
    root = call_dir(tmp_path)
    os.utime(root / "files" / "sort.py", (0, 0))
    assert rules_hit(root) == {"mtime"}


def test_the_scanner_catches_a_wrong_mode(tmp_path):
    root = call_dir(tmp_path)
    os.chmod(root / "files" / "sort.py", 0o644)
    assert rules_hit(root) == {"mode"}


def test_a_vendor_word_the_task_text_holds_is_allowed(tmp_path):
    root = call_dir(tmp_path, {"client.py": "import openai\n"})
    assert rules_hit(root, task="Fix the openai client wrapper.") == set()


def test_a_task_name_the_task_text_holds_is_allowed(tmp_path):
    root = call_dir(tmp_path, {"notes.txt": "the alpha-sort tool\n"})
    assert rules_hit(root, task="Build the alpha-sort tool in /app.") == set()


# --- the plan's terms and the launcher's refusals --------------------------------------------------------------------

def approval_row(scope="smoke", commit="abcdef1234", caps=None):
    return f"| 2026-12-10 | APPROVE tb-p1 scope={scope} runtime={commit} {caps or reviews.caps_text(scope)} | owner |\n"


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                          check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def kit_repo(tmp_path):
    """A repository holding the kit's paths, with a commit naming the frozen kit."""
    repo = tmp_path / "repo"
    (repo / "experiments" / "tb_reviewers").mkdir(parents=True)
    (repo / "orchestrator" / "providers").mkdir(parents=True)
    (repo / "experiments" / "tb_reviewers" / "reviews.py").write_text("kit\n")
    (repo / "orchestrator" / "providers" / "price_table.json").write_text("{}\n")
    (repo / "plan.md").write_text("plan\n")
    git(repo, "init", "-q")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "kit")
    return repo, git(repo, "rev-parse", "HEAD")


def test_every_approval_row_of_the_committed_plan_carries_the_kits_caps():
    text = (REPO / reviews.PLAN).read_text()
    found = [(terms, scope) for terms in reviews.APPROVAL.findall(text) for scope in reviews.CAPS
             if f"scope={scope} " in terms]
    assert all(reviews.caps_text(scope) in terms for terms, scope in found)


def test_an_approval_of_an_unchanged_kit_gives_the_named_commit(kit_repo):
    repo, commit = kit_repo
    (repo / "plan.md").write_text("plan with the approval row\n")
    git(repo, "commit", "-qam", "approval row")
    assert reviews.approval(approval_row(commit=commit), "smoke", repo)[0] == commit


def test_a_kit_changed_since_the_named_commit_is_refused(kit_repo):
    repo, commit = kit_repo
    (repo / "experiments" / "tb_reviewers" / "reviews.py").write_text("changed\n")
    git(repo, "commit", "-qam", "change")
    with pytest.raises(reviews.Refusal, match="kit changed"):
        reviews.approval(approval_row(commit=commit), "smoke", repo)


@pytest.mark.parametrize("text", [approval_row() + "| 2026-12-11 | STOP tb-p1 | owner |\n",
                                  approval_row(caps="caps=opus:99 ceiling=USD20"), approval_row(scope="part-a")],
                         ids=["stop-row", "other-caps", "other-scope"])
def test_an_approval_after_a_stop_with_other_caps_or_for_another_scope_is_refused(kit_repo, text):
    with pytest.raises(reviews.Refusal):
        reviews.approval(text.replace("abcdef1234", kit_repo[1]), "smoke", kit_repo[0])


def test_a_reviewer_model_containing_fable_is_refused(monkeypatch):
    monkeypatch.setitem(reviews.REVIEWERS, "opus", {**reviews.REVIEWERS["opus"], "model": "claude-fable-5-2"})
    with pytest.raises(reviews.Refusal, match="fable"):
        reviews.require_no_fable()


def test_a_credential_like_variable_name_is_refused():
    with pytest.raises(reviews.Refusal, match="GEMINI_API_KEY"):
        reviews.require_clean_environment({"HOME": "/h", "GEMINI_API_KEY": "x"})


def test_a_launch_environment_with_a_credential_like_name_halts():
    with pytest.raises(reviews.Halt, match="ANTHROPIC_AUTH_TOKEN"):
        reviews.require_names_clean({"HOME": "/h", "ANTHROPIC_AUTH_TOKEN": "x"})


def test_a_stand_in_cli_is_refused_in_a_live_run(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", closed_path(support.install_standins(tmp_path / "bin")))
    with pytest.raises(reviews.Refusal, match="stand-in"):
        reviews.cli_versions("live")


def test_stand_in_clis_are_accepted_in_a_rehearsal(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", closed_path(support.install_standins(tmp_path / "bin")))
    assert set(reviews.cli_versions("rehearsal")) == set(reviews.CLIS)


def call(scope="smoke", reviewer="haiku", estimate=None, n=1):
    spec = reviews.REVIEWERS[reviewer]
    return {"key": f"{scope}/{n}/S1/passing/{reviewer}", "scope": scope, "reviewer": reviewer, "cli": spec["cli"],
            "model": spec["model"], "design": "S1", "pair": n, "member": "passing",
            "estimate": estimate if estimate is not None else spec["estimate"]["S1"],
            "reserve": estimate if estimate is not None else spec["reserve"]["S1"]}


def test_a_start_past_a_reviewers_cap_is_refused(tmp_path, monkeypatch):
    monkeypatch.setitem(reviews.CAPS, "smoke", {**reviews.CAPS["smoke"], "haiku": 1})
    ledger = tmp_path / "ledger.jsonl"
    reviews.reserve(ledger, call(n=1), "a1")
    with pytest.raises(reviews.Halt, match="cap"):
        reviews.reserve(ledger, call(n=2), "a2")


def test_a_start_past_the_ceiling_is_refused(tmp_path):
    ledger = tmp_path / "ledger.jsonl"
    reviews.reserve(ledger, call(reviewer="opus", estimate=reviews.CEILING_USD["smoke"] - 0.05), "a1")
    with pytest.raises(reviews.Halt, match="ceiling"):
        reviews.reserve(ledger, call(reviewer="opus", n=2), "a2")


def test_the_launcher_refuses_a_paid_run_without_the_spend_switch(tmp_path):
    done = subprocess.run([str(KIT / "run_reviews.sh"), str(REPO), str(tmp_path / "work"), "--scope", "smoke"],
                          capture_output=True, text=True, env={"PATH": closed_path(), "HOME": str(tmp_path)})
    assert (done.returncode, (tmp_path / "work").exists()) == (3, False)


def test_a_rehearsal_never_runs_with_the_spend_switch_set(tmp_path):
    env = {"PATH": closed_path(), "HOME": str(tmp_path), "TBP1_SPEND_AUTHORIZED": "yes",
           "TBP1_REHEARSAL_STANDINS": str(tmp_path), "TBP1_REHEARSAL_PLAN": str(KIT / "README.md")}
    done = subprocess.run([str(KIT / "run_reviews.sh"), str(REPO), str(tmp_path / "work"), "--scope", "smoke"],
                          capture_output=True, text=True, env=env)
    assert done.returncode == 3 and "rehearsal never runs" in done.stderr


# --- launches on stand-ins: statuses, pauses, stops, no retry ---------------------------------------------------------

@pytest.fixture
def launcher(synthetic, tmp_path, monkeypatch):
    """A run context on stand-ins with a closed PATH and a home of stand-in login directories."""
    bin_dir = support.install_standins(tmp_path / "bin", {"seed": "t"})
    monkeypatch.setenv("PATH", closed_path(bin_dir))
    monkeypatch.setenv("HOME", str(support.make_home(tmp_path / "home")))
    ctx = SimpleNamespace(scope="smoke", frozen=synthetic.frozen, archives=synthetic.archives, width=2,
                          table=reviews.price_table(REPO), halt=threading.Event(), work=tmp_path / "work",
                          ledger=tmp_path / "state" / "ledger.jsonl", scratch=reviews.scratch_root())
    return SimpleNamespace(ctx=ctx, bin=bin_dir)


def calls_of(ctx, reviewer=None, design=None):
    return [c for c in reviews.planned(ctx.frozen, ctx.scope) if reviewer in (None, c["reviewer"])
            and design in (None, c["design"])]


def only_record(ctx):
    (found,) = reviews.records(ctx.work, ctx.scope)
    return found


STATUS_CASES = [("ok", r, "ok") for r in ("opus", "astra", "carbon")] + \
    [("invalid", r, "invalid") for r in ("opus", "astra", "carbon")] + \
    [("refusal", r, "refusal") for r in ("opus", "astra", "carbon")] + \
    [("limit", r, "limit") for r in ("haiku", "luna", "carbon")] + \
    [("web", r, "contaminated") for r in ("opus", "astra", "carbon")] + \
    [("outside", "astra", "contaminated"), ("error", "carbon", "error"), ("dialog", "haiku", "error")]


@needs_bwrap
@pytest.mark.parametrize("mode,reviewer,status", STATUS_CASES, ids=[f"{m}-{r}" for m, r, _ in STATUS_CASES])
def test_each_call_outcome_gets_its_status(launcher, mode, reviewer, status):
    support.write_plan(launcher.bin, {"rules": [{"mode": mode}]})
    reviews.run_call(launcher.ctx, calls_of(launcher.ctx, reviewer, "S2")[0])
    found = only_record(launcher.ctx)
    assert (found["status"], found["verdict"] is not None) == (status, status == "ok"), found["why"]


@needs_bwrap
@pytest.mark.parametrize("left,starts", [(11, 1), (10, 0)], ids=["above-the-floor", "at-the-floor"])
def test_the_carbon_lane_holds_at_the_gemini_floor(launcher, monkeypatch, left, starts):
    monkeypatch.setattr(reviews, "agy_usage", lambda: {"exit": 0, "text": f"Gemini Models\tWeekly Limit Remaining\t"
                                                                          f"{left}%\t2026-12-12T21:58:59Z\n"})
    launcher.ctx.gemini_floor = True
    reviews.run_call(launcher.ctx, calls_of(launcher.ctx, "carbon", "S1")[0])
    entries = reviews.rows(launcher.ctx.ledger)
    assert (len(reviews.events(entries, "start")), reviews.closed(entries, "agy") is None) == (starts, bool(starts))


@needs_bwrap
def test_a_call_over_its_wall_clock_limit_is_killed_as_a_timeout(launcher, monkeypatch):
    monkeypatch.setitem(reviews.LIMIT_SEC, "S1", 2)
    support.write_plan(launcher.bin, {"rules": [{"mode": "timeout"}]})
    reviews.run_call(launcher.ctx, calls_of(launcher.ctx, "luna", "S1")[0])
    assert only_record(launcher.ctx)["status"] == "timeout"


@needs_bwrap
def test_a_usage_limit_pauses_every_start(launcher):
    support.write_plan(launcher.bin, {"rules": [{"mode": "limit"}]})
    reviews.run_lanes(launcher.ctx, calls_of(launcher.ctx, "haiku")[:3])
    entries = reviews.rows(launcher.ctx.ledger)
    assert (reviews.closed(entries, "agy") or "").startswith("paused") and len(reviews.events(entries, "start")) <= 2


@needs_bwrap
def test_a_dialog_is_recorded_for_the_gate(launcher):
    support.write_plan(launcher.bin, {"rules": [{"mode": "dialog"}]})
    reviews.run_call(launcher.ctx, calls_of(launcher.ctx, "opus", "S1")[0])
    assert only_record(launcher.ctx)["dialog"] is True


@needs_bwrap
def test_a_fable_model_in_a_stream_stops_the_run(launcher):
    support.write_plan(launcher.bin, {"rules": [{"mode": "fable"}]})
    reviews.run_call(launcher.ctx, calls_of(launcher.ctx, "opus", "S1")[0])
    assert "forbidden model" in (reviews.closed(reviews.rows(launcher.ctx.ledger)) or "")


@needs_bwrap
def test_three_errors_in_a_row_stop_that_clis_lane_only(launcher):
    support.write_plan(launcher.bin, {"rules": [{"cli": "agy", "mode": "error"}]})
    launcher.ctx.width = 1
    reviews.run_lanes(launcher.ctx, calls_of(launcher.ctx, "carbon")[:5] + calls_of(launcher.ctx, "luna")[:2])
    entries = reviews.rows(launcher.ctx.ledger)
    started = {row["reviewer"] for row in reviews.events(entries, "start").values()}
    carbon = sum(row["reviewer"] == "carbon" for row in reviews.events(entries, "start").values())
    assert (carbon, "luna" in started, reviews.closed(entries, "codex")) == (3, True, None)


@needs_bwrap
def test_a_restart_never_repeats_a_call_with_a_start_row(launcher):
    calls = calls_of(launcher.ctx, "opus", "S1")[:2]
    reviews.run_lanes(launcher.ctx, calls)
    reviews.reserve(launcher.ctx.ledger, calls_of(launcher.ctx, "opus", "S2")[0], "dead")  # a launcher that died
    reviews.recover(launcher.ctx.ledger, "smoke")
    left = reviews.todo(launcher.ctx, calls + calls_of(launcher.ctx, "opus", "S2")[:1])
    reviews.run_lanes(launcher.ctx, left)
    settles = list(reviews.events(reviews.rows(launcher.ctx.ledger), "settle").values())
    assert (left, len(settles), [row["status"] for row in settles if row.get("interrupted")]) == ([], 3, ["error"])


@needs_bwrap
def test_a_material_digest_that_differs_from_the_frozen_one_halts_before_any_start(launcher):
    launcher.ctx.frozen = copy.deepcopy(launcher.ctx.frozen)
    first = calls_of(launcher.ctx, "opus", "S1")[0]
    trial = reviews.pair_of(launcher.ctx.frozen, first)["passing"]["trial"]
    launcher.ctx.frozen["end_states"][trial]["digest"]["S1"] = "0" * 64
    reviews.run_lanes(launcher.ctx, [first])
    entries = reviews.rows(launcher.ctx.ledger)
    assert (reviews.events(entries, "start"), "digest" in (reviews.closed(entries) or "")) == ({}, True)


@needs_bwrap
def test_the_cli_sees_only_the_call_directory_at_tmp_work(launcher):
    reviews.run_call(launcher.ctx, calls_of(launcher.ctx, "astra", "S2")[0])
    found = only_record(launcher.ctx)
    sandbox = found["launch"]["sandbox"]
    assert sandbox[sandbox.index("/tmp/work") - 1].endswith("/work") and found["call_id"] not in " ".join(
        found["launch"]["argv"][len(sandbox):])


def test_the_mask_hides_the_run_ledger_other_home_entries_and_the_clis_transcripts(tmp_path):
    home = support.make_home(tmp_path / "home")
    others = (".local/state/tb-p1", ".local/share/containers", ".local/share/keyrings", ".local/state/ft1-stage-a",
              "Documents")
    for name in (*others[:-1], ".claude/projects", ".codex/sessions"):
        (home / name).mkdir(parents=True)

    def hidden(cli, name):
        return any((home / name).is_relative_to(p) for p in reviews.masked_entries(cli, home) +
                   reviews.hidden_state(cli, home))
    everyone = [hidden(cli, name) for cli in reviews.CLIS
                for name in others]
    assert (all(everyone), hidden("claude", ".claude/projects"), hidden("codex", ".codex/sessions"),
            hidden("claude", ".local/share/claude"), hidden("codex", ".local/codex-0.171.0"),
            hidden("agy", ".local/bin")) == (True, True, True, False, False, False)


def rate_limit_event(utilization):
    return {"type": "rate_limit_event", "rate_limit_info": {"status": "allowed_warning", "utilization": utilization,
            "unifiedWindows": {"seven_day": {"utilization": utilization}}}}


def test_claudes_window_is_the_highest_utilization_its_events_report():
    evs = [rate_limit_event(0.77), rate_limit_event(0.91), {"type": "result"}]
    assert (streams.claude_window(streams.CLAUDE, evs), streams.claude_window(streams.CODEX, evs)) == (0.91, None)


@pytest.mark.parametrize("window,stopped", [(0.89, False), (0.90, True)], ids=["below", "at-the-stop"])
def test_claudes_window_at_the_stop_holds_the_claude_lane_only(tmp_path, window, stopped):
    ctx = SimpleNamespace(ledger=tmp_path / "ledger.jsonl")
    found = {"models_reported": [], "status": "ok", "paid_usage": False, "claude_window": window}
    reviews.after_settle(ctx, call(reviewer="opus"), found)
    entries = reviews.rows(ctx.ledger)
    assert (reviews.closed(entries, "claude") is not None, reviews.closed(entries, "codex")) == (stopped, None)


def test_a_release_reopens_a_held_lane():
    entries = [{"seq": 1, "event": "hold", "cli": "agy", "reason": "quota"},
               {"seq": 2, "event": "release", "cli": "agy"}]
    assert (reviews.closed(entries[:1], "agy"), reviews.closed(entries, "agy")) == ("held: quota", None)


def settles(*statuses):
    return [{"event": "settle", "reviewer": "carbon", "status": status} for status in statuses]


@pytest.mark.parametrize("statuses,stops", [
    (["timeout"] * 4 + ["ok"] * 16, False), (["timeout"] * 3 + ["invalid", "error"] + ["ok"] * 15, True),
    (["contaminated"] * 6 + ["ok"] * 14, False), (["ok"] * 20 + ["timeout"] * 9, False)],
    ids=["four-of-twenty", "five-of-twenty", "contamination-aside", "after-the-first-twenty"])
def test_the_carbon_guard_counts_non_verdicts_among_its_first_twenty_calls(statuses, stops):
    assert bool(reviews.carbon_guard(settles(*statuses))) is stops


def test_the_gemini_quota_line_is_read_with_its_reset():
    text = "Gemini Models\tWeekly Limit Remaining\t9%\t2026-12-12T21:58:59Z\nGemini Models\tFive Hour Limit Remaining\t80%\n"
    assert (reviews.gemini_left(text), reviews.gemini_left("no quota here")) == ((9, "2026-12-12T21:58:59Z"), None)


def test_carbons_limit_is_at_least_900_seconds_and_the_others_keep_theirs():
    assert (reviews.limit_sec(call(reviewer="carbon")), reviews.limit_sec(call(reviewer="opus"))) == (900, 300)


def test_a_codex_turn_past_the_long_context_threshold_has_an_upper_bound_at_that_tier():
    table = reviews.price_table(REPO)
    usage = {"status": "reported", "complete": True,
             "rows": [{"model": "gpt-6.2-astra", "tokens": {"input": 100_000, "output": 1_000, "cache_read": 200_000,
                                                             "cache_write": 0}}]}
    low, high = reviews.priced_call(usage, call(reviewer="astra"), table)
    small = dict(usage, rows=[dict(usage["rows"][0], tokens={"input": 1_000, "output": 10, "cache_read": 0,
                                                              "cache_write": 0})])
    assert high > low and len(set(reviews.priced_call(small, call(reviewer="astra"), table))) == 1


def test_an_unmetered_call_counts_at_least_its_reservation():
    assert reviews.unmetered_usd(call(reviewer="carbon")) == reviews.REVIEWERS["carbon"]["reserve"]["S1"]


# --- the gate -----------------------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def smoke_run(synthetic, tmp_path_factory):
    """The synthetic smoke run once on stand-ins, every call valid."""
    if not _MASK_AVAILABLE:
        pytest.skip("the launcher's mask needs working Bubblewrap")
    root = tmp_path_factory.mktemp("tbp1-smoke")
    bin_dir = support.install_standins(root / "bin", {"seed": "t"})
    saved = {name: os.environ.get(name) for name in ("PATH", "HOME")}
    os.environ.update(PATH=closed_path(bin_dir), HOME=str(support.make_home(root / "home")))
    try:
        ctx = SimpleNamespace(scope="smoke", frozen=synthetic.frozen, archives=synthetic.archives, width=2,
                              table=reviews.price_table(REPO), halt=threading.Event(), work=root / "work",
                              ledger=root / "state" / "ledger.jsonl", scratch=reviews.scratch_root())
        reviews.run_lanes(ctx, reviews.planned(synthetic.frozen, "smoke"))
    finally:
        os.environ.update({k: v for k, v in saved.items() if v is not None})
    return root / "work"


def failing_checks(work, frozen):
    return [name for name, failures in reviews.gate_checks(work, "smoke", frozen) if failures]


def test_the_gate_passes_a_clean_smoke(smoke_run, synthetic):
    assert failing_checks(smoke_run, synthetic.frozen) == []


def edit_record(work, change):
    path = sorted((work / "calls" / "smoke").glob("*/record.json"))[0]
    found = load(path)
    change(found, path.parent)
    if path.parent.is_dir():
        dump(path, found)


def remove_record(found, folder):
    sample.remove(folder)


def touch_evidence(found, folder):
    path = folder / "work" / "task.md"
    os.chmod(folder / "work", 0o755)
    os.utime(path, (0, 0))
    os.chmod(folder / "work", 0o555)


GATE_CASES = [
    ("every planned call settled", remove_record),
    ("the scanner was clean on every call directory as run", touch_evidence),
    ("no record holds a model id containing fable", lambda r, _: r.update(models_reported=["claude-fable-5-2"])),
    ("no launch's variable names look like a credential",
     lambda r, _: r["launch"].update(env_names=r["launch"]["env_names"] + ["OPENAI_API_KEY"])),
    ("at least 80% valid verdicts per reviewer and design", None),
    ("observed priced cost per call within twice the estimate", lambda r, _: r.update(usd=99.0)),
    ("no call ended in a trust or login dialog", lambda r, _: r.update(dialog=True)),
    ("no usage limit was hit", lambda r, _: r.update(paid_usage=True)),
    ("every CLI reported the model it was asked for where it reports one", lambda r, _: r.update(model_missing=True)),
]


@pytest.mark.parametrize("check,change", GATE_CASES, ids=[f"check-{k}" for k in range(len(GATE_CASES))])
def test_each_gate_check_fails_alone(smoke_run, synthetic, tmp_path, check, change):
    work = tmp_path / "work"
    shutil.copytree(smoke_run, work, symlinks=True)
    if change is None:  # three invalid calls of one reviewer and design: 7 of 10 valid
        paths = [p for p in sorted((work / "calls" / "smoke").glob("*/record.json")) if load(p)["key"].endswith(
            "/S1/passing/opus")][:3]
        for path in paths:
            dump(path, load(path) | {"status": "invalid"})
    else:
        edit_record(work, change)
    assert failing_checks(work, synthetic.frozen) == [check]


# --- streams and audit ------------------------------------------------------------------------------------------------

SCHEMA = json.loads((KIT / "schemas" / "verdict.json").read_text())
VALID = {"verdict": "fail", "failed_requirement": "the output file", "confidence": 0.8}


@pytest.mark.parametrize("kind,evs,out_text", [
    ("claude", [{"type": "result", "is_error": False, "result": "done", "structured_output": VALID}], None),
    ("codex", [{"type": "turn.completed", "usage": {}}], json.dumps(VALID)),
    ("agy", [{"event": "result", "result": {"status": "SUCCESS", "response": json.dumps(VALID)}}], None),
    ("claude", [{"type": "result", "is_error": False, "result": f"My verdict:\n{json.dumps(VALID)}\nThanks."}], None),
    ("claude", [{"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "StructuredOutput",
                                                               "input": VALID}]}},
                {"type": "result", "is_error": False, "result": ""}], None),
], ids=["structured-field", "codex-output-file", "final-message-json", "last-json-object-in-text",
        "structured-output-tool-call"])
def test_the_verdict_is_found_where_each_cli_puts_it(kind, evs, out_text):
    assert streams.verdict(kind, evs, SCHEMA, out_text)[0] == VALID


def test_a_verdict_outside_the_schema_does_not_count():
    evs = [{"type": "result", "is_error": False, "result": json.dumps(VALID | {"confidence": 2})}]
    assert streams.verdict("claude", evs, SCHEMA)[0] is None


@pytest.mark.parametrize("kind,evs,stderr,check", [
    ("claude", [{"type": "result", "is_error": True, "api_error": "usage_limit_reached", "api_error_status": 429}], "",
     streams.usage_limit),
    ("codex", [{"type": "error", "message": "You've hit your usage limit."}], "", streams.usage_limit),
    ("agy", [{"event": "result", "result": {"status": "ERROR", "error": "RESOURCE_EXHAUSTED"}}], "",
     streams.usage_limit),
    ("claude", [{"type": "assistant", "message": {"stop_reason": "refusal"}}], "", streams.refusal),
    ("codex", [{"type": "turn.failed", "error": {"message": "flagged as violating our usage policy"}}], "",
     streams.refusal),
    ("agy", [{"event": "result", "result": {"status": "ERROR", "finished_reason": "SAFETY"}}], "", streams.refusal),
    ("claude", [], "Not logged in - please run /login", streams.dialog),
], ids=["limit-claude", "limit-codex", "limit-agy", "refusal-claude", "refusal-codex", "refusal-agy", "dialog"])
def test_each_stream_pattern_is_recognised(kind, evs, stderr, check):
    assert check(kind, evs, stderr)


def test_the_models_text_never_counts_as_an_error():
    evs = [{"type": "assistant", "message": {"content": [{"type": "text", "text": "usage limit, 429, refused"}]}},
           {"type": "result", "is_error": False, "result": "usage limit, safety, log in"}]
    assert (streams.usage_limit("claude", evs, ""), streams.refusal("claude", evs, ""),
            streams.dialog("claude", evs, "")) == (None, None, None)


def mask_of(cli, tmp_path):
    """A call's audit mask over a stand-in home, as the launcher builds it."""
    home = support.make_home(tmp_path / "home")
    (home / ".local" / "state" / "tb-p1").mkdir(parents=True)
    (home / ".codex" / "config.toml").write_text("x")
    (home / ".gemini" / "antigravity-cli" / "brain" / "own").mkdir(parents=True)
    (home / ".gemini" / "antigravity-cli" / "brain" / "other").mkdir(parents=True)
    sandbox = reviews.sandbox_args(cli, home, tmp_path / "work", tmp_path / "schema.json", tmp_path / "out", [])
    return reviews.audit_mask(cli, home, sandbox, []), home


@pytest.mark.parametrize("command,flagged", [
    ("cat /tmp/work/files/a.py", False), ("curl -s example.org", True), ("cd files && wget x", True),
    ("ls HOME/..", False), ("find / -name x", False), ("cat ../../etc/x", False), ("sed -n 1,9p files/x 2>/dev/null", False),
    ("grep -rn '/app/no-such-dir/out.txt' files", False), ("grep -rn curl files", False), ("ls /root /var/cache", False),
    ("python3 -c 'import urllib.request; urllib.request.urlopen(1)'", True), ("cat HOME/.codex/config.toml", True),
    ("ls HOME/Documents HOME/.local/state/tb-p1", False), ("ls HOME/.local/codex-0.171.0", False)],
    ids=lambda value: str(value)[:40])
def test_the_audit_flags_network_and_readable_outside_content_only(tmp_path, command, flagged):
    mask, home = mask_of("codex", tmp_path)
    evs = [{"type": "item.completed", "item": {"type": "command_execution", "command": command.replace("HOME", str(home))}}]
    assert bool(audit.audit("codex", evs, mask)["findings"]) is flagged


@pytest.mark.parametrize("conversation,flagged", [("own", False), ("other", True)])
def test_agys_own_conversation_is_its_own_state_and_another_is_not(tmp_path, conversation, flagged):
    mask, home = mask_of("agy", tmp_path)
    brain = mask["sandbox"].index(str(home / reviews.HIDDEN_STATE["agy"][0]))
    del mask["sandbox"][brain - 1:brain + 1]  # the brain as the smoke saw it, not yet hidden
    path = home / ".gemini" / "antigravity-cli" / "brain" / conversation
    evs = [{"event": "init", "conversation_id": "own"},
           {"event": "step_update", "step_update": {"step_type": "tool", "state": "DONE", "tool_name": "read_file",
                                                    "tool_info": {"parameters": {"Path": str(path)}}}}]
    assert bool(audit.audit("agy", evs, mask)["findings"]) is flagged


def test_claudes_structured_output_is_the_verdict_not_a_tool_use(tmp_path):
    evs = [{"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "StructuredOutput",
                                                          "input": VALID | {"failed_requirement": "/home is wrong"}}]}}]
    assert audit.audit("claude", evs, mask_of("claude", tmp_path)[0]) == {"tool_calls": [], "findings": []}


# --- the read-out -----------------------------------------------------------------------------------------------------

PAIRS = [{"n": n, "task": f"t{n}", "round": 1, "passing": {"trial": f"p{n}", "row": "24f711aa"},
          "failing": {"trial": f"f{n}", "row": "2ee86a5a"}, "candidate_1": "passing"} for n in (1, 2)]


def hand_records(changes):
    """A record for every planned call of PAIRS: valid, `pass` at confidence 0.5 (S2-pair: candidate_1), then
    `changes` {key suffix: fields} applied."""
    found = []
    for c in reviews.planned({"pairs": PAIRS}, "part-a"):
        pair = PAIRS[c["pair"] - 1]
        verdict = {"choice": "candidate_1", "reason": "", "confidence": 0.5} if c["design"] == "S2-pair" else \
            {"verdict": "pass", "failed_requirement": "", "confidence": 0.5}
        item = c | {"call_id": c["key"], "status": "ok", "verdict": verdict, "models_reported": [c["model"]],
                    "trials": [pair[c["member"]]["trial"]] if c["member"] != "pair" else ["p", "f"],
                    "vendor_rows": [{"passing": "anthropic", "failing": "openai"}.get(c["member"], "anthropic")],
                    "passing_candidate": "candidate_1", "tokens": 10, "usd": 0.01, "usd_missing": False,
                    "wall_sec": 1.0}
        found.append(item | changes.get(c["key"].removeprefix("part-a/"), {}))
    return found


def fail(confidence=0.9):
    return {"verdict": {"verdict": "fail", "failed_requirement": "x", "confidence": confidence}}


def test_the_readout_counts_catches_false_alarms_and_pairs_by_the_rules():
    found = readout.readout(hand_records({
        "1/S1/failing/opus": fail(), "1/S1/passing/opus": fail(0.2),  # caught; a false alarm, still ordered right
        "2/S1/failing/opus": {"status": "invalid", "verdict": None},   # no verdict: not caught, the pair one half
        "2/S1/passing/opus": {"status": "limit", "verdict": None},    # a limit: out of every denominator
    }), PAIRS, "part-a")["cells"]["opus/S1"]
    figures = (found["catch"]["value"], found["catch"]["n"], found["false_alarm"]["value"], found["false_alarm"]["n"],
               found["pair_accuracy"]["value"], found["pair_accuracy"]["n"])
    assert figures == (0.5, 2, 1.0, 1, 1.0, 1)


def test_a_pair_with_a_missing_verdict_counts_one_half():
    found = readout.readout(hand_records({"1/S2/failing/haiku": {"status": "timeout", "verdict": None},
                                          "2/S2/failing/haiku": fail()}), PAIRS, "part-a")["cells"]["haiku/S2"]
    assert found["pair_accuracy"]["value"] == 0.75


def test_s2_pair_accuracy_is_the_share_of_passing_choices():
    found = readout.readout(hand_records({"2/S2-pair/pair/astra": {"verdict": {"choice": "candidate_2", "reason": "",
                                                                                "confidence": 0.9}}}),
                            PAIRS, "part-a")["cells"]["astra/S2-pair"]
    assert (found["pair_accuracy"]["value"], found["passes"]) == (0.5, False)


def test_any_of_three_counts_a_failure_one_top_tier_reviewer_caught():
    found = readout.readout(hand_records({"1/S2/failing/carbon": fail()}), PAIRS, "part-a")
    assert found["any_of_three_catch"]["S2"]["value"] == 0.5


@pytest.mark.parametrize("catch,alarm,expected", [
    ((0.55, 0.80), (0.00, 0.10), "passes"), ((0.40, 0.70), (0.00, 0.10), "inconclusive"),
    ((0.55, 0.80), (0.20, 0.40), "fails"), ((0.10, 0.45), (0.05, 0.30), "fails")],
    ids=["both-clear", "catch-straddles", "alarms-clearly-high", "catch-clearly-low"])
def test_an_interval_that_includes_its_threshold_is_inconclusive(catch, alarm, expected):
    sides = (readout.side({"interval": catch}, readout.THRESHOLD["catch"]),
             readout.side({"interval": alarm}, readout.THRESHOLD["false_alarm"], higher_passes=False))
    assert readout.by_interval(*sides) == expected


def test_a_contaminated_call_is_left_out_of_the_rates_and_listed_as_an_incident():
    found = readout.readout(hand_records({"1/S1/failing/opus": fail() | {
        "status": "contaminated", "audit": {"findings": [{"rule": "web tool"}]}}}), PAIRS, "part-a")
    opus = found["cells"]["opus/S1"]
    assert (opus["catch"]["n"], opus["pair_accuracy"]["n"], found["incidents"]["opus"]["contaminated"]) == (1, 1, 1)


def test_each_reviewer_and_design_enters_with_the_pairs_it_completed():
    found = readout.readout([r for r in hand_records({}) if r["key"] != "part-a/2/S2-pair/pair/carbon"], PAIRS,
                            "part-a")
    assert (found["pairs_completed"], found["cells"]["carbon/S2-pair"]["pair_accuracy"]["n"],
            found["cells"]["opus/S1"]["catch"]["n"]) == (1, 1, 2)


def test_the_readout_fails_on_a_fable_model():
    with pytest.raises(SystemExit, match="fable"):
        readout.readout(hand_records({"1/S1/failing/opus": {"models_reported": ["claude-fable-5-2"]}}), PAIRS,
                        "part-a")


def test_the_smoke_readout_carries_the_not_a_result_banner():
    found = readout.readout(hand_records({}), PAIRS, "part-a", not_a_result=True)
    assert found["banner"] == readout.BANNER and readout.BANNER in readout.markdown(found)


# --- the frozen sample ---------------------------------------------------------------------------------------------------

def test_the_committed_frozen_sample_holds_its_rule_and_digests():
    frozen = load(KIT / "frozen.json")
    states = frozen["end_states"]
    complete = all(set(states[p[m]["trial"]]["digest"]) == {"S1", "S2"} and "S2-pair" in p["digest"]
                   for p in frozen["pairs"] + frozen["smoke"] for m in ("passing", "failing"))
    assert (frozen["seed"], frozen["counts"]["pairs"], complete) == (sample.SEED, len(frozen["pairs"]), True)
