"""Public CLI coverage for native provider slash calls with closed-path stand-ins."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import time

import pytest

from tests.test_resume_live_attempt import running
from tests.test_workflow_evaluated_provider_usage import _attempts, _env, _memo, _orchestrator


def _workspace(root: Path, provider: str, source: str) -> Path:
    root.mkdir()
    (root / "main.orc").write_text(source, encoding="utf-8")
    (root / "providers.json").write_text(json.dumps({f"providers.{provider}": provider}), encoding="utf-8")
    (root / "bin").mkdir()
    return root


CODEX_CHAIN = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
  (defmodule main) (export run)
  (defprompt chat-prompt (:fills (text :text)) -> String "{text}")
  (defproc review ((p Provider) (focus String)) -> String (p /review focus))
  (defworkflow run () -> String
    (let* ((reviewed (review providers.codex "focus ${MODEL}\\n--flag"))
           (chat (provider-result providers.codex :prompt (chat-prompt :text reviewed)))
           (skilled (providers.codex /skill:triage chat)))
      skilled)))'''


CODEX_STANDIN = r'''import json, os, sys
from pathlib import Path
argv = sys.argv[1:]
incoming = sys.stdin.buffer.read().decode("utf-8")
calls = Path("calls.jsonl")
index = len(calls.read_text().splitlines()) if calls.exists() else 0
has_output = "ORCHESTRATOR_OUTPUT_BUNDLE_PATH" in os.environ
with calls.open("a", encoding="utf-8") as log:
    log.write(json.dumps({"argv": argv, "input": incoming, "has_output": has_output,
        "prompt_path": os.environ.get("ORCHESTRATOR_ATTEMPT_PROMPT_PATH")}) + "\n")
if argv[:2] == ["exec", "review"]:
    answer = "reviewed"
elif has_output:
    answer = "chat"
    Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps(answer), encoding="utf-8")
else:
    answer = "final"
def emit(row):
    print(json.dumps(row))
emit({"type": "thread.started", "thread_id": "00000000-0000-4000-8000-000000000002"})
emit({"type": "item.completed", "item": {"id": f"item_{index}", "type": "agent_message", "text": answer}})
if index != 2:  # The first skill attempt must not pass without a terminal event.
    emit({"type": "turn.completed", "usage": {"input_tokens": 11, "cached_input_tokens": 5,
          "cache_write_input_tokens": 0, "output_tokens": 7, "reasoning_output_tokens": 0}})
'''


def test_resume_refuses_a_surviving_native_attempt_before_launching_another(tmp_path):
    source = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
      (defmodule main) (export run)
      (defworkflow run () -> String (providers.codex /review)))'''
    root = _workspace(tmp_path / "ws", "codex", source)
    standin = root / "bin" / "codex"
    standin.write_text(f"#!{sys.executable}\n" + r'''import json, os, time
from pathlib import Path
if os.environ.get("STANDIN_BLOCK") == "1":
    child = os.fork()
    if child == 0:
        ready = Path("live-peer.pending")
        ready.write_text(json.dumps({"pids": [os.getppid(), os.getpid()],
            "prompt_path": os.environ.get("ORCHESTRATOR_ATTEMPT_PROMPT_PATH"),
            "has_output": "ORCHESTRATOR_OUTPUT_BUNDLE_PATH" in os.environ}))
        ready.replace("live-peer.json")
        deadline = time.monotonic() + 90
        while not Path("release-peer").exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        os._exit(0)
    os.waitpid(child, 0)
    raise SystemExit(0)
''' + CODEX_STANDIN, encoding="utf-8")
    standin.chmod(0o700)
    marker = root / "live-peer.json"
    pids = []
    with subprocess.Popen([sys.executable, "-m", "orchestrator", "run", "main.orc", "--no-chat"],
                          cwd=root, env=_env(root, block="1"), stdout=subprocess.DEVNULL,
                          stderr=subprocess.PIPE, text=True) as coordinator:
        try:
            deadline = time.monotonic() + 30
            while not marker.exists() and coordinator.poll() is None and time.monotonic() < deadline:
                time.sleep(0.02)
            assert marker.exists(), "native stand-in did not launch"
            peer = json.loads(marker.read_text(encoding="utf-8"))
            pids = peer["pids"]
            coordinator.kill()
            coordinator.communicate(timeout=30)
            assert all(running(pid) for pid in pids)

            (run_root,) = (root / ".orchestrate" / "runs").iterdir()
            (attempt,) = _attempts(root)
            memo = (run_root / "memo.jsonl").read_bytes()
            refused = _orchestrator(root, "resume", run_root.name)

            assert refused.returncode == 2 and "[resume_attempt_process_alive]" in refused.stderr, refused.stderr
            kill_line = next(line for line in refused.stderr.splitlines() if " && kill " in line)
            assert sorted(map(int, kill_line.split(" && kill ")[1].split())) == sorted(pids)
            assert "attempt 1" in refused.stderr and not (root / "calls.jsonl").exists()
            assert (run_root / "memo.jsonl").read_bytes() == memo
            assert peer["prompt_path"] == str(attempt / "prompt.txt") and not peer["has_output"]
        finally:
            if coordinator.poll() is None:
                coordinator.kill()
            (root / "release-peer").touch()
            deadline = time.monotonic() + 10
            while any(running(pid) for pid in pids) and time.monotonic() < deadline:
                time.sleep(0.02)

    assert not any(running(pid) for pid in pids)
    resumed = _orchestrator(root, "resume", run_root.name)
    assert resumed.returncode == 0, resumed.stderr
    assert [attempt.name for attempt in _attempts(root)] == ["attempt-1", "attempt-2"]
    assert json.loads(resumed.stdout.splitlines()[-1]) == "reviewed"


@pytest.mark.parametrize("flags", [[], ["--dry-run"]])
def test_unsupported_command_on_a_later_branch_stops_before_any_launch(tmp_path, flags):
    source = '''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
      (defmodule main) (export run)
      (defworkflow run ((focus String)) -> String
        (if (= focus "") (providers.codex /review) (providers.codex /compact))))'''
    root = _workspace(tmp_path / "ws", "codex", source)
    result = _orchestrator(root, "run", "main.orc", "--input", "focus=", *flags)
    assert result.returncode == 2 and "[provider_slash_unsupported]" in result.stderr, result.stderr
    assert "/compact" in result.stderr
    assert not list((root / ".orchestrate" / "runs").glob("*"))


def test_public_cli_codex_review_chat_skill_and_resume_keep_string_lineage(tmp_path):
    root = _workspace(tmp_path / "ws", "codex", CODEX_CHAIN)
    standin = root / "bin" / "codex"
    standin.write_text(f"#!{sys.executable}\n" + CODEX_STANDIN, encoding="utf-8")
    standin.chmod(0o700)

    compiled = _orchestrator(root, "compile", "main.orc", "--source-root", ".",
                             "--provider-externs-file", "providers.json")
    assert compiled.returncode == 0, compiled.stderr

    first = _orchestrator(root, "run", "main.orc", "--source-root", ".",
                          "--provider-externs-file", "providers.json")
    assert first.returncode == 1, first.stderr
    (run_root,) = (root / ".orchestrate" / "runs").iterdir()
    rows = _memo(root)
    committed = [row for row in rows if row["record"] == "committed"]
    assert [row["value"] for row in committed] == ["reviewed", "chat"]
    saved = {row["result_path"]: (run_root / row["result_path"]).read_bytes() for row in committed}
    calls = [json.loads(line) for line in (root / "calls.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(_attempts(root)) == 3
    assert calls[0]["argv"][:2] == ["exec", "review"] and calls[0]["argv"][-1] == "-"
    assert "--json" in calls[0]["argv"] and calls[0]["input"] == "focus ${MODEL}\n--flag"
    assert not calls[0]["has_output"]
    assert calls[1]["has_output"] and "reviewed" in calls[1]["input"]
    assert calls[1]["argv"][:2] == ["exec", "--json"]
    assert calls[2]["argv"][:2] == ["exec", "--json"] and calls[2]["input"] == "$triage chat"
    assert not calls[2]["has_output"]

    review_attempt = next(path for path in _attempts(root)
                          if (path / "prompt.txt").read_text(encoding="utf-8").startswith("/review "))
    assert calls[0]["prompt_path"] == str(review_attempt / "prompt.txt")
    assert calls[1]["prompt_path"] is None
    review_usage = json.loads((review_attempt / "usage.json").read_text(encoding="utf-8"))
    assert review_usage["complete"] is False and review_usage["reason"] == "codex_review"

    resumed = _orchestrator(root, "resume", run_root.name)
    assert resumed.returncode == 0, resumed.stderr
    calls = [json.loads(line) for line in (root / "calls.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(calls) == 4
    assert [call["input"] for call in calls[2:]] == ["$triage chat", "$triage chat"]
    assert calls[1]["has_output"] and "reviewed" in calls[1]["input"]
    assert len(_attempts(root)) == 4
    assert {path: (run_root / path).read_bytes() for path in saved} == saved
    terminal = _memo(root)[-1]
    assert terminal["record"] == "terminal" and terminal["value"] == "final"
    skill_attempts = [path for path in _attempts(root)
                      if (path / "prompt.txt").read_text(encoding="utf-8").startswith("/skill:triage ")]
    assert [call["prompt_path"] for call in calls[2:]] == [str(path / "prompt.txt") for path in skill_attempts]
    skill_usage = [json.loads((path / "usage.json").read_text(encoding="utf-8")) for path in skill_attempts]
    assert any(row.get("complete") is True and row.get("reason") is None for row in skill_usage)


@pytest.mark.parametrize(("provider", "slash"), [
    ("claude", "/plugin:skill"),
    ("claude", "/unavailable"),
    ("agy", "/plugin:skill"),
    ("pi", "/repo:template.v2"),
])
def test_public_cli_routes_literal_slash_input_through_native_transports(tmp_path, provider, slash):
    model = ' :model "pi-test"' if provider == "pi" else ""
    source = f'''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
      (defmodule main) (export run)
      (defworkflow run () -> String
        (providers.{provider} {slash} "literal ${{MODEL}}\\n--tools"{model})))'''
    root = _workspace(tmp_path / provider, provider, source)
    standin = root / "bin" / provider
    prompt = slash + " literal ${MODEL}\n--tools"
    rows = {
        "claude": [
            {"type": "system", "subtype": "init", "session_id": "s", "slash_commands": ["plugin:skill"]},
            {"type": "result", "subtype": "success", "is_error": False, "result": "native reply",
             "session_id": "s"},
        ],
        "agy": [
            {"event": "step_update", "conversation_id": "s", "step_update": {
                "step_type": "agent_response", "text_delta": "native reply"}},
            {"event": "result", "conversation_id": "s", "result": {"status": "SUCCESS", "response": "native reply"}},
        ],
        "pi": [
            {"type": "session", "version": 3, "id": "00000000-0000-4000-8000-000000000003", "cwd": "/synthetic"},
            {"type": "agent_start"}, {"type": "message_start", "message": {"role": "assistant"}},
            {"type": "message_end", "message": {"role": "assistant", "content": [
                {"type": "text", "text": "native reply"}], "stopReason": "stop"}},
            {"type": "agent_end", "messages": []}, {"type": "agent_settled"},
        ],
    }[provider]
    standin.write_text(f"#!{sys.executable}\n" + r'''import json, os, sys
from pathlib import Path
argv = sys.argv[1:]
incoming = sys.stdin.buffer.read().decode("utf-8")
Path("calls.jsonl").write_text(json.dumps({"argv": argv, "input": incoming,
    "has_output": "ORCHESTRATOR_OUTPUT_BUNDLE_PATH" in os.environ,
    "prompt_path": os.environ.get("ORCHESTRATOR_ATTEMPT_PROMPT_PATH")}), encoding="utf-8")
for row in json.loads(os.environ["STANDIN_ROWS"]):
    print(json.dumps(row))
''', encoding="utf-8")
    standin.chmod(0o700)

    result = _orchestrator(root, "run", "main.orc", "--source-root", ".",
                           "--provider-externs-file", "providers.json", rows=json.dumps(rows))
    if slash == "/unavailable":
        assert result.returncode == 1 and "[provider_slash_unsupported]" in result.stderr, result.stderr
        assert not list(root.rglob("result.json"))
        return
    assert result.returncode == 0, result.stderr
    (call,) = [json.loads(line) for line in (root / "calls.jsonl").read_text(encoding="utf-8").splitlines()]
    (attempt,) = _attempts(root)
    assert call["prompt_path"] == str(attempt / "prompt.txt")
    assert not call["has_output"]
    if provider == "pi":
        assert call["input"] == prompt
        assert "--no-prompt-templates" not in call["argv"] and "--no-skills" in call["argv"]
    else:
        assert prompt in call["argv"]
    assert json.loads(result.stdout.splitlines()[-1]) == "native reply"
