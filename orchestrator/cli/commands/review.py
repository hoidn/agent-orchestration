"""`orchestrator review SUBJECT`: a panel of referees from different vendors' CLIs on one document.

The command prepares a review folder, an ordinary workspace: the subject under `subject/`, the standard under
`standard/`, one empty directory per seat under `seats/`, the packaged program `review_panel.orc`, `providers.json`
and `inputs.json`. It runs the program there as a subprocess (`python -m orchestrator run review_panel.orc`, which
takes the folder as its workspace and the two manifests beside the program), then writes `report.html` from the
read model (`orchestrator.observability.review_report`) and prints a summary. Package data read: the program, the
packaged standards and the default seat table under `orchestrator/review_assets/`.

Exit status (design C1): 0 when every seat delivered a verdict, 1 when the review is incomplete, 2 when the command
refuses before any launch.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from orchestrator.observability.review_report import (
    acceptance,
    collect,
    disagreement,
    render_review,
    severity_counts,
)

ASSETS = Path(__file__).resolve().parents[2] / "review_assets"
PROGRAM = "review_panel.orc"
PROVIDERS = {"providers.claude": "claude_unrestricted_workspace", "providers.codex": "codex",
             "providers.gemini": "agy"}


def review_command(args: argparse.Namespace) -> int:
    subject = Path(args.subject)
    folder = Path(args.out) if args.out else Path(f"{subject.stem}.review")
    if folder.exists():
        print(f"Error: {folder} exists; continue it with: orchestrator review --resume {folder}", file=sys.stderr)
        return 2
    seats = json.loads((ASSETS / "seats.json").read_text(encoding="utf-8"))
    _prepare(folder, subject.name, subject.read_bytes(), ASSETS / "standards" / "paper.md", seats)
    done = subprocess.run([sys.executable, "-m", "orchestrator", "run", PROGRAM], cwd=folder,
                          capture_output=True, text=True, check=False)
    return _finish(folder, done)


def _prepare(folder: Path, name: str, data: bytes, standard: Path, seats: list[dict[str, str]]) -> None:
    for directory in ("subject", "standard", *(f"seats/{seat['name']}" for seat in seats)):
        (folder / directory).mkdir(parents=True)
    (folder / "subject" / name).write_bytes(data)
    (folder / "standard" / standard.name).write_bytes(standard.read_bytes())
    (folder / PROGRAM).write_bytes((ASSETS / PROGRAM).read_bytes())
    (folder / "providers.json").write_text(json.dumps(PROVIDERS, indent=2) + "\n", encoding="utf-8")
    inputs = {"doc": f"subject/{name}", "standard": f"standard/{standard.name}", "seats": seats,
              "author": {**seats[0], "name": "author"}, "rounds": 1, "cross": False}
    (folder / "inputs.json").write_text(json.dumps(inputs, indent=2) + "\n", encoding="utf-8")


def _finish(folder: Path, done: subprocess.CompletedProcess[str]) -> int:
    runs = sorted((folder / ".orchestrate" / "runs").glob("*"))
    if not runs:
        sys.stderr.write(done.stderr)
        print("Error: the panel did not start", file=sys.stderr)
        return 1
    panel = collect(folder, runs[-1])
    (folder / "report.html").write_text(render_review(panel), encoding="utf-8")
    for line in summary_lines(panel):
        print(line)
    return 0 if panel["complete"] else 1


def _minutes(ms: int | None) -> str:
    return "" if ms is None else f"{ms // 60000}:{ms // 1000 % 60:02d}"


def _cell_line(n: int, cell: dict[str, Any]) -> str:
    verdict = cell["verdict"]
    counts = "  ".join(f"{count} {severity}" for count, severity in zip(severity_counts(verdict),
                                                                         ("blocker", "major", "minor")))
    stance = "accept" if verdict["accept"] else "not accept"
    return f"round {n}  {cell['seat']['name']:<8} {stance:<12} {counts}    {_minutes(cell['ms'])}"


def summary_lines(panel: dict[str, Any]) -> list[str]:
    """The terminal summary of a review (design, "Mock: The Terminal")."""
    seats, subject, standard = panel["seats"], panel["subject"], panel["standard"]
    vendors = len({seat["vendor"] for seat in seats})
    lines = ["panel    " + " · ".join(f"{seat['name']} ({seat['model']}, {seat['effort']})" for seat in seats)
             + f"    {vendors} vendor{'s' if vendors > 1 else ''}",
             f"subject  {subject['name']}   {subject['size']:,} bytes   sha256 {subject['sha256'][:12]}",
             f"standard {standard['name']}   {standard['size']:,} bytes   sha256 {standard['sha256'][:12]}",
             f"folder   {panel['folder']}"]
    for rnd in panel["rounds"]:
        lines.extend(_cell_line(rnd["n"], cell) for cell in rnd["cells"])
        view = disagreement(rnd)
        shared = sum(len(passage["by"]) > 1 for passage in view["passages"])
        missing = sum(map(len, view["missing"].values()))
        lines.append(f"         {acceptance(rnd['cells'])}; {len(view['passages'])} passages, {shared} raised by "
                     f"more than one seat; {missing} quote{'' if missing == 1 else 's'} not found")
    lines.append(f"report   {panel['folder'] / 'report.html'}")
    return lines
