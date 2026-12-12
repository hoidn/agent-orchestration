"""End-to-end checks for the local shadow decision queue."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

from tests.agent_session_shims import closed_path


ROOT = Path(__file__).resolve().parents[2]
GUIDE = "docs/workflow_monitoring.md"
RULE = "specs/cli.md"
GUIDE_QUOTE = "The viewer is always read-only."
RULE_QUOTE = "The viewer can send a message with an explicit launch option."
UPDATED_GUIDE_QUOTE = "A shadow fixture uses this updated guide citation."
UPDATED_RULE_QUOTE = "A shadow fixture uses this updated CLI citation."


def _git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def _commit(repo: Path, message: str) -> str:
    _git(repo, "add", "-A")
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=shadow-test", "-c",
         "user.email=shadow-test@example.invalid", "commit", "-m", message],
        check=True,
        capture_output=True,
        text=True,
    )
    return _git(repo, "rev-parse", "HEAD")


def _answer(action: str, *, rule_quote: str = "", guide_quote: str = "") -> dict[str, str]:
    cited = action == "REVIEW" or bool(rule_quote or guide_quote)
    return {
        "action": action,
        "key": "route-consistency" if action == "REVIEW" else "",
        "rule_path": RULE if cited else "",
        "rule_quote": rule_quote,
        "guide_path": GUIDE if cited else "",
        "guide_quote": guide_quote,
        "reason": "Check the route before advising the next operator." if action == "REVIEW" else "No follow-up is needed.",
    }


def _install_reader(bin_dir: Path) -> Path:
    executable = bin_dir / "reader"
    executable.write_text(
        "#!" + sys.executable + "\n"
        + "import json, os, sys\n"
        + "from pathlib import Path\n"
        + "plan = json.loads(Path(os.environ['SHADOW_READER_PLAN']).read_text())\n"
        + "log = Path(os.environ['SHADOW_READER_LOG'])\n"
        + "rows = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []\n"
        + "request = json.load(sys.stdin)\n"
        + "with log.open('a') as stream: stream.write(json.dumps(request) + '\\n')\n"
        + "print(json.dumps(plan[len(rows)]))\n",
        encoding="utf-8",
    )
    executable.chmod(0o700)
    return executable


def _install_reviewer(bin_dir: Path) -> Path:
    executable = bin_dir / "reviewer"
    executable.write_text(
        "#!" + sys.executable + "\n"
        + "import json, os, sys\n"
        + "from pathlib import Path\n"
        + "log = Path(os.environ['SHADOW_REVIEWER_LOG'])\n"
        + "rows = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []\n"
        + "request = json.load(sys.stdin)\n"
        + "with log.open('a') as stream: stream.write(json.dumps(request) + '\\n')\n"
        + "plan = json.loads(Path(os.environ['SHADOW_REVIEWER_PLAN']).read_text())\n"
        + "if plan[len(rows)] == 'fail': sys.exit(7)\n"
        + "print('review receipt')\n",
        encoding="utf-8",
    )
    executable.chmod(0o700)
    return executable


def _read_rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_shadow_cli_reuses_and_retries_without_advancing_incomplete_work(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "docs").mkdir()
    (repo / "specs").mkdir()
    (repo / "docs/index.md").write_text("# Fixture index\n", encoding="utf-8")
    (repo / GUIDE).write_text("old guide text\n", encoding="utf-8")
    (repo / RULE).write_text("old rule text\n", encoding="utf-8")
    (repo / "notes.md").write_text("initial note\n", encoding="utf-8")
    base = _commit(repo, "base")

    (repo / GUIDE).write_text(f"# Monitoring fixture\n\n{GUIDE_QUOTE}\n", encoding="utf-8")
    (repo / RULE).write_text(f"# CLI fixture\n\n{RULE_QUOTE}\n", encoding="utf-8")
    head_quiet = _commit(repo, "current source snapshots")

    answers = [
        _answer("QUIET"),
        _answer("REVIEW", rule_quote=RULE_QUOTE, guide_quote=GUIDE_QUOTE),
        _answer("REVIEW", rule_quote=RULE_QUOTE, guide_quote=GUIDE_QUOTE),
        _answer("REVIEW", rule_quote="not present in the current source", guide_quote=UPDATED_GUIDE_QUOTE),
        _answer("REVIEW", rule_quote=UPDATED_RULE_QUOTE, guide_quote=UPDATED_GUIDE_QUOTE),
        _answer("REVIEW", rule_quote=UPDATED_RULE_QUOTE, guide_quote=UPDATED_GUIDE_QUOTE),
    ]
    plan = tmp_path / "reader-plan.json"
    plan.write_text(json.dumps(answers), encoding="utf-8")
    reviewer_plan = tmp_path / "reviewer-plan.json"
    reviewer_plan.write_text(json.dumps(["success", "fail", "success"]), encoding="utf-8")

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    reader_log = tmp_path / "reader.jsonl"
    reviewer_log = tmp_path / "reviewer.jsonl"
    reader = _install_reader(bin_dir)
    reviewer = _install_reviewer(bin_dir)
    queue = tmp_path / "queue"
    env = {
        **os.environ,
        "HOME": str(tmp_path / "home"),
        "PATH": closed_path(bin_dir),
        "PYTHONPATH": str(ROOT),
        "PYTHONDONTWRITEBYTECODE": "1",
        "SHADOW_READER_PLAN": str(plan),
        "SHADOW_READER_LOG": str(reader_log),
        "SHADOW_REVIEWER_PLAN": str(reviewer_plan),
        "SHADOW_REVIEWER_LOG": str(reviewer_log),
    }

    def visit(
        head: str,
        *,
        base_arg: str | None = None,
        resume_event: Path | None = None,
        expected_status: int = 0,
    ):
        command = [
            sys.executable,
            "-B",
            "-m",
            "experiments.consistency_decisions.shadow",
            "--repo",
            str(repo),
            "--head",
            head,
            "--reviewer",
            str(reviewer),
            "--queue",
            str(queue),
        ]
        if resume_event is None:
            command.extend(("--reader", str(reader)))
        else:
            command.extend(("--resume", str(resume_event)))
        if base_arg is not None:
            command.extend(("--base", base_arg))
        result = subprocess.run(
            command,
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        assert result.returncode == expected_status, result.stderr
        return result

    quiet = json.loads(visit(head_quiet, base_arg=base).stdout)
    assert quiet["action"] == "QUIET"
    assert quiet["open"] == {}
    assert (Path(quiet["event"]) / "request.md").exists() is False
    assert len(_read_rows(reader_log)) == 1
    assert _read_rows(reviewer_log) == []

    reused = json.loads(visit(head_quiet).stdout)
    assert reused == {"action": "REUSED", "head": head_quiet, "open": {}}
    assert len(_read_rows(reader_log)) == 1

    # A fresh range still cites the two explicitly selected current sources.
    with (repo / GUIDE).open("a", encoding="utf-8") as stream:
        stream.write("\nFirst review range.\n")
    with (repo / RULE).open("a", encoding="utf-8") as stream:
        stream.write("\nFirst review range.\n")
    head_review = _commit(repo, "change both cited sources")
    reviewed = json.loads(visit(head_review).stdout)
    assert reviewed["action"] == "REVIEW"
    issue = reviewed["open"]["route-consistency"]
    assert (issue["rule_path"], issue["guide_path"]) == (RULE, GUIDE)
    assert (issue["rule_quote"], issue["guide_quote"]) == (RULE_QUOTE, GUIDE_QUOTE)
    review_request = _read_rows(reader_log)[1]
    assert set((RULE, GUIDE)) <= review_request["packet"]["sources"].keys()
    assert RULE_QUOTE in review_request["packet"]["sources"][RULE]
    assert GUIDE_QUOTE in review_request["packet"]["sources"][GUIDE]
    assert (Path(reviewed["event"]) / "review.md").read_text(encoding="utf-8").strip() == "review receipt"
    assert len(_read_rows(reviewer_log)) == 1

    # The same reviewed answer on a new commit is pending, with no second callback.
    (repo / "notes.md").write_text("unrelated committed change\n", encoding="utf-8")
    head_pending = _commit(repo, "unrelated change")
    pending = json.loads(visit(head_pending).stdout)
    assert pending["action"] == "PENDING"
    assert len(_read_rows(reviewer_log)) == 1
    assert json.loads((queue / "state.json").read_text(encoding="utf-8"))["head"] == head_pending

    # Invalid citations and a failed callback leave the last successful checkpoint intact.
    (repo / GUIDE).write_text(
        (repo / GUIDE).read_text(encoding="utf-8").replace(GUIDE_QUOTE, UPDATED_GUIDE_QUOTE),
        encoding="utf-8",
    )
    (repo / RULE).write_text(
        (repo / RULE).read_text(encoding="utf-8").replace(RULE_QUOTE, UPDATED_RULE_QUOTE),
        encoding="utf-8",
    )
    head_retry = _commit(repo, "update cited passages")
    state = queue / "state.json"
    checkpoint = state.read_bytes()

    incomplete = json.loads(visit(head_retry, expected_status=2).stdout)
    assert incomplete["action"] == "INCOMPLETE"
    assert state.read_bytes() == checkpoint
    assert len(_read_rows(reviewer_log)) == 1

    events_before_failure = {path.resolve() for path in queue.glob("event-*")}
    failed_callback = visit(head_retry, expected_status=1)
    assert not failed_callback.stdout
    assert state.read_bytes() == checkpoint
    assert len(_read_rows(reviewer_log)) == 2
    failed_events = {path.resolve() for path in queue.glob("event-*")} - events_before_failure
    assert len(failed_events) == 1
    failed_event = failed_events.pop()
    reader_count = len(_read_rows(reader_log))

    retried = json.loads(visit(head_retry, resume_event=failed_event).stdout)
    assert retried["action"] == "REVIEW"
    assert retried["head"] == head_retry
    assert Path(retried["event"]) == failed_event
    assert state.read_bytes() != checkpoint
    assert json.loads(state.read_text(encoding="utf-8"))["head"] == head_retry
    assert len(_read_rows(reviewer_log)) == 3
    assert len(_read_rows(reader_log)) == reader_count == 5


def test_live_reader_rejects_incomplete_subscription_auth_before_calling_claude(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    home = tmp_path / "home"
    home.mkdir()
    auth_log = home / "auth.json"
    claude = bin_dir / "claude"
    claude.write_text(
        "#!" + sys.executable + "\n"
        + "import json, os, sys\n"
        + "from pathlib import Path\n"
        + "Path(os.environ['HOME'], 'auth.json').write_text(json.dumps(sys.argv[1:]))\n"
        + "print(json.dumps({'loggedIn': True, 'authMethod': 'claude.ai', 'subscriptionType': None}))\n",
        encoding="utf-8",
    )
    claude.chmod(0o700)

    result = subprocess.run(
        [sys.executable, "-B", str(ROOT / "experiments/consistency_decisions/read_change.py")],
        cwd=tmp_path,
        env={
            **os.environ,
            "HOME": str(home),
            "PATH": closed_path(bin_dir),
            "PYTHONPATH": str(ROOT),
            "PYTHONDONTWRITEBYTECODE": "1",
        },
        input=json.dumps({"prompt": "offline auth check", "packet": {}}),
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )

    assert result.returncode != 0
    assert "Subscription login required" in result.stderr
    assert json.loads(auth_log.read_text(encoding="utf-8")) == ["auth", "status", "--json"]
    assert not (tmp_path / "reader.jsonl").exists()
    assert not (tmp_path / "usage.json").exists()


def test_subscription_adapter_dispatches_only_one_review_with_separate_usage(tmp_path):
    repo, queue = tmp_path / "repo", tmp_path / "queue"
    repo.mkdir()
    _git(repo, "init", "-q")
    (repo / "README.md").write_text("Example")
    base = _commit(repo, "base")
    for path, body in ((RULE, RULE_QUOTE), (GUIDE, GUIDE_QUOTE)):
        (repo / path).parent.mkdir()
        (repo / path).write_text(body)
    _commit(repo, "add guidance")
    skill = tmp_path / ".agents/skills/consistency-quality-pass/SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("Review the evidence.")
    answer = _answer("REVIEW", rule_quote=RULE_QUOTE, guide_quote=GUIDE_QUOTE)
    cli = tmp_path / "claude"
    cli.write_text(f"""#!{sys.executable}
