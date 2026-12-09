"""`orchestrator tune RUN_ID --snapshots DIR --candidates FILE --out OUT [--check SITE[:FIELD]] [--repeats K]
[--max-calls N] [--max-cost-usd X]` (design run_fork_and_tune, T1 to T9).

Per provider site of a finished, passing parent run, `tune` forks with the parent's own setting (the control) and
with each candidate setting, reads the pipeline's check in each fork, and reports per site the cheapest setting that
still passes. A candidate may name another vendor's role; it is screened like any other. Forks are screening
evidence (`inherited`); only whole runs are results.

The check is found by contract (T2): the one `command` site whose result is a record with one `Bool` field, or the
one `--check` names. Before any fork runs, `tune` makes every fork it will need with `fork --no-run` and refuses,
naming the site and the fork's code, when any is refused; a site whose setting is not a literal is listed as not
tunable. `OUT/tune.jsonl` holds one row per fork (T8); the printed report is computed from those rows and the
parent's usage.

Depends on the public `orchestrator fork` command (run as a subprocess) and on readers: the parent's checked program
and journal, the snapshot index, and the attempts' `usage.json`. Writes only under OUT and the forks it makes; never
the parent's run root or workspace.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from orchestrator.cli.commands.fork import (ForkRefusal, first_start, literal_edit, own_usage, provider_attempts,
                                            site_role, snapshot_row, usage_of, bound_roles)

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
    rows: list[dict] = field(default_factory=list)

    @property
    def tunable(self) -> list[Site]:
        return [site for site in self.sites if site.refused is None]


def tune_command(args) -> int:
    try:
        tune = prepare(args, Path.cwd())
        preflight(tune)
    except (OSError, ValueError) as exc:
        print(f"[{getattr(exc, 'code', 'tune_refused')}] {exc}", file=sys.stderr)
        return 2
    status = 0
    try:
        screen(tune)
    except TuneStop as exc:
        print(f"[{exc.code}] {exc}", file=sys.stderr)
        status = 1
    print(report(tune))
    return status


# ---- the parent --------------------------------------------------------------------------------------------------

def prepare(args, workspace: Path) -> Tune:
    from orchestrator.workflow.evaluated.authority import load_run_authority

    run_root = workspace / ".orchestrate" / "runs" / args.run_id
    authority = load_run_authority(run_root)
    check = find_check(authority.program, args.check)
    if not check_passes(run_root, check):
        raise TuneRefusal("tune_parent_not_passing", f"run {args.run_id} did not complete with {check[0]} "
                          f".{check[1]} true")
    candidates = load_candidates(Path(args.candidates), bound_roles(authority.header, workspace))
    sites = reached_sites(authority, run_root, Path(args.snapshots), workspace)
    out = Path(os.path.abspath(args.out))
    if os.path.lexists(out):
        raise TuneRefusal("tune_out_exists", f"{out} exists")
    out.mkdir(parents=True)
    (out / "tune.jsonl").touch()
    parent = usage_of([usage for _offset, _identity, usage in provider_attempts(run_root)])
    return Tune(args, workspace, run_root, dict(authority.header), authority.program, check, candidates,
                order_sites(sites), parent, out)


def find_check(program, flag: str | None) -> tuple[str, str]:
    """T2: (site, field) of the check, by the type of a command site's result and not by its name."""
    from orchestrator.workflow.evaluated.machine import site_nodes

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


def check_passes(run_root: Path, check: tuple[str, str]) -> bool:
    """The run completed (its journal ends with a completed terminal) and the check's last committed value holds the
    field true."""
    from orchestrator.workflow.evaluated.memo_reducer import _DYNAMIC_INDEX

    rows = [json.loads(line) for line in (Path(run_root) / "memo.jsonl").read_bytes().splitlines()]
    completed = bool(rows) and rows[-1]["record"] == "terminal" and rows[-1]["outcome"] == "completed"
    values = [row["value"] for row in rows if row["record"] == "committed"
              and check[0] in (row["identity"], _DYNAMIC_INDEX.sub("[*]", row["identity"]))]
    return completed and bool(values) and values[-1].get(check[1]) is True


