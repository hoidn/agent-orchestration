"""`orchestrator review SUBJECT`: a panel of referees from different vendors' CLIs on one document.

The command checks the subject and the standard, then prepares a review folder, an ordinary workspace: the subject
under `subject/`, the standard under `standard/`, one empty directory per seat under `seats/`, the packaged program
`review_panel.orc`, `providers.json`, `inputs.json` and `review.json` (what the command knows that the run does not:
the file the user gave, whether it was converted, and the vendors left out). It runs the program there as a subprocess
(`python -m orchestrator run review_panel.orc`, which takes the folder as its workspace and the two manifests beside
the program), then writes `report.html` from the read model (`orchestrator.observability.review_report`) and prints a
summary. Package data read: the program, the packaged standards and the default seat table under
`orchestrator/review_assets/`. External tools, found on `PATH`: each vendor's CLI (`CLI`), `pdftotext` (poppler)
for a PDF subject and `git` for `--diff`.

Seats (design C5, C6): the default panel is one seat per vendor whose CLI is on `PATH`, from the packaged table; a
default seat whose CLI is absent is left out and named. `--seat` replaces the table, and a named seat whose CLI is
absent is refused. At most `MAX_SEATS` seats; fewer than two vendors is refused unless `--single-vendor` is given.
Presence is not login: a CLI that is installed and not logged in is a failed seat.

The subject is one UTF-8 text, the same bytes for every seat, whole or refused (design C2): a PDF is converted once
with `pdftotext -layout`; anything that is not UTF-8 text is refused with the export line; subject plus standard
above `LIMIT` bytes is refused. Every refusal happens before the folder exists.

A seat that fails (C8) leaves the run failed with the other seats' verdicts committed; the command then runs
`orchestrator resume` once, which launches only the failed calls. A report is written in every outcome; when the run
did not finish it shows what was committed and is marked incomplete. `--resume DIR` resumes the folder's run once
and rewrites the report; on a finished review it launches nothing. The run's own output goes to `run.log` in the
folder. Ctrl-C, a closed terminal (SIGHUP) or SIGTERM reaches only this process (the run is in its own process
group); the signal is passed to the run, which ends its calls, and the command writes the report of what was
delivered and exits `128 + signal` (130, 129, 143) with the `--resume` line (`Signals`). If the command dies
otherwise, the run is sent SIGTERM: from a `finally` on an exception, through a parent-death signal on SIGKILL.

Exit status (design C1): 0 when every seat delivered a verdict, 1 when the review is incomplete, 2 when the command
refuses before any launch, `128 + signal` when ended by a signal.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import re
import shutil
import signal
import subprocess
import sys
from pathlib import Path
from typing import Any

from orchestrator.observability.review_report import (
    LIMIT,
    SINGLE_VENDOR,
    acceptance,
    collect,
    contradicts,
    cut_short,
    disagreement,
    incomplete_line,
    problems,
    render_review,
    resume_command,
    round_of,
    seat_of,
    severity_counts,
    usage_line,
)
from orchestrator.providers.control import restore_run_signals
from orchestrator.providers.host_access import HostProviderWarnings
from orchestrator.providers.pricing import load_price_table, prices_model
from orchestrator.workflow.evaluated.views import load_evaluated_view

ASSETS = Path(__file__).resolve().parents[2] / "review_assets"
PROGRAM = "review_panel.orc"
PROVIDERS = {"providers.claude": "claude_unrestricted_workspace", "providers.codex": "codex",
             "providers.gemini": "agy"}
STANDARDS = ("paper", "change", "memo")
CLI = {"claude": "claude", "codex": "codex", "gemini": "agy"}     # vendor to the CLI its seats launch
MAX_SEATS = 5
MAX_ROUNDS = 4      # the program's loop bound (`loop/recur :max 4`)
SEAT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,39}")


ENDING = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)


class Refusal(Exception):
    """The command refuses before any launch (exit 2)."""


class Ended(KeyboardInterrupt):
    """SIGINT, SIGTERM or SIGHUP received before the review folder is prepared: nothing was started."""

    def __init__(self, signum: int) -> None:
        super().__init__(signal.Signals(signum).name)
        self.signum = signum


class Signals:
    """The handler of SIGINT, SIGTERM and SIGHUP (C8; a closed terminal or a dropped session ends the seats as
    Ctrl-C does). Until `deferred` is set, a signal ends the command (`Ended`). From then on the first signal is
    recorded in `received` and passed once to the run while it goes (`child`), and the command finishes what it is
    doing (the folder, the report) and then prints the resume line; later signals change nothing."""

    def __init__(self) -> None:
        self.received: int | None = None
        self.child: subprocess.Popen[bytes] | None = None
        self.deferred = False
        self.host_provider_warnings = HostProviderWarnings()

    def __call__(self, signum: int, _frame: Any) -> None:
        if self.received is not None:
            return
        self.received = signum
        if not self.deferred:
            raise Ended(signum)
        if self.child is not None and self.child.poll() is None:
            self.child.send_signal(signum)


def review_command(args: argparse.Namespace) -> int:
    if args.check:
        return check_vendors()
    signals = Signals()
    previous = {}
    try:
        for signum in ENDING:
            previous[signum] = signal.getsignal(signum)
            signal.signal(signum, signals)
        return _review(args, signals)
    except Ended as ended:
        print(f"interrupted ({ended}); nothing was started", file=sys.stderr)
        return 128 + ended.signum
    finally:
        restore_run_signals(previous, interrupted=signals.received is not None)


def _review(args: argparse.Namespace, signals: Signals) -> int:
    if args.resume:
        return _resume(args, signals)
    try:
        name, data, extracted, given = read_input(args.subject, args.diff)
        folder = Path(args.out) if args.out else Path(f"{Path(name).stem}.review")
        if folder.exists():
            raise Refusal(f"{folder} exists; continue it with: {resume_command(folder)}")
        standard = read_standard(args.standard or ("change" if args.diff is not None else "paper"))
        check_size(name, data, standard)
        seats, absent = choose_seats(args.seat or [], args.single_vendor)
        author = choose_author(args.author, seats, args.rounds)
        cap = spend_cap(args.max_cost_usd, [*seats, *([author] if args.rounds > 1 else [])])
        signals.deferred = True     # from here a signal no longer interrupts: the folder is prepared whole
    except Refusal as refusal:
        print(f"Error: {refusal}", file=sys.stderr)
        return 2
    _prepare(folder, (name, data), standard, seats, author, (args.rounds, args.cross_examine))
    facts = {"given": given, "extracted": extracted, "absent": absent, "prompts": not args.no_prompts}
    (folder / "review.json").write_text(json.dumps(facts, indent=2) + "\n", encoding="utf-8")
    return _run_panel(folder, cap, signals)


def _resume(args: argparse.Namespace, signals: Signals) -> int:
    ignored = resume_ignores(args)
    if ignored:
        print(f"Error: --resume takes only --max-cost-usd and --no-prompts, not {', '.join(ignored)}", file=sys.stderr)
        return 2
    signals.deferred = True
    return resume_review(Path(args.resume), args.max_cost_usd, args.no_prompts, signals)


def _run_panel(folder: Path, cap: list[str], signals: Signals) -> int:
    """Run the prepared folder's program, resume it once when it failed (not after a signal), and finish."""
    code = None
    if signals.received is None:
        code, lines = _engine(folder, signals, "run", PROGRAM, *cap)
        if refused(code, lines) and signals.received is None:
            return _refuse(refused(code, lines))
        run_dir = _run_dir(folder)
        if code != 0 and signals.received is None and run_dir is not None:
            code, _ = _engine(folder, signals, "resume", run_dir.name, *cap)     # the one automatic retry
    return _finish(folder, code, signals)


