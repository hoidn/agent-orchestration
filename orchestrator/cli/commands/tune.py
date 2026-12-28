"""`orchestrator tune RUN_ID --snapshots DIR --candidates FILE --out OUT [--check SITE[:FIELD]] [--verify CMD]
[--repeats K] [--confirm N] [--max-calls N] [--max-cost-usd X]` (design run_fork_and_tune, T1 to T9).

Per provider site of a finished, passing parent run, `tune` forks with the parent's own setting (the control) and
with each candidate setting, reads the pipeline's check in each fork, and reports per site the cheapest setting that
still passes. A candidate may name another vendor's role; it is screened like any other. Forks are screening
evidence (`inherited`); only whole runs are results.

The check is found by contract (T2): the one `command` site whose result is a record with one `Bool` field, or the
one `--check` names. Before any fork runs, `tune` makes every fork it will need with `fork --no-run` and refuses,
naming the site and the fork's code, when any is refused; a site whose setting is not a literal is listed as not
tunable. `OUT/tune.jsonl` holds one row per fork and per confirmation run (T8); the printed report is computed from
those rows and the parent's usage. A fork's workspace is deleted once its row is written; its run root and
`fork.json` are kept.

The combined choice is written as `OUT/tuned.patch` and run whole `--confirm` times from the parent's first snapshot,
under the parent's recipe, at the parent's path (T7); only those runs reach the report's `result` line, and a choice
that passed per site and failed combined is reported as that (`combined`). The patch is confirmed when every one of
those whole runs passes and their mean priced cost is below the parent's: forks choose, whole runs confirm.
`--verify CMD` must also exit 0 in a run's final workspace, in the run's namespace; CMD is an argument of `tune` and
is written nowhere a step can read.

SIGTERM and SIGHUP stop `tune` as Ctrl-C does: the fork in flight is stopped, its workspace removed, the report of
what was done printed, and the exit is 130. Every `fork` it starts dies with it, by any signal (`PR_SET_PDEATHSIG`),
and a fork's processes end with their `fork` (its PID namespace). Every fork hides OUT (`fork --hide`), so no step
reads another fork or the log.

Depends on the public `orchestrator fork` command (run as a subprocess) and on readers: the parent's checked program
and journal, the snapshot index, and the attempts' `usage.json`. Writes only under OUT and the forks it makes; never
the parent's run root or workspace.
"""

from __future__ import annotations

import ctypes
from dataclasses import dataclass, field
import difflib
import json
import os
from pathlib import Path
import shlex
import signal
import subprocess
import sys
import time

from orchestrator.cli.commands.fork import (ForkRefusal, edited, first_start, literal_edit, namespace, own_usage,
                                            provider_attempts, remove_tree, require_same_path, role_edit,
                                            site_role, snapshot_row,
                                            source_text, usage_of, bound_roles, within)
from orchestrator.providers.host_access import HostProviderWarnings
from orchestrator.providers.pricing import load_price_table, prices_model
from orchestrator.workflow.evaluated.machine import site_nodes
from orchestrator.workflow.evaluated.snapshots import copy_tree, index_rows

BOOL = {"kind": "primitive", "name": "Bool"}


class TuneRefusal(ValueError):
    """Refused before any fork runs: exit 2."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


class TuneStop(RuntimeError):
    """Stopped between forks (a cap, unmetered usage, a fork refused after the preflight): exit 1."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


@dataclass
class Site:
    key: str
    identity: str           # the parent's first effect of the site
    node: dict
    row: dict               # the snapshot index row taken before `identity`
    order: int              # journal offset of `identity`'s first start
    cost_at: float | None   # the parent's priced cost at the site, over its effects
    cost_before: float      # the parent's priced cost before `identity`
    neutral_before: float   # the same, cache-neutral (`pricing.cache_neutral`)
    calls_before: int
    cancelled_calls: int    # the parent's provider commits from `identity` on: the calls a fork there makes
    setting: dict | None    # {"provider", "model", "effort"}; None when not tunable
    refused: str | None = None


@dataclass
class Tune:
    args: object
    workspace: Path
    run_root: Path
    header: dict
    program: object
    check: tuple[str, str]
    candidates: list[dict]
    sites: list[Site]
    parent: dict            # usage_of over the parent's provider attempts
    out: Path
    first: Path             # DIR/<run id>/<seq> of the snapshot before the run's first effect (S1)
    rows: list[dict] = field(default_factory=list)
    screened: list[str] = field(default_factory=list)   # sites whose screen ran to its end
    stopped: str | None = None                          # the code that stopped the screen or the confirmation
    host_provider_warnings: HostProviderWarnings = field(default_factory=HostProviderWarnings)

    @property
    def tunable(self) -> list[Site]:
        return [site for site in self.sites if site.refused is None]


