#!/usr/bin/env python3
"""Opt-in subscription reader. One tool-free call in the private event directory."""

import json
import os
from pathlib import Path
import subprocess
import sys

from experiments.tb_reviewers import streams
from orchestrator.providers import pricing, usage


MODEL = "claude-sonnet-5-5"
LIMIT = 0.75
FIELDS = "action key rule_path rule_quote guide_path guide_quote reason".split()
SCHEMA = dict(type="object", required=FIELDS, additionalProperties=False,
              properties={key: {"type": "string"} for key in FIELDS})
SCHEMA["properties"]["action"]["enum"] = ["REVIEW", "WAIT", "CLOSED", "QUIET"]


def main():
    request = json.load(sys.stdin)
    prompt = request["prompt"] + "\n" + json.dumps(request["packet"], ensure_ascii=False)
    env = {k: os.environ[k] for k in ("PATH", "HOME", "USER", "LANG", "TERM") if k in os.environ}
    auth = json.loads(subprocess.check_output(["claude", "auth", "status", "--json"], env=env))
    if not auth.get("loggedIn") or auth.get("authMethod") != "claude.ai" or not auth.get("subscriptionType"):
        raise SystemExit("Subscription login required")
    command = [
        "claude", "-p", "--output-format", "stream-json", "--verbose", "--model", MODEL,
        "--effort", "high", "--tools", "", "--restricted", "--permission-mode", "dontAsk",
        "--permission-prompts", "none", "--strict-mcp-config", "--disable-slash-commands",
        "--no-session-persistence", "--max-budget-usd", str(LIMIT),
        "--system-prompt", "Use only supplied evidence. Return the requested JSON. No tools.",
        "--json-schema", json.dumps(SCHEMA),
    ]
    raw = Path("reader.jsonl")
    with raw.open("xb") as stream:
        process = subprocess.run(command, input=prompt.encode(), stdout=stream, env=env, timeout=300)
    data = raw.read_bytes()
    meter = usage.usage_from_stdout("claude_stream_json_stdout", data, model=MODEL)
    charge = pricing.cap_cost(meter, pricing.load_price_table())
    Path("usage.json").write_text(json.dumps(dict(meter=meter, charge=charge)), encoding="utf-8")
    events = [json.loads(line) for line in data.splitlines() if line.strip()]
    if streams.usage_limit("claude", events, "") or streams.paid_usage("claude", events):
        raise SystemExit("Subscription unavailable. Stop and inspect the receipt.")
    process.check_returncode()
    if not charge or charge > LIMIT or {row["model"] for row in meter["rows"]} != {MODEL}:
        raise SystemExit("Unexpected model or missing or excessive priced usage")
    last = events[-1]
    if last["type"] != "result" or last["subtype"] != "success" or last.get("is_error"):
        raise SystemExit("No successful delivery")
    print(json.dumps(last["structured_output"]))


if __name__ == "__main__":
    main()