def refused(code: int, lines: list[str]) -> str | None:
    """The engine's error line when it refused before reaching the run (it printed no `run` or `start` line), such
    as `workspace_run_already_active` for a folder whose run another command is driving; else None."""
    if code == 0 or any(line.startswith(("run     ", "start   ")) for line in lines):
        return None
    errors = [line for line in lines if line.startswith(("Error: ", "["))]
    return (errors or [line for line in lines if line.strip()] or [f"the engine exited {code}"])[-1]


def _refuse(line: str) -> int:
    """C1: a refusal before any launch exits 2 and leaves the folder's report as it was."""
    print(line if line.startswith("Error: ") else f"Error: {line}", file=sys.stderr)
    return 2


def spend_cap(cap: float | None, callers: list[dict[str, str]]) -> list[str]:
    """`--max-cost-usd` passed to `run` and `resume` unchanged (C12); refused, as the runtime would refuse it, when
    the packaged price table does not price a seat's or the author's model."""
    if cap is None:
        return []
    table = load_price_table(None)
    unpriced = [f"{caller['model']} ({caller['name']})" for caller in callers if not prices_model(table, caller["model"])]
    if unpriced:
        raise Refusal(f"--max-cost-usd: the price table does not price {', '.join(unpriced)}, so the run could not be "
                      "capped; remove the cap or seat priced models")
    return ["--max-cost-usd", repr(cap)]


