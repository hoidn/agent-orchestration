"""Pytest controller plugin. Preserve the exact node id and all three phases."""
import json
import os
from pathlib import Path

reports = []


def pytest_runtest_logreport(report):
    reports.append({"nodeid": report.nodeid, "when": report.when, "outcome": report.outcome,
                    "xfail": hasattr(report, "wasxfail")})


def pytest_sessionfinish(session):
    if not hasattr(session.config, "workerinput"):
        guard = os.environ.get("ORC_TEST_PROVIDER_GUARD_LOG")
        Path(os.environ["TRIAGE_REPORT"]).write_text(json.dumps({
            "reports": reports, "guard_hits": bool(guard and Path(guard).exists())
        }))