def load_candidates(path: Path, roles: set[str]) -> list[dict]:
    """T4: a JSON list of `{"provider", "model", "effort"}`, each role bound by the run's provider manifest."""
    candidates = json.loads(path.read_text(encoding="utf-8"))
    keys = {"provider", "model", "effort"}
    if not isinstance(candidates, list) or not all(
            isinstance(entry, dict) and set(entry) == keys and all(isinstance(entry[key], str) for key in keys)
            for entry in candidates):
        raise TuneRefusal("tune_candidates_invalid", f"{path} is not a list of {{provider, model, effort}} strings")
    unbound = sorted({entry["provider"] for entry in candidates} - roles)
    if unbound:
        raise TuneRefusal("tune_candidates_invalid", f"the run's provider manifest binds no role {', '.join(unbound)}")
    return candidates


def reached_sites(authority, run_root: Path, snapshots: Path, workspace: Path) -> list[Site]:
    """T3: every provider site the parent reached, with its costs and setting, or the code that makes it not
    tunable."""
    from orchestrator.workflow.evaluated.machine import site_nodes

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
    return Site(key, identity, node, row, next(offset for offset, entry in rows if entry.get("identity") == identity),
                usage_of(at)["cost_usd"], usage_of(before)["cost_usd"] or 0.0, len(before), cancelled, setting, refused)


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
            done = _orc(tune, _fork_argv(tune, site, setting, into, "--no-run"), capture=True)
            shutil.rmtree(into, ignore_errors=True)
            if done.returncode:
                reason = (done.stderr.strip().splitlines() or ["refused"])[-1]
                raise TuneRefusal("tune_site_refused", f"{site.key}: {reason}")
    shutil.rmtree(tune.out / "preflight", ignore_errors=True)


def screen(tune: Tune) -> None:
    """T5: per site, K control forks, then K forks per candidate unless a control failed (the site is unstable)."""
    repeats = tune.args.repeats
    for site in tune.tunable:
        if not _all_pass(fork_row(tune, site, "control") for _ in range(repeats)):
            continue
        for candidate in settings_to_try(tune, site)[1:]:
            _all_pass(fork_row(tune, site, candidate) for _ in range(repeats))


def _all_pass(rows) -> bool:
    """Consume `rows` until one fails; True when none did."""
    return all(row["pass"] for row in rows)


def fork_row(tune: Tune, site: Site, setting) -> dict:
    """One fork, its row appended to `tune.jsonl` (T8)."""
    require_budget(tune, site.cancelled_calls)
    number = len(tune.rows) + 1
    into = tune.out / "forks" / f"{number:03d}"
    into.parent.mkdir(exist_ok=True)
    with open(tune.out / "forks" / f"{number:03d}.log", "w", encoding="utf-8") as log:
        status = _orc(tune, _fork_argv(tune, site, setting, into), stdout=log).returncode
    if status == 2:
        raise TuneStop("tune_site_refused", f"{site.key}: the fork into {into} was refused (see its log)")
    run_root = into / "workspace" / tune.run_root.relative_to(tune.workspace)
    own = own_usage(into)
    passed = check_passes(run_root, tune.check)
    row = {"tag": "inherited", "site": site.key, "setting": setting, "fork": str(into), "exit": status,
           "check": passed, "verify": None, "pass": passed, "own_calls": own["calls"],
           "own_cost_usd": own["cost_usd"] or 0.0, "run_equivalent_calls": site.calls_before + own["calls"],
           "run_equivalent_usd": site.cost_before + (own["cost_usd"] or 0.0)}
    _append(tune, row)
    if own["unknown_attempts"] or own["partial"]:
        raise TuneStop("tune_unmetered", f"an attempt of {into} has no complete priced usage")
    return row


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
            "--into", str(into), *extra]


def _orc(tune: Tune, argv: list[str], *, capture: bool = False, stdout=None):
    """`python -m orchestrator ARGV` in the parent's workspace."""
    output = {"capture_output": True} if capture else {"stdout": stdout, "stderr": subprocess.STDOUT}
    return subprocess.run([sys.executable, "-m", "orchestrator", *argv], cwd=tune.workspace, text=True, **output)


