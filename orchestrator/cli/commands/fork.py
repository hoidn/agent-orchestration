"""`orchestrator fork` (design run_fork_and_tune, F1 to F9).

`fork RUN_ID --at SITE [--provider ROLE] [--model M] [--effort E] | --rerun --snapshots DIR --into FORK_DIR`
continues a copy of a finished run from one provider site with one setting changed. `FORK_DIR/workspace` is the
snapshot taken before the site's first effect (`snapshots.py`) plus a copy of the parent's run root cut back to what
existed when that snapshot was taken (`truncate_run_root`): the journal's first `journal_bytes`, the attempt
directories started before them, and no derived view. The role symbol
and the string literals the flags name are replaced at the site's call form in a copy of the source; a source outside
the workspace is copied to `FORK_DIR/sources/` and bound read-only at its own path. Every process of the
continuation runs under `bwrap` with `FORK_DIR/workspace` bound at the parent workspace's path (F4).

Inside that namespace the edited program must differ from the parent's at SITE only, and its plan
(`rebase.compute_plan`) must cut at the snapshot's effect and keep exactly the commits before it; plain
`resume --accept-changes=TOKEN` then continues the fork (rule C10 unchanged). `--rerun` changes no setting: plain
`resume` continues the truncated journal under the parent's program from the site (F9).
`FORK_DIR/fork.json` records the fork (F6): it is the copy's lineage record under boundary invariant 1 (the source
run, the cut and the digest of the journal bytes before it, the changed settings, the fork's program). `own_usage`
reads a fork's own attempts and their priced usage (F7).
`--continue FORK_DIR` resumes a fork in its namespace (F8); `--no-run` stops once the fork is made.

Reads the parent's run root, journal, provider manifest and source, and the snapshot index; never writes the
parent's workspace, run root or source. A refusal exits 2 and leaves no `FORK_DIR`; otherwise the exit status is the
continued run's.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys

from orchestrator.workflow.evaluated.snapshots import copy_tree, git_outside, index_rows

PLAN_MODULE = "orchestrator.cli.commands.fork"
UNSUPPORTED_CLASSES = frozenset({"run_ref", "request_input", "agent", "agent_turn"})
LITERAL_SETTINGS = ("model", "effort")


class ForkRefusal(ValueError):
    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


@dataclass(frozen=True)
class Edit:
    """One replacement in a source file: `old` at the 1-based `line` and `column` becomes `new`."""

    setting: str
    path: Path
    line: int
    column: int
    old: str
    new: str
    before: str
    after: str


@dataclass(frozen=True)
class Prepared:
    """What the fork copies and edits, read from the parent before anything is written."""

    workspace: Path
    run_root: Path
    site: str
    identity: str           # the first effect of SITE the parent started
    row: dict               # the snapshot's index row
    snapshot: Path          # DIR/<run id>/<seq>
    journal: bytes          # the parent's journal when the fork was made
    program_digest: str
    edits: tuple[Edit, ...]  # empty for --rerun
    source: Path            # the file of SITE's call form
    hidden: tuple[str, ...]  # directories no step sees: the snapshot directory, and each --hide


def fork_command(args) -> int:
    if args.continue_dir is not None:
        into = Path(os.path.abspath(args.continue_dir))
        try:
            require_same_path(Path(json.loads((into / "fork.json").read_text(encoding="utf-8"))["parent"]["workspace"]))
        except (OSError, ValueError) as exc:
            return _refused(exc)
        return continue_fork(into)
    if not (args.run_id and args.at and args.snapshots and args.into):
        return _refused(ForkRefusal("fork_usage", "RUN_ID, --at, --snapshots and --into are required"))
    into = Path(os.path.abspath(args.into))
    try:
        if os.path.lexists(into):
            raise ForkRefusal("fork_destination_exists", f"{into} exists")
        if within(into, Path.cwd(), Path(args.snapshots)):
            raise ForkRefusal("fork_destination_inside_parent", f"{into} lies at or inside the parent's workspace or "
                              "snapshot directory")
        prepared = prepare(args, Path.cwd())
        require_same_path(prepared.workspace)
    except (OSError, ValueError) as exc:
        return _refused(exc)
    try:
        make(prepared, into)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        if os.path.lexists(into):
            remove_tree(into)
        return _refused(exc)
    if args.no_run:
        from orchestrator.cli.progress import launcher
        print(f"fork made in {into}; continue it with: {launcher()} fork --continue {into}")
        return 0
    return continue_fork(into)


def within(path: Path, *roots: Path) -> bool:
    """`path` is at or under one of `roots`, links resolved."""
    path = Path(os.path.realpath(path))
    return any(path == root or root in path.parents for root in map(Path, map(os.path.realpath, roots)))


def _refused(exc: Exception) -> int:
    print(f"[{getattr(exc, 'code', 'fork_refused')}] {exc}", file=sys.stderr)
    return 2


# ---- the parent, read only ---------------------------------------------------------------------------------------

def prepare(args, workspace: Path) -> Prepared:
    """Every refusal of F5 that the parent decides, in the order of the design's table."""
    from orchestrator.workflow.evaluated.authority import load_run_authority, refuse_retired_run_target

    run_root = workspace / ".orchestrate" / "runs" / args.run_id
    if not (run_root / "run.json").is_file():
        raise ForkRefusal("fork_run_not_found", f"{run_root} holds no run (fork reads the working directory's "
                          ".orchestrate/runs only; a run under --state-dir cannot be forked)")
    refuse_retired_run_target(run_root)
    from orchestrator.planning import applied_run_refusal
    if why := applied_run_refusal(run_root, "fork"):
        raise ForkRefusal("plan_applied_run_refused", why)
    if is_fork_workspace(workspace):
        raise ForkRefusal("fork_parent_edited", f"{workspace} is a fork's workspace: a fork of a fork is refused")
    outside = git_outside(workspace)
    if outside is not None:
        raise ForkRefusal("fork_git_outside_workspace", f"the workspace's git repository {outside} lies outside it, "
                          "so a forked step that commits would move the parent's branch")
    authority = load_run_authority(run_root)
    journal = authority.memo_path.read_bytes()
    rows = [json.loads(line) for line in journal.splitlines()]
    require_idle(authority, run_root)
    if any(row["record"] in ("rebased", "invalidated") for row in rows):
        raise ForkRefusal("fork_parent_edited", "the parent's journal holds a rebased or invalidated record")
    node = provider_node(authority.program, args.at)
    identity = first_start(rows, args.at)
    row = snapshot_row(Path(args.snapshots), args.run_id, identity, journal)
    snapshot = Path(args.snapshots) / args.run_id / str(row["seq"])
    edits = () if args.rerun else setting_edits(args, node, authority.header, workspace, snapshot)
    require_supported(authority.program)
    hidden = (str(Path(args.snapshots)), *(os.path.abspath(path) for path in getattr(args, "hide", None) or ()))
    return Prepared(workspace, run_root, args.at, identity, row, snapshot, journal, authority.program.digest, edits,
                    _position(node)[0], hidden)


