"""Measure the plain-text submission. The workflow decides eligibility."""
import json
import os
from pathlib import Path
import re
import sys


def measure(text):
    issues = []
    # ABSTRACT-STYLE-GUIDE.md §2.2 covers integer multipliers through ten.
    # Leave decimal factors and quantities such as pixel dimensions alone.
    if re.search(r"(?<![\w.,])(?:10|[1-9])\s*(?:×|\\times\b|[xX]\b)(?!\s*\d)", text):
        issues.append("Spell out integer multipliers through ten.")
    if re.search(r"\d(?:--|[–—-])\d+(?:\.\d+)?-fold\b", text):
        issues.append("Write a fold range with a suspended hyphen and the word to.")
    if re.search(r"\n\s*\n", text.strip()):
        issues.append("Use one paragraph.")
    if re.search(r"\bframes\s*/\s*s\b", text, re.I):
        issues.append("Use patterns/s for diffraction throughput.")
    return {"words": len(text.split()), "issues": issues}


if __name__ == "__main__":
    form = measure(sys.argv[1])
    result = form if sys.argv[2:] == ["--form"] else form["words"]
    Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps(result), encoding="utf-8")