import json, sys
if sys.argv[1] == "auth":
    print(json.dumps(dict(loggedIn=True, authMethod="claude.ai", subscriptionType="test")))
else:
    schema = json.loads(sys.argv[sys.argv.index("--json-schema") + 1])
    reply = dict(report="A report") if "report" in schema["properties"] else {answer!r}
    usage = dict(inputTokens=123, outputTokens=25, cacheReadInputTokens=0, cacheCreationInputTokens=0)
    model = sys.argv[sys.argv.index("--model") + 1]
    print(json.dumps(dict(type="result", subtype="success", modelUsage={{model: usage}},
                          total_cost_usd=0.000496, structured_output=reply)))
""")
    cli.chmod(0o700)
    reader = ROOT / "experiments/consistency_decisions/read_change.py"
    result = subprocess.run(
        [sys.executable, "-m", "experiments.consistency_decisions.shadow", "--base", base,
         "--repo", repo, "--queue", queue, "--reader", reader, "--reviewer", reader],
        cwd=ROOT, env={**os.environ, "PATH": closed_path(tmp_path), "HOME": str(tmp_path),
                       "PYTHONPATH": str(ROOT)}, text=True, capture_output=True,
    )
    assert result.returncode == 0, result.stderr
    event = Path(json.loads(result.stdout)["event"])
    assert (event / "review.md").read_text().strip() == "A report"
    assert (event / "usage.json").is_file()
    assert len(list(event.glob("review-*/usage.json"))) == 1
