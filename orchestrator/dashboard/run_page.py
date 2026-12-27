"""Run page HTML (design D2 to D4), one function per section.

Input is a `DashboardRunDetail` from `RunProjector.project_detail` and the `CommandSet` from `CommandBuilder`, plus
the selection the query names (`step`, an identity, and `tab`). The page is a summary bar, the steps column (one
card per parallel map, one row per other effect, the next effect when the view knows it, the commands) and the
selected step's panel with six tabs; a running or settling run's page reloads every 5 seconds. A retired run's page
holds the summary and its refusal line only. Every value shown is escaped; every file link is a
`FileReferenceResolver` reference rendered through `file_href`; the panel reads the selected row's linked attempt
files (the readable stream's last 60 lines, the prompt, stderr) and the run's `usage.json` files; the Chat tab also
reads what `chat_state` reads and the row's operator messages (design A5); the Source tab reads what `source_view`
reads (the run's `closed_program.json` and one confined source file). Nothing else. Under `dashboard --terminal` the Chat tab of an ended call
with a continue command, and of a live interactive row with its attach lines, links to the browser terminal (design
dashboard_chat X10). Under `dashboard --write` the Chat tab of a row that accepts messages holds the message form in
place of the `orchestrator message` line and the readable stream in a frame (`chat_stream`), and does not reload
itself (B2 to B4).
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Mapping, Optional
from urllib.parse import quote

from orchestrator.dashboard.commands import (CHAT_REASONS, INTERACTIVE_SENTENCES, chat_state, interactive_state,
                                             interactive_terminal)
from orchestrator.dashboard.effect_html import select_href, step_href
from orchestrator.dashboard.file_pages import chip, e, file_href, json_html, page, start_time, workflow_name
from orchestrator.dashboard.files import FileReferenceResolver, UnsafePathError
from orchestrator.dashboard.preview import PreviewRenderer
from orchestrator.dashboard.source_view import source_view
from orchestrator.dashboard.terminal import USER, launch_directory, session_name, type_line
from orchestrator.providers.usage import HISTORY_NOTE, usage_bound
from orchestrator.providers.observation import terminal_safe_text
from orchestrator.workflow.evaluated.attempts import map_group
from orchestrator.workflow.evaluated.operator_messages import row_messages
from orchestrator.workflow.evaluated.spend_cap import CAPPED_CLASSES as PROVIDER_CLASSES
from orchestrator.workflow.evaluated.views import IN_FLIGHT, duration_text, map_groups, map_summary, report_snapshot

LIVE = ("running", "settling")      # a run whose pages reload themselves (D4)
TABS = ("activity", "prompt", "result", "errors", "chat", "source")
STREAM_LINES = 60
OPEN_GROUP_LIMIT = 8
_ICONS = {"completed": "✓", "running": "●", "settling": "●", "suspended": "◷", "failed": "✕", "interrupted": "■", "invalidated": "⊘",
          "waiting": "○"}


def run_page(detail, commands, *, now: datetime, step: Optional[str] = None, tab: Optional[str] = None,
             terminal=None, write=None, refused: Optional[str] = None) -> str:
    """The run page; `terminal` is the dashboard's `Terminal` under `--terminal`, else None; `write` its `WriteAccess`
    under `--write`, which makes the form's tokens, else None; `refused` the code of a message post that wrote
    nothing (design dashboard_chat B2), shown on the Chat tab. A page that holds the form does not reload itself."""
    row = detail.row
    crumbs = (workflow_name(row),)
    lines = _summary(detail, now)
    if row.display_status == "retired":
        return page(f"{workflow_name(row)} run", [*lines, f"<p>{e(row.failure_summary)}</p>"], crumbs=crumbs)
    pending_host_input = detail.state.get("pending_host_input") if isinstance(detail.state, Mapping) else None
    if isinstance(pending_host_input, Mapping):
        lines.extend(_pending_host_input_section(row, pending_host_input))
    lines.extend(warnings_section(list(detail.warnings) + list(commands.warnings)))
    selected = _selected(detail, step)
    tab = tab if tab in TABS else "activity"
    source = source_view(detail, selected, page_order(detail.steps)) if tab == "source" and selected is not None else None
    chat, form = _chat(detail, selected, terminal, write, refused) if tab == "chat" else ([], False)
    lines.extend(['<div class="columns">', *_steps_section(detail, commands, selected, tab, source),
                  *_panel(detail, selected, tab, source, chat), "</div>"])
    if isinstance(detail.state, Mapping) and detail.state.get("programs"):
        lines.extend(_programs_section(detail.state["programs"]))
    lines.extend(_values_section(detail))
    return page(f"{workflow_name(row)} run", lines, crumbs=crumbs, refresh=row.display_status in LIVE and not form)


def file_links(row, file_refs) -> list[str]:
    """A `<ul>` of attempt-file links, each its file name (its label after it when that differs, as for unmasked
    provider output) with the `scope:route` locator as its title; the effect page shares it."""
    lines = ["<ul>"]
    for name, file_ref in file_refs.items():
        label = f" ({e(file_ref.label)})" if file_ref.label and file_ref.label != name else ""
        lines.append(f'<li><a href="{file_href(row, file_ref)}" title="{e(file_ref.scope)}:{e(file_ref.route_path)}">'
                     f"{e(name)}</a>{label}</li>")
    lines.append("</ul>")
    return lines


def warnings_section(warnings: list[str]) -> list[str]:
    if not warnings:
        return []
    return ['<section class="card box"><h2>Warnings</h2><ul>', *(f"<li>{e(warning)}</li>" for warning in warnings),
            "</ul></section>"]


def _summary(detail, now: datetime) -> list[str]:
    """D2: status, workflow, workspace (its root as the title), run id, start, elapsed, steps done, usage. The steps
    figure counts the rows that are not invalidated, as `report`'s progress counts them apart, and names the
    invalidated ones after it: `3 of 3 done · 2 invalidated`."""
    row = detail.row
    meta = [f'<span title="{e(row.workspace_root)}">{e(row.workspace_label)}</span>', f"run <code>{e(row.run_dir_id)}</code>"]
    if started := start_time(row.started_at, now):
        meta.append(f'started <time datetime="{e(row.started_at)}" title="{e(row.started_at)}">{e(started)}</time>')
    done = sum(step.status == "completed" for step in detail.steps)
    invalidated = sum(step.status == "invalidated" for step in detail.steps)
    steps = f"{done} of {len(detail.steps) - invalidated} done"
    steps += f" · {invalidated} invalidated" if invalidated else ""
    figures = [("Elapsed", "unknown" if row.elapsed_seconds is None else duration_text(row.elapsed_seconds)),
               ("Steps", steps), ("Usage", _usage(detail))]
    return ['<section class="summary" aria-label="Run summary">',
            f'<div><div class="title">{chip(row.display_status)}<h1>{e(workflow_name(row))}</h1></div>',
            f'<p class="meta">{" · ".join(meta)}</p></div>',
            "<dl>" + "".join(f"<div><dt>{e(term)}</dt><dd>{e(value)}</dd></div>" for term, value in figures) + "</dl>",
            "</section>"]


def _usage(detail) -> str:
    """The run's tokens and cost as `report` sums them (`report_snapshot`); `unknown` when no attempt reported."""
    if not isinstance(detail.state, Mapping):
        return "unknown"
    usage = report_snapshot(detail.state, detail.row.run_root)["run"].get("usage")
    return "no provider calls" if usage is None else usage_line(usage)


