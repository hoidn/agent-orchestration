"""`orchestrator review`: a panel of referees from different vendors' CLIs on one document, and its HTML report.

Every test drives the public command line in a temporary world. One stand-in script is installed as `claude`, `codex`
and `agy` on a closed `PATH`, so no provider is reached. The stand-in answers by the directory it runs in
(`seats/<name>` is that seat) and by `kit/plan.json`: a seat's entry is a verdict, or a list of steps used one per
launch of that seat (the last repeats); a step is a verdict or `die` (exit 7 after a line with markup on its error
stream), `kill` (SIGKILL itself), `hang`, or
`wait` (until `kit/release` exists, then the verdict `<seat>:after`).
`--version` alone prints a version line and is not recorded.
A cross-examination (its prompt's output contract names `no_view`) returns `plan["positions"][seat]`.
With `plan["usage"]` a `claude` or `codex` stand-in prints its CLI's transport lines with fixed usage (as the
metering tests' stand-ins do), so the run records priced usage; `agy` prints none.
A key `<seat>@<round>` overrides a seat's entry in that round (the round is the number of files under `subject/`).
Launched in the folder itself the stand-in is the author: it writes `subject/rev-<round + 1>.md` from the newest
subject (with "cites nothing" made "cites [1]") and returns it with the replies `plan["replies"]`.
Each launch appends a row to `kit/calls.jsonl` and keeps its prompt as `kit/prompts/<seat>-<launch>.txt`.
Installed as `agy`, the stand-in writes its result where its prompt's `- path:` line says, resolving a relative path
against its own working directory, as `agy` 1.5.27 did in the panel's first live check; the others write to
`ORCHESTRATOR_OUTPUT_BUNDLE_PATH`.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from tests.agent_session_shims import closed_path

REPO = Path(__file__).resolve().parents[1]
CLIS = ("claude", "codex", "agy")
SEATS = ("claude", "codex", "gemini")

STAND_IN = r'''import json, os, re, signal, sys, time
from pathlib import Path
if sys.argv[1:] == ["--version"]:
    print(f"9.9.9 ({Path(sys.argv[0]).name} stand-in)")
    sys.exit(0)
prompt = sys.stdin.readline() if "--input-format" in sys.argv else sys.stdin.read()
def strings(value):
    if isinstance(value, str):
        return [value]
    items = value.values() if isinstance(value, dict) else value if isinstance(value, list) else []
    return [text for item in items for text in strings(item)]
def bundle():
    """`agy` writes its result where its prompt's `- path:` line says, a relative path resolved against its own
    working directory (agy 1.5.27, review panel L1); the others use ORCHESTRATOR_OUTPUT_BUNDLE_PATH."""
    text = "\n".join(strings(json.loads(prompt))) if prompt.startswith("{") else prompt
    named = re.findall(r"^- path: (.+)$", text, re.M)
    if Path(sys.argv[0]).name != "agy" or not named:
        return Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"])
    (Path.cwd() / named[-1]).parent.mkdir(parents=True, exist_ok=True)
    return Path.cwd() / named[-1]
root = Path(os.environ.get("ORCHESTRATOR_WORKSPACE_ROOT") or os.getcwd())
kit = Path(os.environ["STAND_IN_KIT"])
plan = json.loads((kit / "plan.json").read_text())
seat = "author" if Path.cwd() == root else Path.cwd().name
docs = sorted((root / "subject").iterdir(), key=lambda path: path.stat().st_mtime_ns)
rounds = len(docs)
calls = kit / "calls.jsonl"
launch = sum(json.loads(line)["seat"] == seat for line in calls.read_text().splitlines()) if calls.exists() else 0
(kit / "prompts").mkdir(exist_ok=True)
(kit / "prompts" / f"{seat}-{launch}.txt").write_text(prompt)
with calls.open("a") as out:
    out.write(json.dumps({"cli": Path(sys.argv[0]).name, "seat": seat, "round": rounds, "launch": launch,
                          "pid": os.getpid()}) + "\n")
if seat == "author":
    revision = f"subject/rev-{rounds + 1}.md"
    text = docs[-1].read_text().replace("cites nothing", "cites [1]")
    (root / revision).write_text(text + f"Revised after round {rounds}.\n")
    bundle().write_text(
        json.dumps({"doc": revision, "replies": plan.get("replies", "The citation is added.")}))
    sys.exit(0)
def transport(line):
    sys.stdout.write(json.dumps(line) + "\n")
argv = sys.argv[1:]
if plan.get("usage") and "stream-json" in argv and Path(sys.argv[0]).name == "claude":
    model = argv[argv.index("--model") + 1]
    transport({"type": "system", "subtype": "init", "session_id": "00000000-0000-4000-8000-000000000001"})
    transport({"type": "result", "subtype": "success", "is_error": False, "result": "done",
               "session_id": "00000000-0000-4000-8000-000000000001", "total_cost_usd": 0.25,
               "modelUsage": {model: {"inputTokens": 11, "outputTokens": 7, "cacheReadInputTokens": 5,
                                      "cacheCreationInputTokens": 3, "costUSD": 0.25}}})
if plan.get("usage") and "--json" in argv and Path(sys.argv[0]).name == "codex":
    transport({"type": "thread.started", "thread_id": "00000000-0000-4000-8000-000000000002"})
    transport({"type": "turn.completed", "usage": {"input_tokens": 11, "cached_input_tokens": 5,
                                                   "cache_write_input_tokens": 0, "output_tokens": 7,
                                                   "reasoning_output_tokens": 0}})
sys.stdout.flush()
if "no_view" in prompt:      # a cross-examination: the output contract names the stance `no_view`
    bundle().write_text(
        json.dumps({"items": plan.get("positions", {}).get(seat, [])}))
    sys.exit(0)
steps = plan.get(f"{seat}@{rounds}", plan.get(seat))
step = steps[min(launch, len(steps) - 1)] if isinstance(steps, list) else steps
if step == "die":
    sys.stderr.write("stand-in: <b>not logged in</b>\n")
    sys.exit(7)
if step == "kill":
    os.kill(os.getpid(), signal.SIGKILL)
if step == "hang":
    (kit / f"hanging-{seat}").write_text(str(os.getpid()))
    time.sleep(300)
if step == "wait":
    deadline = time.monotonic() + 120
    while not (kit / "release").exists() and time.monotonic() < deadline:
        time.sleep(0.05)
    step = plan[f"{seat}:after"]
bundle().write_text(json.dumps(step))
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
                      finding("minor", "this <i>text</i> is not in the document", "GEMINI-INVENTED passage")),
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
    assert list((world / "note.review" / "seats").rglob("result.json")) == []      # every seat wrote into the run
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
    assert ("this &lt;i&gt;text&lt;/i&gt; is not" in report, "<i>text</i>" in report) == (True, False)
    for forbidden in ("<script", "<link", "<iframe", "src="):
        assert forbidden not in report
    assert all(target.startswith("#") for target in re.findall(r'href="([^"]*)"', report))


PDFTOTEXT = r'''import os, sys
from pathlib import Path
with (Path(os.environ["STAND_IN_KIT"]) / "pdftotext.calls").open("a") as calls:
    calls.write(" ".join(sys.argv[1:]) + "\n")
sys.stdout.write("Extracted from a PDF.\nLine two claims x = 2.\n")
'''


def _install(world: Path, name: str, body: str) -> None:
    (world / "bin" / name).write_text(f"#!{sys.executable}\n" + body, encoding="utf-8")
    (world / "bin" / name).chmod(0o700)


def _review_with_path(world: Path, path: str, *argv: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-m", "orchestrator", "review", *argv], cwd=world,
                          env={**_env(world), "PATH": path}, capture_output=True, text=True, check=False, timeout=300)


def _review_inputs(world: Path, folder: str = "note.review") -> list[dict]:
    """The `input_parts` of each review call's latest start, from the run's memo."""
    (memo,) = (world / folder).glob(".orchestrate/runs/*/memo.jsonl")
    rows = [json.loads(line) for line in memo.read_text().splitlines()]
    return [row["input_parts"] for row in rows if row.get("record") == "started" and "seat-ask" in row["identity"]]


def _sha256(path: Path) -> str:
    import hashlib
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def test_oversize_subject_is_refused_before_any_launch(tmp_path):
    world = _world(tmp_path, DISAGREEING)
    (world / "note.md").write_text("A long line of a long manuscript.\n" * 6000, encoding="utf-8")

    done = _review(world, "note.md")

    assert done.returncode == 2
    assert "204,000" in done.stderr and "200,000" in done.stderr
    assert (_launches(world), (world / "note.review").exists()) == ([], False)


def test_pdf_is_converted_once_and_every_seat_reads_the_same_bytes(tmp_path):
    world = _world(tmp_path, DISAGREEING)
    _install(world, "pdftotext", PDFTOTEXT)
    (world / "paper.pdf").write_bytes(b"%PDF-1.4\n\xff\xfe\x00 not text\n")

    done = _review(world, "paper.pdf")

    assert done.returncode == 0, done.stderr
    converted = world / "paper.review" / "subject" / "paper.txt"
    assert len((world / "kit" / "pdftotext.calls").read_text().splitlines()) == 1
    digests = {parts["dependency:subject/paper.txt"] for parts in _review_inputs(world, "paper.review")}
    assert (len(_review_inputs(world, "paper.review")), digests) == (3, {_sha256(converted)})
    assert "extracted text" in _report(world, "paper.review")


def test_missing_pdftotext_is_named(tmp_path):
    world = _world(tmp_path, DISAGREEING)
    (world / "paper.pdf").write_bytes(b"%PDF-1.4\n")

    done = _review_with_path(world, f"{world / 'bin'}:{Path(sys.executable).parent}", "paper.pdf")

    assert done.returncode == 2
    assert "pdftotext" in done.stderr
    assert _launches(world) == []


def test_unsupported_format_is_refused_with_the_export_line(tmp_path):
    import zipfile
    world = _world(tmp_path, DISAGREEING)
    with zipfile.ZipFile(world / "note.docx", "w") as docx:
        docx.writestr("word/document.xml", "<w:document/>")

    done = _review(world, "note.docx")

    assert done.returncode == 2
    assert "export it to text or PDF" in done.stderr
    assert (_launches(world), (world / "note.review").exists()) == ([], False)


def test_standard_file_reaches_every_seat(tmp_path):
    world = _world(tmp_path, DISAGREEING)
    (world / "guide.md").write_text("# House guide\n\n1. Every claim cites a source.\n", encoding="utf-8")

    done = _review(world, "note.md", "--standard", "guide.md")

    assert done.returncode == 0, done.stderr
    digests = [parts["dependency:standard/guide.md"] for parts in _review_inputs(world)]
    assert digests == [_sha256(world / "guide.md")] * 3


def test_seat_whose_accept_contradicts_its_findings_is_marked(tmp_path):
    world = _world(tmp_path, {**DISAGREEING, "codex": verdict(True, "Fine.", finding("major", "", "CODEX-MAJOR"))})

    done = _review(world, "note.md")

    assert done.returncode == 0, done.stderr
    marked = [row for row in _rows(_report(world), "verdict") if "contradicts" in row]
    assert (len(marked), ">codex<" in marked[0]) == (1, True)


def test_absent_vendor_is_left_out_and_named(tmp_path):
    world = _world(tmp_path, DISAGREEING, clis=("claude", "codex"))

    done = _review(world, "note.md")

    assert done.returncode == 0, done.stderr
    assert sorted(row["seat"] for row in _launches(world)) == ["claude", "codex"]
    assert [line for line in done.stdout.splitlines() if line.startswith("absent") and "gemini" in line and "agy" in line]
    assert re.search(r"<th>absent</th><td>[^<]*gemini", _report(world))


def test_one_vendor_is_refused_without_the_flag(tmp_path):
    world = _world(tmp_path, DISAGREEING, clis=("claude",))

    done = _review(world, "note.md")

    assert done.returncode == 2
    assert "--single-vendor" in done.stderr
    assert (_launches(world), (world / "note.review").exists()) == ([], False)


def test_single_vendor_panel_says_so(tmp_path):
    world = _world(tmp_path, {"a": DISAGREEING["claude"], "b": DISAGREEING["codex"]}, clis=("claude",))

    done = _review(world, "note.md", "--seat", "a=claude:claude-haiku-5-5:low", "--seat", "b=claude:claude-haiku-5-5",
                   "--single-vendor")

    assert done.returncode == 0, done.stderr
    assert sorted(row["seat"] for row in _launches(world)) == ["a", "b"]
    line = "single-vendor panel: every referee is from one vendor"
    assert (line in done.stdout, line in _report(world)) == (True, True)


def test_no_seat_prompt_holds_another_seats_output(tmp_path):
    tokens = {seat: f"TOKEN{index}X{seat.upper()}" for index, seat in enumerate(SEATS)}
    world = _world(tmp_path, {seat: verdict(False, tokens[seat], finding("major", "", tokens[seat])) for seat in SEATS})

    done = _review(world, "note.md")

    assert done.returncode == 0, done.stderr
    prompts = {row["seat"]: (world / "kit" / "prompts" / f"{row['seat']}-{row['launch']}.txt").read_text()
               for row in _launches(world) if row["round"] == 1}
    assert sorted(prompts) == sorted(SEATS)
    leaks = [(seat, other) for seat, prompt in prompts.items() for other, token in tokens.items()
             if other != seat and token in prompt]
    assert leaks == []


def test_named_seat_without_its_cli_is_refused(tmp_path):
    world = _world(tmp_path, DISAGREEING, clis=("claude", "codex"))

    done = _review(world, "note.md", "--seat", "claude=claude:claude-haiku-5-5", "--seat", "gemini=gemini:gemini-4-neon")

    assert done.returncode == 2
    assert "agy" in done.stderr
    assert _launches(world) == []


def test_sixth_seat_is_refused(tmp_path):
    world = _world(tmp_path, DISAGREEING)
    seats = [arg for n in range(6) for arg in ("--seat", f"s{n}={('claude', 'codex')[n % 2]}:m")]

    done = _review(world, "note.md", *seats)

    assert done.returncode == 2
    assert "at most 5 seats" in done.stderr
    assert _launches(world) == []


def test_check_launches_nothing(tmp_path):
    world = _world(tmp_path, DISAGREEING, clis=("claude", "codex"))

    done = _review(world, "--check")

    assert done.returncode == 0, done.stderr
    found = {line.split()[0]: line for line in done.stdout.splitlines() if line.strip()}
    assert ("stand-in" in found["claude"], "stand-in" in found["codex"]) == (True, True)
    assert "not found" in found["gemini"]
    assert _launches(world) == []


def _plan(world: Path, plan: dict) -> None:
    (world / "kit" / "plan.json").write_text(json.dumps(plan), encoding="utf-8")


def _memo(world: Path, folder: str = "note.review") -> list[dict]:
    memos = list((world / folder).glob(".orchestrate/runs/*/memo.jsonl"))
    if not memos:
        return []
    return [json.loads(line) for line in memos[0].read_text().split("\n")[:-1]]


def test_dead_reviewer_is_retried_once_then_the_report_is_marked_incomplete(tmp_path):
    world = _world(tmp_path, {**DISAGREEING, "gemini": "die"})

    done = _review(world, "note.md")

    assert done.returncode == 1
    assert done.stderr.count("[provider_host_access]") == 3
    assert "[provider_host_access]" not in done.stdout
    assert [row["seat"] for row in _launches(world)].count("gemini") == 2
    assert "orchestrator review --resume note.review" in done.stdout
    report = _report(world)
    (failed,) = _rows(report, "failed")
    assert (">gemini<" in failed, "provider_exit_nonzero" in failed) == (True, True)
    assert ("&lt;b&gt;not logged in&lt;/b&gt;" in failed, "<b>not logged in" in report) == (True, False)
    assert "incomplete" in report
    assert "CLAUDE-ASSERTED value" in report and "Fit to submit." in report


def test_resume_launches_only_the_missing_seat(tmp_path):
    world = _world(tmp_path, {**DISAGREEING, "gemini": ["die", "die", DISAGREEING["gemini"]]})
    assert _review(world, "note.md").returncode == 1
    before = len(_launches(world))

    resumed = _review(world, "--resume", "note.review")

    assert resumed.returncode == 0, resumed.stderr
    assert [row["seat"] for row in _launches(world)[before:]] == ["gemini"]
    report = _report(world)
    assert (_rows(report, "failed"), "GEMINI-UNDEFINED x" in report) == ([], True)


def test_invalid_verdict_is_a_failed_seat(tmp_path):
    invalid = verdict(True, "ok", finding("catastrophic", "", "INVALID"))
    world = _world(tmp_path, {**DISAGREEING, "codex": invalid})

    done = _review(world, "note.md")

    assert done.returncode == 1
    assert [row["seat"] for row in _launches(world)].count("codex") == 2
    (failed,) = _rows(_report(world), "failed")
    assert (">codex<" in failed, "provider_result_invalid" in failed) == (True, True)


def test_resume_of_a_finished_review_launches_nothing(tmp_path):
    world = _world(tmp_path, DISAGREEING)
    assert _review(world, "note.md").returncode == 0
    (world / "note.review" / "report.html").unlink()

    resumed = _review(world, "--resume", "note.review")

    assert resumed.returncode == 0, resumed.stderr
    assert len(_launches(world)) == 3
    assert "split: 2 of 3 do not accept" in _report(world)


def test_interrupt_exits_130_and_resume_requests_no_committed_verdict_again(tmp_path):
    import signal
    import time
    world = _world(tmp_path, {**DISAGREEING, "gemini": "hang"})
    review = subprocess.Popen([sys.executable, "-m", "orchestrator", "review", "note.md"], cwd=world, env=_env(world),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    deadline = time.monotonic() + 60
    while not ((world / "kit" / "hanging-gemini").exists()
               and sum(row.get("record") == "committed" for row in _memo(world)) == 2):
        assert time.monotonic() < deadline and review.poll() is None
        time.sleep(0.05)

    review.send_signal(signal.SIGINT)
    out, _ = review.communicate(timeout=60)

    assert review.returncode == 130
    assert "orchestrator review --resume note.review" in out
    _plan(world, DISAGREEING)
    resumed = _review(world, "--resume", "note.review")
    assert resumed.returncode == 0, resumed.stderr
    assert sorted(row["seat"] for row in _launches(world)) == ["claude", "codex", "gemini", "gemini"]


def test_record_lists_every_launch_with_its_digests(tmp_path):
    world = _world(tmp_path, {**DISAGREEING, "gemini": ["die", DISAGREEING["gemini"]]})

    done = _review(world, "note.md")

    assert done.returncode == 0, done.stderr
    launches = _rows(_report(world), "launch")
    assert len(launches) == len(_launches(world)) == 4
    subject, standard = _sha256(world / "note.md"), _sha256(world / "note.review" / "standard" / "paper.md")
    assert all(subject in row and standard in row for row in launches)
    committed = [row["result_digest"] for row in _memo(world) if row.get("record") == "committed"]
    assert all(any(digest in row for row in launches) for digest in committed)
    gemini = [row for row in launches if ">gemini<" in row]
    assert [("provider_exit_nonzero" in row) for row in gemini] == [True, False]


def test_progress_names_each_seat_as_it_finishes(tmp_path):
    import time
    world = _world(tmp_path, {**DISAGREEING, "gemini": "wait", "gemini:after": DISAGREEING["gemini"]})
    review = subprocess.Popen([sys.executable, "-m", "orchestrator", "review", "note.md"], cwd=world, env=_env(world),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    seen, deadline = [], time.monotonic() + 60
    while not all(any(re.match(rf"round 1  {seat}\s+delivered", line) for line in seen) for seat in ("claude", "codex")):
        assert time.monotonic() < deadline and review.poll() is None, seen
        seen.append(review.stdout.readline().rstrip("\n"))

    running = review.poll() is None
    (world / "kit" / "release").write_text("")
    rest, _ = review.communicate(timeout=60)

    assert running and review.returncode == 0
    assert [line for line in seen if re.match(r"round 1  gemini\s+started", line)]
    assert not [line for line in seen if re.match(r"round 1  gemini\s+delivered", line)]
    assert [line for line in rest.splitlines() if re.match(r"round 1  gemini\s+delivered", line)]


def test_quote_found_after_normalising_whitespace_is_located_and_says_so(tmp_path):
    loose = verdict(False, "Loose.", finding("major", "Line  three\nclaims x\u00ad = 2", "CLAUDE-LOOSE quote"))
    world = _world(tmp_path, {**DISAGREEING, "claude": loose})

    done = _review(world, "note.md")

    assert done.returncode == 0, done.stderr
    (row,) = [row for row in _rows(_report(world), "passage") if "CLAUDE-LOOSE" in row]
    assert ("GEMINI-UNDEFINED" in row, "after normalising" in row) == (True, True)


def test_a_call_under_a_second_shows_tenths(tmp_path):
    world = _world(tmp_path, DISAGREEING)

    done = _review(world, "note.md")

    assert done.returncode == 0, done.stderr
    (claude,) = [line for line in done.stdout.splitlines() if line.startswith("round 1  claude") and "accept" in line]
    assert re.search(r"\s\d+\.\ds$", claude)


CHECK_CASES = {
    "absent": None,
    "not executable": ("#!/bin/sh\necho 1.0\n", 0o600),
    "no interpreter line": ("echo 1.0\n", 0o700),
    "exits non-zero": (f"#!{sys.executable}\nimport sys; sys.exit(3)\n", 0o700),
    "prints nothing": (f"#!{sys.executable}\n", 0o700),
}


@pytest.mark.parametrize("case", sorted(CHECK_CASES))
def test_check_never_prints_a_traceback(tmp_path, case):
    world = _world(tmp_path, DISAGREEING, clis=("codex", "agy"))
    if CHECK_CASES[case] is not None:
        body, mode = CHECK_CASES[case]
        (world / "bin" / "claude").write_text(body, encoding="utf-8")
        (world / "bin" / "claude").chmod(mode)

    done = _review(world, "--check")

    assert (done.returncode, "Traceback" in done.stderr) == (0, False)
    assert [line.split()[0] for line in done.stdout.splitlines()] == ["claude", "codex", "gemini"]


def test_no_prompts_leaves_the_subject_out_of_the_report(tmp_path):
    world = _world(tmp_path, DISAGREEING)
    secret = "".join(f"Confidential line {n} of the manuscript.\n" for n in range(20))
    (world / "note.md").write_text(NOTE + secret, encoding="utf-8")

    done = _review(world, "note.md", "--no-prompts")

    assert done.returncode == 0, done.stderr
    report = _report(world)
    assert ("Confidential line 7 of" in report, "left out" in report) == (False, True)
    assert "CLAUDE-ASSERTED value" in report


ACCEPTING = {seat: verdict(True, f"{seat} accepts the revision.") for seat in SEATS}
NEVER = {**DISAGREEING, "codex": verdict(False, "Not yet.", finding("major", "", "CODEX-NOT-YET"))}


def test_panel_that_accepts_in_round_two_stops_there(tmp_path):
    world = _world(tmp_path, {**DISAGREEING, **{f"{seat}@2": ACCEPTING[seat] for seat in SEATS}})

    done = _review(world, "note.md", "--rounds", "3")

    assert done.returncode == 0, done.stderr
    assert [row["seat"] for row in _launches(world)].count("author") == 1
    assert len(_launches(world)) == 7
    assert "all accept after 2 rounds" in _report(world)


def test_launches_never_exceed_the_bound_when_no_seat_accepts(tmp_path):
    world = _world(tmp_path, NEVER)

    done = _review(world, "note.md", "--rounds", "3")

    assert done.returncode == 0, done.stderr
    assert len(_launches(world)) == 3 * 3 + 2


def test_the_users_file_is_never_written(tmp_path):
    world = _world(tmp_path, NEVER)
    before = _sha256(world / "note.md")

    done = _review(world, "note.md", "--rounds", "2")

    assert done.returncode == 0, done.stderr
    assert (_sha256(world / "note.md"), (world / "note.review" / "subject" / "rev-2.md").is_file()) == (before, True)


def test_second_round_is_given_the_authors_replies(tmp_path):
    world = _world(tmp_path, {**NEVER, "replies": "REPLY-TOKEN-7 the citation is added"})
    assert _review(world, "note.md", "--rounds", "2").returncode == 0

    shown = subprocess.run([sys.executable, "-m", "orchestrator", "report", "--format", "json"],
                           cwd=world / "note.review", env=_env(world), capture_output=True, text=True, check=True)

    rounds = json.loads(shown.stdout)["run"]["workflow_outputs"]["outcome"]["rounds"]
    assert [rnd["replies"] for rnd in rounds] == ["none", "REPLY-TOKEN-7 the citation is added"]


def test_report_shows_the_diff_and_marks_the_authors_vendor_seat(tmp_path):
    world = _world(tmp_path, {**NEVER, "replies": "Fixed <i>REPLIED</i>."})

    done = _review(world, "note.md", "--rounds", "2", "--author", "claude:claude-haiku-5-5:low")

    assert done.returncode == 0, done.stderr
    report = _report(world)
    assert ("-Line five cites nothing." in report, "+Line five cites [1]." in report) == (True, True)
    assert ("&lt;i&gt;REPLIED&lt;/i&gt;" in report, "<i>REPLIED</i>" in report) == (True, False)
    round_two = report.split("<h3>Round 2")[1].split("</table>")[0]
    marked = [row for row in _rows(round_two, "verdict") if "author" in row]
    assert (len(marked), ">claude<" in marked[0]) == (1, True)


def _git(repo: Path, *argv: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.org", "-c", "init.defaultBranch=main",
                           *argv], cwd=repo, capture_output=True, check=True, env={"PATH": "/usr/bin:/bin",
                                                                                    "HOME": str(repo.parent / "home")})


def _repository(world: Path) -> Path:
    repo = world / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    (repo / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    _git(repo, "add", "calc.py")
    _git(repo, "commit", "-q", "-m", "add")
    (repo / "calc.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    _git(repo, "commit", "-q", "-am", "subtract")
    return repo


def _review_in(world: Path, cwd: Path, *argv: str, stdin: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-m", "orchestrator", "review", *argv], cwd=cwd, env=_env(world),
                          input=stdin, capture_output=True, text=True, check=False, timeout=300)


def test_a_git_range_becomes_the_subject(tmp_path):
    world = _world(tmp_path, DISAGREEING)
    repo = _repository(world)

    done = _review_in(world, repo, "--diff", "HEAD~1..HEAD")

    assert done.returncode == 0, done.stderr
    folder = repo / "change.review"
    assert (folder / "subject" / "change.diff").read_bytes() == _git(repo, "diff", "HEAD~1..HEAD").stdout
    assert (folder / "standard" / "change.md").is_file()


def test_an_empty_diff_is_refused(tmp_path):
    world = _world(tmp_path, DISAGREEING)
    repo = _repository(world)

    done = _review_in(world, repo, "--diff")

    assert done.returncode == 2
    assert "empty" in done.stderr
    assert (_launches(world), (repo / "change.review").exists()) == ([], False)


def test_subject_from_standard_input(tmp_path):
    world = _world(tmp_path, DISAGREEING)

    done = _review_in(world, world, "-", stdin=NOTE)

    assert done.returncode == 0, done.stderr
    assert (world / "stdin.review" / "subject" / "stdin.txt").read_text(encoding="utf-8") == NOTE


PRICED_SEATS = ("--seat", "claude=claude:claude-haiku-5-5:low", "--seat", "codex=codex:gpt-6-luna:low")


def test_report_prices_metered_seats_and_says_unknown_for_an_unpriced_model(tmp_path):
    world = _world(tmp_path, {**DISAGREEING, "usage": True})

    done = _review(world, "note.md", *PRICED_SEATS, "--seat", "gemini=gemini:gemini-4-neon:low")

    assert done.returncode == 0, done.stderr
    rows = {re.search(r"<td>(\w+)</td>", row)[1]: row for row in _rows(_report(world), "usage")}
    assert ("USD" in rows["claude"], "unknown" in rows["claude"], ">26<" in rows["claude"]) == (True, False, True)
    assert ("USD" in rows["codex"], "unknown" in rows["codex"]) == (True, False)
    assert "unknown" in rows["gemini"]
    (total,) = _rows(_report(world), "usage-total")
    assert ("USD" in total, "unknown" in total) == (True, True)


def test_spend_cap_is_passed_through(tmp_path):
    world = _world(tmp_path, {**DISAGREEING, "usage": True})

    capped = _review(world, "note.md", *PRICED_SEATS, "--max-cost-usd", "0")
    unpriced = _review(world, "note.md", "--out", "unpriced.review", "--max-cost-usd", "1")

    assert (capped.returncode, _launches(world)) == (1, [])
    assert "spend_cap_reached" in (world / "note.review" / "run.log").read_text()
    assert (unpriced.returncode, "gemini-4-neon" in unpriced.stderr) == (2, True)
    assert not (world / "unpriced.review").exists()


def test_review_runs_from_an_installed_wheel(tmp_path):
    import os
    import shutil
    source, wheels, venv = tmp_path / "source", tmp_path / "wheels", tmp_path / "venv"
    source.mkdir()
    for name in ("pyproject.toml", "LICENSE.md"):
        shutil.copyfile(REPO / name, source / name)
    shutil.copytree(REPO / "orchestrator", source / "orchestrator", ignore=shutil.ignore_patterns("__pycache__"))
    quiet = {**os.environ, "PIP_NO_INDEX": "1", "PYTHONPATH": "", "PYTHONNOUSERSITE": "1"}
    subprocess.run([sys.executable, "-m", "pip", "wheel", "--no-deps", "--no-build-isolation", "--wheel-dir",
                    str(wheels), str(source)], env=quiet, capture_output=True, check=True)
    subprocess.run([sys.executable, "-m", "venv", "--system-site-packages", str(venv)], capture_output=True, check=True)
    (wheel,) = wheels.glob("*.whl")
    subprocess.run([str(venv / "bin" / "python"), "-m", "pip", "install", "--no-index", "--no-deps", str(wheel)],
                   env=quiet, capture_output=True, check=True)
    world = _world(tmp_path, DISAGREEING)
    env = {**_env(world), "PATH": f"{world / 'bin'}:{venv / 'bin'}:/usr/bin:/bin", "PYTHONPATH": "",
           "PYTHONNOUSERSITE": "1"}

    done = subprocess.run(["orchestrator", "review", "note.md"], cwd=world, env=env, capture_output=True, text=True,
                          check=False, timeout=300)

    assert done.returncode == 0, done.stderr
    assert "split: 2 of 3 do not accept" in _report(world)
    installed = subprocess.run([str(venv / "bin" / "python"), "-c", "import orchestrator; print(orchestrator.__file__)"],
                               cwd=world, env=env, capture_output=True, text=True, check=True)
    assert installed.stdout.startswith(str(venv))


POSITIONS = {"codex": [{"seat": "claude", "finding": 1, "stance": "dispute", "why": "CODEX-DISPUTES <i>the</i> claim"}],
             "gemini": [{"seat": "claude", "finding": 1, "stance": "uphold", "why": "GEMINI-UPHOLDS the claim"}],
             "claude": [{"seat": "claude", "finding": 1, "stance": "uphold", "why": "CLAUDE-OWN-POSITION"}]}


def test_cross_examination_adds_one_launch_per_seat_and_shows_positions(tmp_path):
    world = _world(tmp_path, {**DISAGREEING, "positions": POSITIONS})

    done = _review(world, "note.md", "--cross-examine")

    assert done.returncode == 0, done.stderr
    assert sorted(row["seat"] for row in _launches(world)) == sorted([*SEATS, *SEATS])
    (row,) = [row for row in _rows(_report(world), "passage") if "CLAUDE-ASSERTED" in row]
    assert ("CODEX-DISPUTES" in row, "GEMINI-UPHOLDS" in row) == (True, True)
    assert ("CODEX-DISPUTES &lt;i&gt;the&lt;/i&gt;" in row, "<i>the</i>" in row) == (True, False)


def test_a_seats_position_on_its_own_finding_is_not_shown(tmp_path):
    world = _world(tmp_path, {**DISAGREEING, "positions": POSITIONS})

    done = _review(world, "note.md", "--cross-examine")

    assert done.returncode == 0, done.stderr
    assert "CLAUDE-OWN-POSITION" not in _report(world).split('id="record"')[0]


GUIDE = REPO / "docs" / "review_panel.md"
GUIDE_MARK = re.compile(r"<!-- (file: (?P<file>\S+)|run(?:: exit (?P<exit>\d+))?) -->\n```\w*\n(?P<body>.*?)```", re.S)


def test_guide_commands_run_as_written(tmp_path):
    world = _world(tmp_path, DISAGREEING)
    ran = []
    for block in GUIDE_MARK.finditer(GUIDE.read_text(encoding="utf-8")):
        if block["file"]:
            (world / block["file"]).write_text(block["body"], encoding="utf-8")
            continue
        commands = [line[2:] for line in block["body"].splitlines() if line.startswith("$ orchestrator ")]
        for n, command in enumerate(commands, 1):
            argv = [sys.executable, "-m", "orchestrator", *command.split()[1:]]
            done = subprocess.run(argv, cwd=world, env=_env(world), capture_output=True, text=True, timeout=300)
            expected = int(block["exit"] or 0) if n == len(commands) else 0
            ran.append((command, done.returncode == expected or done.stderr))

    assert ran and all(ok is True for _, ok in ran), ran


MATH_SCRIPT = r"$\text{<script>alert(1)</script>}$"
MATH_LINK = r"$\href{javascript:alert(1)}{x}$"
HOSTILE = (f"{MATH_SCRIPT} {MATH_LINK} <script>alert(2)</script> <img src=x onerror=alert(3)> "
           "![i](javascript:alert(4)) [r][1] <https://evil.example/a> [d](data:text/html,<script>alert(5)</script>) "
           '<svg onload=alert(6)> <meta http-equiv="refresh" content="0;url=https://evil.example"> '
           '<base href="https://evil.example/"> <iframe src="https://evil.example"></iframe>\n\n'
           "[1]: javascript:alert(7)\n")


def _active_markup(report: str) -> list[str]:
    """Everything in the page that could run or load: script-like elements, a `src`, an `href`, an event attribute,
    an `http-equiv` other than the report's own content security policy."""
    from html.parser import HTMLParser

    class Active(HTMLParser):
        found: list[str] = []

        def handle_starttag(self, tag, attrs):
            self.found += [tag] if tag in {"script", "iframe", "base", "object", "embed", "img", "svg"} else []
            for name, value in attrs:
                policy = name == "http-equiv" and (value or "").lower() == "content-security-policy"
                if name in {"src", "href", "action", "srcdoc", "http-equiv"} and not policy or name.startswith("on"):
                    self.found.append(f"{tag} {name}={value}")

    parser = Active()
    parser.feed(report)
    return parser.found


