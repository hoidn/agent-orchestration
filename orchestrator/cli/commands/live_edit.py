"""One private editor invocation and the terminal's read-only candidate preview."""

import difflib
import os
from pathlib import Path
import shlex
import stat
import subprocess
import tempfile
import termios

from orchestrator.workflow.evaluated import live_control, live_source
from orchestrator.workflow.evaluated.live_protocol import MAX_BYTES, bounded_json, text
from orchestrator.workflow.evaluated.live_sessions import _inspection, _select


def _read_saved(directory):
    fd = os.open("expression.orc", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_NOCTTY, dir_fd=directory)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.geteuid():
            raise ValueError("editor must save a private regular file")
        saved = stream.read(MAX_BYTES + 1)
    # Reserve the complete owner envelope, including JSON escaping and UTF-8 bytes.
    command = live_control.Control("0" * 64, "0" * 32, "hold", "sel-" + "0" * 64, saved.decode())
    if not text(command.payload, MAX_BYTES) or bounded_json(live_control.edit_packet(command)) is None:
        raise ValueError("invalid or oversized editor output")
    return saved


def edit_expression(original: bytes, *, outside=()) -> bytes:
    """Open an isolated copy. Accept an ordinary atomic save, never a link."""
    argv = shlex.split(os.environ.get("VISUAL") or os.environ.get("EDITOR") or "vi")
    if not argv:
        raise ValueError("empty editor command")
    parent = Path(tempfile.gettempdir()).resolve(strict=True)
    if any(parent.is_relative_to(path.resolve(strict=True)) for path in outside):
        raise ValueError("editor temporary directory overlaps the workspace or run")
    try:
        with tempfile.TemporaryDirectory(prefix="orc-edit-", dir=parent) as name:
            path = Path(name) / "expression.orc"
            directory = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                fd = os.open(path.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=directory)
                with os.fdopen(fd, "wb") as stream:
                    stream.write(original)
                terminal = termios.tcgetattr(0) if os.isatty(0) else None
                try:
                    result = subprocess.run([*argv, str(path)], check=False)
                finally:
                    if terminal is not None:
                        termios.tcsetattr(0, termios.TCSAFLUSH, terminal)
                if result.returncode or not os.path.samestat(os.fstat(directory), os.lstat(name)):
                    raise ValueError("editor failed or replaced the private directory")
                return _read_saved(directory)
            finally:
                os.close(directory)
    except (OSError, termios.error) as exc:
        raise ValueError("cannot open or read the private editor file") from exc


def generation(capture, workspace):
    """Require a fresh owner challenge at this prefix, with the invocation's input policy."""
    if (capture.authority.retired or capture.authority.source_bundle is None
            or not capture.active or capture.terminal is not None):
        return None
    try:
        rights = live_control._exchange(capture.files, frontier=capture.snapshot.complete_bytes)
        if (rights["chat"] is True and rights.get("editable") is True
                and rights["workspace"] == live_control._digest(os.fspath(workspace.resolve(strict=True)))
                and text(rights["generation"], 64)):
            return rights["generation"]
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        return None
    return None


def _current(capture, view, workspace, selected, owner):
    if not owner or generation(capture, workspace) != owner:
        raise ValueError("editor authority changed")
    node = _select(view, selected.key, "edit")
    if node.edit_origin != selected.edit_origin or node.checked_uses != selected.checked_uses:
        raise ValueError("editor selection changed")
    return node


def prepare(run, workspace, selected, owner):
    """Recheck before revealing the bytes and after the editor returns."""
    with _inspection(run, workspace, edits=True) as (capture, view):
        node = _current(capture, view, workspace, selected, owner)
        original = node.selected_bytes
        worktrees = tuple(workspace / item.launch_workspace.json_value() for item in capture.prefix.frontiers
                          if item.launch_workspace is not None)
    saved = edit_expression(original, outside=(workspace, run, *worktrees))
    with _inspection(run, workspace, edits=True) as (capture, view):
        node = _current(capture, view, workspace, selected, owner)
        candidate = live_source.preview(capture, workspace, node, saved)
    with _inspection(run, workspace, edits=True) as (capture, view):
        _current(capture, view, workspace, selected, owner)
    return candidate


