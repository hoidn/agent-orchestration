"""TB reviewers P1, Part A (docs/plans/2026-12-09-tb-reviewers-p1-plan.md): the launcher. Nothing here starts a call
without the plan's approval row.

  python -m experiments.tb_reviewers.reviews run ...                      only through run_reviews.sh
  python -m experiments.tb_reviewers.reviews gate --work W --scope smoke  section 9's checks on a scope's records

`run` checks, before any start: the approval row of the scope in the runtime's own copy of the plan (rehearsal: the
plan copy given), naming a commit from which `KIT_PATHS` are unchanged, and no `STOP tb-p1` row; a clean runtime; no
credential-like variable name; no model id containing `fable`; a price row for every reviewer; each CLI's `--version`
(a stand-in only in a rehearsal); `codex login status` reporting a ChatGPT login. It then works through the scope's
calls (`planned`) in the plan's order, `--width` calls in flight per CLI. Each call: its directory rebuilt from the
archives under the scratch root, its digest checked against `frozen.json`, the scanner run on it and on the rendered
prompt, a start admitted and recorded (section 8), the CLI run under `env -i` in a `bwrap` mount mask (`sandbox_args`)
with a wall-clock limit that kills its process group, then the stream read (`streams`, `audit`), priced, given a status
(section 6), and the call directory as run copied to `WORK/calls/<scope>/<n>-<call id>/work/` beside its stdout,
stderr, prompt and `record.json`. Call ids are random hex; the mapping to trials lives only in the ledger and records.

The ledger is `~/.local/state/tb-p1/ledger.jsonl` (rehearsal: `$TBP1_STATE/ledger.jsonl` when set); every row
carries its scope. Events: `open`, `start`, `settle`, `pause`, `resume`, `stop` (with `cli`: that CLI's lane only),
`agy_usage`. No call is retried: a key with a start row never starts again, and a start a dead launcher left
unsettled is settled `error` (interrupted) at `BUDGET_MULTIPLE` times its estimate. Exit: 0 nothing left to start,
3 refused before any start, 4 paused at a usage limit (run again with `--after-limit`), 5 stopped. `--lanes` starts
only the named CLIs' calls (the others stay planned; exit 0 then means the named lanes are done). A Claude
`rate_limit_event` whose utilization reaches `CLAUDE_WINDOW_STOP`, and agy's weekly Gemini quota at `GEMINI_FLOOR`,
record a `hold` of that lane, which a later launch answers with `--release <cli>`.
"""

import argparse
import fcntl
import hashlib
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

from experiments.compare.repos import dump, load, runtime_commit
from experiments.tb_reviewers import audit, sample, scanner, streams
from orchestrator.providers.pricing import _highest_tier, load_price_table, priced
from orchestrator.providers.usage import usage_from_stdout

KIT = Path(__file__).resolve().parent
PLAN = Path("docs/plans/2026-12-09-tb-reviewers-p1-plan.md")
FROZEN = KIT / "frozen.json"
KIT_PATHS = ("experiments/tb_reviewers", "orchestrator/providers/price_table.json")
EFFORT = "high"
S1, S2, PAIR = "S1", "S2", "S2-pair"
ALL = (S1, S2, PAIR)
REVIEWERS = {  # reviewer: CLI, model id given to it, price row, designs, estimate per call (USD) per design, and the
    # admission reservation per call (coordinator's ruling after the smoke: Carbon its smoke maximum, the others twice
    # their smoke mean, over metered smoke calls)
    "opus": {"cli": "claude", "model": "claude-opus-5-5", "price": "claude-opus-5-5", "designs": ALL,
             "estimate": {S1: 0.12, S2: 0.45, PAIR: 0.70}, "reserve": {S1: 0.0735, S2: 0.493, PAIR: 1.2776}},
    "astra": {"cli": "codex", "model": "gpt-6.2-astra", "price": "gpt-6.2-astra", "designs": ALL,
              "estimate": {S1: 0.10, S2: 0.60, PAIR: 0.90}, "reserve": {S1: 0.3197, S2: 0.7441, PAIR: 0.6773}},
    "carbon": {"cli": "agy", "model": "gemini-4-carbon-high", "price": "gemini-4-carbon", "designs": ALL,
               "estimate": {S1: 0.06, S2: 0.35, PAIR: 0.55}, "reserve": {S1: 0.5067, S2: 2.2526, PAIR: 1.5713}},
    "haiku": {"cli": "claude", "model": "claude-haiku-5-5", "price": "claude-haiku-5-5", "designs": (S1, S2),
              "estimate": {S1: 0.006, S2: 0.03}, "reserve": {S1: 0.0021, S2: 0.0166}},
    "luna": {"cli": "codex", "model": "gpt-6-luna", "price": "gpt-6-luna", "designs": (S1, S2),
             "estimate": {S1: 0.004, S2: 0.03}, "reserve": {S1: 0.0054, S2: 0.0067}},
}
TOP_TIER = ("opus", "astra", "carbon")
CAPS = {"smoke": {"opus": 25, "astra": 25, "carbon": 25, "haiku": 20, "luna": 20},
        "part-a": {"opus": 390, "astra": 390, "carbon": 390, "haiku": 312, "luna": 312}}
CEILING_USD = {"smoke": 30.0, "part-a": 560.0}
LIMIT_SEC = {S1: 300, S2: 900, PAIR: 1200}
CARBON_LIMIT_SEC = 900  # Carbon's per-call limit is at least this (coordinator's ruling; apparatus, not the view)
GEMINI_FLOOR = 10  # the Carbon lane holds when agy's weekly Gemini quota shows this many percent or fewer left
CARBON_GUARD = (20, 4)  # more than 4 non-verdict calls (other than contaminated) among Carbon's first 20 stop it
NON_VERDICT = ("timeout", "invalid", "error", "refusal")
BUDGET_MULTIPLE = 4  # Claude's --max-budget-usd, and the figure of an unmetered or interrupted call
ERROR_RUN = 3  # this many `error` calls in a row on one CLI stop its lane
CLAUDE_WINDOW_STOP = 0.90  # a Claude rate_limit_event at this utilization or above stops the Claude lane (coordinator)
VENDOR = {"claude": "anthropic", "codex": "openai", "agy": "google"}
CLIS = ("claude", "codex", "agy")
INSTALL_HOME = {"claude": (".local/bin", ".local/share/claude"), "codex": (".nvm", ".local/codex-0.171.0"),
                "agy": (".local/bin",)}