RESUME_IGNORES = (("subject", "SUBJECT"), ("diff", "--diff"), ("standard", "--standard"), ("seat", "--seat"),
                  ("author", "--author"), ("cross_examine", "--cross-examine"), ("single_vendor", "--single-vendor"),
                  ("out", "--out"))


def resume_ignores(args: argparse.Namespace) -> list[str]:
    """The options given with `--resume` that a resume could not honour: the folder fixes them."""
    return [name for field, name in RESUME_IGNORES if getattr(args, field) not in (None, False, [])] + (
        ["--rounds"] if args.rounds != 1 else [])


def resume_review(folder: Path, cap: float | None, no_prompts: bool, signals: Signals) -> int:
    """`--resume DIR`: resume the folder's run once (no committed call is launched again) and rewrite the report;
    a prepared folder whose run never started (a signal came first) is run. `--max-cost-usd` is passed on
    unchanged; `--no-prompts` leaves the prompts out from now on (it never puts them back)."""
    if not (folder / "review.json").is_file():     # written last when the folder is prepared
        print(f"Error: {folder} is not a review folder", file=sys.stderr)
        return 2
    from orchestrator.workflow.evaluated.authority import RunTargetRetiredError, refuse_retired_run_target

    run_dir = _run_dir(folder)
    if run_dir is not None:
        try:
            refuse_retired_run_target(run_dir)
        except RunTargetRetiredError as exc:
            return _refuse(f"[{exc.code}] {exc}")
    if no_prompts:
        facts = json.loads((folder / "review.json").read_text(encoding="utf-8"))
        (folder / "review.json").write_text(json.dumps({**facts, "prompts": False}, indent=2) + "\n", encoding="utf-8")
    capped = [] if cap is None else ["--max-cost-usd", repr(cap)]
    if run_dir is None:
        return _run_panel(folder, capped, signals)
    code, lines = _engine(folder, signals, "resume", run_dir.name, *capped)
    if refused(code, lines) and signals.received is None:
        return _refuse(refused(code, lines))
    return _finish(folder, code, signals)


def _run_dir(folder: Path) -> Path | None:
    """The folder's latest run that got as far as its `run.json`; a run stopped before that has nothing to resume
    or report, and the folder is run again."""
    runs = sorted(run for run in (folder / ".orchestrate" / "runs").glob("*") if (run / "run.json").is_file())
    return runs[-1] if runs else None