def test_math_in_a_referees_text_puts_no_markup_or_link_in_the_report(tmp_path):
    hostile = verdict(False, f"Summary {MATH_SCRIPT}", finding("major", "claims x = 2", f"Claim {MATH_LINK}"))
    world = _world(tmp_path, {**DISAGREEING, "claude": hostile})

    done = _review(world, "note.md")

    assert done.returncode == 0, done.stderr
    report = _report(world)
    assert "<script" not in report
    assert all(target.startswith("#") for target in re.findall(r'href="([^"]*)"', report))


def test_no_text_a_referee_the_author_the_subject_or_the_standard_wrote_can_run_in_the_report(tmp_path):
    hostile = verdict(False, f"S {HOSTILE}", finding("major", f"Q {HOSTILE}", f"C {HOSTILE}", f"W {HOSTILE}"))
    positions = {seat: [{"seat": "claude", "finding": 1, "stance": "dispute", "why": f"P {HOSTILE}"}]
                 for seat in ("codex", "gemini")}
    world = _world(tmp_path, {**{seat: hostile for seat in SEATS}, "replies": f"R {HOSTILE}", "positions": positions})
    (world / "note.md").write_text(NOTE + HOSTILE, encoding="utf-8")
    (world / "hostile.md").write_text(f"# Standard\n\n1. {HOSTILE}", encoding="utf-8")

    done = _review(world, "note.md", "--standard", "hostile.md", "--rounds", "2", "--cross-examine")

    assert done.returncode == 0, done.stderr
    report = _report(world)
    assert _active_markup(report) == []
    policy = re.match(r'<meta http-equiv="Content-Security-Policy" content="([^"]*)">', report.split("<head>", 1)[1])
    assert sorted(part.strip() for part in policy[1].split(";")) == [
        "base-uri 'none'", "default-src 'none'", "form-action 'none'", "style-src 'unsafe-inline'"]


