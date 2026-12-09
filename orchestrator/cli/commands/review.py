"""`orchestrator review SUBJECT`: a panel of referees from different vendors' CLIs on one document.

The command checks the subject and the standard, then prepares a review folder, an ordinary workspace: the subject
under `subject/`, the standard under `standard/`, one empty directory per seat under `seats/`, the packaged program
`review_panel.orc`, `providers.json`, `inputs.json` and `review.json` (what the command knows that the run does not:
the file the user gave and whether it was converted). It runs the program there as a subprocess
(`python -m orchestrator run review_panel.orc`, which takes the folder as its workspace and the two manifests beside
the program), then writes `report.html` from the read model (`orchestrator.observability.review_report`) and prints a
summary. Package data read: the program, the packaged standards and the default seat table under
`orchestrator/review_assets/`. External tool: `pdftotext` (poppler) for a PDF subject, found on `PATH`.

The subject is one UTF-8 text, the same bytes for every seat, whole or refused (design C2): a PDF is converted once
with `pdftotext -layout`; anything that is not UTF-8 text is refused with the export line; subject plus standard
above `LIMIT` bytes is refused. Every refusal happens before the folder exists.

Exit status (design C1): 0 when every seat delivered a verdict, 1 when the review is incomplete, 2 when the command
refuses before any launch.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from orchestrator.observability.review_report import (
    acceptance,
    collect,
    contradicts,
    disagreement,
    render_review,
    severity_counts,
)

ASSETS = Path(__file__).resolve().parents[2] / "review_assets"
PROGRAM = "review_panel.orc"
PROVIDERS = {"providers.claude": "claude_unrestricted_workspace", "providers.codex": "codex",
             "providers.gemini": "agy"}
STANDARDS = ("paper", "change", "memo")
LIMIT = 200_000     # bytes of subject plus standard; below the runtime's 262,144-byte injection cap, which truncates


class Refusal(Exception):
    """The command refuses before any launch (exit 2)."""


def review_command(args: argparse.Namespace) -> int:
    subject = Path(args.subject)
    folder = Path(args.out) if args.out else Path(f"{subject.stem}.review")
    try:
        if folder.exists():
            raise Refusal(f"{folder} exists; continue it with: orchestrator review --resume {folder}")
        name, data, extracted = read_subject(subject)
        standard = read_standard(args.standard or "paper")
        check_size(name, data, standard)
    except Refusal as refusal:
        print(f"Error: {refusal}", file=sys.stderr)
        return 2
    seats = json.loads((ASSETS / "seats.json").read_text(encoding="utf-8"))
    _prepare(folder, (name, data), standard, seats)
    (folder / "review.json").write_text(json.dumps({"given": subject.name, "extracted": extracted}, indent=2) + "\n",
                                        encoding="utf-8")
    done = subprocess.run([sys.executable, "-m", "orchestrator", "run", PROGRAM], cwd=folder,
                          capture_output=True, text=True, check=False)
    return _finish(folder, done)


def read_subject(path: Path) -> tuple[str, bytes, bool]:
    """`(name under subject/, bytes, extracted from a PDF)`; refuses a missing file, a PDF without `pdftotext` and
    anything that is not UTF-8 text."""
    if not path.is_file():
        raise Refusal(f"{path}: no such file")
    if path.suffix.lower() != ".pdf":
        return path.name, _utf8(path.name, path.read_bytes()), False
    tool = shutil.which("pdftotext")
    if tool is None:
        raise Refusal(f"{path.name} is a PDF and pdftotext is not installed (it is part of poppler-utils); install "
                      "it, or give the LaTeX source or a text export instead")
    done = subprocess.run([tool, "-layout", str(path), "-"], capture_output=True, check=False)
    if done.returncode != 0:
        raise Refusal(f"pdftotext could not convert {path.name}: {done.stderr.decode(errors='replace').strip()}")
    return f"{path.stem}.txt", _utf8(f"{path.name} as extracted", done.stdout), True


def read_standard(value: str) -> tuple[str, bytes]:
    """A standard file, or a packaged standard by name (`STANDARDS`): `(name under standard/, bytes)`."""
    path = Path(value)
    if not path.is_file():
        if value not in STANDARDS:
            raise Refusal(f"standard {value}: no such file, and not one of {', '.join(STANDARDS)}")
        path = ASSETS / "standards" / f"{value}.md"
    return path.name, _utf8(f"standard {path.name}", path.read_bytes())


def _utf8(what: str, data: bytes) -> bytes:
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        raise Refusal(f"{what} is not UTF-8 text; export it to text or PDF") from None
    return data


def check_size(name: str, data: bytes, standard: tuple[str, bytes]) -> None:
    total = len(data) + len(standard[1])
    if total > LIMIT:
        raise Refusal(f"subject {name} is {len(data):,} bytes and standard {standard[0]} {len(standard[1]):,} bytes: "
                      f"{total:,} together, above the limit of {LIMIT:,}. Nothing is truncated; shorten the subject "
                      "or review it in parts")


def _prepare(folder: Path, subject: tuple[str, bytes], standard: tuple[str, bytes],
             seats: list[dict[str, str]]) -> None:
    for directory in ("subject", "standard", *(f"seats/{seat['name']}" for seat in seats)):
        (folder / directory).mkdir(parents=True)
    (folder / "subject" / subject[0]).write_bytes(subject[1])
    (folder / "standard" / standard[0]).write_bytes(standard[1])
    (folder / PROGRAM).write_bytes((ASSETS / PROGRAM).read_bytes())
    (folder / "providers.json").write_text(json.dumps(PROVIDERS, indent=2) + "\n", encoding="utf-8")
    inputs = {"doc": f"subject/{subject[0]}", "standard": f"standard/{standard[0]}", "seats": seats,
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
    marked = "    contradicts its findings" if contradicts(verdict) else ""
    return f"round {n}  {cell['seat']['name']:<8} {stance:<12} {counts}    {_minutes(cell['ms'])}{marked}"


def summary_lines(panel: dict[str, Any]) -> list[str]:
    """The terminal summary of a review (design, "Mock: The Terminal")."""
    seats, subject, standard = panel["seats"], panel["subject"], panel["standard"]
    vendors = len({seat["vendor"] for seat in seats})
    lines = ["panel    " + " · ".join(f"{seat['name']} ({seat['model']}, {seat['effort']})" for seat in seats)
             + f"    {vendors} vendor{'s' if vendors > 1 else ''}",
             f"subject  {subject['name']}   {subject['size']:,} bytes   sha256 {subject['sha256'][:12]}"
             + (f"   extracted from {panel['given']}" if panel["extracted"] else ""),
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