def require_idle(authority, run_root: Path) -> None:
    """No writer holds `run.lock` and the journal has no pending start."""
    from orchestrator.workflow.evaluated.machine import site_classes
    from orchestrator.workflow.evaluated.memo import read_memo

    with parent_locked(run_root):
        pass
    if read_memo(authority.memo_path, site_classes(authority.program)).pending_starts:
        raise ForkRefusal("fork_parent_running", "the parent's journal has a pending start")


@contextmanager
def parent_locked(run_root: Path):
    """Hold the parent's writer lock (an `flock` of `run.lock`, opened read-only, so nothing is written);
    `fork_parent_running` when a writer holds it."""
    descriptor = os.open(run_root / "run.lock", os.O_RDONLY | os.O_CLOEXEC)
    try:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ForkRefusal("fork_parent_running", f"a writer holds {run_root / 'run.lock'}") from None
        yield
    finally:
        os.close(descriptor)


def provider_node(program, site: str):
    from orchestrator.workflow.evaluated.machine import site_nodes

    node = site_nodes(program).get(site)
    if node is None:
        raise ForkRefusal("fork_site_unknown", f"{site} is not a site of the parent's program")
    if node["class"] != "provider":
        raise ForkRefusal("fork_site_not_provider", f"{site} is a {node['class']} site")
    return node