def _engine(folder: Path, signals: Signals, *argv: str) -> tuple[int, list[str]]:
    """`python -m orchestrator ARGV` in the folder, its output appended to `run.log`; its exit status and the lines
    of its error stream (where its terminal lines go). Each of the
    run's `start`, `commit` and `failed` lines is also printed as a progress line (`_progress`). The child has its own
    process group, so a terminal's Ctrl-C or hang-up reaches only this process, whose `Signals` handler passes the
    first SIGINT, SIGTERM or SIGHUP on to the run; the run ends its calls and exits `128 + signal`."""
    lines: list[str] = []
    with (folder / "run.log").open("ab") as log:
        log.write(f"$ orchestrator {' '.join(argv)}\n".encode())
        log.flush()
        child = subprocess.Popen([sys.executable, "-m", "orchestrator", *argv], cwd=folder, stdin=subprocess.DEVNULL,
                                 stdout=log, stderr=subprocess.PIPE, process_group=0,
                                 preexec_fn=_end_with_parent if sys.platform == "linux" else None)
        signals.child = child
        if signals.received is not None:      # it came while the run was being started
            child.send_signal(signals.received)
        try:
            for line in child.stderr:
                log.write(line)
                log.flush()
                lines.append(line.decode("utf-8", errors="replace").rstrip("\n"))
                signals.host_provider_warnings.relay(lines[-1])
                _progress(folder, lines[-1])
            return child.wait(), lines
        finally:
            if child.poll() is None:     # any other exception (a closed standard output): the run ends its calls
                child.send_signal(signal.SIGTERM)
                child.wait()


PR_SET_PDEATHSIG = 1


def _end_with_parent() -> None:
    """In the run's process before it starts (Linux): SIGTERM when this command dies, even by SIGKILL, so the run
    ends its calls instead of going on unwatched. The command has no threads, so `preexec_fn` is safe here."""
    ctypes.CDLL(None, use_errno=True).prctl(PR_SET_PDEATHSIG, signal.SIGTERM)


PROGRESS = {"start": "started", "commit": "delivered", "failed": "failed"}


def _progress(folder: Path, line: str) -> None:
    """One line per call as the run starts, commits or fails it: `round N  SEAT  started|delivered|failed`. The seat
    and round come from the read model's row for the line's identity (launch directory and place in the program)."""
    word = line[:8].strip()
    if word not in PROGRESS:
        return
    identity = line[8:].split("  attempt ")[0]
    try:
        step = load_evaluated_view(_run_dir(folder), describe=True)["steps"].get(identity)
    except (OSError, ValueError):    # a view is never authority: a read that fails costs this line its seat only
        step = None
    if step is None:
        print(f"         a call {PROGRESS[word]}", flush=True)
        return
    who = seat_of(step) or "author"
    detail = {"commit": duration(step.get("duration_ms")),
              "failed": line.rsplit("[", 1)[-1].rstrip("]\n") if "[" in line else ""}.get(word, "")
    place = f"round {round_of(step)}" if round_of(step) else "cross  "
    print(f"{place}  {who:<8} {PROGRESS[word]:<10} {detail}  attempt {step['attempt']}",
          flush=True)


def check_vendors() -> int:
    """`--check`: per vendor, whether its CLI is on `PATH` and the first line of its `--version`; no review call."""
    for vendor, cli in CLI.items():
        path = shutil.which(cli)
        if path is None:
            print(f"{vendor:<8} {cli:<7} not found on PATH")
            continue
        try:
            done = subprocess.run([path, "--version"], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                  timeout=30, check=False)
        except subprocess.TimeoutExpired:
            print(f"{vendor:<8} {cli:<7} {path}   did not answer --version within 30 s")
            continue
        except OSError as exc:      # found on PATH and cannot be started, such as a script without an interpreter line
            print(f"{vendor:<8} {cli:<7} {path}   cannot be started: {exc.strerror}")
            continue
        first = (done.stdout.strip() or done.stderr.strip() or f"--version exited {done.returncode}").splitlines()[0]
        print(f"{vendor:<8} {cli:<7} {path}   {first}")
    return 0


def choose_seats(named: list[str], single_vendor: bool) -> tuple[list[dict[str, str]], list[str]]:
    """`(seats, vendors left out)`: the named seats, or the default table less the vendors whose CLI is absent."""
    seats, absent = (_named_seats(named), []) if named else _default_seats()
    vendors = sorted({seat["vendor"] for seat in seats})
    if not seats:
        raise Refusal("no vendor CLI found on PATH (claude, codex, agy); see: orchestrator review --check")
    if len(vendors) < 2 and not single_vendor:
        raise Refusal(f"only {vendors[0]} would be seated; a panel needs two vendors, or give --single-vendor to "
                      "run one vendor's referees")
    return seats, absent