def usage_line(usage: Mapping) -> str:
    """One `report` usage summary as the dashboard shows it, marked as `report` marks it (`usage.usage_bound`)."""
    if usage["tokens"] is None:
        return "unknown"
    bound = usage_bound(usage)
    cost = "cost unknown" if usage["cost_usd"] is None else f"USD {usage['cost_usd']:.4g}"
    history = f" · {HISTORY_NOTE}" if usage.get("upper_bound") else ""
    return f"{bound}{sum(usage['tokens'].values()):,} tokens · {cost}{history}"


def _selected(detail, ref: Optional[str]):
    """The row `ref` names; else the first in flight, the last failed, the last row, among the rows that are not
    invalidated when there are any; None for a run without rows."""
    by_ref = {step.ref: step for step in detail.steps}
    if ref in by_ref:
        return by_ref[ref]
    nodes = detail.cursor.nodes if detail.cursor is not None else []
    flying = [by_ref[node.step_id] for node in nodes if node.kind == "in_flight" and node.step_id in by_ref]
    kept = [step for step in detail.steps if step.status != "invalidated"] or detail.steps
    failed = [step for step in kept if step.status == "failed"]
    return (flying or failed[-1:] or kept[-1:] or [None])[0]


def _steps_section(detail, commands, selected, tab: str, source=None) -> list[str]:
    """One row per effect; the rows of one parallel map fold into one `<details>` card headed by its counts, open up
    to `OPEN_GROUP_LIMIT` items (R4); then the next effect when it has no row, then the commands. With the Source
    tab (`source`) each row carries its form's class, which the tab's hover rules name."""
    row = detail.row
    sites = source.sites if source is not None else {}
    lines = ['<section class="steps" aria-label="Steps">', "<h2>Steps</h2>"]
    groups = map_groups(detail.steps, lambda step: step.ref)
    shown = set()
    for step in detail.steps:
        group = map_group(step.ref)
        if group is None:
            lines.append(_step_row(row, step, selected, tab, card=True, site=sites.get(step.ref, "")))
        elif group not in shown:
            shown.add(group)
            members = groups[group]
            opened = " open" if len(members) <= OPEN_GROUP_LIMIT else ""
            summary = map_summary(group, [member.status for member in members])
            lines.append(f'<details class="card"{opened}><summary>{e(summary)}</summary>')
            lines.extend(_step_row(row, member, selected, tab, site=sites.get(member.ref, "")) for member in members)
            lines.append("</details>")
    lines.extend(_next_rows(detail))
    lines.extend(_commands_block(commands))
    lines.append("</section>")
    return lines


