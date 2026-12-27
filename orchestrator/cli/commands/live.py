"""Headless owner controls for a checked managed occurrence."""

from dataclasses import asdict
import json
from pathlib import Path
import sys
from uuid import uuid4

from orchestrator._common.safe_tree import SafeTreeError
from orchestrator.workflow.evaluated.live_control import Control, Decision, decode, report_live, submit
from orchestrator.workflow.evaluated.live_protocol import MAX_BYTES
from orchestrator.workflow.evaluated.views import _capture_evaluated_run

from .human_input import _run_root


def _command(args, run, payload):
    nonce = args.nonce if args.nonce is not None else uuid4().hex
    with _capture_evaluated_run(run) as capture:
        live = report_live(capture, capture.files, workspace=Path.cwd())
    if live is None or live["generation"] is None:
        return Decision(nonce, "stale")
    # The writer can replay this exact selection even after the report key rotates.
    return submit(run, Control(live["generation"], nonce, args.live_action, args.key, payload), selection=True)


def live_command(args):
    try:
        if args.run_id in {"", ".", ".."} or Path(args.run_id).name != args.run_id:
            raise ValueError("invalid run ID")
        run = _run_root(args.run_id, args.state_dir)
        raw = sys.stdin.buffer.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("payload too large")
        payload = decode(raw) if args.live_action == "answer" else raw.decode("utf-8")
        decision = _command(args, run, payload)
    except (SafeTreeError, OSError, ValueError, TypeError, RecursionError):
        print("live control failed. Inspect report before any further action.", file=sys.stderr)
        return 2
    print(json.dumps(asdict(decision)))
    return 0 if decision.disposition in {"won", "proposed", "queued"} else 2