def _stand_in(world: Path, before: str, inserted: str) -> None:
    """Replace the stand-in of every CLI with one that runs `inserted` just before the line `before`."""
    body = STAND_IN.replace(before, inserted + before, 1)
    assert body != STAND_IN
    for cli in CLIS:
        (world / "bin" / cli).write_text(f"#!{sys.executable}\n" + body, encoding="utf-8")


def test_a_revision_above_the_limit_is_not_reviewed_truncated_in_silence(tmp_path):
    world = _world(tmp_path, NEVER)
    _stand_in(world, 'if seat == "author":\n',
              'if seat == "author":\n'
              '    revision = f"subject/rev-{rounds + 1}.md"\n'
              '    (root / revision).write_text(docs[-1].read_text() + "BIG " * 70000 + "\\nTAILMARK\\n")\n'
              '    Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(\n'
              '        json.dumps({"doc": revision, "replies": "grew"}))\n'
              '    sys.exit(0)\n')

    done = _review(world, "note.md", "--rounds", "2")

    assert done.returncode == 1
    header = _report(world).split('id="verdicts"')[0]
    assert re.search(r"<th>cut short</th><td>[^<]*round 2", header)
    assert [line for line in done.stdout.splitlines() if "round 2" in line and "cut short" in line]


def test_a_diff_range_cannot_pass_an_option_to_git(tmp_path):
    world = _world(tmp_path, DISAGREEING)
    repo = _repository(world)
    victim = world / "victim.txt"
    victim.write_text("precious\n", encoding="utf-8")

    done = _review_in(world, repo, f"--diff=--output={victim}")

    assert done.returncode == 2
    assert (victim.read_text(encoding="utf-8"), (repo / "change.review").exists()) == ("precious\n", False)


