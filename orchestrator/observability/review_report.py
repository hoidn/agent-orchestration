"""The report of `orchestrator review`: one self-contained HTML file from a review folder's run.

`collect(folder, run_dir)` reads the run through the read model (`report_snapshot` of `load_evaluated_view`), the
run's `memo.jsonl` and attempt files, and the folder's `inputs.json`, `review.json`, subject and standard files, and
returns the panel as plain data: the seats; per round, each seat's verdict or the error of its call; and one record
per launch. When the run finished, the rounds and verdicts come from the typed `Review` the program returned; when it
did not, from the committed steps. Either way the call of a seat in a round is the step whose launch directory is the
seat's (`call.workspace`) and whose place (`effect_place`) names the round; identities are not parsed.
`render_review(panel)` turns that data into one HTML string.

The report is a view (design C9): nothing routes on it. It has no script, no stylesheet link, no image and no link
that leaves the page, and its first `<head>` element is a content security policy that allows inline style only.
Every text a referee, the subject or the standard wrote is escaped; Markdown in a referee's text is rendered by the
dashboard's renderer in its inert form (no math, links and images shown as their source text). The disagreement view (C10) groups
findings by place only: a finding's quote is found in the round's subject by exact search, and findings whose line
ranges overlap form one passage. Nothing is averaged or merged.
"""

from __future__ import annotations

import difflib
import hashlib
import html
import json
import math
import shlex
from pathlib import Path
from typing import Any

from orchestrator.dashboard.file_pages import STYLE, render_markdown_preview
from orchestrator.providers.pricing import load_price_table
from orchestrator.workflow.evaluated.operator_messages import attempt_directory
from orchestrator.workflow.evaluated.views import effect_place, load_evaluated_view, report_snapshot

SEVERITIES = ("blocker", "major", "minor")
LIMIT = 200_000     # bytes of subject plus standard; below the runtime's 262,144-byte injection cap, which truncates
POLICY = '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; form-action \'none\'; base-uri \'none\'">'
SINGLE_VENDOR = "single-vendor panel: every referee is from one vendor"
WHOLE = (0, 0)      # the place of a finding with an empty quote: the whole document
LIMITS = ("Referees are language models. This report shows what each said and where they differ; it does not say "
          "who is right. A seat is not confined: each ran with its CLI's permission bypass and could read the "
          "review folder, so independence is shown only as far as what each seat was sent.")


def collect(folder: Path, run_dir: Path, ended: str | None = None) -> dict[str, Any]:
    """The panel of one review folder as plain data (see the module docstring); `ended` names the signal that
    ended the command, if one did."""
    snapshot = report_snapshot(load_evaluated_view(run_dir, describe=True), run_dir, load_price_table(None))
    inputs = json.loads((folder / "inputs.json").read_text(encoding="utf-8"))
    given = json.loads((folder / "review.json").read_text(encoding="utf-8"))
    seats, review, steps = inputs["seats"], snapshot["run"]["workflow_outputs"], snapshot["steps"]
    judged = {(round_of(step), seat_of(step)): step for step in steps if round_of(step) and seat_of(step)}
    if review is None:
        rounds = _committed_rounds(run_dir, inputs["doc"], seats, judged, steps)
    else:
        rounds = [{"n": n, "doc": rnd["doc"], "replies": rnd["replies"],
                   "cells": [_cell(run_dir, seat, judged.get((n, seat["name"])), verdict)
                             for seat, verdict in zip(seats, rnd["verdicts"])]}
                  for n, rnd in enumerate(review["outcome"]["rounds"], 1)]
    standard = file_facts(folder / inputs["standard"])
    for rnd in rounds:
        _read_round(folder, rnd, standard["size"], inputs["author"]["vendor"], given.get("prompts", True))
    return {"folder": folder, "run_dir": run_dir, "run_id": snapshot["run"]["run_id"],
            "started_at": snapshot["run"]["started_at"], "seats": seats, "rounds": rounds,
            "author": inputs["author"], "max_rounds": inputs["rounds"],
            "complete": review is not None and all(rnd["size"] <= LIMIT for rnd in rounds),
            "finished": review is not None, "failures": _failures(steps),
            "engine_error": None if review is not None else _engine_error(snapshot, ended),
            "given": given["given"], "extracted": given["extracted"], "absent": given["absent"],
            "prompts": given.get("prompts", True), "subject": file_facts(folder / inputs["doc"]),
            "standard": standard, "program": file_facts(folder / "review_panel.orc"),
            "launches": _launches(run_dir, steps), "usage": _usage(snapshot),
            "positions": _positions(seats, review["positions"] if review else [])}