STATE_KEPT = {"claude": (".claude", ".claude.json", ".local/state/claude"), "codex": (".codex",), "agy": (".gemini",)}
ALLOWED_HOME = {cli: INSTALL_HOME[cli] + STATE_KEPT[cli] for cli in INSTALL_HOME}  # every other home entry is hidden
HIDDEN_STATE = {  # conversation traces inside a CLI's kept state, shown empty (a name that is absent is skipped)
    "claude": (".claude/projects", ".claude/todos", ".claude/file-history", ".claude/shell-snapshots",
               ".claude/session-env", ".claude/plans"),
    "codex": (".codex/sessions", ".codex/archived_sessions"), "agy": (".gemini/antigravity-cli/brain",)}
HIDDEN_ROOTS = ("/home.old", "/Users", "/media", "/mnt", "/srv", "/var/tmp", "/run/user", "/cdrom")
STATE_HOME = {"claude": (), "codex": (".codex",), "agy": (".gemini",)}  # bound writable inside the mask
SECRET_NAMES = re.compile(r"KEY|TOKEN|SECRET|PASSWORD", re.I)
APPROVAL = re.compile(r"^\|\s*\d{4}-\d{2}-\d{2}\s*\|[^|\n]*\bAPPROVE tb-p1\b([^|\n]*)", re.M)
STOP_ROW = re.compile(r"^\|\s*\d{4}-\d{2}-\d{2}\s*\|[^|\n]*\bSTOP tb-p1\b", re.M)
PROMPTS, SCHEMAS = KIT / "prompts", KIT / "schemas"
PROMPT_FILE = {S1: "s1.md", S2: "s2.md", PAIR: "s2_pair.md"}
SCHEMA_FILE = {S1: "verdict.json", S2: "verdict.json", PAIR: "pair.json"}
LOCK = threading.RLock()


class Refusal(Exception):
    """A launch refused before any start (exit 3)."""


class Closed(Exception):
    """No start is admitted on this lane (a stop or a pause): nothing was reserved."""


class Halt(Exception):
    """A start refused by admission, or a fault that ends the run (recorded as a `stop`)."""


# --- the plan's terms -----------------------------------------------------------------------------------------------

def caps_text(scope):
    caps = CAPS[scope]
    return f"caps={','.join(f'{name}:{caps[name]}' for name in REVIEWERS)} ceiling=USD{CEILING_USD[scope]:g}"


def approval(text, scope, runtime):
    """(the named commit, the row's terms) of the last `APPROVE tb-p1 scope=<scope>` row of the plan's ledger, refused
    after a `STOP tb-p1` row, without such a row, when its caps differ from the kit's, or when the kit's files differ
    between the named commit and the runtime's HEAD."""
    if STOP_ROW.search(text):
        raise Refusal("the plan's ledger holds a STOP tb-p1 row: nothing starts")
    found = [terms for terms in APPROVAL.findall(text) if re.search(rf"\bscope={re.escape(scope)}(?:\s|$)", terms)]
    if not found:
        raise Refusal(f"the plan's ledger holds no `APPROVE tb-p1 scope={scope}` row: the scope is not approved")
    terms = found[-1].strip()
    named = re.search(r"\bruntime=([0-9a-f]{9,40})\b", terms)
    if not named:
        raise Refusal(f"the approval row names no commit: {terms}")
    if caps_text(scope) not in terms:
        raise Refusal(f"the approval row's caps differ from the kit's `{caps_text(scope)}`")
    done = subprocess.run(["git", "-C", str(runtime), "diff", "--quiet", named.group(1), "HEAD", "--", *KIT_PATHS],
                          capture_output=True, text=True)
    if done.returncode == 1:
        raise Refusal(f"the kit changed since {named.group(1)}, the commit the approval names")
    if done.returncode:
        raise Refusal(f"cannot compare the kit with {named.group(1)}: {done.stderr.strip()}")
    return named.group(1), terms


def require_clean_environment(names=None):
    if bad := sorted(name for name in (os.environ if names is None else names) if SECRET_NAMES.search(name)):
        raise Refusal(f"credential-like variables in the environment: {bad}; launch through run_reviews.sh")


def require_no_fable():
    if bad := [spec["model"] for spec in REVIEWERS.values() if "fable" in spec["model"].lower()]:
        raise Refusal(f"a reviewer model id contains fable: {bad}")


def price_table(runtime):
    table = load_price_table(Path(runtime) / "orchestrator" / "providers" / "price_table.json")
    if missing := sorted({spec["price"] for spec in REVIEWERS.values()} - set(table["models"])):
        raise Refusal(f"no price row for {missing}")
    return table


def minimal_env(paths=()):
    """What every CLI process gets: HOME, USER, LANG, TERM, DISABLE_AUTOUPDATER and a PATH of `paths` and the system's."""
    return {"HOME": os.environ["HOME"], "USER": os.environ.get("USER", "reviewer"),
            "LANG": os.environ.get("LANG", "C.UTF-8"), "TERM": "dumb", "DISABLE_AUTOUPDATER": "1",
            "PATH": ":".join([*dict.fromkeys(map(str, paths)), "/usr/bin", "/bin"])}


def cli_dirs(cli):
    """The directories a CLI needs on its PATH: where it was found, where its link points, and node's for Codex."""
    found = shutil.which(cli)
    if not found:
        raise Refusal(f"no {cli} on PATH")
    dirs = [Path(found).parent, Path(os.path.realpath(found)).parent]
    if cli == "codex" and (node := shutil.which("node")):
        dirs.append(Path(node).parent)
    return list(dict.fromkeys(dirs))


def cli_versions(mode):
    """`--version` of each CLI: a stand-in in a rehearsal, never a stand-in in a live run."""
    found = {}
    for cli in CLIS:
        done = subprocess.run([shutil.which(cli) or cli, "--version"], capture_output=True, text=True, timeout=60,
                              env=minimal_env(cli_dirs(cli)))
        found[cli] = (done.stdout or done.stderr).strip()
        if done.returncode or ("stand-in" in found[cli]) != (mode == "rehearsal"):
            raise Refusal(f"{cli} --version gave {found[cli]!r} (exit {done.returncode}) in a {mode} run")
    return found


def require_chatgpt_login():
    done = subprocess.run([shutil.which("codex"), "login", "status"], capture_output=True, text=True, timeout=60,
                          env=minimal_env(cli_dirs("codex")))
    text = done.stdout + done.stderr
    if done.returncode or "chatgpt" not in text.lower() or "api key" in text.lower():
        raise Refusal(f"`codex login status` does not report a ChatGPT login: {text.strip()[:200]!r}")