def _default_seats() -> tuple[list[dict[str, str]], list[str]]:
    table = json.loads((ASSETS / "seats.json").read_text(encoding="utf-8"))
    present = [seat for seat in table if shutil.which(CLI[seat["vendor"]])]
    return present, [seat["vendor"] for seat in table if seat not in present]


def _named_seats(values: list[str]) -> list[dict[str, str]]:
    if len(values) > MAX_SEATS:
        raise Refusal(f"{len(values)} seats given; a panel has at most {MAX_SEATS} seats")
    seats = [parse_seat(value) for value in values]
    if len({seat["name"] for seat in seats}) < len(seats):
        raise Refusal("two seats have the same name")
    for seat in seats:
        if shutil.which(CLI[seat["vendor"]]) is None:
            raise Refusal(f"seat {seat['name']} needs `{CLI[seat['vendor']]}`, which is not on PATH")
    return seats


def choose_author(value: str | None, seats: list[dict[str, str]], rounds: int) -> dict[str, str]:
    """The author of revisions (C7): `--author VENDOR:MODEL[:EFFORT]`, else the first seat's vendor and model."""
    if not 1 <= rounds <= MAX_ROUNDS:
        raise Refusal(f"--rounds {rounds}: give 1 to {MAX_ROUNDS}")
    if value is None:
        return {**seats[0], "name": "author"}
    author = parse_seat(f"author={value}")
    if shutil.which(CLI[author["vendor"]]) is None:
        raise Refusal(f"the author needs `{CLI[author['vendor']]}`, which is not on PATH")
    return author


def parse_seat(value: str) -> dict[str, str]:
    """`NAME=VENDOR:MODEL[:EFFORT]`; the effort defaults to `high`."""
    name, _, rest = value.partition("=")
    parts = rest.split(":")
    if not SEAT_NAME.fullmatch(name) or len(parts) not in (2, 3) or parts[0] not in CLI or not all(parts[1:]):
        raise Refusal(f"--seat {value}: expected NAME=VENDOR:MODEL[:EFFORT], NAME letters, digits, '.', '_' or '-', "
                      f"VENDOR one of {', '.join(CLI)}")
    return {"name": name, "vendor": parts[0], "model": parts[1], "effort": parts[2] if len(parts) == 3 else "high"}


def read_input(subject: str | None, diff: str | None) -> tuple[str, bytes, bool, str]:
    """`(name under subject/, bytes, extracted from a PDF, what the user gave)` from a file, `-` (standard input)
    or `--diff [RANGE]` (C2); a subject with no text (an empty file, a PDF without a text layer) is refused."""
    name, data, extracted, given = _source(subject, diff)
    if not data.decode("utf-8").strip():
        raise Refusal(f"{given} has no text to review"
                      + (" (a PDF without a text layer, such as a scan, yields none)" if extracted else ""))
    return name, data, extracted, given


def _source(subject: str | None, diff: str | None) -> tuple[str, bytes, bool, str]:
    if diff is not None and subject is not None:
        raise Refusal("give a SUBJECT or --diff, not both")
    if diff is not None:
        return "change.diff", read_diff(diff), False, f"git diff {diff or 'HEAD'}"
    if subject is None:
        raise Refusal("give a SUBJECT, - (standard input), --diff [RANGE] or --check")
    if subject == "-":
        return "stdin.txt", _utf8("standard input", sys.stdin.buffer.read()), False, "standard input"
    if "\\" in Path(subject).name:     # a workspace path cannot hold one: the run could never start
        raise Refusal(f"{Path(subject).name}: the file name holds a backslash, which a review folder cannot hold; "
                      "rename the file")
    return (*read_subject(Path(subject)), Path(subject).name)


