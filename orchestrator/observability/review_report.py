"""The report of `orchestrator review`: one self-contained HTML file from a review folder's run.

`collect(folder, run_dir)` reads the run through the read model (`report_snapshot` of `load_evaluated_view`) and the
folder's `inputs.json`, `review.json`, subject and standard files, and returns the panel as plain data: the seats and, per round,
each seat's verdict and the time its call took. The rounds and verdicts come from the typed `Review` the program
returns; the call of a verdict is the step whose launch directory is the seat's (`call.workspace`) and whose place
(`effect_place`) names the round. `render_review(panel)` turns that data into one HTML string.

The report is a view (design C9): nothing routes on it. It has no script, no stylesheet link, no image and no link
that leaves the page. Every text a referee, the subject or the standard wrote is escaped; Markdown and `$...$` math
in a referee's text are rendered by the dashboard's renderer with links off. The disagreement view (C10) groups
findings by place only: a finding's quote is found in the round's subject by exact search, and findings whose line
ranges overlap form one passage. Nothing is averaged or merged.
"""

from __future__ import annotations

import hashlib
import html
import json
from pathlib import Path
from typing import Any

from orchestrator.dashboard.file_pages import STYLE, render_markdown_preview
from orchestrator.providers.pricing import load_price_table
from orchestrator.workflow.evaluated.views import effect_place, load_evaluated_view, report_snapshot

SEVERITIES = ("blocker", "major", "minor")
SINGLE_VENDOR = "single-vendor panel: every referee is from one vendor"
WHOLE = (0, 0)      # the place of a finding with an empty quote: the whole document
LIMITS = ("Referees are language models. This report shows what each said and where they differ; it does not say "
          "who is right. A seat is not confined: each ran with its CLI's permission bypass and could read the "
          "review folder, so independence is shown only as far as what each seat was sent.")


def collect(folder: Path, run_dir: Path) -> dict[str, Any]:
    """The panel of one review folder as plain data (see the module docstring)."""
    snapshot = report_snapshot(load_evaluated_view(run_dir, describe=True), run_dir, load_price_table(None))
    inputs = json.loads((folder / "inputs.json").read_text(encoding="utf-8"))
    given = json.loads((folder / "review.json").read_text(encoding="utf-8"))
    seats, review = inputs["seats"], snapshot["run"]["workflow_outputs"]
    judged = _judged_steps(snapshot["steps"])
    rounds = [{"n": n, "doc": rnd["doc"], "text": (folder / rnd["doc"]).read_text(encoding="utf-8"),
               "cells": [{"seat": seat, "verdict": verdict, "error": None,
                          "ms": judged.get((n, seat["name"]), {}).get("duration_ms")}
                         for seat, verdict in zip(seats, rnd["verdicts"])]}
              for n, rnd in enumerate(review["outcome"]["rounds"], 1)]
    return {"folder": folder, "run_id": snapshot["run"]["run_id"], "started_at": snapshot["run"]["started_at"],
            "seats": seats, "rounds": rounds, "complete": True, "given": given["given"],
            "extracted": given["extracted"], "absent": given["absent"],
            "subject": file_facts(folder / inputs["doc"]), "standard": file_facts(folder / inputs["standard"])}