def _positions(seats: list[dict[str, Any]], positions: list[dict[str, Any]]) -> dict[tuple[str, int], list[dict]]:
    """C13: `(seat, finding number)` of a last-round finding to the other seats' positions on it; a seat's position
    on its own finding is dropped."""
    found: dict[tuple[str, int], list[dict]] = {}
    for seat, held in zip(seats, positions):
        for position in held["items"]:
            if position["seat"] != seat["name"]:
                found.setdefault((position["seat"], position["finding"]), []).append({**position, "by": seat["name"]})
    return found


def _read_round(folder: Path, rnd: dict[str, Any], standard_size: int, author_vendor: str, prompts: bool) -> None:
    """Add a round's subject text and size (C2: above `LIMIT` its seats got it cut), mark each seat of the author's
    vendor from round 2 on (C7), and drop error output under `--no-prompts` (a CLI's can quote what it read)."""
    rnd["text"] = (folder / rnd["doc"]).read_text(encoding="utf-8", errors="replace")
    rnd["size"] = (folder / rnd["doc"]).stat().st_size + standard_size
    for cell in rnd["cells"]:
        cell["authored"] = rnd["n"] > 1 and cell["seat"]["vendor"] == author_vendor
        if not prompts:
            cell["message"] = ""


def _failures(steps: list[dict[str, Any]]) -> list[dict[str, str]]:
    """C8: every call whose latest attempt failed, named by its place: `round N SEAT`, `author after round N` or
    `cross SEAT`, with its error code."""
    found = []
    for step in steps:
        if step["status"] != "failed":
            continue
        seat, n = seat_of(step), round_of(step)
        label = f"round {n} {seat}" if seat and n else f"cross {seat}" if seat else f"author after round {n}"
        found.append({"label": label, "code": (step.get("error") or {}).get("code") or "failed"})
    return found


def _engine_error(snapshot: dict[str, Any], ended: str | None) -> str:
    """Why a run that did not finish stopped, when no call failed: the signal that ended it, else the error the run
    recorded. Never a line of the run's output, which also carries what the author's CLI wrote."""
    error = snapshot["run"].get("error")
    if ended:
        return f"interrupted ({ended})"
    if error:
        return f"[{error['code']}] {error['message']}"
    return "the run stopped without recording why; its output is in run.log"


def round_of(step: dict[str, Any]) -> int | None:
    """The loop round a step ran in, from its place in the program (`effect_place`), or None outside the loop."""
    rounds = [int(part[6:]) for part in effect_place(step["identity"]).split(" · ") if part.startswith("round ")]
    return rounds[0] if rounds else None


def seat_of(step: dict[str, Any]) -> str | None:
    """The seat whose directory a step was launched in (`seats/<name>`), or None (the author's call)."""
    workspace = (step.get("call") or {}).get("workspace") or ""
    return workspace[6:] if workspace.startswith("seats/") else None


