"""Recognize pytest outcomes for wide-oracle qualification and development workflow routing."""

import json
import os
from pathlib import Path
import re
import signal
import sys


def check_assertions(report):
    """Only a pytest assertion run qualifies; collection/setup errors and timeouts fail closed."""
    excerpt = report.get("excerpt", "")
    if re.search(r"(?m)^(?:ERROR \S+::|ERROR collecting |INTERNALERROR\b|.*\b[1-9]\d* errors?(?: in |[ =]*$)|no tests ran\b)",
                 excerpt):
        return False
    if report.get("passed") is True:
        return re.search(r"\b[1-9]\d* passed\b", excerpt) is not None
    assertion_exit = any(re.search(r" exited 1$", failure) for failure in report.get("failing", []))
    return report.get("passed") is False and assertion_exit and re.search(r"\b[1-9]\d* failed\b", excerpt) is not None \
        and re.search(r"(?m)^FAILED \S+::", excerpt) is not None


if __name__ == "__main__":
    import wide_check  # staged beside this script in the candidate clone

    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))  # let wide_check restore its files
    report = wide_check.check()
    if not check_assertions(report):
        raise SystemExit(f"wide check has no qualifying pytest result: {report['failing']}\n{report['excerpt']}")
    Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps(report))