def _failed_row(report: str) -> str:
    found = re.search(r"<th>failed</th><td>(.*?)</td>", report)
    return found[1] if found else ""


def test_a_failed_author_is_named_in_the_report(tmp_path):
    world = _world(tmp_path, NEVER)
    _stand_in(world, 'if seat == "author":\n', 'if seat == "author":\n    sys.exit(9)\n')

    done = _review(world, "note.md", "--rounds", "2")

    assert done.returncode == 1
    assert "author after round 1" in _failed_row(_report(world))
    assert [line for line in done.stdout.splitlines() if "author after round 1" in line]


def test_an_author_revision_that_is_not_text_is_named_in_the_report(tmp_path):
    world = _world(tmp_path, NEVER)
    _stand_in(world, 'if seat == "author":\n',
              'if seat == "author":\n'
              '    (root / "subject" / "rev-2.md").write_bytes(b"\\xff\\xfe not text")\n'
              '    Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(\n'
              '        json.dumps({"doc": "subject/rev-2.md", "replies": "binary"}))\n'
              '    sys.exit(0)\n')

    done = _review(world, "note.md", "--rounds", "2")

    assert done.returncode == 1
    assert "utf8" in _failed_row(_report(world)).lower()


def test_a_failed_cross_examination_is_named_in_the_report(tmp_path):
    world = _world(tmp_path, DISAGREEING)
    _stand_in(world, 'if "no_view" in prompt:', 'if "no_view" in prompt:\n    sys.exit(8)\n')

    done = _review(world, "note.md", "--cross-examine")

    assert done.returncode == 1
    assert "cross claude" in _failed_row(_report(world))