def read_diff(revisions: str) -> bytes:
    """The output of `git diff RANGE` (default: the working tree against `HEAD`); an empty diff is refused, and so
    is a RANGE that starts with `-`, which git would read as an option (`--output=FILE` writes a file); this holds
    for every git version, unlike `--end-of-options`. No external diff driver or text conversion runs."""
    if revisions.startswith("-"):
        raise Refusal(f"--diff {revisions}: a range cannot start with '-'")
    git = shutil.which("git")
    if git is None:
        raise Refusal("--diff needs git, which is not on PATH")
    done = subprocess.run([git, "diff", "--no-color", "--no-ext-diff", "--no-textconv", revisions or "HEAD"],
                          capture_output=True, check=False)
    if done.returncode != 0:
        why = (done.stderr.decode(errors="replace").strip().splitlines() or [f"exit {done.returncode}"])[0]
        raise Refusal(f"git diff {revisions or 'HEAD'} failed: {why}")     # outside a repository git adds its usage
    if not done.stdout.strip():
        raise Refusal(f"git diff {revisions or 'HEAD'} is empty: there is no change to review")
    return _utf8("the diff", done.stdout)


def read_subject(path: Path) -> tuple[str, bytes, bool]:
    """`(name under subject/, bytes, extracted from a PDF)`; refuses a missing file, a PDF without `pdftotext` and
    anything that is not UTF-8 text."""
    if path.is_dir():
        raise Refusal(f"{path} is a directory; give a file")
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


def _prepare(folder: Path, subject: tuple[str, bytes], standard: tuple[str, bytes], seats: list[dict[str, str]],
             author: dict[str, str], shape: tuple[int, bool]) -> None:
    for directory in ("subject", "standard", *(f"seats/{seat['name']}" for seat in seats)):
        (folder / directory).mkdir(parents=True)
    (folder / "subject" / subject[0]).write_bytes(subject[1])
    (folder / "standard" / standard[0]).write_bytes(standard[1])
    (folder / PROGRAM).write_bytes((ASSETS / PROGRAM).read_bytes())
    (folder / "providers.json").write_text(json.dumps(PROVIDERS, indent=2) + "\n", encoding="utf-8")
    inputs = {"doc": f"subject/{subject[0]}", "standard": f"standard/{standard[0]}", "seats": seats,
              "author": author, "rounds": shape[0], "cross": shape[1]}
    (folder / "inputs.json").write_text(json.dumps(inputs, indent=2) + "\n", encoding="utf-8")


def _finish(folder: Path, code: int | None, signals: Signals) -> int:
    """Write the report and print the summary; after a signal (the command's, or the run's own exit status), the
    resume line and exit `128 + signal`."""
    ended = signals.received or (code - 128 if code is not None and code - 128 in ENDING else None)
    run_dir = _run_dir(folder)
    if run_dir is None and ended:
        print(f"interrupted ({signal.Signals(ended).name}) before the run started. Continue with: "
              f"{resume_command(folder)}")
        return 128 + ended
    if run_dir is None:
        sys.stderr.write((folder / "run.log").read_text(encoding="utf-8", errors="replace"))
        print(f"Error: the panel did not start; its output is in {folder / 'run.log'}", file=sys.stderr)
        return 1
    panel = collect(folder, run_dir, signal.Signals(ended).name if ended else None)
    (folder / "report.html").write_text(render_review(panel), encoding="utf-8")
    for line in summary_lines(panel):
        print(printable(line))
    if ended:
        print(f"interrupted ({signal.Signals(ended).name}). Continue with: {resume_command(folder)}")
        return 128 + ended
    if not panel["complete"]:
        print(printable(incomplete_line(panel, folder)))
        return 1
    return 0


CONTROL = {code: f"\\x{code:02x}" for code in (*range(0x20), *range(0x7f, 0xa0))}


def printable(line: str) -> str:
    """`line` with each control character as `\\xNN`: a name the author chose (its revision's) cannot start a
    forged line or rewrite one on the terminal."""
    return line.translate(CONTROL)


def duration(ms: int | None) -> str:
    """`0.4s` and `42.0s` under a minute, `8:32` from a minute on; empty when unknown."""
    if ms is None:
        return ""
    return f"{ms / 1000:.1f}s" if ms < 60000 else f"{ms // 60000}:{ms // 1000 % 60:02d}"