def _committed_rounds(run_dir: Path, doc: str, seats: list[dict[str, Any]], judged: dict,
                      steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The rounds of a run that did not finish, from its steps: a round's subject and replies are those of the
    revision committed in the round before it."""
    revisions = {round_of(step): step["value"] for step in steps
                 if step["status"] == "completed" and seat_of(step) is None and isinstance(step.get("value"), dict)
                 and "doc" in step["value"]}
    rounds, revision = [], {"doc": doc, "replies": "none"}
    for n in range(1, max([n for n, _ in judged] + [1]) + 1):
        rounds.append({"n": n, "doc": revision["doc"], "replies": revision["replies"],
                       "cells": [_cell(run_dir, seat, judged.get((n, seat["name"]))) for seat in seats]})
        revision = revisions.get(n, revision)
    return rounds


def _cell(run_dir: Path, seat: dict[str, Any], step: dict[str, Any] | None, verdict: dict | None = None) -> dict:
    """A seat in a round: its verdict, or the error of its call (`not started` when it has no step)."""
    if verdict is None and step is not None and step["status"] == "completed":
        verdict = step["value"]
    cell = {"seat": seat, "verdict": verdict, "error": None, "message": "", "ms": None, "attempt": None}
    if step is not None:
        cell.update(ms=step.get("duration_ms"), attempt=step["attempt"])
    if verdict is None:
        cell["error"] = "not started" if step is None else (step.get("error") or {}).get("code") or step["status"]
        cell["message"] = "" if step is None else _tail(run_dir / attempt_directory(step["result_path"]) / "stderr.txt")
    return cell


def _usage(snapshot: dict[str, Any]) -> dict[str, Any]:
    """C12: per provider call (all its attempts), the tokens and priced cost the read model gives, and the total."""
    calls = [{"seat": seat_of(step) or "author", "round": round_of(step), **step["usage"]}
             for step in snapshot["steps"] if "usage" in step]
    return {"calls": calls, "total": snapshot["run"].get("usage")}


def tokens(usage: dict[str, Any] | None) -> str:
    """The tokens of a call or total, all kinds together, or `unknown` when none were reported."""
    counts = (usage or {}).get("tokens")
    return f"{sum(counts.values()):,}" if counts else "unknown"


def cost_text(usage: dict[str, Any] | None) -> str:
    """`USD 3.87`, `USD 0.0133` below a dollar, two significant digits below a hundredth of a cent (`USD 0.000021`),
    `at least USD …` for a partial figure, `unknown` when no attempt was priced."""
    if not usage or usage.get("cost_usd") is None:
        return "unknown"
    cost = usage["cost_usd"]
    figure = f"USD {cost:.2f}" if cost >= 1 else f"USD {cost:.4f}" if cost >= 0.0001 or cost == 0 else (
        f"USD {cost:.{1 - math.floor(math.log10(cost))}f}")
    return f"at least {figure}" if usage.get("partial") else figure


def usage_line(usage: dict[str, Any]) -> str:
    """The total for the terminal: tokens, priced cost, and how many calls the price table could not price."""
    unknown = sum(call.get("cost_usd") is None or call.get("unknown_attempts", 0) > 0 for call in usage["calls"])
    priced = cost_text(usage["total"]) if usage["total"] else "unknown"
    return (f"{tokens(usage['total'])} tokens   priced {priced}"
            + (f"   ({unknown} call{'s' if unknown > 1 else ''} unknown)" if unknown else ""))


def _tail(path: Path, lines: int = 5) -> str:
    """The last lines of a call's error stream: the CLI's own message, such as a login error."""
    if not path.is_file():
        return ""
    return "\n".join(path.read_text(encoding="utf-8", errors="replace").strip().splitlines()[-lines:])[-1000:]


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""


def _served(attempt: Path) -> str:
    """The models a call's `usage.json` reports as served, or `unknown`."""
    usage = json.loads(_read(attempt / "usage.json") or "{}")
    return ", ".join(sorted({row["model"] for row in usage.get("rows", []) if row.get("model")})) or "unknown"


def _launches(run_dir: Path, steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One record per attempt of each call (C11), in launch order: from the memo's complete rows (`started`, then
    `committed` or `failed`) and the attempt's files (prompt, delivered result, usage)."""
    rows = [json.loads(line) for line in (run_dir / "memo.jsonl").read_text(encoding="utf-8").split("\n")[:-1]]
    ended = {(row["identity"], row["attempt"]): row for row in rows if row.get("record") in ("committed", "failed")}
    by_identity = {step["identity"]: step for step in steps}
    launches = []
    for row in rows:
        step = by_identity.get(row.get("identity"))
        if row.get("record") != "started" or step is None:
            continue
        attempt = run_dir / attempt_directory(row["result_path"], row["attempt"])
        end = ended.get((row["identity"], row["attempt"]), {})
        launches.append({"seat": seat_of(step) or "author", "round": round_of(step), "attempt": row["attempt"],
                         "model": (step.get("call") or {}).get("policy", {}).get("model", ""),
                         "served": _served(attempt), "result": end.get("result_digest"), "error": end.get("code"),
                         "inputs": {key[11:]: digest for key, digest in row["input_parts"].items()
                                    if key.startswith("dependency:")},
                         "prompt": _read(attempt / "prompt.txt"), "delivered": _read(attempt / "result.json")})
    return launches


def file_facts(path: Path) -> dict[str, Any]:
    data = path.read_bytes()
    return {"name": path.name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def normalised(text: str) -> tuple[str, list[int]]:
    """`text` without soft hyphens and with each run of whitespace (line breaks included) as one space, and the
    offset in `text` of each character kept."""
    kept: list[str] = []
    offsets: list[int] = []
    for at, char in enumerate(text):
        if char == "\u00ad" or (char.isspace() and kept and kept[-1] == " "):
            continue
        kept.append(" " if char.isspace() else char)
        offsets.append(at)
    return "".join(kept), offsets


def _lines(text: str, start: int, end: int) -> tuple[int, int]:
    return text.count("\n", 0, start) + 1, text.count("\n", 0, end) + 1


def locate(text: str, loose_text: tuple[str, list[int]], quote: str) -> tuple[tuple[int, int] | None, bool, int]:
    """`(lines, loose, occurrences)`: the 1-based inclusive line range of the first exact occurrence of `quote` in
    `text`, else of its first occurrence once both sides are `normalised` (`loose_text` is `normalised(text)`;
    `loose` is then true), and how often it occurs; `WHOLE` for an empty quote; None when it does not occur."""
    if not quote.strip():
        return WHOLE, False, 0
    at = text.find(quote)
    if at >= 0:
        return _lines(text, at, at + len(quote)), False, text.count(quote)
    wanted = normalised(quote)[0].strip()
    at = loose_text[0].find(wanted) if wanted else -1     # a quote of soft hyphens only occurs nowhere
    if at < 0:
        return None, False, 0
    offsets = loose_text[1]
    return _lines(text, offsets[at], offsets[at + len(wanted) - 1] + 1), True, loose_text[0].count(wanted)


def acceptance(cells: list[dict[str, Any]]) -> str:
    """`all accept`, `none accepts` or `split: k of n do not accept` over the seats that delivered a verdict; when a
    seat gave none, the line says how many delivered and how many did not (C10)."""
    verdicts = [cell["verdict"] for cell in cells if cell["verdict"] is not None]
    rejecting, missing = sum(not verdict["accept"] for verdict in verdicts), len(cells) - len(verdicts)
    if not verdicts:
        return f"no verdict: {missing} seat{'s' if missing > 1 else ''} gave none"
    if not missing:
        return ("all accept" if rejecting == 0 else "none accepts" if rejecting == len(verdicts)
                else f"split: {rejecting} of {len(verdicts)} do not accept")
    delivered = f"the {len(verdicts)} delivered verdict{'s' if len(verdicts) > 1 else ''}"
    line = (f"all of {delivered} accept" if rejecting == 0 else f"none of {delivered} accepts"
            if rejecting == len(verdicts) else f"split: {rejecting} of {delivered} do not accept")
    return f"{line}; {missing} seat{'s' if missing > 1 else ''} gave no verdict"


def disagreement(rnd: dict[str, Any]) -> dict[str, Any]:
    """C10 for one round: `passages` (findings whose located line ranges overlap, as `{"lines", "by": {seat: [finding]}}`
    in document order), `whole` and `missing` (`{seat: [finding]}` for empty quotes and quotes not found), and
    `alone` (per seat, the passages no other seat raised)."""
    located, whole, missing, loose_text = [], {}, {}, normalised(rnd["text"])
    for cell in rnd["cells"]:
        name = cell["seat"]["name"]
        for index, finding in enumerate((cell["verdict"] or {}).get("findings", []), 1):
            span, loose, count = locate(rnd["text"], loose_text, finding["quote"])
            finding = {**finding, "loose": loose, "count": count, "seat": name, "index": index}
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
    alone = {cell["seat"]["name"]: None if cell["verdict"] is None else
             sum(list(p["by"]) == [cell["seat"]["name"]] for p in passages) for cell in rnd["cells"]}
    return {"passages": passages, "whole": whole, "missing": missing, "alone": alone}


def contradicts(verdict: dict[str, Any]) -> bool:
    """Whether `accept` breaks the verdict rule "accept only if no blocker or major finding remains" (C4): an
    accepting verdict with a blocker or major finding. Not accepting with minor findings only follows the rule."""
    return verdict["accept"] and any(finding["severity"] != "minor" for finding in verdict["findings"])


def severity_counts(verdict: dict[str, Any]) -> list[int]:
    return [sum(finding["severity"] == severity for finding in verdict["findings"]) for severity in SEVERITIES]


def outcome_line(panel: dict[str, Any]) -> str:
    rounds = panel["rounds"]
    if not panel["complete"]:
        return incomplete_line(panel, Path(panel["folder"].name))     # the report names no absolute path
    return f"{acceptance(rounds[-1]['cells'])} after {len(rounds)} round{'s' if len(rounds) > 1 else ''}"


def cut_short(panel: dict[str, Any]) -> list[str]:
    """C2: each round whose subject plus the standard is above `LIMIT`, so the run gave its seats a cut copy."""
    return [f"round {rnd['n']}: {rnd['doc']} plus the standard is {rnd['size']:,} bytes, above the {LIMIT:,}-byte "
            "limit; its referees were given it cut short" for rnd in panel["rounds"] if rnd["size"] > LIMIT]


def problems(panel: dict[str, Any]) -> list[str]:
    """What failed (C8): each failed call with its code, else, for a run that did not finish, the engine's error."""
    found = [f"{failure['label']}: {failure['code']}" for failure in panel["failures"]]
    if not found and not panel["finished"]:
        found.append(panel["engine_error"])
    return found


def incomplete_line(panel: dict[str, Any], folder: Path) -> str:
    """Why the review is incomplete (C2, C8) and, when the run did not finish, how to continue with `folder`."""
    cells = panel["rounds"][-1]["cells"]
    delivered = sum(cell["verdict"] is not None for cell in cells)
    parts = [f"{delivered} of {len(cells)} verdicts in round {panel['rounds'][-1]['n']}"] if delivered < len(cells) else []
    parts += [f"{problem}" for problem in problems(panel)]
    parts += [f"round {rnd['n']} was reviewed cut short" for rnd in panel["rounds"] if rnd["size"] > LIMIT]
    resume = "" if panel["finished"] else f". Continue with: {resume_command(folder)}"
    return "incomplete: " + "; ".join(parts) + resume


def resume_command(folder: Path) -> str:
    return f"orchestrator review --resume {shlex.quote(str(folder))}"


def seat_text(seat: dict[str, Any]) -> str:
    return f"{seat['name']} ({seat['vendor']} · {seat['model']} · {seat['effort']})"


def _e(text: Any) -> str:
    return html.escape(str(text))


def _md(text: str) -> str:
    return render_markdown_preview(html.escape(text), inert=True)


def _header(panel: dict[str, Any]) -> str:
    subject, standard = panel["subject"], panel["standard"]
    rows = [("subject", f"{subject['name']} · {subject['size']:,} bytes · sha256 {subject['sha256']}"),
            ("standard", f"{standard['name']} · {standard['size']:,} bytes · sha256 {standard['sha256']}"),
            ("date", panel["started_at"][:10]),
            ("panel", " · ".join(seat_text(seat) for seat in panel["seats"])),
            *_notes(panel),
            ("outcome", outcome_line(panel))]
    cells = "".join(f"<tr><th>{_e(key)}</th><td>{_e(value)}</td></tr>" for key, value in rows)
    return f"<h1>Review panel: {_e(subject['name'])}</h1><table class=meta>{cells}</table>"


def _notes(panel: dict[str, Any]) -> list[tuple[str, str]]:
    """The header rows that apply to this review only."""
    notes = []
    if panel["extracted"]:
        notes.append(("extracted", f"{panel['given']} was reviewed as extracted text (pdftotext -layout): figures and "
                                   "typeset equations were not read. Give the LaTeX source if you have it."))
    if panel["max_rounds"] > 1:
        notes.append(("author", f"{seat_text(panel['author'])}; at most {panel['max_rounds']} rounds"))
    if panel["absent"]:
        notes.append(("absent", " · ".join(f"{vendor} (its CLI was not found on PATH)" for vendor in panel["absent"])))
    if len({seat["vendor"] for seat in panel["seats"]}) == 1:
        notes.append(("note", SINGLE_VENDOR))
    notes.extend(("cut short", line) for line in cut_short(panel))
    if problems(panel):
        notes.append(("failed", " · ".join(problems(panel))))
    if not panel["prompts"]:
        notes.append(("left out", LEFT_OUT))
    return notes


def _verdict_row(cell: dict[str, Any]) -> str:
    seat, verdict = cell["seat"], cell["verdict"]
    who = f'<td>{_e(seat["name"])}</td><td>{_e(seat["vendor"])} · {_e(seat["model"])} · {_e(seat["effort"])}</td>'
    if verdict is None:
        attempts = f" after {cell['attempt']} attempt{'s' if cell['attempt'] > 1 else ''}" if cell["attempt"] else ""
        message = f"<pre>{_e(cell['message'])}</pre>" if cell["message"] else ""
        return (f'<tr class="failed">{who}<td colspan=5><b class=warn>failed</b> {_e(cell["error"])}{attempts}'
                f"{message}</td></tr>")
    counts = "".join(f"<td>{count}</td>" for count in severity_counts(verdict))
    stance = "accept" if verdict["accept"] else "not accept"
    if contradicts(verdict):
        stance += " <b class=warn>contradicts its own findings</b>"
    if cell["authored"]:
        stance += " <b class=warn>same vendor as the author of this revision</b>"
    return f'<tr class="verdict">{who}<td>{stance}</td>{counts}<td>{_md(verdict["summary"])}</td></tr>'


def _verdicts(panel: dict[str, Any]) -> str:
    parts = ['<h2 id="verdicts">Verdicts</h2>']
    for rnd in panel["rounds"]:
        parts.append(f"<h3>Round {rnd['n']}: {_e(rnd['doc'])}</h3><table><tr><th>seat</th><th>model</th>"
                     "<th>verdict</th><th>blocker</th><th>major</th><th>minor</th><th>summary</th></tr>")
        parts.extend(_verdict_row(cell) for cell in rnd["cells"])
        parts.append("</table>")
    return "".join(parts)


def _stances(positions: list[dict[str, Any]]) -> str:
    return "".join(f"<div class=stance>{_e(position['by'])}: <b>{_e(position['stance'])}</b> {_md(position['why'])}"
                   "</div>" for position in positions)


def _findings(findings: list[dict[str, Any]] | None, delivered: bool = True,
              positions: dict[tuple[str, int], list[dict]] | None = None) -> str:
    if not delivered:
        return "<span class=muted>no verdict</span>"
    if not findings:
        return "<span class=muted>raised nothing here</span>"
    positions = positions or {}
    return "".join(f"<div class=finding><b class=sev>{_e(f['severity'].upper())}</b> {_md(f['claim'])}"
                   + (f"<blockquote>{_e(f['quote'])}</blockquote>" if f["quote"] else "")
                   + _placement(f)
                   + f"<div class=muted>{_md(f['why'])}</div>"
                   + _stances(positions.get((f["seat"], f["index"]), [])) + "</div>" for f in findings)


def _placement(finding: dict[str, Any]) -> str:
    """How a finding's quote was placed, when that needs saying."""
    notes = (["located after normalising whitespace and soft hyphens"] if finding["loose"] else []) + (
        [f"the quote occurs {finding['count']} times; placed at its first"] if finding["count"] > 1 else [])
    return "".join(f"<div class=muted>{_e(note)}</div>" for note in notes)


def _places(view: dict[str, Any]) -> list[tuple[str, str, dict[str, list[dict]]]]:
    """The rows of a round's disagreement table: `(class, where, {seat: findings})`."""
    rows = [("passage", f"lines {p['lines'][0]}–{p['lines'][1]}", p["by"]) for p in view["passages"]]
    if view["whole"]:
        rows.append(("whole", "about the whole document", view["whole"]))
    if view["missing"]:
        rows.append(("not-found", "quote not found in the subject", view["missing"]))
    return rows


def _disagreement(panel: dict[str, Any]) -> str:
    parts = ['<h2 id="disagreement">Where they disagree</h2>']
    for rnd in panel["rounds"]:
        view, names = disagreement(rnd), [cell["seat"]["name"] for cell in rnd["cells"]]
        delivered = {cell["seat"]["name"] for cell in rnd["cells"] if cell["verdict"] is not None}
        positions = panel["positions"] if rnd is panel["rounds"][-1] else {}     # cross-examined: the last round
        parts.append(f"<h3>Round {rnd['n']}</h3><p class=acceptance>{_e(acceptance(rnd['cells']))}</p>"
                     "<table><tr><th>where</th>" + "".join(f"<th>{_e(name)}</th>" for name in names) + "</tr>")
        for kind, where, by in _places(view):
            parts.append(f'<tr class="{kind}"><td>{_e(where)}</td>'
                         + "".join(f"<td>{_findings(by.get(name), name in delivered, positions)}</td>"
                                   for name in names)
                         + "</tr>")
        alone = " · ".join(f"{_e(name)} {'no verdict' if count is None else count}"
                           for name, count in view["alone"].items())
        parts.append(f"</table><p>passages raised by one seat only: {alone}</p>")
    return "".join(parts)


LEFT_OUT = ("Left out of this report (--no-prompts): the prompts as sent, the results as delivered, the diffs between "
            "rounds and the error output of failed calls. Kept, and able to hold text of the subject: the referees' "
            "quotes of any length, their summaries, claims and reasons, the author's replies, the positions, and the "
            "file names.")


def _launch_row(launch: dict[str, Any], prompts: bool) -> str:
    inputs = "<br>".join(f"{_e(name)} {_e(digest)}" for name, digest in launch["inputs"].items())
    outcome = (f"result {_e(launch['result'])}" if launch["result"]
               else f"<b class=warn>failed</b> {_e(launch['error'])}" if launch["error"] else "did not end")
    return (f'<tr class="launch"><td>{_e(launch["seat"])}</td><td>{_e(launch["round"] or "")}</td>'
            f'<td>{launch["attempt"]}</td><td>{_e(launch["model"])}</td><td>{_e(launch["served"])}</td>'
            f"<td class=mono>{inputs}</td><td class=mono>{outcome}</td><td>{_launch_files(launch) if prompts else ''}"
            "</td></tr>")


def _launch_files(launch: dict[str, Any]) -> str:
    return (f"<details><summary>prompt and result</summary><h4>Prompt as sent</h4><pre>{_e(launch['prompt'])}</pre>"
            f"<h4>Result as delivered</h4><pre>{_e(launch['delivered'])}</pre></details>")


def _usage_section(panel: dict[str, Any]) -> str:
    usage = panel["usage"]
    table = (usage["total"] or {}).get("price_table", {})
    rows = "".join(f'<tr class="usage"><td>{_e(call["seat"])}</td><td>{_e(call["round"] or "")}</td>'
                   f'<td>{_e(", ".join(call.get("models", {}).get("served", [])) or "unknown")}</td>'
                   f'<td>{call.get("attempts", "")}</td><td>{tokens(call)}</td><td>{_e(cost_text(call))}</td></tr>'
                   for call in usage["calls"])
    return ('<h2 id="usage">Usage and cost</h2>'
            f"<p>Priced with the packaged price table of {_e(table.get('date', 'unknown date'))}. A dollar figure is "
            "metered tokens times that table, not a bill; a model the table does not price shows unknown.</p>"
            "<table><tr><th>call</th><th>round</th><th>model served</th><th>attempts</th><th>tokens</th>"
            f"<th>priced</th></tr>{rows}<tr class=\"usage-total\"><th colspan=4>total</th>"
            f"<td>{tokens(usage['total'])}</td><td>{_e(usage_line(usage).split('priced ', 1)[1])}</td></tr></table>")


def _record(panel: dict[str, Any]) -> str:
    program = panel["program"]
    return ('<h2 id="record">The record</h2>'
            f"<p>Folder {_e(panel['folder'].name)} · run {_e(panel['run_id'])} · program {_e(program['name'])} "
            f"sha256 {_e(program['sha256'])}. Continue or re-render, from the folder's parent directory: "
            f"{_e(resume_command(Path(panel['folder'].name)))}</p>"
            + ("" if panel["prompts"] else f"<p>{_e(LEFT_OUT)}</p>") +
            "<table><tr><th>seat</th><th>round</th><th>attempt</th><th>model asked</th><th>model served</th>"
            "<th>files given</th><th>outcome</th><th></th></tr>"
            + "".join(_launch_row(launch, panel["prompts"]) for launch in panel["launches"]) + "</table>")


def _changes(panel: dict[str, Any]) -> str:
    """What changed between rounds (C9): the author's replies and a unified diff of each revision."""
    rounds = panel["rounds"]
    if len(rounds) < 2:
        return ""
    parts = ['<h2 id="changes">What changed between rounds</h2>']
    for before, after in zip(rounds, rounds[1:]):
        diff = "\n".join(difflib.unified_diff(before["text"].splitlines(), after["text"].splitlines(), before["doc"],
                                              after["doc"], lineterm=""))
        parts.append(f"<h3>Round {before['n']} to round {after['n']}: {_e(after['doc'])}</h3>"
                     f"<h4>The author's replies</h4>{_md(after['replies'])}<h4>Diff</h4>"
                     + (f"<pre>{_e(diff)}</pre>" if panel["prompts"] else f"<p>{_e(LEFT_OUT)}</p>"))
    return "".join(parts)


def render_review(panel: dict[str, Any]) -> str:
    """One self-contained HTML page (C9) of a panel from `collect`."""
    body = (_header(panel) + _verdicts(panel) + _disagreement(panel) + _changes(panel) + _usage_section(panel) + _record(panel)
            + f'<h2 id="limits">Limits</h2><p>{_e(LIMITS)}</p>')
    style = (STYLE + "main{max-width:1200px;margin:0 auto;padding:16px}table{border-collapse:collapse;margin:8px 0}"
             "td,th{border:1px solid #DFE2E8;padding:6px 8px;vertical-align:top;text-align:left}"
             ".stance{margin-top:4px;padding-left:8px;border-left:3px solid #C9D6EE}.muted{color:#5B6170}.warn{color:#A4262C}.sev{font-size:12px}blockquote{margin:4px 0;padding-left:8px;"
             "border-left:3px solid #DFE2E8;font-family:ui-monospace,monospace;font-size:12.5px}")
    return (f"<!doctype html><html lang=en><head>{POLICY}<meta charset=utf-8><meta name=viewport "
            f"content=\"width=device-width,initial-scale=1\"><title>Review panel: {_e(panel['subject']['name'])}"
            f"</title><style>{style}</style></head><body><main>{body}</main></body></html>\n")