def page_order(steps) -> list:
    """The rows in the order the step list shows them: a parallel map's items together, where its first item is."""
    groups = map_groups(steps, lambda step: step.ref)
    shown, order = set(), []
    for step in steps:
        group = map_group(step.ref)
        if group is None:
            order.append(step)
        elif group not in shown:
            shown.add(group)
            order.extend(groups[group])
    return order


def _step_row(row, step, selected, tab: str, *, card: bool = False, site: str = "") -> str:
    """Status icon (its accessible name the status), the label linking the row's selection (identity as its title),
    the second line, and the time; `site` is its form's class on the Source tab."""
    classes = " ".join(name for name in ("card" if card else "", "step", site, "selected" if step is selected else "")
                       if name)
    current = ' aria-current="true"' if step is selected else ""
    return (f'<div class="{classes}">{_icon(step.status)}<span class="what">'
            f'<a href="{select_href(row, step.ref, tab)}" title="{e(step.ref)}"{current}>{e(step.label or step.name)}</a>'
            f'<span class="sub">{_second_line(row, step)}</span></span><span class="time">{e(step.time_text)}</span></div>')


def _icon(status: str) -> str:
    return (f'<span class="icon is-{e(status)}" role="img" aria-label="{e(status.capitalize())}">'
            f'{_ICONS.get(status, "•")}</span>')


def _second_line(row, step) -> str:
    """A completed row's produced files (R5), a failed row's error code, else its attempt and, running, its last output
    (L1); and its program."""
    if step.status == "completed" and step.produced:
        parts = [" ".join(f'<a href="{file_href(row, ref)}">{e(ref.label or ref.route_path)}</a>' for ref in step.produced)]
    elif step.status == "failed":
        parts = [e(error_code(step.error)), *_retry_at(step.retry_at)]
    else:
        parts = [] if step.attempt is None else [f"attempt {e(step.attempt)}"]
        parts += [e(step.last_output)] if step.last_output else []
    if step.program is not None:
        parts.append(f"program {e(step.program)}")
    return " · ".join(parts)


def _retry_at(when: Optional[str]) -> list[str]:
    """`retry at <time>` for a failed row whose next attempt waits to start (RT16), its time shown as the run's start
    time is; none for any other row."""
    if not when:
        return []
    return [f'retry at <time datetime="{e(when)}" title="{e(when)}">{e(start_time(when, datetime.now().astimezone()))}'
            '</time>']