def _cell_line(n: int, cell: dict[str, Any]) -> str:
    verdict = cell["verdict"]
    if verdict is None:
        attempts = f"   after {cell['attempt']} attempt{'s' if cell['attempt'] > 1 else ''}" if cell["attempt"] else ""
        return f"round {n}  {cell['seat']['name']:<8} failed       {cell['error']}{attempts}"
    counts = "  ".join(f"{count} {severity}" for count, severity in zip(severity_counts(verdict),
                                                                         ("blocker", "major", "minor")))
    stance = "accept" if verdict["accept"] else "not accept"
    marked = ("    contradicts its findings" if contradicts(verdict) else "") + (
        "    same vendor as the author" if cell["authored"] else "")
    return f"round {n}  {cell['seat']['name']:<8} {stance:<12} {counts}    {duration(cell['ms'])}{marked}"


def _round_lines(panel: dict[str, Any], rnd: dict[str, Any]) -> list[str]:
    """A round's seats, its disagreement line and, when one follows, the revision that the next round judges."""
    view = disagreement(rnd)
    shared = sum(len(passage["by"]) > 1 for passage in view["passages"])
    missing = sum(map(len, view["missing"].values()))
    whole = sum(map(len, view["whole"].values()))
    lines = [*(_cell_line(rnd["n"], cell) for cell in rnd["cells"]),
             f"         {acceptance(rnd['cells'])}; {len(view['passages'])} passage"
             f"{'' if len(view['passages']) == 1 else 's'}, {shared} raised by more than "
             f"one seat; {whole} about the whole document; {missing} quote{'' if missing == 1 else 's'} not found"]
    later = [after for after in panel["rounds"] if after["n"] == rnd["n"] + 1]
    if later:
        lines.append(f"revise   author   {later[0]['doc']}   ({panel['author']['vendor']}, "
                     f"{panel['author']['model']})")
    return lines


def summary_lines(panel: dict[str, Any]) -> list[str]:
    """The terminal summary of a review (design, "Mock: The Terminal")."""
    seats, subject, standard = panel["seats"], panel["subject"], panel["standard"]
    vendors = len({seat["vendor"] for seat in seats})
    lines = ["panel    " + " · ".join(f"{seat['name']} ({seat['model']}, {seat['effort']})" for seat in seats)
             + f"    {vendors} vendor{'s' if vendors > 1 else ''}",
             *(f"absent   {vendor}: `{CLI[vendor]}` not found on PATH" for vendor in panel["absent"]),
             *([SINGLE_VENDOR] if vendors == 1 else []),
             f"subject  {subject['name']}   {subject['size']:,} bytes   sha256 {subject['sha256'][:12]}"
             + (f"   extracted from {panel['given']}" if panel["extracted"] else ""),
             f"standard {standard['name']}   {standard['size']:,} bytes   sha256 {standard['sha256'][:12]}",
             f"folder   {panel['folder']}"]
    for rnd in panel["rounds"]:
        lines.extend(_round_lines(panel, rnd))
    return lines + _closing_lines(panel)


def _closing_lines(panel: dict[str, Any]) -> list[str]:
    """The summary's lines after the rounds: what was cut short or failed, the revision, positions, usage, report."""
    lines = [*(f"cut      {line}" for line in cut_short(panel)), *(f"failed   {problem}" for problem in problems(panel))]
    if len(panel["rounds"]) > 1:
        lines.append(f"revision {panel['folder'] / panel['rounds'][-1]['doc']}   (the subject you gave was not "
                     "changed)")
    if panel["positions"]:
        count = sum(map(len, panel["positions"].values()))
        lines.append(f"cross    {count} position{'s' if count > 1 else ''} on other seats' findings of the last round")
    lines.append(f"usage    {usage_line(panel['usage'])}")
    lines.append(f"report   {panel['folder'] / 'report.html'}" + ("" if panel["complete"] else "   (marked incomplete)"))
    return lines
