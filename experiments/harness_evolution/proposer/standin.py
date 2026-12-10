"""Stand-in author for the proposer smoke's rehearsal and tests: installed as `claude`, `codex` and `agy` (with the
running interpreter as its first line) in a directory beside a `plan.json`. No model is called.

  --version             prints "stand-in"
  codex login status    prints a ChatGPT login line (stand-in)
  agy usage             prints the two Gemini quota lines, at the plan's `quota` percent (default 90)
  a model call          reads the prompt (stdin; `agy`: the `-p` argument), finds its job from its working directory
                        (`calls/<author>/<nn>/ws`), and does what the plan's entry `"<author>/<nn>"` says:
                          child   "parent" (default: copy parent.orc), "none" (write nothing), or any other string,
                                  written as out/child.orc
                          model   the model name its metered stream reports (default: the `--model` it was given)
                          limit   true: print a usage-limit line and exit 1
                          crash   true: exit 3 with no output (an unmetered call)
                          exit    N: exit N after the metered stream (a metered failure)
                          silent  true: write the result, print no stream and exit 0 (broken metering)
                        then writes the typed result to $ORCHESTRATOR_OUTPUT_BUNDLE_PATH and prints the CLI's
                        metered stream (formats as in the orchestrator's transports), so usage is recorded.
"""
import json
import os
import shutil
import sys
from pathlib import Path

cli, argv = Path(sys.argv[0]).name, sys.argv[1:]
plan = json.loads(Path(__file__).with_name("plan.json").read_text())
if argv == ["--version"]:
    print(f"{cli} stand-in")
    sys.exit(0)
if argv == ["login", "status"]:
    print("Logged in using ChatGPT (stand-in)")
    sys.exit(0)
if argv == ["usage"]:
    quota = plan.get("quota", 90)
    print(f"Gemini Models\tWeekly Limit Remaining\t{quota}%\t2026-12-12T21:58:59Z")
    print(f"Gemini Models\tFive Hour Limit Remaining\t{quota}%\t2026-12-09T23:00:00Z")
    sys.exit(0)

opt = lambda flag: argv[argv.index(flag) + 1] if flag in argv else ""  # noqa: E731
prompt = opt("-p") if cli == "agy" else sys.stdin.read()
ws = Path.cwd()
job = plan.get("jobs", {}).get(f"{ws.parent.parent.name}/{ws.parent.name}", {})
if job.get("crash"):
    sys.exit(3)
if job.get("limit"):
    print("You've hit your usage limit. It resets at 11pm.", file=sys.stderr)
    print(json.dumps({"type": "result", "subtype": "error", "is_error": True,
                      "result": "You've hit your usage limit"}), flush=True)
    sys.exit(1)

child = job.get("child", "parent")
if child == "parent":
    shutil.copyfile("parent.orc", "out/child.orc")
elif child != "none":
    Path("out/child.orc").write_text(child)
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(
    json.dumps({"child": "out/child.orc", "rationale": "a stand-in's proposal"}))

if job.get("silent"):
    sys.exit(0)
model, tin, tout = job.get("model") or opt("--model"), 20000, 3000
emit = lambda event: print(json.dumps(event), flush=True)  # noqa: E731
if cli == "claude":
    emit({"type": "system", "subtype": "init", "session_id": "stand-in", "model": model})
    emit({"type": "assistant", "session_id": "stand-in", "message": {
        "model": model, "id": "msg_1", "role": "assistant", "content": [{"type": "text", "text": "done"}],
        "usage": {"input_tokens": tin, "output_tokens": tout, "cache_read_input_tokens": 0,
                  "cache_creation_input_tokens": 0}}})
    emit({"type": "result", "subtype": "success", "is_error": False, "session_id": "stand-in", "result": "done",
          "total_cost_usd": 0.0, "modelUsage": {model: {"inputTokens": tin, "outputTokens": tout,
                                                        "cacheReadInputTokens": 0, "cacheCreationInputTokens": 0}}})
elif cli == "codex":
    emit({"type": "thread.started", "thread_id": "stand-in"})
    emit({"type": "turn.started"})
    emit({"type": "item.completed", "item": {"type": "agent_message", "text": "done"}})
    emit({"type": "turn.completed", "usage": {"input_tokens": tin, "cached_input_tokens": 0,
                                              "cache_write_input_tokens": 0, "output_tokens": tout}})
else:
    tokens = {"input_tokens": tin, "output_tokens": tout, "thinking_tokens": 0, "cache_read_tokens": 0,
              "total_tokens": tin + tout}
    emit({"event": "init", "conversation_id": "stand-in",
          "init": {"model": model, "permission_mode": "always-proceed"}})
    emit({"event": "step_update", "step_update": {"conversation_id": "stand-in", "step_index": 0, "state": "DONE",
                                                  "step_type": "user_input"}})
    emit({"event": "step_update", "step_update": {"conversation_id": "stand-in", "step_index": 1, "state": "DONE",
                                                  "step_type": "agent_response", "text_delta": "done\n",
                                                  "duration_seconds": 0.1, "usage": tokens}})
    emit({"event": "result", "result": {"conversation_id": "stand-in", "status": "SUCCESS", "response": "done\n",
                                        "duration_seconds": 0.1, "num_turns": 1, "usage": tokens}})
sys.exit(job.get("exit", 0))