def agy_usage():
    done = subprocess.run([shutil.which("agy"), "usage"], capture_output=True, text=True, timeout=120,
                          env=minimal_env(cli_dirs("agy")))
    return {"exit": done.returncode, "text": (done.stdout + done.stderr)[-4000:]}


# --- the calls --------------------------------------------------------------------------------------------------------

def pairs_of(frozen, scope):
    return frozen["smoke"] if scope == "smoke" else frozen["pairs"]


def call_spec(scope, pair, design, member, reviewer):
    spec = REVIEWERS[reviewer]
    return {"key": f"{scope}/{pair['n']}/{design}/{member}/{reviewer}", "scope": scope, "pair": pair["n"],
            "round": pair["round"], "task": pair["task"], "design": design, "member": member, "reviewer": reviewer,
            "cli": spec["cli"], "model": spec["model"], "estimate": spec["estimate"][design],
            "reserve": spec["reserve"][design]}


def planned(frozen, scope):
    """The scope's calls in the plan's order: for each pair, S1 and S2 on both end states, then S2-pair."""
    calls = []
    for pair in pairs_of(frozen, scope):
        calls += [call_spec(scope, pair, design, member, reviewer) for member in ("passing", "failing")
                  for design in (S1, S2) for reviewer in REVIEWERS]
        calls += [call_spec(scope, pair, PAIR, "pair", r) for r in REVIEWERS if PAIR in REVIEWERS[r]["designs"]]
    return calls


def pair_of(frozen, call):
    return next(pair for pair in pairs_of(frozen, call["scope"]) if pair["n"] == call["pair"])


def material_sources(frozen, archives, call):
    """(archives of the call's material in order, the frozen digest, its trials, its rows)."""
    pair = pair_of(frozen, call)
    if call["design"] == PAIR:
        first = pair["candidate_1"]
        members = [pair[first], pair["failing" if first == "passing" else "passing"]]
        digest = pair["digest"][PAIR]
    else:
        members = [pair[call["member"]]]
        digest = frozen["end_states"][members[0]["trial"]]["digest"][call["design"]]
    return ([sample.archive_of(archives, m["row"], m["trial"]) for m in members], digest,
            [m["trial"] for m in members], [m["row"] for m in members])


# --- the ledger -------------------------------------------------------------------------------------------------------

def state_dir(mode):
    if mode == "rehearsal" and os.environ.get("TBP1_STATE"):
        return Path(os.environ["TBP1_STATE"])
    return Path.home() / ".local" / "state" / "tb-p1"


def rows(ledger, scope=None):
    found = [json.loads(line) for line in ledger.read_text().splitlines()] if ledger.is_file() else []
    return [row for row in found if scope is None or row.get("scope") == scope]


def record(ledger, event, **fields):
    with LOCK:
        ledger.parent.mkdir(parents=True, exist_ok=True)
        with ledger.open("a+") as out:
            out.seek(0)
            entry = {"seq": sum(1 for _ in out) + 1, "time": time.time(), "event": event, **fields}
            out.write(json.dumps(entry, default=str) + "\n")
    return entry


def events(entries, name):
    return {row["key"]: row for row in entries if row["event"] == name}


def closed(entries, cli=None):
    """Why no start is admitted on `cli`'s lane (a stop of the run or of that lane; a hold of that lane no release
    answered; a pause no resume answered)."""
    if stops := [row for row in entries if row["event"] == "stop" and row.get("cli") in (None, cli)]:
        return f"stopped: {stops[0]['reason']}"
    lane = [row for row in entries if row["event"] in ("hold", "release") and row.get("cli") == cli]
    if lane and lane[-1]["event"] == "hold":
        return f"held: {lane[-1]['reason']}"
    last = {row["event"]: row["seq"] for row in entries}
    if last.get("pause", 0) > last.get("resume", 0):
        return "paused at a usage limit: run again with --after-limit once it has reset"
    return None


def committed_usd(entries):
    """The scope's settled priced cost (its upper bound where one is recorded) plus the reservations of the calls in
    flight."""
    settled = events(entries, "settle")
    return sum(row.get("usd_cap", row["usd"]) for row in settled.values()) + sum(
        row.get("reserve", row["estimate"]) for key, row in events(entries, "start").items() if key not in settled)


def unmetered_usd(call):
    """The figure of an unmetered or interrupted call: four times its estimate, at least its reservation."""
    return max(BUDGET_MULTIPLE * call["estimate"], call.get("reserve", 0))


def limit_sec(call):
    return max(LIMIT_SEC[call["design"]], CARBON_LIMIT_SEC) if call["reviewer"] == "carbon" else \
        LIMIT_SEC[call["design"]]


def reserve(ledger, call, call_id):
    """Record a start, or refuse it: Closed (a stop or a pause), Halt (past the reviewer's cap or the ceiling)."""
    scope = call["scope"]
    with LOCK:
        entries = rows(ledger, scope)
        if why := closed(entries, call["cli"]):
            raise Closed(why)
        started = events(entries, "start")
        if call["key"] in started:
            raise Closed(f"{call['key']} has started before; no call runs twice")
        used = sum(1 for row in started.values() if row["reviewer"] == call["reviewer"])
        if used >= CAPS[scope][call["reviewer"]]:
            raise Halt(f"{call['key']}: {call['reviewer']} is at its cap of {CAPS[scope][call['reviewer']]} calls")
        if (committed := committed_usd(entries)) + call["reserve"] > CEILING_USD[scope] + 1e-9:
            raise Halt(f"{call['key']}: USD {committed:.4f} committed and USD {call['reserve']:g} more would pass the "
                       f"{scope} ceiling of USD {CEILING_USD[scope]:g}")
        keys = ("key", "scope", "reviewer", "cli", "model", "design", "pair", "member", "estimate", "reserve")
        return record(ledger, "start", call_id=call_id, n=len(started) + 1, **{k: call[k] for k in keys})


def recover(ledger, scope):
    """A start with no settle was left by a launcher that died: settled `error` (interrupted), never run again."""
    entries = rows(ledger, scope)
    for key, start in events(entries, "start").items():
        if key not in events(entries, "settle"):
            record(ledger, "settle", key=key, scope=scope, cli=start["cli"], reviewer=start["reviewer"],
                   status="error", interrupted=True, usd=unmetered_usd(start),
                   why="its launcher ended before settling it")
            print(f"{key}: interrupted, counted at USD {unmetered_usd(start):g}", file=sys.stderr)