def _use_lines(uses):
    return [f"{use.owner} · {use.path} · {use.binding or use.node_id} · {use.site or 'pure'}" for use in uses]


def edited_lines(node):
    row = node.edit_origin
    lines = [f"{row.owner} · {row.kind} · bytes {row.start}:{row.end}", node.selected_bytes.decode()]
    return [*lines, *_use_lines(node.checked_uses)]


def preview_lines(node, candidate):
    row = candidate.row
    lines = [f"Private preview · {candidate.program.digest}", "- " + node.selected_bytes.decode(),
             "+ " + candidate.index.slice(row).decode()]
    lines.extend(_use_lines(candidate.index.uses(row)))
    if candidate.source_only:
        lines.append("Same program · export to display the separate source diff")
    return lines


def diff(node, candidate):
    path = node.edit_origin.file
    original = node._source_bytes.decode().splitlines(keepends=True)
    updated = candidate.bundle.sources[Path(path)].decode().splitlines(keepends=True)
    return "".join(difflib.unified_diff(original, updated, fromfile=path, tofile=path))


def proposal_lines(reply):
    state = reply["state"]
    if state == "preview":
        return _final_lines(reply["preview"], reply["token"])
    if state == "draining":
        return ["Edit proposal · draining · " + (", ".join(reply["blockers"]) or "next outer admission")]
    if state == "applied":
        return [f"Edit applied · {reply['retained']} retained", f"Source {reply['revision']} · program {reply['program']}"]
    lines = ["Edit proposal · " + state]
    if "code" in reply:
        lines.append("Diagnostic " + reply["code"])
    if reply.get("identity"):
        lines.append("Conflict at " + reply["identity"])
    if reply.get("detail"):
        lines.append(reply["detail"])
    lines.extend("Affected use " + key for key in reply.get("uses", ()))
    in_force = reply.get("change_in_force")
    if in_force:
        state = "may be" if in_force == "may" else "is"
        lines.append(f"The accepted change {state} in force. Use report or resume to check the run.")
    elif state in {"refused", "stale"}:
        lines.append("For a fresh execution, edit the workflow separately and launch a new run.")
    return lines


def _final_lines(preview, token):
    lines = ["Final preview", f"{preview['file']} · {preview['owner']} · bytes {preview['start']}:{preview['end']}",
             f"Source {preview['revision']} · program {preview['program']}",
             "Checked permissions retained · " + preview["policy"]]
    lines.extend(difflib.unified_diff(preview["before"].splitlines(), preview["after"].splitlines(),
                                     fromfile="current expression", tofile="proposed expression", lineterm=""))
    for label, key in (("Original use", "old_uses"), ("Candidate use", "uses")):
        lines.extend(f"{label} {use['owner']} · {use['path']} · {use['binding'] or use['node_id']} · {use['site'] or 'pure'}"
                     for use in preview[key])
    lines.extend(f"Retained use {key}" for key in preview["retained_uses"])
    lines.extend(f"Kept {identity} · attempt {attempt}" for identity, attempt in preview["kept"])
    lines.extend(f"Idle lead {scope} · predecessor {previous} · profile {profile}"
                 for scope, previous, profile in preview["leads"])
    lines.extend(f"New effect {site} · {kind}" for site, kind in preview["new_sites"])
    lines.extend(f"Future site {site} · {kind}" for site, kind in preview["future"])
    lines.extend(f"Retained cost {identity} · {cost if cost is not None else 'unknown'} · {bound}"
                 for identity, cost, bound in preview["costs"])
    next_dispatch = list(preview["next"])
    if preview.get("next_pending", not next_dispatch):
        next_dispatch.append("pending transition")
    lines.append("Next dispatch · " + (", ".join(next_dispatch) or "no further dispatch"))
    lines.append(f"confirm {token} · within 60 seconds · cancel")
    return lines