def require_supported(program) -> None:
    from orchestrator.workflow.evaluated.machine import site_classes
    from orchestrator.workflow.evaluated.parallel import has_parallel

    found = sorted(UNSUPPORTED_CLASSES & set(site_classes(program).values())) + (
        ["parallel map"] if has_parallel(program) else [])
    if found:
        raise ForkRefusal("fork_class_unsupported", f"the parent's program holds {', '.join(found)}")


def first_start(rows: list[dict], site: str) -> str:
    """The identity of the first `started` row whose site key is `site`."""
    from orchestrator.workflow.evaluated.memo_reducer import _DYNAMIC_INDEX

    for row in rows:
        if row["record"] == "started" and site in (row["identity"], _DYNAMIC_INDEX.sub("[*]", row["identity"])):
            return row["identity"]
    raise ForkRefusal("fork_site_not_reached", f"the parent started no effect of {site}")


def snapshot_row(root: Path, run_id: str, identity: str, journal: bytes) -> dict:
    """The index row of the snapshot taken before `identity`, checked against the parent's journal now."""
    row = next((row for row in index_rows(root, run_id) if row["identity"] == identity), None)
    if row is None:
        raise ForkRefusal("fork_snapshot_missing", f"{root} holds no snapshot taken before {identity}")
    if hashlib.sha256(journal[:row["journal_bytes"]]).hexdigest() != row["journal_sha256"]:
        raise ForkRefusal("fork_snapshot_stale", f"the parent's journal no longer starts with the bytes snapshot "
                          f"{row['seq']} digests")
    return row


# ---- the edit (F2) -----------------------------------------------------------------------------------------------

def setting_edits(args, node, header, workspace: Path, snapshot: Path) -> tuple[Edit, ...]:
    edits = [literal_edit(node, setting, getattr(args, setting)) for setting in LITERAL_SETTINGS
             if getattr(args, setting) is not None]
    if args.provider is not None:
        edits.insert(0, role_edit(node, args.provider, header, workspace, snapshot))
    if not edits:
        raise ForkRefusal("fork_no_change", "name --provider, --model or --effort, or --rerun")
    if all(edit.old == edit.new for edit in edits):
        raise ForkRefusal("fork_no_change", "every setting named already has that value at the site")
    return tuple(edits)


def literal_edit(node, setting: str, value: str) -> Edit:
    if not (value.isascii() and value.isprintable()):
        raise ForkRefusal("fork_setting_value_invalid", f"--{setting} {value!r} is not printable ASCII")
    literal = node["policy"].get(setting)
    if literal is None or literal.get("k") != "lit" or not isinstance(literal.get("v"), str):
        raise ForkRefusal("fork_setting_not_literal", f":{setting} is not a string literal at the call form")
    path, line, column = _position(literal)
    return Edit(setting, path, line, column, json.dumps(literal["v"]), json.dumps(value), literal["v"], value)


def role_edit(node, role: str, header, workspace: Path, snapshot: Path) -> Edit:
    if role not in bound_roles(header, workspace):
        raise ForkRefusal("fork_provider_unbound", f"the run's provider manifest binds no role {role}")
    path, line, start, old = site_role(node, workspace, snapshot)
    return Edit("provider", path, line, start, old, role, old, role)


def bound_roles(header, workspace: Path) -> set[str]:
    """The roles the run's provider manifest binds."""
    manifest = workspace / header["resume_request"]["provider_externs_path"]
    return set(json.loads(manifest.read_text(encoding="utf-8")))


def site_role(node, workspace: Path, snapshot: Path) -> tuple[Path, int, int, str]:
    """(file, line, column, symbol) of the role symbol after `(provider-result` at the call form's recorded position
    (the checked program records the template, not the role)."""
    path, line, column = _position(node)
    text = source_text(path, workspace, snapshot).splitlines()[line - 1][column - 1:]
    found = re.match(r"\(provider-result(\s+)([^\s()]+)", text)
    if found is None:
        raise ForkRefusal("fork_setting_not_literal", f"{path}:{line}:{column} is not a provider-result form")
    return path, line, column + len("(provider-result") + len(found.group(1)), found.group(2)