def error_code(error) -> str:
    code = error.get("code") if isinstance(error, Mapping) else None
    return str(code or "unknown")


def _next_rows(detail) -> list[str]:
    """The next effect, shown waiting, when the view knows it and it has no row yet."""
    refs = {step.ref for step in detail.steps}
    nodes = detail.cursor.nodes if detail.cursor is not None else []
    return [f'<div class="card step next">{_icon("waiting")}<span class="what"><span title="{e(node.step_id)}">'
            f'{e(node.name)}</span><span class="sub">next</span></span><span class="time"></span></div>'
            for node in nodes if node.kind == "next_effect" and node.step_id not in refs]


def _commands_block(commands) -> list[str]:
    """The location-independent `report` and `resume` lines as selectable text (the CSP allows no script)."""
    shown = [command for command in (commands.report, commands.resume) if command is not None]
    return ['<div class="card box commands" role="group" aria-label="Commands"><h3>Commands</h3>',
            *(f"<pre>{e(command.shell_text)}</pre>" for command in shown),
            *([] if shown else ["<p>Commands unavailable for this run.</p>"]), "</div>"]


def _panel(detail, step, tab: str, source=None, chat: Optional[list[str]] = None) -> list[str]:
    """D3: the selected row's label and identity, the six tabs as links, the selected tab and the row's files."""
    if step is None:
        return []
    row = detail.row
    current = {name: ' aria-current="page"' if name == tab else "" for name in TABS}
    links = "".join(f'<a href="{select_href(row, step.ref, name)}"{current[name]}>{name.capitalize()}</a>' for name in TABS)
    files = ["<h3>Files</h3>", *file_links(row, step.file_refs)] if step.file_refs else []
    content = (chat if tab == "chat" else source.lines if tab == "source"
               else _TAB_CONTENT[tab](detail, step))
    return ['<section class="panel" aria-label="Selected step">', f"<h2>{e(step.label or step.name)}</h2>",
            f'<p class="meta"><code>{e(step.ref)}</code> · <a href="{step_href(row, step)}">Effect page</a></p>',
            *([_INVALIDATED] if step.status == "invalidated" else []), '<div class="body">',
            f'<nav class="tabs" aria-label="Step output">{links}{_output_note(step, tab)}</nav>',
            '<div class="content">', *content, "</div></div>", *files, "</section>"]


_UNMASKED = '<span class="note">Unmasked provider output</span>'
_INVALIDATED = ('<p class="note invalidated">This step was invalidated: its result is not part of the run\'s '
                "outcome.</p>")


def _output_note(step, tab: str) -> str:
    """The output tabs' label for a provider-class row, whose files carry provider output (design V3); none for
    another row, such as a command, and none on the Source tab, which shows source."""
    return _UNMASKED if step.kind in PROVIDER_CLASSES and tab != "source" else ""


def _activity(detail, step) -> list[str]:
    """The last `STREAM_LINES` lines of the readable stream the link policy links: `activity.txt`, else `stdout.txt`."""
    ref = step.file_refs.get("activity.txt") or step.file_refs.get("stdout.txt")
    if ref is None:
        return ["<p>This step has no readable stream.</p>"]
    name = Path(ref.route_path).name
    return [*_file_text(ref, lambda path: PreviewRenderer().tail(path, STREAM_LINES)),
            f'<p><a href="{file_href(detail.row, ref)}">Open {e(name)}</a></p>']


def _prompt(detail, step) -> list[str]:
    ref = step.file_refs.get("prompt.txt")
    if ref is None:
        return ["<p>This step has no prompt file.</p>"]
    return _file_text(ref, PreviewRenderer().preview)


def _result(detail, step) -> list[str]:
    payload = detail.state["steps"][step.ref]
    lines = [f"<pre>{json_html(payload['value'])}</pre>"] if "value" in payload else ["<p>No result value yet.</p>"]
    if step.produced:
        lines.append("<ul>" + "".join(f'<li><a href="{file_href(detail.row, ref)}">{e(ref.label or ref.route_path)}</a></li>'
                                      for ref in step.produced) + "</ul>")
    return lines