def test_a_subject_whose_name_has_a_backslash_is_refused_before_any_folder(tmp_path):
    world = _world(tmp_path, DISAGREEING)
    (world / "draft\\v2.md").write_text(NOTE, encoding="utf-8")

    done = _review(world, "draft\\v2.md", "--out", "d.review")

    assert (done.returncode, (world / "d.review").exists(), "rename" in done.stderr) == (2, False, True)


def _alive(pid: int) -> bool:
    try:
        return Path(f"/proc/{pid}/stat").read_text().split()[2] != "Z"
    except FileNotFoundError:
        return False


@pytest.mark.parametrize("signum", ["SIGTERM", "SIGHUP"])
def test_sigterm_or_sighup_to_the_command_ends_the_seats_and_writes_the_report(tmp_path, signum):
    import os
    import signal
    import time
    world = _world(tmp_path, {**DISAGREEING, "gemini": "hang"})
    review = subprocess.Popen([sys.executable, "-m", "orchestrator", "review", "note.md"], cwd=world, env=_env(world),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    deadline = time.monotonic() + 60
    while not ((world / "kit" / "hanging-gemini").exists()
               and sum(row.get("record") == "committed" for row in _memo(world)) == 2):
        assert time.monotonic() < deadline and review.poll() is None
        time.sleep(0.05)
    hanging = int((world / "kit" / "hanging-gemini").read_text())
    run = [int(pid) for pid in Path(f"/proc/{review.pid}/task/{review.pid}/children").read_text().split()]

    review.send_signal(getattr(signal, signum))
    out, _ = review.communicate(timeout=60)
    deadline = time.monotonic() + 30
    while _alive(hanging) and time.monotonic() < deadline:
        time.sleep(0.1)
    try:
        assert not _alive(hanging)
        assert review.returncode == 128 + getattr(signal, signum)
        assert "orchestrator review --resume note.review" in out
        assert "CLAUDE-ASSERTED value" in _report(world)
    finally:
        for pid in (hanging, *run):       # stop what the command left behind
            if _alive(pid):
                os.kill(pid, signal.SIGKILL)


def test_no_prompts_leaves_a_failed_calls_error_stream_and_the_folders_path_out(tmp_path):
    world = _world(tmp_path, {**DISAGREEING, "gemini": "die"})
    _stand_in(world, 'if step == "die":\n',
              'if step == "die":\n    sys.stderr.write((root / "subject" / "note.md").read_text())\n')
    secret = "".join(f"Confidential line {n} of the manuscript.\n" for n in range(20))
    (world / "note.md").write_text(NOTE + secret, encoding="utf-8")

    done = _review(world, "note.md", "--no-prompts")

    assert done.returncode == 1
    report = _report(world)
    assert ("Confidential line" in report, str(world) in report) == (False, False)


def test_a_pdf_without_text_is_refused_before_any_launch(tmp_path):
    world = _world(tmp_path, DISAGREEING)
    _install(world, "pdftotext", "import sys\nsys.stdout.write('\\f\\n')\n")
    (world / "scan.pdf").write_bytes(b"%PDF-1.4\n")

    done = _review(world, "scan.pdf")

    assert (done.returncode, _launches(world), "scan.pdf" in done.stderr) == (2, [], True)


def test_an_empty_subject_is_refused_before_any_launch(tmp_path):
    world = _world(tmp_path, DISAGREEING)
    (world / "empty.md").write_text("\n \n", encoding="utf-8")

    done = _review(world, "empty.md")

    assert (done.returncode, _launches(world), (world / "empty.review").exists()) == (2, [], False)


def test_a_quote_of_soft_hyphens_only_is_not_located_over_the_whole_document(tmp_path):
    world = _world(tmp_path, {**DISAGREEING, "codex": verdict(False, "x", finding("minor", "­­", "CODEX-SOFT"))})

    done = _review(world, "note.md")

    assert done.returncode == 0, done.stderr
    report = _report(world)
    assert [row for row in _rows(report, "not-found") if "CODEX-SOFT" in row]
    assert not [row for row in _rows(report, "passage") if "CODEX-SOFT" in row]


def test_resume_of_a_folder_whose_run_is_active_refuses_without_rewriting_the_report(tmp_path):
    import time
    world = _world(tmp_path, {**DISAGREEING, "gemini": "wait", "gemini:after": DISAGREEING["gemini"]})
    first = subprocess.Popen([sys.executable, "-m", "orchestrator", "review", "note.md"], cwd=world, env=_env(world),
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        deadline = time.monotonic() + 60
        while sum(row.get("record") == "committed" for row in _memo(world)) < 2:
            assert time.monotonic() < deadline and first.poll() is None
            time.sleep(0.05)

        second = _review(world, "--resume", "note.review")

        assert second.returncode == 2 and "active" in second.stderr
        assert not (world / "note.review" / "report.html").exists()
    finally:
        (world / "kit" / "release").write_text("")
        first.communicate(timeout=120)


def test_not_accepting_with_only_minor_findings_is_not_marked_as_a_contradiction(tmp_path):
    world = _world(tmp_path, {**DISAGREEING, "codex": verdict(False, "Minor only.", finding("minor", "", "CODEX-MINOR"))})

    done = _review(world, "note.md")

    assert done.returncode == 0, done.stderr
    assert [row for row in _rows(_report(world), "verdict") if "contradicts" in row] == []


def test_the_counts_of_a_round_with_a_failed_seat_say_who_delivered(tmp_path):
    world = _world(tmp_path, {**DISAGREEING, "gemini": "die"})

    done = _review(world, "note.md")

    assert done.returncode == 1
    report = _report(world)
    line = "split: 1 of the 2 delivered verdicts do not accept; 1 seat gave no verdict"
    assert (line in report, line in done.stdout) == (True, True)
    assert "gemini no verdict" in report.split('id="disagreement"')[1]


def test_the_terminal_counts_whole_document_findings(tmp_path):
    world = _world(tmp_path, DISAGREEING)

    done = _review(world, "note.md")

    assert done.returncode == 0, done.stderr
    assert [line for line in done.stdout.splitlines() if "1 about the whole document" in line]


def test_a_quote_that_occurs_twice_is_placed_at_its_first_occurrence_and_says_so(tmp_path):
    world = _world(tmp_path, {**DISAGREEING, "codex": verdict(False, "x", finding("minor", "Line", "CODEX-TWICE"))})

    done = _review(world, "note.md")

    assert done.returncode == 0, done.stderr
    (row,) = [row for row in _rows(_report(world), "passage") if "CODEX-TWICE" in row]
    assert ("lines 3–3" in row, "occurs 2 times" in row) == (True, True)


def test_no_prompts_leaves_the_diff_between_rounds_out(tmp_path):
    world = _world(tmp_path, NEVER)

    done = _review(world, "note.md", "--rounds", "2", "--no-prompts")

    assert done.returncode == 0, done.stderr
    report = _report(world)
    assert ("+Line five cites [1]." in report, "-Line five cites nothing." in report) == (False, False)
    assert "Revised after round 1." not in report


def test_a_directory_given_as_the_subject_is_named_as_one(tmp_path):
    world = _world(tmp_path, DISAGREEING)
    (world / "drafts").mkdir()

    done = _review(world, "drafts")

    assert (done.returncode, "is a directory" in done.stderr) == (2, True)


def test_diff_outside_a_repository_prints_one_line(tmp_path):
    world = _world(tmp_path, DISAGREEING)

    done = _review_in(world, world, "--diff")

    assert (done.returncode, len(done.stderr.strip().splitlines())) == (2, 1), done.stderr


def _stances(report: str) -> dict[str, str]:
    """Each seat's stance in the first round's verdict rows of the report."""
    rows = _rows(report.split("<h3>Round 2")[0], "verdict")
    return {re.search(r"<td>(\w+)</td>", row)[1]: re.findall(r"<td>([^<]*)</td>", row)[2].strip() for row in rows}


def test_each_seats_stance_reads_as_its_verdict_in_the_report_and_the_terminal(tmp_path):
    world = _world(tmp_path, DISAGREEING)

    done = _review(world, "note.md")

    assert done.returncode == 0, done.stderr
    assert _stances(_report(world)) == {"claude": "not accept", "codex": "accept", "gemini": "not accept"}
    terminal = {line.split()[2]: line.split()[3] for line in done.stdout.splitlines() if line.startswith("round 1 ")}
    assert terminal == {"claude": "not", "codex": "accept", "gemini": "not"}


def test_a_round_nobody_accepts_says_none_accepts(tmp_path):
    world = _world(tmp_path, NEVER)

    done = _review(world, "note.md")

    assert done.returncode == 0, done.stderr
    assert ("none accepts after 1 round" in _report(world), "none accepts" in done.stdout) == (True, True)


def test_resume_with_no_prompts_leaves_the_subject_out_and_keeps_it_out(tmp_path):
    world = _world(tmp_path, DISAGREEING)
    secret = "".join(f"Confidential line {n} of the manuscript.\n" for n in range(20))
    (world / "note.md").write_text(NOTE + secret, encoding="utf-8")
    assert _review(world, "note.md").returncode == 0

    tightened = _review(world, "--resume", "note.review", "--no-prompts")
    again = _review(world, "--resume", "note.review")

    assert (tightened.returncode, again.returncode) == (0, 0), tightened.stderr
    assert ("Confidential line 7 of" in _report(world), "left out" in _report(world)) == (False, True)


@pytest.mark.parametrize("extra", [["SUBJECT", "note.md"], ["--rounds", "2"], ["--seat", "claude=claude:m"],
                                   ["--cross-examine"], ["--out", "x.review"], ["--standard", "memo"], ["--single-vendor"]])
def test_resume_refuses_an_option_it_would_ignore(tmp_path, extra):
    world = _world(tmp_path, DISAGREEING)
    assert _review(world, "note.md").returncode == 0
    before = (world / "note.review" / "report.html").read_bytes()

    done = _review(world, "--resume", "note.review", *(extra[1:] if extra[0] == "SUBJECT" else extra))

    assert (done.returncode, extra[0] in done.stderr) == (2, True), done.stderr
    assert (world / "note.review" / "report.html").read_bytes() == before


def _start_hanging(world: Path, stdout=subprocess.PIPE, argv=("note.md",), *, env=None) -> tuple[subprocess.Popen, int]:
    """Start a review whose gemini seat hangs; return the command and the hanging seat's pid once the others
    delivered."""
    import time
    review = subprocess.Popen([sys.executable, "-m", "orchestrator", "review", *argv], cwd=world, env=env or _env(world),
                              stdout=stdout, stderr=subprocess.PIPE, text=True)
    deadline = time.monotonic() + 60
    while not ((world / "kit" / "hanging-gemini").exists()
               and sum(row.get("record") == "committed" for row in _memo(world)) == 2):
        assert time.monotonic() < deadline and review.poll() is None
        time.sleep(0.05)
    return review, int((world / "kit" / "hanging-gemini").read_text())


def _ends(pid: int) -> bool:
    """Whether `pid` ends within 30 seconds; kills it when it does not."""
    import os
    import signal
    import time
    deadline = time.monotonic() + 30
    while _alive(pid) and time.monotonic() < deadline:
        time.sleep(0.1)
    if _alive(pid):
        os.kill(pid, signal.SIGKILL)
        return False
    return True


def _engine_pid(review: subprocess.Popen) -> int:
    (pid,) = Path(f"/proc/{review.pid}/task/{review.pid}/children").read_text().split()
    return int(pid)


def test_a_closed_standard_output_ends_the_run_and_its_seats(tmp_path):
    world = _world(tmp_path, {**DISAGREEING, "gemini": "hang"})
    read, write = __import__("os").pipe()
    review, hanging = None, None
    try:
        review, hanging = _start_hanging(world, stdout=write)
        engine = _engine_pid(review)
    finally:
        __import__("os").close(read)
        __import__("os").close(write)
    review.communicate(timeout=60)

    assert (_ends(hanging), _ends(engine)) == (True, True)


def test_sigkill_of_the_command_ends_the_run_and_its_seats(tmp_path):
    import signal
    world = _world(tmp_path, {**DISAGREEING, "gemini": "hang"})
    review, hanging = _start_hanging(world)
    engine = _engine_pid(review)

    review.send_signal(signal.SIGKILL)
    review.communicate(timeout=60)

    assert (_ends(hanging), _ends(engine)) == (True, True)


def test_ctrl_c_twice_mid_round_writes_the_report_and_the_resume_line(tmp_path):
    import signal
    import time
    world = _world(tmp_path, {**DISAGREEING, "gemini": "hang"})
    review, hanging = _start_hanging(world)

    review.send_signal(signal.SIGINT)
    time.sleep(0.8)
    review.send_signal(signal.SIGINT)
    out, err = review.communicate(timeout=60)

    assert (review.returncode, "Traceback" in err, _ends(hanging)) == (130, False, True), err
    assert "orchestrator review --resume note.review" in out
    assert "CLAUDE-ASSERTED value" in _report(world)


def test_interrupted_review_ignores_signals_through_process_shutdown(tmp_path):
    import signal
    world = _world(tmp_path, {**DISAGREEING, "gemini": "hang"})
    # Python resets callable handlers during finalization. Only SIG_IGN survives that reset.
    (world / "sitecustomize.py").write_text("""
import atexit, os, signal, sys
from pathlib import Path

def interrupt_at_exit():
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        if signal.getsignal(sig) is signal.SIG_IGN:
            Path(sig.name).touch()
        os.kill(os.getpid(), sig)

if sys.argv[1:2] == ["review"]:
    atexit.register(interrupt_at_exit)
""")
    review, hanging = _start_hanging(world, env={**_env(world), "PYTHONPATH": f"{world}:{REPO}"})
    review.send_signal(signal.SIGTERM)
    out, err = review.communicate(timeout=60)

    assert (review.returncode, "Traceback" in err, _ends(hanging)) == (143, False, True), err
    assert "orchestrator review --resume note.review" in out
    assert "CLAUDE-ASSERTED value" in _report(world)
    assert all((world / sig.name).exists() for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP))


def test_review_restores_the_callers_signal_handlers(tmp_path):
    world = _world(tmp_path, DISAGREEING)
    script = """
import signal, sys
from types import SimpleNamespace
from orchestrator.cli.main import main

signals = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
signal.signal(signal.SIGTERM, lambda *_: None)
previous = [signal.getsignal(sig) for sig in signals]
assert main(["review", "missing.md"]) == 2
assert [signal.getsignal(sig) for sig in signals] == previous

class InterruptedInput:
    def read(self):
        signal.raise_signal(signal.SIGINT)

sys.stdin = SimpleNamespace(buffer=InterruptedInput())
assert main(["review", "-"]) == 130
assert [signal.getsignal(sig) for sig in signals] == previous
"""
    done = subprocess.run([sys.executable, "-c", script], cwd=world, env=_env(world), capture_output=True,
                          text=True, timeout=60)
    assert done.returncode == 0, done.stderr


def test_a_signal_while_reading_standard_input_ends_the_command_with_no_folder(tmp_path):
    import signal
    import time
    world = _world(tmp_path, DISAGREEING)
    review = subprocess.Popen([sys.executable, "-m", "orchestrator", "review", "-"], cwd=world, env=_env(world),
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    deadline = time.monotonic() + 60
    while not Path(f"/proc/{review.pid}/wchan").read_text().endswith("pipe_read"):     # blocked reading stdin
        assert time.monotonic() < deadline and review.poll() is None
        time.sleep(0.05)

    review.send_signal(signal.SIGINT)
    _, err = review.communicate(timeout=30)

    assert (review.returncode, "Traceback" in err, (world / "stdin.review").exists()) == (130, False, False), err


def test_a_signal_just_after_the_run_directory_appears_leaves_a_resumable_review(tmp_path):
    import signal
    import time
    world = _world(tmp_path, DISAGREEING)
    review = subprocess.Popen([sys.executable, "-m", "orchestrator", "review", "note.md"], cwd=world, env=_env(world),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    deadline = time.monotonic() + 60
    while not list((world / "note.review" / ".orchestrate" / "runs").glob("*")):
        assert time.monotonic() < deadline and review.poll() is None
        time.sleep(0.01)

    review.send_signal(signal.SIGINT)
    out, err = review.communicate(timeout=60)

    assert (review.returncode, "Traceback" in err, "Error" in err) == (130, False, False), err
    assert "orchestrator review --resume note.review" in out
    assert _review(world, "--resume", "note.review").returncode == 0


def test_a_prepared_folder_with_no_run_is_resumable(tmp_path):
    import shutil
    world = _world(tmp_path, DISAGREEING)
    assert _review(world, "note.md").returncode == 0
    shutil.rmtree(world / "note.review" / ".orchestrate")
    (world / "note.review" / "report.html").unlink()

    done = _review(world, "--resume", "note.review")

    assert done.returncode == 0, done.stderr
    assert "CLAUDE-ASSERTED value" in _report(world)


def test_an_interrupted_authors_error_stream_cannot_name_the_failure(tmp_path):
    import signal
    import time
    world = _world(tmp_path, NEVER)
    _stand_in(world, 'if seat == "author":\n',
              'if seat == "author":\n'
              '    sys.stderr.write("[forged_code] AUTHOR-TEXT\\n"); sys.stderr.flush()\n'
              '    (kit / "hanging-author").write_text(str(os.getpid())); time.sleep(600)\n')
    review = subprocess.Popen([sys.executable, "-m", "orchestrator", "review", "note.md", "--rounds", "2",
                               "--no-prompts"], cwd=world, env=_env(world), stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True)
    deadline = time.monotonic() + 60
    while not (world / "kit" / "hanging-author").exists():
        assert time.monotonic() < deadline and review.poll() is None
        time.sleep(0.05)
    author = int((world / "kit" / "hanging-author").read_text())

    review.send_signal(signal.SIGINT)
    out, _ = review.communicate(timeout=60)

    assert (review.returncode, _ends(author)) == (130, True)
    report = _report(world)
    assert ("AUTHOR-TEXT" in report, "AUTHOR-TEXT" in out) == (False, False)
    assert "interrupted" in _failed_row(report)


def test_a_revision_name_chosen_by_the_author_cannot_forge_a_terminal_line(tmp_path):
    world = _world(tmp_path, NEVER)
    _stand_in(world, 'if seat == "author":\n',
              'if seat == "author":\n'
              '    revision = "subject/r\\nround 9  claude   accept FORGED\\r.md"\n'
              '    (root / revision).write_text(docs[-1].read_text() + "More.\\n")\n'
              '    Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(\n'
              '        json.dumps({"doc": revision, "replies": "renamed"}))\n'
              '    sys.exit(0)\n')

    done = _review(world, "note.md", "--rounds", "2")

    assert ("\r" in done.stdout, [line for line in done.stdout.splitlines() if line.startswith("round 9")]) == (False, [])


def test_the_resume_line_quotes_a_folder_name_for_the_shell(tmp_path):
    world = _world(tmp_path, {**DISAGREEING, "gemini": "die"})

    done = _review(world, "note.md", "--out", "my $(review)")

    assert done.returncode == 1
    assert "orchestrator review --resume 'my $(review)'" in done.stdout
    assert "orchestrator review --resume &#x27;my $(review)&#x27;" in _report(world, "my $(review)")


def test_an_empty_link_or_image_in_a_referees_text_gives_no_link_or_image(tmp_path):
    world = _world(tmp_path, {**DISAGREEING, "claude": verdict(False, "See [e]() and ![i]().")})

    done = _review(world, "note.md")

    assert done.returncode == 0, done.stderr
    report = _report(world)
    assert ("<a " in report, "<img" in report, "[e]()" in report) == (False, False, True)


@pytest.mark.parametrize(("cost", "text"), [(0.0133, "at least USD 0.0133"), (0.5, "at least USD 0.5000"),
                                            (3.871, "at least USD 3.87"), (0.0000209, "at least USD 0.000021")])
def test_a_priced_cost_below_a_dollar_shows_four_decimals(cost, text):
    from orchestrator.observability.review_report import cost_text

    assert cost_text({"cost_usd": cost, "partial": True}) == text
