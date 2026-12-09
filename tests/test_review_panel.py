"""`orchestrator review`: a panel of referees from different vendors' CLIs on one document, and its HTML report.

Every test drives the public command line in a temporary world. One stand-in script is installed as `claude`, `codex`
and `agy` on a closed `PATH`, so no provider is reached. The stand-in answers by the directory it runs in
(`seats/<name>` is that seat) and by `kit/plan.json`: a seat's entry is a verdict, or a list of steps used one per
launch of that seat (the last repeats); a step is a verdict or `die` (exit 7), `kill` (SIGKILL itself) or `hang`.
Each launch appends a row to `kit/calls.jsonl` and keeps its prompt as `kit/prompts/<seat>-<launch>.txt`.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

from tests.agent_session_shims import closed_path

REPO = Path(__file__).resolve().parents[1]
CLIS = ("claude", "codex", "agy")
SEATS = ("claude", "codex", "gemini")

STAND_IN = r'''import json, os, signal, sys, time
from pathlib import Path
prompt = sys.stdin.readline() if "--input-format" in sys.argv else sys.stdin.read()
root = Path(os.environ.get("ORCHESTRATOR_WORKSPACE_ROOT") or os.getcwd())
kit = Path(os.environ["STAND_IN_KIT"])
plan = json.loads((kit / "plan.json").read_text())
seat = "author" if Path.cwd() == root else Path.cwd().name
rounds = len(list((root / "subject").iterdir()))
calls = kit / "calls.jsonl"
launch = sum(json.loads(line)["seat"] == seat for line in calls.read_text().splitlines()) if calls.exists() else 0
(kit / "prompts").mkdir(exist_ok=True)
(kit / "prompts" / f"{seat}-{launch}.txt").write_text(prompt)
with calls.open("a") as out:
    out.write(json.dumps({"cli": Path(sys.argv[0]).name, "seat": seat, "round": rounds, "launch": launch,
                          "pid": os.getpid()}) + "\n")
steps = plan.get(f"{seat}@{rounds}", plan.get(seat))
step = steps[min(launch, len(steps) - 1)] if isinstance(steps, list) else steps
if step == "die":
    sys.exit(7)
if step == "kill":
    os.kill(os.getpid(), signal.SIGKILL)
if step == "hang":
    (kit / f"hanging-{seat}").write_text(str(os.getpid()))
    time.sleep(300)
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps(step))
'''

NOTE = "# A note\n\nLine three claims x = 2.\n\nLine five cites nothing.\n"


def finding(severity: str, quote: str, claim: str, why: str = "Standard rule 1.") -> dict:
    return {"severity": severity, "quote": quote, "claim": claim, "why": why}


def verdict(accept: bool, summary: str, *findings: dict) -> dict:
    return {"accept": accept, "summary": summary, "findings": list(findings)}


DISAGREEING = {
    "claude": verdict(False, "The value of $x$ is asserted.",
                      finding("major", "claims x = 2", "CLAUDE-ASSERTED value"),
                      finding("minor", "cites nothing", "CLAUDE-NO-CITATION")),
    "codex": verdict(True, "Fit to submit.", finding("minor", "", "CODEX-NO-DATA-STATEMENT <b>bold</b> & co")),
    "gemini": verdict(False, "See [the guide](https://example.org/guide) and ![x](https://example.org/x.png).",
                      finding("blocker", "Line three claims x = 2.", "GEMINI-UNDEFINED x"),
                      finding("minor", "this text is not in the document", "GEMINI-INVENTED passage")),
}


def _world(tmp_path: Path, plan: dict, clis: tuple[str, ...] = CLIS) -> Path:
    world = tmp_path / "w"
    for directory in ("bin", "kit", "home"):
        (world / directory).mkdir(parents=True)
    for cli in clis:
        (world / "bin" / cli).write_text(f"#!{sys.executable}\n" + STAND_IN, encoding="utf-8")
        (world / "bin" / cli).chmod(0o700)
    (world / "kit" / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    (world / "note.md").write_text(NOTE, encoding="utf-8")
    return world


def _env(world: Path) -> dict[str, str]:
    return {"PATH": closed_path(world / "bin"), "PYTHONPATH": str(REPO), "PYTHONDONTWRITEBYTECODE": "1",
            "HOME": str(world / "home"), "TMPDIR": str(world), "STAND_IN_KIT": str(world / "kit"),
            "LANG": "C.UTF-8"}


def _review(world: Path, *argv: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-m", "orchestrator", "review", *argv], cwd=world, env=_env(world),
                          capture_output=True, text=True, check=False, timeout=300)


def _launches(world: Path) -> list[dict]:
    calls = world / "kit" / "calls.jsonl"
    return [json.loads(line) for line in calls.read_text().splitlines()] if calls.exists() else []


def _report(world: Path, folder: str = "note.review") -> str:
    return (world / folder / "report.html").read_text(encoding="utf-8")


def _rows(report: str, kind: str) -> list[str]:
    """The `<tr class=KIND>` rows of the report, each up to its closing tag."""
    return re.findall(rf'<tr class="{kind}">.*?</tr>', report, re.S)


def test_three_scripted_reviewers_give_one_self_contained_report(tmp_path):
    world = _world(tmp_path, DISAGREEING)

    done = _review(world, "note.md")

    assert done.returncode == 0, done.stderr
    assert sorted(row["cli"] for row in _launches(world)) == sorted(CLIS)
    report = _report(world)
    for name in SEATS:
        assert f">{name}<" in report
    for claim in ("CLAUDE-ASSERTED value", "CLAUDE-NO-CITATION", "GEMINI-UNDEFINED x", "GEMINI-INVENTED passage",
                  "CODEX-NO-DATA-STATEMENT &lt;b&gt;bold&lt;/b&gt; &amp; co"):
        assert claim in report
    assert "<b>bold</b>" not in report
    assert "split: 2 of 3 do not accept" in report
    assert [row for row in _rows(report, "passage") if "CLAUDE-ASSERTED" in row and "GEMINI-UNDEFINED" in row]
    assert [row for row in _rows(report, "not-found") if "GEMINI-INVENTED" in row]
    assert not [row for row in _rows(report, "passage") if "GEMINI-INVENTED" in row]
    for forbidden in ("<script", "<link", "<iframe", "src="):
        assert forbidden not in report
    assert all(target.startswith("#") for target in re.findall(r'href="([^"]*)"', report))