def _errors(detail, step) -> list[str]:
    lines = [] if step.error is None else [f"<pre>{json_html(step.error)}</pre>"]
    ref = step.file_refs.get("stderr.txt")
    if ref is not None:
        lines.extend(["<h3>stderr</h3>", *_file_text(ref, lambda path: PreviewRenderer().tail(path, STREAM_LINES))])
    return lines or ["<p>No errors.</p>"]


# B2: why a message post wrote nothing, by the code its redirect names
REFUSED = {"call_ended": "The message was not sent: the attempt this page showed has ended.",
           "input_closed": "The message was not sent: the call's input has closed.",
           "no_open_input": "The message was not sent: this call does not accept messages.",
           "message_invalid": "The message was not sent: a message is UTF-8 text without NUL, at most 8,000 bytes.",
           "too_many_messages": "The message was not sent: the attempt has 100 messages, its limit."}


def _chat(detail, step, terminal=None, write=None, refused: Optional[str] = None) -> tuple[list[str], bool]:
    """A1: the state line with its reason (A2), the readable stream as Activity shows it, then the commands (A3, A4),
    each with its notes; before them the terminal's link and its line (X10). First, the line of a message post that
    wrote nothing (B2), for a code of `REFUSED`. Under `--write` (`write`), a row that accepts messages has the
    stream in a frame and the message form in place of the `orchestrator message` line, its last command (B2 to
    B4), and the messages are listed in the frame, which stays current, not on the page. Returns the lines and
    whether they hold the form; nothing for a run without rows (`step` None)."""
    if step is None:
        return [], False
    row = detail.row
    payload = detail.state["steps"][step.ref]
    reason, commands = chat_state(row.workspace_root, row.run_root, payload, live=step.status in IN_FLIGHT)
    if reason == "managed":
        return [*_refused(refused), f'<p class="state" data-reason="managed">{e(CHAT_REASONS[reason])}</p>',
                *_activity(detail, step), *_command_lines(commands)], False
    linked, sentence = _terminal_lines(row, step, reason, commands, terminal)
    held, interactive = _interactive_state(row, payload) if reason == "interactive" else ("", None)
    sentence = sentence or interactive
    state = (f'<p class="state" data-reason="{e(reason)}"{held}>{e(sentence or CHAT_REASONS[reason])}</p>' if reason
             else '<p class="state">This call accepts messages.</p>')
    form = _form(row, step, payload, write) if write is not None and reason is None else []
    stream = [_frame(row, step)] if form else _activity(detail, step)
    return [*_refused(refused), state, *stream, *([] if form else _messages(detail, step)), *form,
            '<div role="group" aria-label="Chat commands">', *linked,
            *_command_lines(commands[:-1] if form else commands), "</div>"], bool(form)


def _command_lines(commands) -> list[str]:
    """Each command as selectable text, then its notes."""
    return [line for command in commands for line in
            (f"<pre>{e(terminal_safe_text(command.shell_text))}</pre>",
             *(f'<p class="note">{e(note)}</p>' for note in command.warnings))]


def _refused(code: Optional[str]) -> list[str]:
    """B2: the line of a message post that wrote nothing, for a code of `REFUSED`; nothing for another value."""
    return [f'<p class="refused" data-refused="{e(code)}">{e(REFUSED[code])}</p>'] if code in REFUSED else []


def _form(row, step, payload, write) -> list[str]:
    """B2: the message form: one text area and one button, posting to `chat/messages` with the step, the attempt the
    page shows and the token `write` makes for them (S4)."""
    attempt = str(payload.get("attempt"))
    action = f"/runs/{quote(row.workspace_id)}/{quote(row.run_dir_id)}/chat/messages"
    hidden = (("step", step.ref), ("attempt", attempt),
              ("token", write.token(row.workspace_id, row.run_dir_id, step.ref, attempt)))
    return [f'<form method="post" action="{e(action)}" accept-charset="utf-8" aria-label="Send a message">',
            *(f'<input type="hidden" name="{name}" value="{e(value)}">' for name, value in hidden),
            '<textarea name="text" rows="4" required aria-label="Message" style="width:100%"></textarea>',
            '<button type="submit">Send</button></form>']