# ---- the decision and the report ---------------------------------------------------------------------------------

def decide(rows: list[dict], site: str, repeats: int) -> tuple[str, dict | None]:
    """T6: (`chosen`, the holding candidate with the lowest mean run-equivalent cost, first in the file on a tie),
    (`kept`, None) when none holds, (`unstable`, None) when a control failed, (`not screened`, None)."""
    forks = [row for row in rows if row["tag"] == "inherited" and row["site"] == site]
    controls = [row for row in forks if row["setting"] == "control"]
    if not all(row["pass"] for row in controls):
        return "unstable", None
    if len(controls) < repeats:
        return "not screened", None
    holding = []
    for order, setting in enumerate(_settings(forks)[1:]):
        tried = [row for row in forks if row["setting"] == setting]
        if len(tried) == repeats and all(row["pass"] for row in tried):
            holding.append((sum(row["run_equivalent_usd"] for row in tried) / repeats, order, setting))
    return ("chosen", min(holding, key=lambda entry: entry[:2])[2]) if holding else ("kept", None)


def _settings(forks: list[dict]) -> list:
    seen = []
    for row in forks:
        if row["setting"] not in seen:
            seen.append(row["setting"])
    return seen


def report(tune: Tune) -> str:
    parent_cost = tune.parent["cost_usd"] or 0.0
    lines = [f"tune     run {tune.run_root.name}   program {tune.program.digest[:15]}…",
             f"check    {tune.check[0]} .{tune.check[1]}   (command site, Bool field; true in the parent)",
             f"parent   {len(tune.sites)} provider sites reached, {tune.parent['calls']} calls, "
             f"USD {parent_cost:.4f} priced",
             f"order    by the parent's priced cost at the site, largest first; {tune.args.repeats} fork per setting",
             "         control = the parent's own setting run again from the site"]
    lines += [f"skip     {site.key}  not tunable  [{site.refused}]" for site in tune.sites if site.refused]
    lines += ["", f"{'site':<28}  {'setting':<40}  {'pass':>4}  {'calls':>5}  {'own USD':>7}  {'run-equivalent':>14}"
              f"  {'against parent':>14}"]
    for site in tune.tunable:
        lines += _site_lines(tune, site, parent_cost)
    lines += ["", *_screen_lines(tune)]
    return "\n".join(lines)


def _site_lines(tune: Tune, site: Site, parent_cost: float) -> list[str]:
    forks = [row for row in tune.rows if row["tag"] == "inherited" and row["site"] == site.key]
    status, chosen = decide(tune.rows, site.key, tune.args.repeats)
    lines = []
    for index, setting in enumerate(_settings(forks)):
        tried = [row for row in forks if row["setting"] == setting]
        passes = sum(row["pass"] for row in tried)
        equivalent = sum(row["run_equivalent_usd"] for row in tried) / len(tried)
        against = ("unstable" if setting == "control" and status == "unstable"
                   else "check failed" if passes < len(tried)
                   else f"{(equivalent / parent_cost - 1) * 100:.1f}%" if parent_cost else "unpriced")
        label = "control" if setting == "control" else f"{setting['provider']} {setting['model']} {setting['effort']}"
        lines.append(f"{site.key if index == 0 else '':<28}  {label:<40}  {passes}/{len(tried):<2}  "
                     f"{sum(row['own_calls'] for row in tried):>5}  {sum(row['own_cost_usd'] for row in tried):>7.4f}"
                     f"  {equivalent:>14.4f}  {against:>14}{'  chosen' if setting == chosen else ''}")
    return lines


def _screen_lines(tune: Tune) -> list[str]:
    forks = [row for row in tune.rows if row["tag"] == "inherited"]
    return [f"screen   {len(forks)} forks, {sum(row['own_calls'] for row in forks)} provider calls, "
            f"USD {sum(row['own_cost_usd'] for row in forks):.4f} priced",
            f"         the same {len(forks)} as whole runs, from the parent's recorded usage: "
            f"{sum(row['run_equivalent_calls'] for row in forks)} calls, "
            f"USD {sum(row['run_equivalent_usd'] for row in forks):.4f}"]