def _position(node) -> tuple[Path, int, int]:
    path, line, column = node["@"]["span"].rsplit(":", 2)
    return Path(path), int(line), int(column)


def source_text(path: Path, workspace: Path, snapshot: Path) -> str:
    """The source as the parent ran it: the snapshot's copy of a file inside the workspace, else the file itself."""
    inside = workspace in path.parents
    return (snapshot / path.relative_to(workspace) if inside else path).read_text(encoding="utf-8")


def edited(text: str, edits) -> str:
    """`text` with each edit's `old` at its position replaced by `new`, right to left."""
    lines = text.splitlines(keepends=True)
    for edit in sorted(edits, key=lambda edit: (edit.line, edit.column), reverse=True):
        line, start = lines[edit.line - 1], edit.column - 1
        if line[start:start + len(edit.old)] != edit.old:
            raise ForkRefusal("fork_setting_not_literal", f"{edit.path}:{edit.line}:{edit.column} does not hold "
                              f"{edit.old}")
        lines[edit.line - 1] = line[:start] + edit.new + line[start + len(edit.old):]
    return "".join(lines)


# ---- the fork directory ------------------------------------------------------------------------------------------

def make(prepared: Prepared, into: Path) -> dict:
    """Write FORK_DIR (the snapshot, the run root, the edited sources), check the cut in the namespace and write
    `fork.json` (F3, F6); return the record."""
    target = into / "workspace"
    target.mkdir(parents=True)
    copy_tree(prepared.snapshot, target)
    run_copy = target / prepared.run_root.relative_to(prepared.workspace)
    run_copy.parent.mkdir(parents=True, exist_ok=True)
    with parent_locked(prepared.run_root):
        if (prepared.run_root / "memo.jsonl").read_bytes() != prepared.journal:
            raise ForkRefusal("fork_parent_running", "the parent's journal changed after the fork was prepared")
        subprocess.run(["cp", "-a", "--reflink=auto", "--", str(prepared.run_root), str(run_copy)], check=True,
                       capture_output=True)
    truncate_run_root(run_copy, prepared.row["journal_bytes"])
    binds = write_sources(prepared, into)
    mode = "plan" if prepared.edits else "rerun"
    root = prepared.snapshot.parents[1]
    answer = inside(prepared.workspace, into, binds, [mode, prepared.run_root.name, prepared.site, prepared.identity,
                                                      str(prepared.row["journal_bytes"])], prepared.hidden)
    record = {"parent": {"workspace": str(prepared.workspace), "run_id": prepared.run_root.name,
                         "program_digest": prepared.program_digest, "journal_bytes": len(prepared.journal),
                         "journal_sha256": hashlib.sha256(prepared.journal).hexdigest()},
              "snapshot": {"root": str(root),
                           **{key: prepared.row[key] for key in ("seq", "identity", "journal_bytes",
                                                                 "journal_sha256")}},
              "site": prepared.site,
              "changes": [{"setting": edit.setting, "before": edit.before, "after": edit.after}
                          for edit in prepared.edits],
              "program_digest": answer["program_digest"], "token": answer["token"], "binds": binds,
              "hidden": list(prepared.hidden)}
    (into / "fork.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return record


def truncate_run_root(run_root: Path, journal_bytes: int) -> None:
    """Cut a copied run root back to what existed when the snapshot was taken (F3): the journal's first
    `journal_bytes`, only the attempt directories whose `started` row lies before them, and no `state.json` (a view
    `resume` publishes again)."""
    journal = run_root / "memo.jsonl"
    kept, offset = set(), 0
    for line in journal.read_bytes()[:journal_bytes].splitlines(keepends=True):
        row, offset = json.loads(line), offset + len(line)
        if row["record"] == "started":
            kept.add(run_root / Path(row["result_path"]).parent)
    os.truncate(journal, journal_bytes)
    (run_root / "state.json").unlink(missing_ok=True)
    for effect in (run_root / "effects").glob("*"):
        for attempt in effect.iterdir():
            if attempt not in kept:
                shutil.rmtree(attempt)
        if not any(effect.iterdir()):
            effect.rmdir()


def write_sources(prepared: Prepared, into: Path) -> list[list[str]]:
    """Write each edited source: in the fork's workspace when it lies in the parent's, else under FORK_DIR/sources/
    with a read-only bind at its own path; return the binds `[copy, original]`. Unedited (`--rerun`), SITE's source
    outside the workspace is bound read-only at its own path."""
    outside = prepared.workspace not in prepared.source.parents
    binds = [[str(prepared.source), str(prepared.source)]] if outside and not prepared.edits else []
    for index, path in enumerate(sorted({edit.path for edit in prepared.edits})):
        text = edited(source_text(path, prepared.workspace, prepared.snapshot),
                      [edit for edit in prepared.edits if edit.path == path])
        inside_workspace = prepared.workspace in path.parents
        copy = (into / "workspace" / path.relative_to(prepared.workspace) if inside_workspace
                else into / "sources" / str(index) / path.name)
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.write_text(text, encoding="utf-8")
        binds += [] if inside_workspace else [[str(copy), str(path)]]
    return binds


def remove_tree(path: Path) -> None:
    """Remove a directory tree that may hold directories without write permission (copied as the workspace had
    them): give the owner full access to every directory, top down, then remove it, raising on any error."""
    os.chmod(path, os.lstat(path).st_mode | stat.S_IRWXU)
    for root, directories, _files in os.walk(path):
        for name in directories:
            child = os.path.join(root, name)
            if not os.path.islink(child):
                os.chmod(child, os.lstat(child).st_mode | stat.S_IRWXU)
    shutil.rmtree(path)


def require_same_path(workspace: Path) -> None:
    probe = ["bwrap", "--dev-bind", "/", "/", "--bind", str(workspace), str(workspace), "true"]
    if shutil.which("bwrap") is None or subprocess.run(probe, capture_output=True).returncode:
        raise ForkRefusal("fork_same_path_unavailable", f"`{' '.join(probe)}` fails here")


def namespace(workspace: Path, into: Path, binds, read_only=(), hidden=()) -> list[str]:
    """The `bwrap` prefix that hides each directory of `hidden` under an empty tmpfs (the snapshot directory, a
    tune's OUT), then puts FORK_DIR/workspace at the parent workspace's path, each edited outside source at its own,
    and each file of `read_only` (`fork.json`) read-only at its own (F4, F6); bind sources are read from the host,
    so a hidden directory can still provide them. The command runs in a PID namespace of its own (with its own
    `/proc`), so every process it starts ends when it ends or when the caller dies (`--die-with-parent`), by any
    signal."""
    sources = [option for copy, original in [*binds, *([path, path] for path in read_only)]
               for option in ("--ro-bind", copy, original)]
    return ["bwrap", "--dev-bind", "/", "/", *(option for path in hidden for option in ("--tmpfs", str(path))),
            "--bind", str(into / "workspace"), str(workspace), *sources,
            "--unshare-pid", "--proc", "/proc", "--chdir", str(workspace), "--die-with-parent", "--"]


def inside(workspace: Path, into: Path, binds, arguments: list[str], hidden) -> dict:
    """Run this module's plan or rerun step in the namespace; its answer, or its refusal raised."""
    done = subprocess.run(namespace(workspace, into, binds, (), hidden) + [sys.executable, "-m", PLAN_MODULE,
                                                                          *arguments],
                          capture_output=True, text=True)
    answer = json.loads(done.stdout.splitlines()[-1]) if done.stdout.strip() else {
        "code": "fork_plan_failed", "message": done.stderr.strip()}
    if done.returncode:
        raise ForkRefusal(answer["code"], answer["message"])
    return answer


def continue_fork(into: Path) -> int:
    """Resume the fork in its namespace: accepting its plan's token the first time, plain `resume` after (F8).

    `resume`'s stderr is passed on with paths at the parent's workspace shown at the fork's copy, and without its
    lines that name `resume RUN_ID` (on the host that is the parent's run); a fork that did not complete ends with
    one line naming FORK_DIR/workspace and `fork --continue FORK_DIR`."""
    from orchestrator.cli.progress import launcher

    record = json.loads((into / "fork.json").read_text(encoding="utf-8"))
    run_id, workspace = record["parent"]["run_id"], Path(record["parent"]["workspace"])
    from orchestrator.workflow.evaluated.authority import RunTargetRetiredError, refuse_retired_run_target

    run_root = into / "workspace" / ".orchestrate" / "runs" / run_id
    try:
        refuse_retired_run_target(run_root)
    except RunTargetRetiredError as exc:
        return _refused(exc)
    journal = (run_root / "memo.jsonl").read_bytes()
    accepted = any(json.loads(line)["record"] == "rebased" for line in journal.splitlines())
    accept = [f"--accept-changes={record['token']}"] if record["token"] and not accepted else []
    process = subprocess.Popen(namespace(workspace, into, record["binds"], [str(into / "fork.json")],
                                         record["hidden"]) + [
        sys.executable, "-m", "orchestrator", "resume", run_id, *accept, "--no-chat"], stderr=subprocess.PIPE,
        text=True)
    for line in process.stderr:
        if f"resume {run_id}" not in line:
            sys.stderr.write(line.replace(f"{workspace}/", f"{into / 'workspace'}/"))
    status = process.wait()
    if status:
        print(f"fork not completed: its files are under {into / 'workspace'}; continue it with: {launcher()} fork "
              f"--continue {into}", file=sys.stderr)
    return status


def is_fork_workspace(workspace: Path) -> bool:
    """`workspace` is a fork's workspace copy on the host: FORK_DIR/workspace, beside its `fork.json`."""
    return workspace.name == "workspace" and (workspace.parent / "fork.json").is_file()


def refuse_fork_workspace(workspace: Path) -> None:
    """Refuse `resume` or `invalidate` run on the host in a fork's workspace copy: its steps would run outside the
    fork's namespace, at the copy's path instead of the parent's."""
    if is_fork_workspace(workspace):
        from orchestrator.cli.progress import launcher

        raise ForkRefusal("fork_workspace_outside_namespace", f"{workspace} is a fork's workspace; continue the fork "
                          f"in its namespace with: {launcher()} fork --continue {workspace.parent}")


def own_usage(fork_dir: Path) -> dict:
    """The fork's own provider attempts, those started at or after the snapshot's journal offset, where the fork's
    journal begins to differ from the parent's (F7): `calls` and `providers.usage.summed_usage` over their
    `usage.json`."""
    record = json.loads((Path(fork_dir) / "fork.json").read_text(encoding="utf-8"))
    run_root = Path(fork_dir) / "workspace" / ".orchestrate" / "runs" / record["parent"]["run_id"]
    return usage_of([usage for offset, _identity, usage in provider_attempts(run_root)
                     if offset >= record["snapshot"]["journal_bytes"]])


def usage_of(usages: list) -> dict:
    """`calls`, `providers.usage.summed_usage` over attempts' usage (None: unknown) and `neutral_usd`, the same
    attempts priced with cache reads and writes at the plain input rate (`pricing.cache_neutral`)."""
    from orchestrator.providers.pricing import cache_neutral, load_price_table
    from orchestrator.providers.usage import summed_usage

    table = load_price_table()
    return {"calls": len(usages), **summed_usage(usages, table),
            "neutral_usd": summed_usage(usages, cache_neutral(table))["cost_usd"]}


def provider_attempts(run_root: Path) -> list[tuple[int, str, dict | None]]:
    """(offset of its `started` row, identity, usage or None) of each provider attempt of a run, in journal order."""
    attempts, offset = [], 0
    for line in (Path(run_root) / "memo.jsonl").read_bytes().splitlines(keepends=True):
        row, start, offset = json.loads(line), offset, offset + len(line)
        attempt = Path(run_root) / Path(row.get("result_path") or ".").parent
        if row["record"] == "started" and (attempt / "prompt.txt").is_file():
            usage = attempt / "usage.json"
            attempts.append((start, row["identity"],
                             json.loads(usage.read_text(encoding="utf-8")) if usage.is_file() else None))
    return attempts


# ---- inside the namespace ----------------------------------------------------------------------------------------

def plan_inside(run_id: str, site: str, identity: str, journal_bytes: int) -> dict:
    """Run in the fork's namespace (cwd = the parent's path): the edited program differs at SITE only, and its plan
    cuts at `identity` keeping exactly the commits before `journal_bytes` (F2, F3)."""
    from orchestrator.workflow.evaluated.rebase import compute_plan
    from orchestrator.workflow.workspace_files import WorkspaceFiles

    workspace = Path.cwd()
    run_root = workspace / ".orchestrate" / "runs" / run_id
    files = WorkspaceFiles(run_root)
    try:
        authority, candidate, inputs, provider_io = _candidate(run_root, workspace, files)
        changed = changed_sites(authority.program, candidate)
        if changed != [site]:
            raise ForkRefusal("fork_no_change" if not changed else "fork_edit_not_local",
                              f"the edited program differs at {changed or 'no site'}, not at {site} only")
        plan = compute_plan(authority, candidate, inputs, workspace=workspace, provider_io=provider_io)
    finally:
        files.close()
    check_cut(plan.runs_first, plan.kept, plan.cancelled, identity, journal_bytes, plan.cut_reason)
    return {"token": plan.token, "program_digest": candidate.digest}


def rerun_inside(run_id: str, site: str, identity: str, journal_bytes: int) -> dict:
    """Run in the fork's namespace: require that the workspace as restored changes no kept commit's input (the plan
    of the truncated journal under the run's own program has nothing to accept) (F9)."""
    from orchestrator.workflow.evaluated.authority import load_run_authority
    from orchestrator.workflow.evaluated.machine import site_classes
    from orchestrator.workflow.evaluated.memo import read_memo
    from orchestrator.workflow.evaluated.rebase import PlanRefusal, plan_resume

    workspace = Path.cwd()
    run_root = workspace / ".orchestrate" / "runs" / run_id
    try:
        plan = plan_resume(run_root, workspace)
    except PlanRefusal as exc:
        if exc.code != "resume_preflight_failed":
            raise
        authority = load_run_authority(run_root)
        commits = read_memo(authority.memo_path, site_classes(authority.program)).active_commits.values()
        check_cut((identity,), commits, (), identity, journal_bytes, "a commit after the snapshot is kept")
        return {"token": None, "program_digest": authority.program.digest}
    raise ForkRefusal("fork_cut_moved", f"the restored workspace changes a kept step's input: {plan.cut_reason}")


def _candidate(run_root: Path, workspace: Path, files):
    """(authority, the edited program, inputs, provider io); the stored program as the candidate when unchanged."""
    from orchestrator.cli.commands.evaluated import candidate_preflight, prepare_evaluated_resume

    try:
        authority, inputs, provider_io = prepare_evaluated_resume(run_root, workspace=workspace, run_files=files)
    except ValueError as exc:
        if getattr(exc, "code", None) != "resume_program_changed" or not hasattr(exc, "fresh_program"):
            raise
        return candidate_preflight(exc, run_root, workspace, files)
    return authority, authority.program, inputs, provider_io


def changed_sites(stored, fresh) -> list[str]:
    """The site keys at which two programs differ (added, removed or changed), source positions aside."""
    from orchestrator.workflow.evaluated.machine import site_nodes
    from orchestrator.workflow_lisp.closed.build import _strip_provenance

    old, new = ({key: _strip_provenance(node) for key, node in site_nodes(program).items()}
                for program in (stored, fresh))
    return sorted(key for key in old.keys() | new.keys() if old.get(key) != new.get(key))


def check_cut(runs_first, kept, cancelled, identity: str, journal_bytes: int, reason: str) -> None:
    if (tuple(runs_first) != (identity,) or any(entry.offset >= journal_bytes for entry in kept)
            or any(entry.offset < journal_bytes for entry in cancelled)):
        raise ForkRefusal("fork_cut_moved", f"the plan runs {list(runs_first)} first, not {identity}: {reason}")


if __name__ == "__main__":
    step = {"plan": plan_inside, "rerun": rerun_inside}[sys.argv[1]]
    try:
        print(json.dumps(step(sys.argv[2], sys.argv[3], sys.argv[4], int(sys.argv[5]))))
    except (OSError, ValueError) as exc:
        print(json.dumps({"code": getattr(exc, "code", "fork_plan_failed"), "message": str(exc)}))
        sys.exit(2)