def _frame(row, step) -> str:
    """B3: the frame that holds the readable stream (`chat_stream`). Its address has no fragment: a fragment's
    navigation scrolls the page that holds the frame."""
    src = f"/runs/{quote(row.workspace_id)}/{quote(row.run_dir_id)}/chat/stream?step={quote(step.ref, safe='')}"
    return (f'<iframe src="{e(src)}" title="Readable stream" '
            'style="width:100%;height:28em;border:1px solid #DFE2E8;border-radius:6px"></iframe>')


FRAME_RELOAD_SECONDS = 3
# B3: the stream's box is a reversed column that scrolls, which a browser keeps anchored at its end, so the newest line
# is in view after every reload without a fragment or a script.
_FRAME_STYLE = ("html,body{height:100%}body{margin:0;display:flex;flex-direction:column;background:#FFF;color:#16181D;"
                "font:12.5px/1.45 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}"
                ".stream{display:flex;flex-direction:column-reverse;overflow-y:auto;flex:1 1 auto;min-height:0}"
                "pre{margin:0;padding:10px 12px;white-space:pre-wrap;word-break:break-word}"
                "p{margin:10px 12px;color:#4A5060}"
                ".messages{flex:0 1 auto;max-height:40%;overflow-y:auto;padding:4px 12px;border-bottom:1px solid #DFE2E8;"
                "font-family:system-ui,-apple-system,'Segoe UI',Roboto,sans-serif}.messages h3,.messages h4{margin:4px 0}"
                ".messages ol{margin:0;padding-left:20px}.muted{color:#4A5060}")


def chat_stream(detail, ref: Optional[str], parity: Optional[str]) -> Optional[str]:
    """B3: the page of the Chat tab's frame for the row `ref` names: the operator messages of its attempts with their
    states (A1), then the readable stream's last `STREAM_LINES` lines in a box shown from its end; while the row is live, a reload after `FRAME_RELOAD_SECONDS` to an address whose query
    differs from this one's (the stream's size in bytes and `n`, which alternates between 0 and 1 with each load, so
    that a stream that did not grow still reloads); once the row has ended, no reload and a line that says so, with a
    link that reloads the Chat tab in the top window (the page that holds the form does not reload itself). None for a
    row the run does not have."""
    step = next((candidate for candidate in detail.steps if candidate.ref == ref), None)
    if step is None:
        return None
    text, size = _stream_text(step)
    row = detail.row
    head = ['<!doctype html>', '<html lang="en"><head><meta charset="utf-8">', "<title>Readable stream</title>"]
    if step.status in IN_FLIGHT:
        again = (f"/runs/{quote(row.workspace_id)}/{quote(row.run_dir_id)}/chat/stream?step={quote(ref, safe='')}"
                 f"&size={size}&n={'0' if parity == '1' else '1'}")
        head.append(f'<meta http-equiv="refresh" content="{FRAME_RELOAD_SECONDS}; url={e(again)}">')
        ended = []
    else:
        ended = [f'<p class="ended" data-ended="call">This call has ended. <a href="{select_href(row, ref, "chat")}" '
                 'target="_top">Reload the tab</a> to see how it ended.</p>']
    listed = _messages(detail, step)
    listed = ['<section class="messages" aria-label="Messages">', *listed, "</section>"] if listed else []
    return "\n".join([*head, f"<style>{_FRAME_STYLE}</style>", "</head><body>", *listed,
                      f'<div class="stream"><div>{text}</div></div>', *ended, "</body></html>"])


def _stream_text(step) -> tuple[str, int]:
    """The readable stream (`activity.txt`, else `stdout.txt`) of a row as the frame shows it, and its size in
    bytes; a line that says why when there is none to show."""
    ref = step.file_refs.get("activity.txt") or step.file_refs.get("stdout.txt")
    if ref is None:
        return "<p>This step has no readable stream.</p>", 0
    preview = PreviewRenderer().tail(ref.absolute_path, STREAM_LINES) if ref.status == "ok" else None
    status = ref.status if preview is None else preview.status
    if status != "ok":
        return f"<p>{e(Path(ref.route_path).name)}: {e(status)}</p>", 0
    if not preview.display_text:
        return "<p>The stream is empty.</p>", preview.size_bytes
    return f"<pre>{preview.display_text}</pre>", preview.size_bytes