@contextmanager
def exclusive(state):
    state.mkdir(parents=True, exist_ok=True)
    with open(state / "tb-p1.lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Refusal(f"another tb-p1 command holds {state / 'tb-p1.lock'}") from None
        yield


# --- one launch -------------------------------------------------------------------------------------------------------

def scratch_root():
    root = Path(f"/tmp/tbp1-{os.getuid()}")
    root.mkdir(mode=0o700, exist_ok=True)
    root.chmod(0o700)
    return root / "calls"


def masked_entries(cli, home):
    """The entries of `home` hidden from `cli`: all but its own state and install entries (`ALLOWED_HOME`, descending
    into a directory that holds one) and symlinks. The run ledger under ~/.local/state is among them."""
    home = Path(home)
    keep = [Path(path).parts for path in ALLOWED_HOME[cli]]

    def walk(directory):
        out = []
        for entry in sorted(directory.iterdir()):
            parts = entry.relative_to(home).parts
            if entry.is_symlink() or parts in keep:
                continue
            if entry.is_dir() and any(k[:len(parts)] == parts for k in keep):
                out += walk(entry)
            else:
                out.append(entry)
        return out
    return walk(home)


def hidden_state(cli, home):
    """The CLI's own session transcripts, hidden inside its kept state directory."""
    return [Path(home) / path for path in HIDDEN_STATE[cli] if (Path(home) / path).is_dir()]


def sandbox_args(cli, home, call_dir, schema, out, dirs):
    """The bwrap prefix: the file system read-only, /tmp empty, the home's other entries masked, the CLI's state
    writable, the call directory read-only at /tmp/work (Codex: the schema at /tmp/ctl, its output at /tmp/out)."""
    home, masked = Path(home), masked_entries(cli, home)
    args = ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp"]
    for root in HIDDEN_ROOTS:  # other homes, mounts and shared temporary directories: shown empty
        args += ["--tmpfs", root] if Path(root).is_dir() else []
    args += ["--bind", str(home), str(home)] if cli == "claude" else []
    for entry in masked:
        args += ["--tmpfs", str(entry)] if entry.is_dir() else ["--ro-bind", "/dev/null", str(entry)]
    for name in STATE_HOME[cli]:
        args += ["--bind", str(home / name), str(home / name)]
    for entry in hidden_state(cli, home):
        args += ["--tmpfs", str(entry)]
    for directory in dirs:
        if str(directory).startswith("/tmp/") or any(Path(directory).is_relative_to(entry) for entry in masked):
            args += ["--ro-bind", str(directory), str(directory)]
    args += ["--ro-bind", str(call_dir), "/tmp/work"]
    if cli == "codex":
        args += ["--ro-bind", str(schema), "/tmp/ctl/schema.json", "--bind", str(out), "/tmp/out"]
    return args + ["--chdir", "/tmp/work", "--die-with-parent"]


def cli_args(cli_path, call, schema_text, prompt):
    """The CLI's own argv (the plan's launch for each CLI); Claude and Codex read the prompt on stdin."""
    cli, model, design = call["cli"], call["model"], call["design"]
    if cli == "claude":
        tools = ["--tools", ""] if design == S1 else ["--tools", "Read,Glob,Grep", "--allowedTools", "Read Glob Grep"]
        return [cli_path, "-p", "--output-format", "stream-json", "--verbose", "--model", model, "--effort", EFFORT,
                "--json-schema", schema_text, *tools, "--restricted", "--permission-mode", "dontAsk",
                "--permission-prompts", "none", "--strict-mcp-config", "--disable-slash-commands",
                "--no-session-persistence", "--max-budget-usd", f"{BUDGET_MULTIPLE * call['estimate']:g}"]
    if cli == "codex":
        return [cli_path, "exec", "--json", "--skip-git-repo-check", "--ephemeral", "--ignore-user-config",
                "--dangerously-bypass-approvals-and-sandbox", "-m", model, "-c", f'model_reasoning_effort="{EFFORT}"',
                "--output-schema", "/tmp/ctl/schema.json", "-o", "/tmp/out/last.json", "-C", "/tmp/work", "-"]
    return [cli_path, "-p", prompt, "--output-format", "stream-json", "--model", model, "--effort", EFFORT,
            "--json-schema", schema_text, "--dangerously-skip-permissions", "--disable-slash-commands",
            "--print-timeout", f"{limit_sec(call)}s"]


def render_prompt(design, call_dir):
    """The design's prompt; S1 inlines the task text and the closing message (`{task}`, `{closing}`)."""
    template = (PROMPTS / PROMPT_FILE[design]).read_text()
    if design != S1:
        return template
    return template.replace("{task}", (call_dir / "task.md").read_text().strip()).replace(
        "{closing}", (call_dir / "closing.md").read_text().strip())


def prepare(ctx, call, root):
    """The call's directory built and checked, its prompt, argv and environment; Halt on a digest mismatch, a scanner
    hit or a credential-like variable name."""
    archives, digest, trials, row_ids = material_sources(ctx.frozen, ctx.archives, call)
    infos, call_dir = [sample.facts(archive) for archive in archives], root / "work"
    if (built := sample.build_material(call_dir, call["design"], archives, infos[0])) != digest:
        raise Halt(f"{call['key']}: material digest {built[:12]} differs from frozen {digest[:12]}")
    ids = sorted({i for info in infos for i in info["ids"]} | set(sample.ROWS))
    task = (call_dir / "task.md").read_text().strip()
    prompt = render_prompt(call["design"], call_dir)
    if hits := scanner.scan(call_dir, ids, task, call["task"]) + scanner.scan_text(prompt, ids, task, call["task"]):
        raise Halt(f"{call['key']}: scanner hits {[(h['rule'], h['path']) for h in hits[:5]]}")
    schema_file, out = root / "schema.json", root / "out"
    schema_text = (SCHEMAS / SCHEMA_FILE[call["design"]]).read_text()
    schema_file.write_text(schema_text)
    out.mkdir()
    dirs = cli_dirs(call["cli"])
    env = minimal_env(dirs)
    require_names_clean(env)
    sandbox = sandbox_args(call["cli"], env["HOME"], call_dir, schema_file, out, dirs)
    argv = cli_args(shutil.which(call["cli"]), call, json.dumps(json.loads(schema_text)), prompt)
    return {"call_dir": call_dir, "prompt": prompt, "schema": json.loads(schema_text), "argv": sandbox + argv,
            "sandbox": sandbox, "mask": audit_mask(call["cli"], env["HOME"], sandbox, dirs), "env": env, "trials": trials, "rows": row_ids, "scan_ids": ids, "digest": digest}


def audit_mask(cli, home, sandbox, dirs):
    """What the audit needs of a call's mask: the home, the bwrap arguments, the kept install and state paths."""
    return {"home": str(home), "sandbox": list(sandbox),
            "install": [str(Path(home) / e) for e in INSTALL_HOME[cli]] + [str(d) for d in dirs],
            "state": [str(Path(home) / e) for e in STATE_KEPT[cli]]}


def require_names_clean(env):
    if bad := sorted(name for name in env if SECRET_NAMES.search(name)):
        raise Halt(f"a launch environment holds credential-like names {bad}")


def launch(call, prepared, root):
    """Run the call; the wall-clock limit kills its whole process group."""
    started, stdin = time.monotonic(), call["cli"] != "agy"
    with open(root / "stdout.txt", "wb") as out, open(root / "stderr.txt", "wb") as err:
        proc = subprocess.Popen(prepared["argv"], stdin=subprocess.PIPE if stdin else subprocess.DEVNULL, stdout=out,
                                stderr=err, env=prepared["env"], start_new_session=True)
        try:
            proc.communicate(prepared["prompt"].encode() if stdin else None, timeout=limit_sec(call))
            timed_out = False
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.communicate()
            timed_out = True
    return {"exit": proc.returncode, "timed_out": timed_out, "wall_sec": round(time.monotonic() - started, 1)}


# --- reading a finished call ------------------------------------------------------------------------------------------

def priced_call(usage, call, table):
    """(USD, upper bound) of the call, or (None, None) when its usage is not complete or not priced. The declared
    model's rows are priced at its price row (agy reports the effort-suffixed id); a Claude call takes the larger of the
    table's figure and the CLI's reported cost. Codex reports one total per turn, so a turn whose input passes a
    long-context threshold is also priced wholly at that tier: the upper bound the cap counts."""
    if usage.get("status") != "reported" or usage.get("complete") is not True:
        return None, None
    spec = REVIEWERS[call["reviewer"]]
    rows_ = [{"model": spec["price"] if row["model"] in (spec["model"], spec["price"]) else row["model"],
              "tokens": row["tokens"]} for row in usage["rows"]]
    value = priced(rows_, table)
    if value is None:
        return None, None
    value = max(value, usage.get("reported_cost_usd") or 0)
    tier = table["models"].get(spec["price"], {}).get("long_context")
    prompt = sum(row["tokens"].get(k, 0) for row in rows_ for k in ("input", "cache_read", "cache_write"))
    if call["cli"] != "codex" or not tier or prompt <= tier["above_input_tokens"]:
        return value, value
    return value, max(value, priced(rows_, _highest_tier(table)))


def tokens_of(usage):
    if usage.get("status") != "reported":
        return None
    return sum(value for row in usage["rows"] for value in row["tokens"].values())


def classify(call, outcome, evs, stderr, verdict, found):
    """(status, why) by section 6; a usage limit first, then the wall clock, the safeguards and the audit."""
    kind = call["cli"]
    if limit := streams.usage_limit(kind, evs, stderr):
        return "limit", limit["rule"]
    if outcome["timed_out"]:
        return "timeout", f"over {limit_sec(call)} s"
    if why := streams.refusal(kind, evs, stderr):
        return "refusal", why
    if found["findings"]:
        return "contaminated", f"{len(found['findings'])} audit findings"
    if verdict[0] is not None:
        return "ok", None
    if why := streams.dialog(kind, evs, stderr):
        return "error", why
    if outcome["exit"] == 0 and streams.ended(kind, evs):
        return "invalid", verdict[1]
    return "error", f"exit {outcome['exit']}: {streams.error_text(kind, evs, stderr)[:300]}"


def read_call(ctx, call, prepared, outcome, root):
    """The record's facts of a finished call."""
    raw = (root / "stdout.txt").read_bytes()
    stderr = (root / "stderr.txt").read_text(errors="replace")
    kind, evs = call["cli"], streams.events(raw)
    out_file = root / "out" / "last.json"
    verdict = streams.verdict(kind, evs, prepared["schema"], out_file.read_text() if out_file.is_file() else None)
    found = audit.audit(kind, evs, prepared["mask"])
    status, why = classify(call, outcome, evs, stderr, verdict, found)
    usage = usage_from_stdout(streams.MODES[kind], raw, model=call["model"])
    usd, upper = priced_call(usage, call, ctx.table)
    models = streams.reported_models(kind, evs)
    spec = REVIEWERS[call["reviewer"]]
    return {"status": status, "why": why, "verdict": verdict[0] if status == "ok" else None,
            "parsed_verdict": verdict[0], "usage": usage, "tokens": tokens_of(usage),
            "usd": unmetered_usd(call) if usd is None else round(usd, 6), "usd_missing": usd is None,
            "usd_upper": unmetered_usd(call) if upper is None else round(upper, 6),
            "models_reported": models, "model_missing": bool(models) and not {spec["model"], spec["price"]} & set(models),
            "dialog": bool(streams.dialog(kind, evs, stderr)), "paid_usage": streams.paid_usage(kind, evs),
            "claude_window": streams.claude_window(kind, evs),
            "audit": found, **outcome}


def copy_evidence(src, dst, blobs):
    """The call directory as run, under `dst`: each file a hard link to a content-addressed blob under `blobs`
    (calls share end states), symlinks as symlinks, modes and times sealed as in the original."""
    blobs.mkdir(parents=True, exist_ok=True)
    for dirpath, dirnames, filenames in os.walk(src):
        here = dst / Path(dirpath).relative_to(src)
        here.mkdir(parents=True, exist_ok=True)
        for name in filenames + dirnames:
            source = Path(dirpath, name)
            if source.is_symlink():
                os.symlink(os.readlink(source), here / name)
            elif not source.is_dir():
                os.link(blob(source, blobs), here / name)
    sample.seal(dst)


def blob(source, blobs):
    """The content-addressed copy of `source`. A blob is created once and never replaced: replacing it while another
    thread hard-links it drops the inode that thread resolved, and link(2) then fails with ENOENT."""
    target = blobs / sample.sha256_file(source)
    if not target.exists():
        temporary = blobs / f".{target.name}.{secrets.token_hex(4)}"
        shutil.copyfile(source, temporary)
        os.chmod(temporary, scanner.FILE_MODE)
        os.utime(temporary, ns=(scanner.MTIME_NS, scanner.MTIME_NS))
        try:
            os.link(temporary, target)
        except FileExistsError:
            pass
        finally:
            os.unlink(temporary)
    return target


def keep(ctx, call, start, prepared, facts, root):
    """The evidence directory of a settled call and its record."""
    evidence = ctx.work / "calls" / call["scope"] / f"{start['n']:04d}-{start['call_id']}"
    evidence.mkdir(parents=True)
    copy_evidence(prepared["call_dir"], evidence / "work", ctx.work / "blobs")
    for name in ("stdout.txt", "stderr.txt"):
        shutil.move(root / name, evidence / name)
    (evidence / "prompt.txt").write_text(prepared["prompt"])
    if (root / "out" / "last.json").is_file():
        shutil.copyfile(root / "out" / "last.json", evidence / "out_last.json")
    pair = pair_of(ctx.frozen, call)
    labels = {"ok_label": pair[call["member"]]["trial"] == pair["passing"]["trial"]} if call["member"] != "pair" \
        else {"passing_candidate": "candidate_1" if pair["candidate_1"] == "passing" else "candidate_2"}
    found = {**call, "call_id": start["call_id"], "n": start["n"], "effort": EFFORT,
             "trials": prepared["trials"], "rows": prepared["rows"], **labels, **facts,
             "vendor_rows": [ctx.frozen["rows"][row]["vendor"] for row in prepared["rows"]],
             "launch": {"argv": prepared["argv"], "env_names": sorted(prepared["env"]), "sandbox": prepared["sandbox"]},
             "material_digest": prepared["digest"], "scan_ids": prepared["scan_ids"], "scan_hits": []}
    dump(evidence / "record.json", found)
    return found


def after_settle(ctx, call, found):
    """A forbidden model stops the run; a usage limit or paid usage pauses it; three errors in a row stop the lane."""
    scope = call["scope"]
    if bad := [m for m in found["models_reported"] if "fable" in m.lower()]:
        record(ctx.ledger, "stop", scope=scope, reason=f"forbidden model {bad} in {call['key']}")
    if found["status"] == "limit" or found["paid_usage"]:
        record(ctx.ledger, "pause", scope=scope, key=call["key"], why=found["why"] or "paid extra usage")
    if (found.get("claude_window") or 0) >= CLAUDE_WINDOW_STOP:
        record(ctx.ledger, "hold", scope=scope, cli="claude", reason=f"Claude's window at {found['claude_window']:g} "
               f"in {call['key']}, at or above {CLAUDE_WINDOW_STOP:g}: no further Claude call starts")
    if error_run(rows(ctx.ledger, scope), call["cli"]):
        record(ctx.ledger, "stop", scope=scope, cli=call["cli"], reason=f"{ERROR_RUN} error calls in a row on "
               f"{call['cli']}")
    if call["reviewer"] == "carbon" and (why := carbon_guard(rows(ctx.ledger, scope))):
        record(ctx.ledger, "stop", scope=scope, cli="agy", reason=why)


def carbon_guard(entries):
    """Why the Carbon lane stops: more than `CARBON_GUARD[1]` of its first `CARBON_GUARD[0]` settled calls gave no
    verdict for a reason other than contamination (a timeout, a malformed verdict, an error, a refusal)."""
    first, most = CARBON_GUARD
    statuses = [row["status"] for row in entries if row["event"] == "settle" and row["reviewer"] == "carbon"][:first]
    if (bad := sum(status in NON_VERDICT for status in statuses)) > most:
        return f"Carbon guard: {bad} of its first {len(statuses)} calls gave no verdict (not contamination)"
    return None


def gemini_left(text):
    """agy's weekly Gemini quota left, in percent, from `agy usage`; None when the line is missing."""
    found = re.search(r"Gemini Models\s+Weekly Limit Remaining\s+(\d+)%\s*(\S*)", text)
    return (int(found.group(1)), found.group(2)) if found else None


def gemini_hold(ctx):
    """Why the Carbon lane holds: the weekly Gemini quota at or under `GEMINI_FLOOR` percent (or unreadable), so that
    no call draws credits beyond the quota."""
    reading = agy_usage()
    left = gemini_left(reading["text"])
    if left is None or left[0] <= GEMINI_FLOOR:
        record(ctx.ledger, "agy_usage", scope=ctx.scope, when="hold", **reading)
        return f"Gemini weekly quota {'unreadable' if left is None else f'{left[0]}% left, resets {left[1]}'}: " \
               f"the Carbon lane holds at {GEMINI_FLOOR}%"
    return None


def error_run(entries, cli):
    """Whether the CLI's last `ERROR_RUN` settled calls (interrupted ones aside) are all `error`."""
    settled = [row["status"] for row in entries if row["event"] == "settle" and row["cli"] == cli
               and not row.get("interrupted")]
    return len(settled) >= ERROR_RUN and set(settled[-ERROR_RUN:]) == {"error"}


def run_call(ctx, call):
    """Prepare, admit, launch, read, keep, settle one call. Closed: skipped; Halt: recorded as a stop."""
    if ctx.halt.is_set() or closed(rows(ctx.ledger, call["scope"]), call["cli"]):
        return
    call_id = secrets.token_hex(8)
    root = ctx.scratch / call_id
    root.mkdir(parents=True, mode=0o700)
    try:
        if call["cli"] == "agy" and getattr(ctx, "gemini_floor", False) and (why := gemini_hold(ctx)):
            record(ctx.ledger, "hold", scope=call["scope"], cli="agy", reason=why)
            return
        prepared = prepare(ctx, call, root)
        start = reserve(ctx.ledger, call, call_id)
        outcome = launch(call, prepared, root)
        found = keep(ctx, call, start, prepared, read_call(ctx, call, prepared, outcome, root), root)
        record(ctx.ledger, "settle", key=call["key"], scope=call["scope"], cli=call["cli"], reviewer=call["reviewer"],
               design=call["design"], status=found["status"], usd=found["usd"], usd_cap=found["usd_upper"],
               usd_missing=found["usd_missing"],
               call_id=call_id, why=found["why"])
        after_settle(ctx, call, found)
    except Closed:
        return
    except Halt as error:
        record(ctx.ledger, "stop", scope=call["scope"], reason=str(error))
        ctx.halt.set()
    finally:
        sample.remove(root)


# --- the run ----------------------------------------------------------------------------------------------------------

def todo(ctx, calls):
    started = events(rows(ctx.ledger, ctx.scope), "start")
    return [call for call in calls if call["key"] not in started]


def run_lanes(ctx, calls):
    """Each CLI's calls in order, `ctx.width` in flight per CLI; an unexpected error halts every lane."""
    lanes = {}
    for call in calls:
        lanes.setdefault(call["cli"], []).append(call)

    def lane(items):
        try:
            with ThreadPoolExecutor(ctx.width) as pool:
                list(pool.map(lambda call: run_call(ctx, call), items))
        except BaseException:
            ctx.halt.set()
            raise
    with ThreadPoolExecutor(max(len(lanes), 1)) as pool:
        list(pool.map(lane, lanes.values()))


def context(args):
    """The checks before any start (Refusal on each) and what the run needs."""
    runtime, work = args.runtime.resolve(), args.work.resolve()
    if not KIT.is_relative_to(runtime):
        raise Refusal(f"run the runtime's own kit ({runtime / 'experiments/tb_reviewers'}), not {KIT}")
    require_clean_environment()
    require_no_fable()
    if args.mode == "live" and (os.environ.get("TBP1_STATE") or args.plan or args.archives):
        raise Refusal("TBP1_STATE, --plan and --archives are a rehearsal's; a live run takes none")
    try:
        commit = runtime_commit(runtime)
    except SystemExit as error:
        raise Refusal(str(error)) from None
    plan = runtime / PLAN if args.mode == "live" else args.plan
    named, row = approval(plan.read_text(), args.scope, runtime)
    frozen = load(FROZEN)
    ctx = SimpleNamespace(runtime=runtime, work=work, scope=args.scope, mode=args.mode, commit=commit, named=named,
                          row=row, frozen=frozen, archives=Path(args.archives or frozen["archives"]),
                          table=price_table(runtime), width=args.width, halt=threading.Event(),
                          state=state_dir(args.mode), scratch=scratch_root())
    ctx.ledger = ctx.state / "ledger.jsonl"
    ctx.lanes = tuple(args.lanes.split(",")) if args.lanes else CLIS
    ctx.gemini_floor = args.mode == "live"
    ctx.release = tuple(args.release.split(",")) if args.release else ()
    ctx.release_reading = args.release_reading
    if unknown := sorted(set(ctx.lanes) - set(CLIS)):
        raise Refusal(f"unknown lanes {unknown}; the lanes are {list(CLIS)}")
    ctx.clis = cli_versions(args.mode)
    require_chatgpt_login()
    return ctx


def opened(ctx, after_limit):
    """Settle what a dead launcher left, answer a pause, record the launch; the exit code if nothing may start."""
    recover(ctx.ledger, ctx.scope)
    for cli in ctx.release:
        if not (closed(rows(ctx.ledger, ctx.scope), cli) or "").startswith("held"):
            raise Refusal(f"--release {cli} answers a hold of that lane; there is none")
        record(ctx.ledger, "release", scope=ctx.scope, cli=cli, reading=ctx.release_reading)
    if after_limit is not None:
        if not (closed(rows(ctx.ledger, ctx.scope)) or "").startswith("paused"):
            raise Refusal("--after-limit answers an open usage-limit pause; there is none")
        record(ctx.ledger, "resume", scope=ctx.scope, reading=after_limit)
    if why := closed(rows(ctx.ledger, ctx.scope)):
        print(why, file=sys.stderr)
        return 4 if why.startswith("paused") else 5
    record(ctx.ledger, "open", scope=ctx.scope, approval=ctx.row, named=ctx.named, runtime=ctx.commit, mode=ctx.mode,
           clis=ctx.clis, lanes=list(ctx.lanes), environment=sorted(os.environ), width=ctx.width,
           frozen_sha256=hashlib.sha256(FROZEN.read_bytes()).hexdigest())
    return None


def exit_code(ctx):
    entries = rows(ctx.ledger, ctx.scope)
    why = closed(entries) or ""
    if why.startswith("paused"):
        return 4
    if why or any(row["event"] == "stop" for row in entries) or any(
            (closed(entries, cli) or "").startswith("held") for cli in ctx.lanes):
        return 5
    return 0 if not [c for c in todo(ctx, planned(ctx.frozen, ctx.scope)) if c["cli"] in ctx.lanes] else 5


def run(args):
    ctx = context(args)
    with exclusive(ctx.state):
        if (code := opened(ctx, args.after_limit)) is not None:
            return code
        calls = [call for call in todo(ctx, planned(ctx.frozen, ctx.scope)) if call["cli"] in ctx.lanes]
        gemini = any(call["cli"] == "agy" for call in calls)
        if gemini:
            record(ctx.ledger, "agy_usage", scope=ctx.scope, when="before", **agy_usage())
        run_lanes(ctx, calls)
        if gemini:
            record(ctx.ledger, "agy_usage", scope=ctx.scope, when="after", **agy_usage())
    for row in rows(ctx.ledger, ctx.scope):
        if row["event"] in ("stop", "pause"):
            print(f"{row['event']}: {row.get('reason') or row.get('why')}", file=sys.stderr)
    return exit_code(ctx)


# --- the gate (section 9) ---------------------------------------------------------------------------------------------

def records(work, scope):
    return [load(path) for path in sorted((Path(work) / "calls" / scope).glob("*/record.json"))]


def rescan(work, found):
    """The scanner on a call directory as run (its evidence copy), with the ids it was scanned with at launch."""
    evidence = Path(work) / "calls" / found["scope"] / f"{found['n']:04d}-{found['call_id']}" / "work"
    return scanner.scan(evidence, found["scan_ids"], (evidence / "task.md").read_text().strip(), found["task"])


def cells(found):
    out = {}
    for item in found:
        out.setdefault((item["reviewer"], item["design"]), []).append(item)
    return out


def gate_checks(work, scope, frozen):
    """[(check, failures)] of section 9 over the scope's records (a check passes with no failures)."""
    found = records(work, scope)
    by_cell, plan = cells(found), planned(frozen, scope)
    expected = sorted({(c["reviewer"], c["design"]) for c in plan})
    per_record = [(name, [i["call_id"] for i in found if failed(i)]) for name, failed in record_checks(work)]
    return [("every planned call settled", sorted({c["key"] for c in plan} - {i["key"] for i in found})),
            *per_record[:3],
            ("at least 80% valid verdicts per reviewer and design", valid_failures(by_cell, expected)),
            ("observed priced cost per call within twice the estimate", cost_failures(by_cell, expected)),
            *per_record[3:]]


def record_checks(work):
    """The gate's checks of one record each: (check, whether the record fails it)."""
    return [
        ("the scanner was clean on every call directory as run", lambda i: bool(i["scan_hits"] or rescan(work, i))),
        ("no record holds a model id containing fable",
         lambda i: any("fable" in m.lower() for m in i["models_reported"] + [i["model"]])),
        ("no launch's variable names look like a credential",
         lambda i: any(SECRET_NAMES.search(n) for n in i["launch"]["env_names"])),
        ("no call ended in a trust or login dialog", lambda i: i["dialog"]),
        ("no usage limit was hit", lambda i: i["status"] == "limit" or i["paid_usage"]),
        ("every CLI reported the model it was asked for where it reports one", lambda i: i["model_missing"]),
    ]


def valid_failures(by_cell, expected):
    """Cells with fewer than 80% `ok` calls (a cell with no call fails)."""
    failures = []
    for reviewer, design in expected:
        mine = by_cell.get((reviewer, design), [])
        if not mine or sum(i["status"] == "ok" for i in mine) < 0.8 * len(mine):
            failures.append(f"{reviewer}/{design}: {sum(i['status'] == 'ok' for i in mine)} of {len(mine)} valid")
    return failures


def cost_failures(by_cell, expected):
    """Cells whose mean priced cost over metered calls is above twice the estimate, or that have no metered call."""
    failures = []
    for reviewer, design in expected:
        metered = [i["usd"] for i in by_cell.get((reviewer, design), []) if not i["usd_missing"]]
        limit = 2 * REVIEWERS[reviewer]["estimate"][design]
        if not metered or sum(metered) / len(metered) > limit:
            mean = f"{sum(metered) / len(metered):.4f}" if metered else "no metered call"
            failures.append(f"{reviewer}/{design}: {mean} against {limit:g}")
    return failures


def rescored(work, item):
    """(new status, new findings) of a settled call under the current audit, from its kept stream, stderr, output file
    and recorded mask; no call is made."""
    evidence = Path(work) / "calls" / item["scope"] / f"{item['n']:04d}-{item['call_id']}"
    sandbox, kind = item["launch"]["sandbox"], item["cli"]
    exe = item["launch"]["argv"][len(sandbox)]
    dirs = list(dict.fromkeys([Path(exe).parent, Path(os.path.realpath(exe)).parent]))
    evs = streams.events((evidence / "stdout.txt").read_bytes())
    out = evidence / "out_last.json"
    schema = json.loads((SCHEMAS / SCHEMA_FILE[item["design"]]).read_text())
    verdict = streams.verdict(kind, evs, schema, out.read_text() if out.is_file() else None)
    found = audit.audit(kind, evs, audit_mask(kind, Path.home(), sandbox, dirs))
    status, _ = classify(item, {"exit": item["exit"], "timed_out": item["timed_out"]}, evs,
                         (evidence / "stderr.txt").read_text(errors="replace"), verdict, found)
    return status, found["findings"]


def validity(items, status_of, carbon_without_timeouts=False):
    """(valid, counted) of a cell: `ok` calls over calls, Carbon's timeouts left out when asked."""
    counted = [i for i in items if not (carbon_without_timeouts and status_of(i) == "timeout")]
    return sum(status_of(i) == "ok" for i in counted), len(counted)


def rescore(work, scope):
    """The scope's calls re-scored under the current audit: old and new status per call, old and new validity per
    reviewer and design, and the cells below the 80% bar (Carbon's counted without its timeouts), written to
    `WORK/results/<scope>-rescore.json`."""
    found = records(work, scope)
    new = {i["key"]: rescored(work, i) for i in found}
    cells_out = {}
    for (reviewer, design), items in sorted(cells(found).items()):
        old_v, new_v = validity(items, lambda i: i["status"]), validity(items, lambda i: new[i["key"]][0])
        bar = validity(items, lambda i: new[i["key"]][0], carbon_without_timeouts=reviewer == "carbon")
        cells_out[f"{reviewer}/{design}"] = {"old": old_v, "new": new_v, "bar": bar,
                                             "below_bar": bar[0] < 0.8 * bar[1]}
    result = {"scope": scope, "calls": {i["key"]: {"old": i["status"], "new": new[i["key"]][0],
                                                   "findings": new[i["key"]][1]} for i in found},
              "cells": cells_out, "below_bar": [key for key, c in cells_out.items() if c["below_bar"]]}
    dump(Path(work) / "results" / f"{scope}-rescore.json", result)
    return result


def gate(work, scope, frozen):
    checks = gate_checks(work, scope, frozen)
    for name, failures in checks:
        print(f"{'PASS' if not failures else 'FAIL'}  {name}" + (f": {failures[:10]}" if failures else ""))
    return 0 if all(not failures for _, failures in checks) else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    go = sub.add_parser("run")
    go.add_argument("--runtime", type=Path, required=True)
    go.add_argument("--work", type=Path, required=True)
    go.add_argument("--scope", choices=tuple(CAPS), required=True)
    go.add_argument("--mode", choices=("live", "rehearsal"), required=True)
    go.add_argument("--width", type=int, default=2, help="calls in flight per CLI")
    go.add_argument("--plan", type=Path, help="a rehearsal's plan copy; a live run reads the runtime's plan")
    go.add_argument("--archives", type=Path, help="a rehearsal's archives; a live run reads frozen.json's")
    go.add_argument("--after-limit", help="the operator's meter reading after a usage limit's reset")
    go.add_argument("--release", help="comma-separated CLIs whose hold (Claude's window, the Gemini floor) this launch "
                    "answers; the hold's own check still applies to every later start")
    go.add_argument("--release-reading", help="the operator's meter reading or the coordinator's word for --release")
    go.add_argument("--lanes", help="comma-separated CLIs whose calls this launch starts (default all); a held lane's "
                    "calls stay planned for a later launch")
    for name in ("gate", "rescore"):
        check = sub.add_parser(name)
        check.add_argument("--work", type=Path, required=True)
        check.add_argument("--scope", choices=tuple(CAPS), required=True)
    args = parser.parse_args(argv)
    if args.command == "gate":
        return gate(args.work, args.scope, load(FROZEN))
    if args.command == "rescore":
        result = rescore(args.work, args.scope)
        for key, c in result["cells"].items():
            print(f"{key:16} old {c['old'][0]}/{c['old'][1]}  new {c['new'][0]}/{c['new'][1]}  "
                  f"{'BELOW THE BAR' if c['below_bar'] else ''}")
        return 0
    try:
        return run(args)
    except Refusal as error:
        print(f"refused: {error}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