def file_facts(path: Path) -> dict[str, Any]:
    data = path.read_bytes()
    return {"name": path.name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def _judged_steps(steps: list[dict[str, Any]]) -> dict[tuple[int, str], dict[str, Any]]:
    """`(round, seat name)` to the step of a seat's review call: launched in `seats/<name>` inside a loop round."""
    found = {}
    for step in steps:
        workspace = (step.get("call") or {}).get("workspace") or ""
        rounds = [int(part[6:]) for part in effect_place(step["identity"]).split(" · ") if part.startswith("round ")]
        if workspace.startswith("seats/") and rounds:
            found[(rounds[0], workspace[6:])] = step
    return found


def locate(text: str, quote: str) -> tuple[int, int] | None:
    """The 1-based inclusive line range of the first exact occurrence of `quote`; `WHOLE` for an empty quote; None
    when the quote does not occur."""
    if not quote:
        return WHOLE
    at = text.find(quote)
    if at < 0:
        return None
    return text.count("\n", 0, at) + 1, text.count("\n", 0, at + len(quote)) + 1


def acceptance(cells: list[dict[str, Any]]) -> str:
    """`all accept`, `none accepts` or `split: k of n do not accept`, over the seats that delivered a verdict."""
    verdicts = [cell["verdict"] for cell in cells if cell["verdict"] is not None]
    rejecting = sum(not verdict["accept"] for verdict in verdicts)
    if rejecting == 0:
        return "all accept"
    if rejecting == len(verdicts):
        return "none accepts"
    return f"split: {rejecting} of {len(verdicts)} do not accept"


def disagreement(rnd: dict[str, Any]) -> dict[str, Any]:
    """C10 for one round: `passages` (findings whose located line ranges overlap, as `{"lines", "by": {seat: [finding]}}`
    in document order), `whole` and `missing` (`{seat: [finding]}` for empty quotes and quotes not found), and
    `alone` (per seat, the passages no other seat raised)."""
    located, whole, missing = [], {}, {}
    for cell in rnd["cells"]:
        name = cell["seat"]["name"]
        for finding in (cell["verdict"] or {}).get("findings", []):
            span = locate(rnd["text"], finding["quote"])
            if span is None:
                missing.setdefault(name, []).append(finding)
            elif span == WHOLE:
                whole.setdefault(name, []).append(finding)
            else:
                located.append((span, name, finding))
    passages: list[dict[str, Any]] = []
    for span, name, finding in sorted(located, key=lambda item: item[0]):
        if passages and span[0] <= passages[-1]["lines"][1]:
            last = passages[-1]
            last["lines"] = (last["lines"][0], max(last["lines"][1], span[1]))
            last["by"].setdefault(name, []).append(finding)
        else:
            passages.append({"lines": span, "by": {name: [finding]}})
    alone = {cell["seat"]["name"]: sum(list(p["by"]) == [cell["seat"]["name"]] for p in passages)
             for cell in rnd["cells"]}
    return {"passages": passages, "whole": whole, "missing": missing, "alone": alone}


def contradicts(verdict: dict[str, Any]) -> bool:
    """Whether `accept` breaks the verdict rule "accept only if no blocker or major finding remains" (C4)."""
    return verdict["accept"] == any(finding["severity"] != "minor" for finding in verdict["findings"])


def severity_counts(verdict: dict[str, Any]) -> list[int]:
    return [sum(finding["severity"] == severity for finding in verdict["findings"]) for severity in SEVERITIES]


def outcome_line(panel: dict[str, Any]) -> str:
    rounds = panel["rounds"]
    return f"{acceptance(rounds[-1]['cells'])} after {len(rounds)} round{'s' if len(rounds) > 1 else ''}"


def seat_text(seat: dict[str, Any]) -> str:
    return f"{seat['name']} ({seat['vendor']} · {seat['model']} · {seat['effort']})"


def _e(text: Any) -> str:
    return html.escape(str(text))


def _md(text: str) -> str:
    return render_markdown_preview(html.escape(text), links=False)


def _header(panel: dict[str, Any]) -> str:
    subject, standard = panel["subject"], panel["standard"]
    rows = [("subject", f"{subject['name']} · {subject['size']:,} bytes · sha256 {subject['sha256']}"),
            *([("extracted", f"{panel['given']} was reviewed as extracted text (pdftotext -layout): figures and "
                             "typeset equations were not read. Give the LaTeX source if you have it.")]
              if panel["extracted"] else []),
            ("standard", f"{standard['name']} · {standard['size']:,} bytes · sha256 {standard['sha256']}"),
            ("date", panel["started_at"][:10]),
            ("panel", " · ".join(seat_text(seat) for seat in panel["seats"])),
            *([("absent", " · ".join(f"{vendor} (its CLI was not found on PATH)" for vendor in panel["absent"]))]
              if panel["absent"] else []),
            *([("note", SINGLE_VENDOR)] if len({seat["vendor"] for seat in panel["seats"]}) == 1 else []),
            ("outcome", outcome_line(panel))]
    cells = "".join(f"<tr><th>{_e(key)}</th><td>{_e(value)}</td></tr>" for key, value in rows)
    return f"<h1>Review panel: {_e(subject['name'])}</h1><table class=meta>{cells}</table>"


def _verdicts(panel: dict[str, Any]) -> str:
    parts = ['<h2 id="verdicts">Verdicts</h2>']
    for rnd in panel["rounds"]:
        parts.append(f"<h3>Round {rnd['n']}: {_e(rnd['doc'])}</h3><table><tr><th>seat</th><th>model</th>"
                     "<th>verdict</th><th>blocker</th><th>major</th><th>minor</th><th>summary</th></tr>")
        for cell in rnd["cells"]:
            seat, verdict = cell["seat"], cell["verdict"]
            counts = "".join(f"<td>{count}</td>" for count in severity_counts(verdict))
            stance = "accept" if verdict["accept"] else "not accept"
            if contradicts(verdict):
                stance += " <b class=warn>contradicts its own findings</b>"
            parts.append(f'<tr class="verdict"><td>{_e(seat["name"])}</td><td>{_e(seat["vendor"])} · '
                         f'{_e(seat["model"])} · {_e(seat["effort"])}</td><td>{stance}</td>'
                         f'{counts}<td>{_md(verdict["summary"])}</td></tr>')
        parts.append("</table>")
    return "".join(parts)


def _findings(findings: list[dict[str, Any]] | None) -> str:
    if not findings:
        return "<span class=muted>raised nothing here</span>"
    return "".join(f"<div class=finding><b class=sev>{_e(f['severity'].upper())}</b> {_md(f['claim'])}"
                   + (f"<blockquote>{_e(f['quote'])}</blockquote>" if f["quote"] else "")
                   + f"<div class=muted>{_md(f['why'])}</div></div>" for f in findings)


def _disagreement(panel: dict[str, Any]) -> str:
    parts = ['<h2 id="disagreement">Where they disagree</h2>']
    for rnd in panel["rounds"]:
        view, names = disagreement(rnd), [cell["seat"]["name"] for cell in rnd["cells"]]
        parts.append(f"<h3>Round {rnd['n']}</h3><p class=acceptance>{_e(acceptance(rnd['cells']))}</p>"
                     "<table><tr><th>where</th>" + "".join(f"<th>{_e(name)}</th>" for name in names) + "</tr>")
        rows = [("passage", f"lines {p['lines'][0]}–{p['lines'][1]}", p["by"]) for p in view["passages"]]
        if view["whole"]:
            rows.append(("whole", "about the whole document", view["whole"]))
        if view["missing"]:
            rows.append(("not-found", "quote not found in the subject", view["missing"]))
        for kind, where, by in rows:
            parts.append(f'<tr class="{kind}"><td>{_e(where)}</td>'
                         + "".join(f"<td>{_findings(by.get(name))}</td>" for name in names) + "</tr>")
        alone = " · ".join(f"{_e(name)} {count}" for name, count in view["alone"].items())
        parts.append(f"</table><p>passages raised by one seat only: {alone}</p>")
    return "".join(parts)


def render_review(panel: dict[str, Any]) -> str:
    """One self-contained HTML page (C9) of a panel from `collect`."""
    body = (_header(panel) + _verdicts(panel) + _disagreement(panel)
            + f'<h2 id="limits">Limits</h2><p>{_e(LIMITS)}</p>')
    style = (STYLE + "main{max-width:1200px;margin:0 auto;padding:16px}table{border-collapse:collapse;margin:8px 0}"
             "td,th{border:1px solid #DFE2E8;padding:6px 8px;vertical-align:top;text-align:left}"
             ".muted{color:#5B6170}.warn{color:#A4262C}.sev{font-size:12px}blockquote{margin:4px 0;padding-left:8px;"
             "border-left:3px solid #DFE2E8;font-family:ui-monospace,monospace;font-size:12.5px}")
    return (f"<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport "
            f"content=\"width=device-width,initial-scale=1\"><title>Review panel: {_e(panel['subject']['name'])}"
            f"</title><style>{style}</style></head><body><main>{body}</main></body></html>\n")