def _interactive_state(row, payload) -> tuple[str, Optional[str]]:
    """N10: an interactive row's `data-state` attribute (running, held, ended), and the sentence of a state that
    shows no command: `ended` (the contract launch runs headless) or a record the dashboard does not trust. An
    ended turn is told as ended first: its clean hang-up removed the reservation its record names."""
    state = interactive_state(row.workspace_root, row.run_root, payload)
    if state != "ended" and interactive_terminal(row.workspace_root, row.run_root, payload) is None:
        return "", INTERACTIVE_SENTENCES["untrusted"]
    return f' data-state="{e(state)}"', INTERACTIVE_SENTENCES.get(state)


def _messages(detail, step) -> list[str]:
    """A1: the operator messages of the row's attempts, grouped by attempt, each with its sender, its text and its
    state (`offer_failed` with its reason); nothing for a row without message files (O3, O6)."""
    found = [(attempt, rows) for attempt, rows in row_messages(detail.row.run_root, detail.state["steps"][step.ref],
                                                               detail.state.get("status", "")) if rows]
    if not found:
        return []
    lines = ["<h3>Messages</h3>"]
    for attempt, rows in found:
        lines.append(f'<h4>Attempt {e(attempt)}</h4><ol class="messages" aria-label="Messages of attempt {e(attempt)}">')
        lines.extend(f'<li data-number="{e(row["number"])}" data-state="{e(row["state"])}" '
                     f'data-why="{e(row["reason"] or "")}"><span class="by">{e(row["by"])}</span>: '
                     f'<span class="text">{e(row["text"])}</span> <span class="muted">{e(_state_text(row))}</span></li>'
                     for row in rows)
        lines.append("</ol>")
    return lines


def _state_text(row) -> str:
    return row["state"] if row["reason"] is None else f"{row['state']} ({row['reason']})"


_LINKED = ("This call has ended; continue its conversation in a browser terminal with the link below, or in your own "
           "terminal with the command.")
_LINKED_INTERACTIVE = ("This call's task turn runs in its CLI's own terminal: type into it in a browser terminal with the "
                       "link below, or in your own terminal with the `tmux ... attach` command without `-r`; watch it "
                       "with the one with `-r`. While a terminal is attached to type, the call waits for it.")
_LOGIN = (f'<p class="login" data-user="{e(USER)}">The terminal asks you to sign in: user <code>{e(USER)}</code>, '
          "with the password the dashboard printed once where it was started.</p>")


def _terminal_lines(row, step, reason, commands, terminal) -> tuple[list[str], Optional[str]]:
    """X10: for an ended row with a continue command, or a live `interactive` row with its attach lines, under a
    running terminal, the link (a plain anchor that opens a new browser tab), the login line and the line on how to
    leave, with the state sentence that names the link; when `ttyd` has ended, the line that says so; for an ended
    row's launch directory the wrapper would refuse (`launch_directory`), the line that the terminal is unavailable.
    Nothing without a terminal, for another row, or for a run directory name outside the link's pattern."""
    interactive = type_line(reason, commands) is not None
    if terminal is None or not (reason == "call_ended" or interactive):
        return [], None
    if not terminal.alive():
        return ['<p class="terminal" data-terminal="stopped">The browser terminal has stopped; restart the dashboard '
                'with --terminal to open it again.</p>'], None
    href = terminal.link(row.workspace_id, row.run_dir_id, step.ref)
    if href is None:
        return [], None
    if interactive:
        return [_anchor(href, "Open this call's terminal in a browser tab, to type into it"), _LOGIN,
                '<p class="leave" data-holds="call">While that browser tab is open the call waits, even after the '
                "agent has stopped, until you close the tab or press Ctrl-b d; quitting the CLI there fails the "
                "call.</p>"], _LINKED_INTERACTIVE
    if launch_directory(commands[0].cwd) is None:
        return ['<p class="terminal" data-terminal="unavailable">The browser terminal is unavailable for this call: '
                "its launch directory is missing, not a directory, or reached through a symlink. The command below "
                "shows where it ran.</p>"], None
    name = session_name(row.workspace_root, row.run_dir_id, step.ref, commands[0].argv)
    return [_anchor(href, "Open this conversation in a browser terminal"), _LOGIN,
            f'<p class="leave" data-session="{e(name)}">It runs in the tmux session <code>{e(name)}</code>: closing '
            "the browser tab, or Ctrl-b d, keeps it; quitting the CLI ends it, and the link then asks before it "
            "starts a new one.</p>"], _LINKED


