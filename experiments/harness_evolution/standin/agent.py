"""Stand-in for the `claude` and `codex` CLIs with scripted pass rates (`world.prepare` installs it under both
names, with the running interpreter as its first line). No model is called.

A call's role is read from the field names of the prompt's output contract: steps -> plan, detail -> implement,
cause -> repair, findings -> review. What the call does to the task's state file `work.json` ({"visible": bool,
"hidden": bool}; the visible check reads the first, the hidden verifier the second) is drawn from the world file
$HEVO_WORLD (world.py documents its fields) with a generator seeded by the world's seed, $HEVO_TASK, $HEVO_TRIAL and
the call's number in the run, so one trial repeats exactly and two trials differ. The call appends one line to
$HEVO_CALLS, writes its typed result to $ORCHESTRATOR_OUTPUT_BUNDLE_PATH and prints the CLI's metered stream with the
token counts the world gives the role, so the run's usage is recorded and priced like a real call's.
"""
import fcntl, json, os, random, sys
from pathlib import Path

ROLES = (("steps", "plan"), ("detail", "implement"), ("cause", "repair"), ("findings", "review"))
cli, argv = Path(sys.argv[0]).name, sys.argv[1:]
opt = lambda flag: argv[argv.index(flag) + 1] if flag in argv else ""
prompt = sys.stdin.read()
model = opt("--model")
effort = opt("--effort") or next((a.split("=", 1)[1] for a in argv if a.startswith("model_reasoning_effort=")), "")
shape = prompt.rsplit("## Output Contract", 1)[-1]
role = next(name for field, name in ROLES if f'"{field}"' in shape)

world = json.loads(Path(os.environ["HEVO_WORLD"]).read_text())
task, trial = os.environ["HEVO_TASK"], os.environ["HEVO_TRIAL"]
with open(os.environ["HEVO_CALLS"], "a+") as log:      # the call's number, counted under a lock
    fcntl.flock(log, fcntl.LOCK_EX)
    log.seek(0); k = len(log.read().splitlines()) + 1
    log.write(json.dumps({"k": k, "cli": cli, "model": model, "effort": effort, "role": role}) + "\n"); log.flush()
rng = random.Random(f"{world['seed']}|{task}|{trial}|{k}")
family = world["families"][world["tasks"][task]["family"]]
ease = 1.0 - world["tasks"][task]["difficulty"]
skill = world["skill"][model] * world["effort"][effort]
state = Path("work.json")
work = json.loads(state.read_text()) if state.exists() else {"visible": False, "hidden": False}

if role == "plan":
    result = {"summary": "a plan", "steps": "PLAN-STEPS edit the module, then its caller"}
elif role == "review":
    right = rng.random() < family["review_accuracy"] * min(1.0, skill / 0.5)
    ok = work["hidden"] if right else not work["hidden"]
    result = {"ok": ok, "findings": "" if ok else "FINDINGS the change misses a required behaviour"}
elif role == "implement" and "FINDINGS" in prompt:      # a revision after a review
    if not work["hidden"] and rng.random() < min(0.95, family["fix"] * skill / 0.5):
        work = {"visible": True, "hidden": True}
    result = {"summary": "revised", "detail": "addressed the findings"}
elif role == "implement":
    p = min(0.95, skill * ease + (family["plan_bonus"] if "PLAN-STEPS" in prompt else 0.0))
    draw = rng.random()
    work = ({"visible": True, "hidden": True} if draw < p else
            {"visible": True, "hidden": False} if draw < p + (1 - p) * family["near_miss"] else
            {"visible": False, "hidden": False})
    result = {"summary": "implemented", "detail": "changed the module"}
else:                                                    # repair, given the visible check's output
    if not work["visible"] and rng.random() < min(0.95, family["fix"] * skill / 0.5):
        work = {"visible": True, "hidden": rng.random() >= family["near_miss"]}
    result = {"summary": "repaired", "cause": "an off-by-one in the module"}
state.write_text(json.dumps(work))
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps(result))

tin, tout = world["tokens"][role]
emit = lambda event: print(json.dumps(event), flush=True)
if cli == "claude":
    emit({"type": "system", "subtype": "init", "session_id": "stand-in", "model": model})
    emit({"type": "assistant", "session_id": "stand-in", "message": {"model": model, "id": f"msg_{k}", "role": "assistant",
          "content": [{"type": "text", "text": f"{role} done"}], "usage": {"input_tokens": tin, "output_tokens": tout,
          "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}}})
    emit({"type": "result", "subtype": "success", "is_error": False, "session_id": "stand-in", "result": f"{role} done",
          "total_cost_usd": 0.0, "modelUsage": {model: {"inputTokens": tin, "outputTokens": tout,
          "cacheReadInputTokens": 0, "cacheCreationInputTokens": 0}}})
else:
    emit({"type": "thread.started", "thread_id": "stand-in"}); emit({"type": "turn.started"})
    emit({"type": "item.completed", "item": {"type": "agent_message", "text": f"{role} done"}})
    emit({"type": "turn.completed", "usage": {"input_tokens": tin, "cached_input_tokens": 0, "cache_write_input_tokens": 0,
                                                "output_tokens": tout}})
