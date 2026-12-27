"""Public CLI coverage for native provider slash calls with closed-path stand-ins."""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

from tests.test_workflow_evaluated_provider_usage import _attempts, _memo, _orchestrator


def _workspace(root: Path, provider: str, source: str) -> Path:
    root.mkdir()
    (root / "main.orc").write_text(source, encoding="utf-8")
    (root / "providers.json").write_text(json.dumps({f"providers.{provider}": provider}), encoding="utf-8")
    (root / "bin").mkdir()
    return root


CODEX_CHAIN = '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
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
    log.write(json.dumps({"argv": argv, "input": incoming, "has_output": has_output}) + "\n")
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
    skill_usage = [json.loads((path / "usage.json").read_text(encoding="utf-8")) for path in skill_attempts]
    assert any(row.get("complete") is True and row.get("reason") is None for row in skill_usage)


CLAUDE_USAGE = {"inputTokens": 11, "outputTokens": 7, "cacheReadInputTokens": 5,
                "cacheCreationInputTokens": 3, "costUSD": 0.25}
AGY_USAGE = {"input_tokens": 10, "output_tokens": 3, "thinking_tokens": 2,
             "cache_read_tokens": 4, "total_tokens": 13}
PI_USAGE = {"input": 10, "output": 3, "cacheRead": 5, "cacheWrite": 2,
            "cost": {"total": 0.02}}


@pytest.mark.parametrize(("provider", "slash", "protocol"), [
    ("claude", "/plugin:skill", "claude"),
    ("agy", "/plugin:skill", "agy"),
    ("pi", "/repo:template.v2", "pi"),
])
def test_public_cli_routes_literal_slash_input_through_native_transports(tmp_path, provider, slash, protocol):
    model = ' :model "pi-test"' if provider == "pi" else ""
    source = f'''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
      (defmodule main) (export run)
      (defworkflow run () -> String
        (providers.{provider} {slash} "literal ${{MODEL}}\\n--tools"{model})))'''
    root = _workspace(tmp_path / provider, provider, source)
    standin = root / "bin" / provider
    prompt = slash + " literal ${MODEL}\n--tools"
    rows = {
        "claude": [
            {"type": "system", "subtype": "init", "session_id": "00000000-0000-4000-8000-000000000001"},
            {"type": "assistant", "session_id": "00000000-0000-4000-8000-000000000001",
             "message": {"id": "msg_1", "model": "claude-haiku-5-5", "content": [
                 {"type": "text", "text": "native reply"}], "usage": {
                     "input_tokens": 11, "output_tokens": 7, "cache_read_input_tokens": 5,
                     "cache_creation_input_tokens": 3}}},
            {"type": "result", "subtype": "success", "is_error": False, "result": "native reply",
             "session_id": "00000000-0000-4000-8000-000000000001", "total_cost_usd": 0.25,
             "modelUsage": {"claude-haiku-5-5": CLAUDE_USAGE}},
        ],
        "agy": [
            {"event": "step_update", "conversation_id": "conversation-1", "step_update": {
                "step_type": "agent_response", "text_delta": "native reply", "usage": AGY_USAGE}},
            {"event": "result", "conversation_id": "conversation-1", "result": {
                "status": "SUCCESS", "response": "native reply", "conversation_id": "conversation-1",
                "num_turns": 1, "usage": AGY_USAGE}},
        ],
        "pi": [
            {"type": "session", "version": 3, "id": "00000000-0000-4000-8000-000000000003", "cwd": "/synthetic"},
            {"type": "agent_start"}, {"type": "message_start", "message": {"role": "assistant"}},
            {"type": "message_end", "message": {"role": "assistant", "content": [
                {"type": "text", "text": "native reply"}], "stopReason": "stop", "model": "pi-model",
                "usage": PI_USAGE}},
            {"type": "agent_end", "messages": []}, {"type": "agent_settled"},
        ],
    }[protocol]
    standin.write_text(f"#!{sys.executable}\n" + r'''import json, os, sys
from pathlib import Path
argv = sys.argv[1:]
incoming = sys.stdin.buffer.read().decode("utf-8")
Path("calls.jsonl").write_text(json.dumps({"argv": argv, "input": incoming,
    "has_output": "ORCHESTRATOR_OUTPUT_BUNDLE_PATH" in os.environ}), encoding="utf-8")
for row in json.loads(os.environ["STANDIN_ROWS"]):
    print(json.dumps(row))
''', encoding="utf-8")
    standin.chmod(0o700)

    result = _orchestrator(root, "run", "main.orc", "--source-root", ".",
                           "--provider-externs-file", "providers.json", rows=json.dumps(rows))
    assert result.returncode == 0, result.stderr
    (call,) = [json.loads(line) for line in (root / "calls.jsonl").read_text(encoding="utf-8").splitlines()]
    assert not call["has_output"]
    if provider == "pi":
        assert call["input"] == prompt
        assert "--no-prompt-templates" not in call["argv"] and "--no-skills" in call["argv"]
    else:
        assert prompt in call["argv"]
    assert json.loads(result.stdout.splitlines()[-1]) == "native reply"