def _anchor(href: str, text: str) -> str:
    return f'<p><a href="{e(href)}" target="_blank" rel="noopener noreferrer">{e(text)}</a></p>'


_TAB_CONTENT = {"activity": _activity, "prompt": _prompt, "result": _result, "errors": _errors}


def _file_text(ref, read) -> list[str]:
    """`read(path)` of a linked file as escaped text, or the file's state when it cannot be shown."""
    preview = read(ref.absolute_path) if ref.status == "ok" else None
    status = ref.status if preview is None else preview.status
    if status != "ok":
        return [f'<p class="muted">{e(Path(ref.route_path).name)}: {e(status)}</p>']
    note = ['<p class="muted">Shortened to fit the page.</p>'] if preview.truncated else []
    return [*note, f"<pre>{preview.display_text}</pre>" if preview.display_text else '<p class="muted">The file is empty.</p>']


def _pending_host_input_section(row, pending_host_input) -> list[str]:
    lines = [
        '<section class="card box"><h2>Pending Host Input</h2><dl>',
        f"<dt>Request</dt><dd>{e(pending_host_input.get('request_id', ''))}</dd>",
        f"<dt>Question</dt><dd>{e(pending_host_input.get('question', ''))}</dd>",
        f"<dt>Answer type</dt><dd><pre>{json_html(pending_host_input.get('answer_contract'))}</pre></dd>",
        f"<dt>Deadline</dt><dd>{e(pending_host_input.get('deadline') if pending_host_input.get('deadline') is not None else 'none')}</dd>",
        f"<dt>Deadline elapsed</dt><dd>{e(pending_host_input.get('deadline_elapsed', False))}</dd>",
        "</dl>",
    ]
    shown = pending_host_input.get("show")
    if isinstance(shown, list) and shown:
        lines.extend(_shown_evidence(row, shown))
    lines.append("</section>")
    return lines


def _shown_evidence(row, shown) -> list[str]:
    resolver = FileReferenceResolver(row.workspace_root, row.run_root)
    lines = ["<h3>Shown evidence</h3><ul>"]
    for item in shown:
        if not isinstance(item, Mapping) or not isinstance(item.get("path"), str):
            continue
        path = item["path"]
        digest = item.get("sha256")
        digest_html = f" <span class=\"muted\">SHA-256: {e(digest)}</span>" if isinstance(digest, str) else ""
        try:
            file_ref = resolver.workspace_ref(path, label=path)
        except UnsafePathError:
            lines.append(f"<li>{e(path)} <span class=\"muted\">unsafe path</span>{digest_html}</li>")
            continue
        lines.append(f"<li><a href=\"{file_href(row, file_ref)}\">{e(path)}</a>{digest_html}</li>")
    lines.append("</ul>")
    return lines


def _programs_section(programs) -> list[str]:
    """A run with several programs (a `rebased` record); step rows name them by index."""
    lines = ['<section class="card box"><h2>Programs</h2><ol start="0">']
    for item in programs:
        cut = "" if item.get("cut") is None else f", cut at byte {e(item['cut'])}"
        lines.append(f"<li><code>{e(item.get('digest', ''))}</code> since {e(item.get('time', ''))}{cut}</li>")
    lines.append("</ol></section>")
    return lines


def _values_section(detail) -> list[str]:
    row = detail.row
    return [
        '<section class="card box"><h2>Inputs</h2>',
        f"<pre>{json_html(detail.bound_inputs)}</pre></section>",
        '<section class="card box"><h2>Outputs</h2>',
        f"<pre>{json_html(detail.workflow_outputs)}</pre></section>",
        '<section class="card box"><h2>Run Error</h2>',
        f"<pre>{json_html(detail.error)}</pre></section>",
        f"<p><a href=\"/runs/{quote(row.workspace_id)}/{quote(row.run_dir_id)}/state\">State JSON</a></p>",
    ]