def tune_command(args) -> int:
    for signum in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(signum, _interrupted)
    try:
        tune = prepare(args, Path.cwd())
        preflight(tune)
    except (OSError, ValueError) as exc:
        print(f"[{getattr(exc, 'code', 'tune_refused')}] {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("[tune_interrupted] stopped before any fork ran", file=sys.stderr)
        return 130
    status = 0
    try:
        screen(tune)
        confirm(tune)
    except TuneStop as exc:
        print(f"[{exc.code}] {exc}", file=sys.stderr)
        tune.stopped, status = exc.code, 1
    except KeyboardInterrupt:
        print("[tune_interrupted] stopped by a signal; the fork in flight was stopped and its workspace removed",
              file=sys.stderr)
        tune.stopped, status = "tune_interrupted", 130
    status = max(status, _confirmed(tune))
    print(report(tune))
    return status


def _is_confirmed(tune: Tune) -> bool:
    """`--confirm` whole runs of the patched program, at least one, ran, every one passed, and their mean
    cache-neutral priced cost is below the parent's. The settings were chosen on forks (`inherited` rows), for
    passing and for costing less; both are confirmed here on `whole` rows only (boundary invariant 1)."""
    whole = [row for row in tune.rows if row["tag"] == "whole"]
    return (0 < len(whole) == tune.args.confirm and all(row["pass"] for row in whole)
            and _mean_cost(whole) < (tune.parent["neutral_usd"] or 0.0))


def _confirmed(tune: Tune) -> int:
    """1, said on stderr, when a patch was written and not confirmed (a whole run failed, the whole runs did not
    cost less than the parent, or fewer than `--confirm` ran: `--confirm 0`, a stop); a patch that was not confirmed
    is never reported as a result (the coordinator's ruling). 0 otherwise, a tune that changed no site included."""
    if not (tune.out / "tuned.patch").exists() or _is_confirmed(tune):
        return 0
    whole = [row for row in tune.rows if row["tag"] == "whole"]
    cost = (f"; mean cache-neutral priced cost USD {_mean_cost(whole):.4f} against the parent's USD "
            f"{tune.parent['neutral_usd'] or 0.0:.4f}") if whole else ""
    print(f"[tune_not_confirmed] {tune.out / 'tuned.patch'} is not confirmed: {sum(row['pass'] for row in whole)} "
          f"of {len(whole)} whole runs passed, {tune.args.confirm} asked{cost}", file=sys.stderr)
    return 1


def _interrupted(_signum, _frame):
    raise KeyboardInterrupt


# ---- the parent --------------------------------------------------------------------------------------------------

def prepare(args, workspace: Path) -> Tune:
    from orchestrator.workflow.evaluated.authority import load_run_authority, refuse_retired_run_target

    run_root = workspace / ".orchestrate" / "runs" / args.run_id
    if not (run_root / "run.json").is_file():
        raise TuneRefusal("tune_run_not_found", f"{run_root} holds no run (tune reads the working directory's "
                          ".orchestrate/runs only)")
    refuse_retired_run_target(run_root)
    from orchestrator.planning import applied_run_refusal
    if why := applied_run_refusal(run_root, "tune"):
        raise TuneRefusal("plan_applied_run_refused", why)
    require_same_path(workspace)
    if within(Path(args.out), workspace, Path(args.snapshots)):
        raise TuneRefusal("tune_out_inside_parent", f"{args.out} lies at or inside the parent's workspace or snapshot "
                          "directory")
    authority = load_run_authority(run_root)
    check = find_check(authority.program, args.check)
    if not check_passes(run_root, check)[0] or not parent_verifies(args, workspace):
        raise TuneRefusal("tune_parent_not_passing", f"run {args.run_id} did not complete with {check[0]} "
                          f".{check[1]} true" + (" and --verify passing" if args.verify else ""))
    candidates = load_candidates(Path(args.candidates), bound_roles(authority.header, workspace))
    sites = reached_sites(authority, run_root, Path(args.snapshots), workspace)
    first = first_snapshot(Path(args.snapshots), args.run_id)
    parent = usage_of([usage for _offset, _identity, usage in provider_attempts(run_root)])
    if parent["unknown_attempts"] or parent["partial"]:
        raise TuneRefusal("tune_unmetered", f"run {args.run_id} has a provider attempt without complete priced usage, "
                          "so no cost can be compared with it")
    out = Path(os.path.abspath(args.out))
    if os.path.lexists(out):
        raise TuneRefusal("tune_out_exists", f"{out} exists")
    out.mkdir(parents=True)
    (out / "tune.jsonl").touch()
    return Tune(args, workspace, run_root, dict(authority.header), authority.program, check, candidates,
                order_sites(sites), parent, out, first)


def find_check(program, flag: str | None) -> tuple[str, str]:
    """T2: (site, field) of the check, by the type of a command site's result and not by its name."""
    checks = {key: [entry["name"] for entry in node["result"]["fields"] if entry["type"] == BOOL]
              for key, node in site_nodes(program).items()
              if node["class"] == "command" and (node.get("result") or {}).get("kind") == "record"}
    checks = {key: fields for key, fields in checks.items() if fields}
    site, name = _named_check(flag, checks) if flag else (None, None)
    listed = "; ".join(f"{key} .{name}" for key, fields in checks.items() for name in fields) or "none"
    if site is None and len(checks) != 1:
        raise TuneRefusal("tune_check_missing" if not checks else "tune_check_ambiguous",
                          f"the program needs exactly one command site with one Bool field (found: {listed})")
    site = site or next(iter(checks))
    if name is None and len(checks[site]) != 1:
        raise TuneRefusal("tune_check_ambiguous", f"{site} has several Bool fields: name one ({listed})")
    return site, name or checks[site][0]


def _named_check(flag: str, checks: dict) -> tuple[str, str | None]:
    site, name = (flag, None) if flag in checks else (flag.rsplit(":", 1) + [None])[:2]
    if site not in checks or (name is not None and name not in checks[site]):
        raise TuneRefusal("tune_check_missing", f"--check {flag} names no command site with that Bool field")
    return site, name


def check_passes(run_root: Path, check: tuple[str, str], start: int = 0) -> tuple[bool, bool]:
    """(passed, reached): reached when the check committed at or after journal byte `start` (a fork's own records
    begin at its snapshot's offset); passed when, besides, the run completed (its journal ends with a completed
    terminal) and the last such commit holds the field true."""
    from orchestrator.workflow.evaluated.memo_reducer import _DYNAMIC_INDEX

    rows = [json.loads(line) for line in (Path(run_root) / "memo.jsonl").read_bytes()[start:].splitlines()]
    completed = bool(rows) and rows[-1]["record"] == "terminal" and rows[-1]["outcome"] == "completed"
    values = [row["value"] for row in rows if row["record"] == "committed"
              and check[0] in (row["identity"], _DYNAMIC_INDEX.sub("[*]", row["identity"]))]
    return completed and bool(values) and values[-1].get(check[1]) is True, bool(values)


def parent_verifies(args, workspace: Path) -> bool:
    """`--verify` in a copy of the parent's final workspace bound at its path, so CMD cannot write the parent."""
    if not args.verify:
        return True
    into = Path(os.path.abspath(args.out)).with_name(Path(args.out).name + ".parent-verify")
    (into / "workspace").mkdir(parents=True)
    try:
        copy_tree(workspace, into / "workspace")
        return verifies(args.verify, workspace, into, [], [], [args.snapshots])
    finally:
        remove_tree(into)


def verifies(command: str, workspace: Path, into: Path, binds, read_only, hidden) -> bool:
    """CMD (split as a shell would, run without one) exits 0 in INTO/workspace bound at the parent's path, with
    the files of `read_only` bound read-only and the directories of `hidden` hidden."""
    done = subprocess.run(namespace(workspace, into, binds, read_only, hidden) + shlex.split(command),
                          capture_output=True)
    return done.returncode == 0


def load_candidates(path: Path, roles: set[str]) -> list[dict]:
    """T4: a JSON list of `{"provider", "model", "effort"}`, each role bound by the run's provider manifest."""
    candidates = json.loads(path.read_text(encoding="utf-8"))
    keys = {"provider", "model", "effort"}
    if not isinstance(candidates, list) or not all(
            isinstance(entry, dict) and set(entry) == keys
            and all(isinstance(entry[key], str) and entry[key].isascii() and entry[key].isprintable() for key in keys)
            for entry in candidates):
        raise TuneRefusal("tune_candidates_invalid", f"{path} is not a list of {{provider, model, effort}} strings "
                          "of printable ASCII")
    unbound = sorted({entry["provider"] for entry in candidates} - roles)
    if unbound:
        raise TuneRefusal("tune_candidates_invalid", f"the run's provider manifest binds no role {', '.join(unbound)}")
    table = load_price_table()
    unpriced = sorted({entry["model"] for entry in candidates if not prices_model(table, entry["model"])})
    if unpriced:
        raise TuneRefusal("tune_unmetered", f"the price table does not price {', '.join(unpriced)}")
    return candidates


def reached_sites(authority, run_root: Path, snapshots: Path, workspace: Path) -> list[Site]:
    """T3: every provider site the parent reached, with its costs and setting, or the code that makes it not
    tunable."""
    journal = (run_root / "memo.jsonl").read_bytes()
    rows = _offsets(journal)
    attempts = provider_attempts(run_root)
    sites = []
    for key, node in site_nodes(authority.program).items():
        if node["class"] != "provider" or not _reached(rows, key):
            continue
        sites.append(_site(key, node, rows, journal, attempts, authority.header, snapshots, workspace))
    return sites


def _site(key, node, rows, journal, attempts, header, snapshots, workspace) -> Site:
    from orchestrator.workflow.evaluated.memo_reducer import _DYNAMIC_INDEX

    identity = first_start([row for _offset, row in rows], key)
    try:
        row = snapshot_row(snapshots, header["run_id"], identity, journal)
    except ForkRefusal as exc:
        raise TuneRefusal("tune_site_refused", f"{key}: [{exc.code}] {exc}") from None
    start = row["journal_bytes"]
    at = [usage for _offset, identity_, usage in attempts if key in (identity_, _DYNAMIC_INDEX.sub("[*]", identity_))]
    before = [usage for offset, _identity, usage in attempts if offset < start]
    cancelled = sum(1 for offset, entry in rows if offset >= start and entry["record"] == "committed"
                    and entry.get("effect_class") == "provider")
    setting, refused = _setting(node, header, workspace, snapshots / header["run_id"] / str(row["seq"]))
    prior = usage_of(before)
    return Site(key, identity, node, row, next(offset for offset, entry in rows if entry.get("identity") == identity),
                usage_of(at)["cost_usd"], prior["cost_usd"] or 0.0, prior["neutral_usd"] or 0.0, len(before),
                cancelled, setting, refused)


def _setting(node, header, workspace, snapshot) -> tuple[dict | None, str | None]:
    try:
        role = site_role(node, workspace, snapshot)[3]
        return {"provider": role, **{name: literal_edit(node, name, "").before for name in ("model", "effort")}}, None
    except ForkRefusal as exc:
        return None, exc.code


def _offsets(journal: bytes) -> list[tuple[int, dict]]:
    rows, offset = [], 0
    for line in journal.splitlines(keepends=True):
        rows.append((offset, json.loads(line)))
        offset += len(line)
    return rows


def _reached(rows, key: str) -> bool:
    try:
        first_start([row for _offset, row in rows], key)
    except ForkRefusal:
        return False
    return True


def order_sites(sites: list[Site]) -> list[Site]:
    """T3: by the parent's priced cost at the site, largest first; unpriced last; ties by journal order, later
    first."""
    return sorted(sites, key=lambda site: (site.cost_at is None, -(site.cost_at or 0.0), -site.order))


# ---- the screen --------------------------------------------------------------------------------------------------

def settings_to_try(tune: Tune, site: Site) -> list:
    """The control, then each candidate that differs from the site's own setting (T4, T5)."""
    return ["control", *(candidate for candidate in tune.candidates if candidate != site.setting)]


def preflight(tune: Tune) -> None:
    """Make, with `fork --no-run`, one fork of every setting the screen will try, and delete it; a refusal refuses
    the tune by the site's name before any step runs."""
    for site in tune.tunable:
        for index, setting in enumerate(settings_to_try(tune, site)):
            into = tune.out / "preflight" / f"{site.order}-{index}"
            done = subprocess.run(_orc_argv(_fork_argv(tune, site, setting, into, "--no-run")),
                                  cwd=tune.workspace, text=True, capture_output=True, preexec_fn=_die_with_parent)
            if os.path.lexists(into):
                remove_tree(into)
            if done.returncode:
                reason = (done.stderr.strip().splitlines() or ["refused"])[-1]
                raise TuneRefusal("tune_site_refused", f"{site.key}: {reason}")
    if os.path.lexists(tune.out / "preflight"):
        remove_tree(tune.out / "preflight")


def screen(tune: Tune) -> None:
    """T5: per site, K control forks, then K forks per candidate unless a control failed (the site is unstable)."""
    repeats = tune.args.repeats
    for site in tune.tunable:
        if not _all_pass(fork_row(tune, site, "control") for _ in range(repeats)):
            tune.screened.append(site.key)
            continue
        for candidate in settings_to_try(tune, site)[1:]:
            _all_pass(fork_row(tune, site, candidate) for _ in range(repeats))
        tune.screened.append(site.key)


def _all_pass(rows) -> bool:
    """Consume `rows` until one fails; True when none did."""
    return all(row["pass"] for row in rows)


def fork_row(tune: Tune, site: Site, setting) -> dict:
    """One fork, its row appended to `tune.jsonl` (T8)."""
    require_budget(tune, site.cancelled_calls)
    number = len(tune.rows) + 1
    into = tune.out / "forks" / f"{number:03d}"
    into.parent.mkdir(exist_ok=True)
    try:
        snapshot = Path(tune.args.snapshots) / tune.run_root.name / str(site.row["seq"])
        roles = () if setting == "control" else (setting["provider"],)
        _warn_before_tuning(tune, snapshot, roles)
        with open(tune.out / "forks" / f"{number:03d}.log", "wb") as log:
            status = _logged_run(_orc_argv(_fork_argv(tune, site, setting, into)), cwd=tune.workspace, log=log)
    except KeyboardInterrupt:
        _remove_stopped(into / "workspace")
        raise
    if status == 2:
        raise TuneStop("tune_site_refused", f"{site.key}: the fork into {into} was refused (see its log)")
    relative = tune.run_root.relative_to(tune.workspace)
    own = own_usage(into)
    record = json.loads((into / "fork.json").read_text())
    passed, reached, verified = answers(tune, into, relative, record["binds"], record["snapshot"]["journal_bytes"])
    row = {"tag": "inherited", "site": site.key, "setting": setting, "fork": str(into), "exit": status,
           "check": passed, "check_reached": reached, "verify": verified, "pass": passed and verified is not False,
           "own_calls": own["calls"], "metered": _metered(own),
           "run_equivalent_calls": site.calls_before + own["calls"],
           **_costs(own, site.cost_before, site.neutral_before)}
    _append(tune, row)
    strip_workspace(into, relative)
    _require_metered(own, into)
    return row


def answers(tune: Tune, into: Path, relative: Path, binds, start: int = 0) -> tuple[bool, bool, bool | None]:
    """(the check, whether the run reached it at or after journal byte `start`, `--verify` or None) of the run in
    INTO/workspace."""
    run_root = into / "workspace" / relative
    read_only = [str(into / "fork.json")] if (into / "fork.json").exists() else []
    hidden = [str(tune.args.snapshots), str(tune.out)]
    verified = verifies(tune.args.verify, tune.workspace, into, binds, read_only, hidden) if tune.args.verify else None
    return *check_passes(run_root, tune.check, start), verified


def _remove_stopped(workspace: Path) -> None:
    """Remove a stopped fork's workspace. Its namespace ends just after its killed `fork` process, so a process there
    may still write it for a moment."""
    # ponytail: bounded retry (5 s); wait on the namespace itself if a step ever outlives that.
    for _ in range(50):
        try:
            remove_tree(workspace)
            return
        except FileNotFoundError:
            return
        except OSError:
            time.sleep(0.1)
    remove_tree(workspace)


def strip_workspace(into: Path, relative: Path) -> None:
    """Delete a fork's workspace once its row is written, keeping its run root at its place (T8)."""
    kept = into / "run-root"
    (into / "workspace" / relative).rename(kept)
    remove_tree(into / "workspace")
    (into / "workspace" / relative).parent.mkdir(parents=True)
    kept.rename(into / "workspace" / relative)


def _costs(own: dict, cost_before: float = 0.0, neutral_before: float = 0.0) -> dict:
    """A run's priced cost, metered and cache-neutral, of its own attempts and as a whole run (adding the parent's
    cost before the site), and the cache tokens that set the two apart."""
    tokens = own["tokens"] or {}
    return {"own_cost_usd": own["cost_usd"] or 0.0, "run_equivalent_usd": cost_before + (own["cost_usd"] or 0.0),
            "own_neutral_usd": own["neutral_usd"] or 0.0,
            "run_equivalent_neutral_usd": neutral_before + (own["neutral_usd"] or 0.0),
            "cache_read": tokens.get("cache_read", 0), "cache_write": tokens.get("cache_write", 0)}


def _metered(own: dict) -> bool:
    """Every provider attempt of the run has complete priced usage."""
    return not (own["unknown_attempts"] or own["partial"])


def _require_metered(own: dict, into: Path) -> None:
    if not _metered(own):
        raise TuneStop("tune_unmetered", f"an attempt of {into} has no complete priced usage")


def require_budget(tune: Tune, upcoming: int) -> None:
    """T9: stop before a run whose calls would pass `--max-calls`, or once the priced cost reached
    `--max-cost-usd`."""
    calls = sum(row["own_calls"] for row in tune.rows)
    cost = sum(row["own_cost_usd"] for row in tune.rows)
    if tune.args.max_calls is not None and calls + upcoming > tune.args.max_calls:
        raise TuneStop("tune_cap_reached", f"{calls} calls made; the next run makes up to {upcoming}, past the cap "
                       f"of {tune.args.max_calls}")
    if tune.args.max_cost_usd is not None and cost >= tune.args.max_cost_usd:
        raise TuneStop("tune_cap_reached", f"USD {cost:.4f} priced, at or past the cap of {tune.args.max_cost_usd}")


def _append(tune: Tune, row: dict) -> None:
    tune.rows.append(row)
    with open(tune.out / "tune.jsonl", "a", encoding="utf-8") as log:
        log.write(json.dumps(row, sort_keys=True) + "\n")


def _fork_argv(tune: Tune, site: Site, setting, into: Path, *extra: str) -> list[str]:
    change = ["--rerun"] if setting == "control" else [
        "--provider", setting["provider"], "--model", setting["model"], "--effort", setting["effort"]]
    return ["fork", tune.run_root.name, "--at", site.key, *change, "--snapshots", str(tune.args.snapshots),
            "--into", str(into), "--hide", str(tune.out), *extra]


def _orc_argv(argv):
    return [sys.executable, "-m", "orchestrator", *argv]


def _logged_run(argv, *, log, cwd=None):
    """Give both child streams the same output descriptor to preserve bytes and write order."""
    return subprocess.run(argv, cwd=cwd, stdout=log, stderr=subprocess.STDOUT,
                          preexec_fn=_die_with_parent).returncode


def _warn_before_tuning(tune, snapshot, roles):
    """Describe potential dispatch before the child whose own warnings go to its log."""
    providers = {node['provider'] for node in site_nodes(tune.program).values()
                 if node['class'] in {'provider', 'provider_phased'}}
    locator = tune.header['resume_request']['provider_externs_path']
    if roles and locator:
        try:
            bindings = json.loads(source_text(tune.workspace / locator, tune.workspace, snapshot))
        except (OSError, ValueError):
            bindings = {}  # the child's ordinary preflight diagnoses a missing or invalid manifest
        if isinstance(bindings, dict):
            providers.update(bindings[role] for role in roles if isinstance(bindings.get(role), str))
    for provider in sorted(providers):
        tune.host_provider_warnings.before_tuning(provider)


def _die_with_parent() -> None:
    """In the child before exec: SIGKILL when the parent dies (PR_SET_PDEATHSIG)."""
    ctypes.CDLL(None).prctl(1, signal.SIGKILL, 0, 0, 0)


# ---- the combined choice, run whole (T7) ------------------------------------------------------------------------

def confirm(tune: Tune) -> None:
    """Write `tuned.patch` and run the patched program whole `--confirm` times; nothing when no site changed."""
    sources = patched_sources(tune)
    if not sources:
        return
    (tune.out / "tuned.patch").write_text("".join(
        _diff(tune, path, before, after) for path, (before, after) in sources.items()), encoding="utf-8")
    for number in range(1, tune.args.confirm + 1):
        require_budget(tune, tune.parent["calls"])
        whole_row(tune, number, sources)


def choices(tune: Tune) -> dict[str, dict]:
    """The chosen candidate per site that has one (T6)."""
    decided = {site.key: decide(tune.rows, site.key, tune.args.repeats) for site in tune.tunable}
    return {key: setting for key, (status, setting) in decided.items() if status == "chosen"}


def patched_sources(tune: Tune) -> dict[Path, tuple[str, str]]:
    """{source file: (text as the parent ran it, text with every choice applied)}, from the first snapshot."""
    first = tune.first
    edits = []
    for site in tune.tunable:
        setting = choices(tune).get(site.key)
        if setting is not None:
            edits += [role_edit(site.node, setting["provider"], tune.header, tune.workspace, first),
                      literal_edit(site.node, "model", setting["model"]),
                      literal_edit(site.node, "effort", setting["effort"])]
    sources = {}
    for path in sorted({edit.path for edit in edits}):
        before = source_text(path, tune.workspace, first)
        sources[path] = (before, edited(before, [edit for edit in edits if edit.path == path]))
    return sources


def first_snapshot(snapshots: Path, run_id: str) -> Path:
    """`DIR/<run id>/<seq>` of the snapshot taken before the run's first effect (S1), where T7's whole runs start;
    refused when the invocation that started the run had no `--snapshots`."""
    row = next((row for row in index_rows(snapshots, run_id) if row["identity"] is None), None)
    if row is None:
        raise TuneRefusal("tune_first_snapshot_missing", f"{snapshots} holds no snapshot taken before run {run_id}'s "
                          "first effect, where the tuned program's whole runs start")
    return snapshots / run_id / str(row["seq"])


def _diff(tune: Tune, path: Path, before: str, after: str) -> str:
    inside = tune.workspace in path.parents
    name = path.relative_to(tune.workspace).as_posix() if inside else str(path)
    labels = (f"a/{name}", f"b/{name}") if inside else (name, name)
    return "".join(difflib.unified_diff(before.splitlines(keepends=True), after.splitlines(keepends=True), *labels))


def whole_row(tune: Tune, number: int, sources: dict[Path, tuple[str, str]]) -> dict:
    """One run of the patched program from the first snapshot, under the parent's recipe, at the parent's path."""
    from orchestrator.cli.recovery import run_command

    into = tune.out / f"confirm-{number}"
    copy_tree(tune.first, _made(into / "workspace"))
    binds = []
    for index, (path, (_before, after)) in enumerate(sources.items()):
        inside = tune.workspace in path.parents
        copy = into / "workspace" / path.relative_to(tune.workspace) if inside else into / "sources" / str(index) / path.name
        _made(copy.parent).joinpath(copy.name).write_text(after, encoding="utf-8")
        binds += [] if inside else [[str(copy), str(path)]]
    recipe = shlex.split(run_command(tune.header, launcher="", state_dir=None))
    _warn_before_tuning(tune, tune.first, tuple(setting['provider'] for setting in choices(tune).values()))
    with open(tune.out / f"confirm-{number}.log", "wb") as log:
        hidden = [str(tune.args.snapshots), str(tune.out)]
        status = _logged_run(namespace(tune.workspace, into, binds, (), hidden) +
                             _orc_argv([*recipe, "--no-chat"]), log=log)
    (run_root,) = (into / "workspace" / ".orchestrate" / "runs").iterdir()
    own = usage_of([usage for _offset, _identity, usage in provider_attempts(run_root)])
    passed, reached, verified = answers(tune, into, run_root.relative_to(into / "workspace"), binds)
    row = {"tag": "whole", "site": None, "setting": "tuned", "confirm": str(into), "run_id": run_root.name,
           "run_root": str(run_root), "exit": status, "check": passed, "check_reached": reached, "verify": verified,
           "pass": passed and verified is not False, "own_calls": own["calls"], "metered": _metered(own),
           "run_equivalent_calls": own["calls"], **_costs(own)}
    _append(tune, row)
    _require_metered(own, into)
    return row


def _made(directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    return directory


# ---- the decision and the report ---------------------------------------------------------------------------------

def decide(rows: list[dict], site: str, repeats: int) -> tuple[str, dict | None]:
    """T6: (`chosen`, the holding candidate with the lowest mean run-equivalent cache-neutral cost, first in the file
    on a tie), where a candidate holds when all its forks pass and its mean cost is below the control's (the
    coordinator's ruling); (`kept`, None) when none holds, (`unstable`, None) when a control failed, (`not screened`, None)."""
    forks = [row for row in rows if row["tag"] == "inherited" and row["site"] == site]
    controls = [row for row in forks if row["setting"] == "control"]
    if not all(row["pass"] for row in controls):
        return "unstable", None
    if len(controls) < repeats:
        return "not screened", None
    holding, control = [], _mean_cost(controls)
    for order, setting in enumerate(_settings(forks)[1:]):
        tried = [row for row in forks if row["setting"] == setting]
        if len(tried) == repeats and all(row["pass"] for row in tried) and _mean_cost(tried) < control:
            holding.append((_mean_cost(tried), order, setting))
    return ("chosen", min(holding, key=lambda entry: entry[:2])[2]) if holding else ("kept", None)


def _mean_cost(rows: list[dict]) -> float:
    """The mean cache-neutral run-equivalent cost: what tune chooses and confirms on (the coordinator's ruling)."""
    return sum(row["run_equivalent_neutral_usd"] for row in rows) / len(rows)


def _settings(forks: list[dict]) -> list:
    seen = []
    for row in forks:
        if row["setting"] not in seen:
            seen.append(row["setting"])
    return seen


def report(tune: Tune) -> str:
    parent_cost = tune.parent["neutral_usd"] or 0.0
    lines = [f"tune     run {tune.run_root.name}   program {tune.program.digest[:15]}…",
             f"check    {tune.check[0]} .{tune.check[1]}   (command site, Bool field; true in the parent)",
             f"parent   {len(tune.sites)} provider sites reached, {tune.parent['calls']} calls, "
             f"USD {tune.parent['cost_usd'] or 0.0:.4f} priced, USD {parent_cost:.4f} cache-neutral",
             f"order    by the parent's priced cost at the site, largest first; {tune.args.repeats} fork per setting",
             "         control = the parent's own setting run again from the site",
             "         settings are compared cache-neutral: cache reads and writes at the plain input rate"]
    lines += [f"skip     {site.key}  not tunable  [{site.refused}]" for site in tune.sites if site.refused]
    lines += ["", f"{'site':<28}  {'setting':<40}  {'pass':>4}  {'calls':>5}  {'own USD':>7}  {'run-equivalent':>14}"
              f"  {'cache-neutral':>13}  {'cache read/write':>16}  {'against parent':>14}"]
    for site in tune.tunable:
        lines += _site_lines(tune, site, parent_cost)
    lines += ["", *_screen_lines(tune), *_whole_lines(tune, parent_cost)]
    return "\n".join(lines)


def _site_lines(tune: Tune, site: Site, parent_cost: float) -> list[str]:
    forks = [row for row in tune.rows if row["tag"] == "inherited" and row["site"] == site.key]
    if not forks:
        return []
    status, chosen = decide(tune.rows, site.key, tune.args.repeats)
    control = _mean_cost([row for row in forks if row["setting"] == "control"])
    lines = []
    for index, setting in enumerate(_settings(forks)):
        tried = [row for row in forks if row["setting"] == setting]
        passes = sum(row["pass"] for row in tried)
        equivalent = _mean_cost(tried)
        against = ("unstable" if setting == "control" and status == "unstable"
                   else "check not reached" if not all(row["check_reached"] for row in tried)
                   else "check failed" if passes < len(tried)
                   else "passes, not cheaper" if setting != "control" and equivalent >= control
                   else f"{(equivalent / parent_cost - 1) * 100:.1f}%" if parent_cost else "unpriced")
        own = f"{sum(row['own_cost_usd'] for row in tried):.4f}"
        metered = f"{sum(row['run_equivalent_usd'] for row in tried) / len(tried):.4f}"
        cache = f"{sum(row['cache_read'] for row in tried)}/{sum(row['cache_write'] for row in tried)}"
        neutral = f"{equivalent:.4f}"
        if not all(row["metered"] for row in tried):
            own, metered, neutral, cache, against = "-", "-", "-", "-", "unmetered"
        label = "control" if setting == "control" else f"{setting['provider']} {setting['model']} {setting['effort']}"
        lines.append(f"{site.key if index == 0 else '':<28}  {label:<40}  {passes}/{len(tried):<2}  "
                     f"{sum(row['own_calls'] for row in tried):>5}  {own:>7}  {metered:>14}  {neutral:>13}  "
                     f"{cache:>16}  {against:>14}"
                     f"{'  chosen' if setting == chosen and site.key in tune.screened else ''}")
    return lines


def _screen_lines(tune: Tune) -> list[str]:
    forks = [row for row in tune.rows if row["tag"] == "inherited"]
    unmetered = sum(not row["metered"] for row in forks)
    return [f"screen   {len(forks)} forks, {sum(row['own_calls'] for row in forks)} provider calls, "
            f"USD {sum(row['own_cost_usd'] for row in forks):.4f} priced"
            + (f", {unmetered} forks unmetered and not priced" if unmetered else ""),
            f"         the same {len(forks)} as whole runs, from the parent's recorded usage: "
            f"{sum(row['run_equivalent_calls'] for row in forks)} calls, "
            f"USD {sum(row['run_equivalent_usd'] for row in forks):.4f}"]


def _whole_lines(tune: Tune, parent_cost: float) -> list[str]:
    """After a stop, the `stopped` line, preceded by the confirmation's lines only when the patch was written."""
    if tune.stopped is None:
        return _confirm_lines(tune, parent_cost)
    missing = len(tune.tunable) - len(tune.screened)
    stop = [f"stopped  [{tune.stopped}] {missing} of {len(tune.tunable)} tunable sites not screened"]
    if not (tune.out / "tuned.patch").exists():
        return [stop[0] + "; nothing is patched or confirmed"]
    return _confirm_lines(tune, parent_cost) + stop


def _confirm_lines(tune: Tune, parent_cost: float) -> list[str]:
    """`tuned`, `confirm`, `result` and, when per-site choices failed together, `combined`: only whole runs count."""
    changed = len(choices(tune))
    if not changed:
        return ["tuned    no site changed: the parent's settings are kept and nothing is confirmed"]
    whole = [row for row in tune.rows if row["tag"] == "whole"]
    passes, runs = sum(row["pass"] for row in whole), len(whole)
    decider = "the check and --verify" if tune.args.verify else "the check"
    lines = [f"tuned    {tune.out / 'tuned.patch'}: {changed} sites changed"
             + ("" if _is_confirmed(tune) else ", not confirmed"),
             f"confirm  {runs} whole runs of the patched program: {decider} passed {passes}/{runs}, "
             f"{sum(row['own_calls'] for row in whole)} calls, "
             f"USD {sum(row['own_cost_usd'] for row in whole):.4f} priced, "
             f"USD {sum(row['own_neutral_usd'] for row in whole):.4f} cache-neutral"]
    if not runs:
        return lines
    share = _mean_cost(whole) / parent_cost * 100 if parent_cost else None
    lines.append(f"result   {passes} of {runs} whole runs of the tuned program passed {decider}"
                 + (f" at {share:.1f}% of the parent's cache-neutral priced cost (USD {parent_cost:.4f})."
                    if share is not None else ".")
                 + ("" if _is_confirmed(tune) else " The patch is not confirmed.")
                 + " The confirmation is on the same task and parent that chose the settings: not held-out evidence.")
    if passes < runs:
        lines.append(f"combined {runs - passes} of {runs} whole runs failed although each chosen setting passed at "
                     "its own site: the per-site choices do not hold together")
    return lines + ["         Fork rows are screening evidence (inherited) and are not counted here. One parent: "
                    "no rate is claimed."]
