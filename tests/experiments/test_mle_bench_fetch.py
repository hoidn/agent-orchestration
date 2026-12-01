"""fetch.sh, the one command of the MLE-bench line that reads the Kaggle token (family plan M10, Task 10a).

Every run is against a stand-in for the benchmark's python (planted at <home>/lh-cache/mle/venv/bin/python, where
fetch.sh runs `python -I -m mlebench.cli prepare`), a stand-in `df` and a decoy `mlebench` on a closed PATH, with
a fake token this module generates: no Kaggle, no real credential, no network. The stand-in does what the real tool may do with the token:
it reads kaggle.json from KAGGLE_CONFIG_DIR, prints the account name and key on stdout and stderr, writes them to
its working and temporary directories, tries /dev/tty and asks a question on standard input. The tests then
check that the key and the account name are nowhere outside the token directory, and that the pane shows only
fetch.sh's fixed lines.
"""

import json
import os
import secrets
import select
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from tests.agent_session_shims import closed_path

FETCH = Path(__file__).resolve().parents[2] / "experiments" / "mle_bench_tasks" / "fetch.sh"
FLOOR = 20 * 10**9  # the ladder's free-disk floor, 20 GB (family plan M9)
DONE, FAILED, NO_ROOM = "done", "rules not accepted or download failed", "no room"
# The fixed line after every search (what it cannot read).
NOT_SEARCHED = ("  not searched: the inside of compressed archives, and text in encodings other than ASCII and UTF-8"
                " (UTF-16 among them)")

# Slug suffixes pick the stand-in's behaviour: `-fail` fails noisily, `-ask` asks the rules question, `-killed` kills
# itself with SIGKILL, `-hang` starts a child in its process group and sleeps, `-stubborn` does the same ignoring
# SIGTERM; else done.
STAND_IN = r'''
import json, os, pathlib, resource, signal, subprocess, sys, tempfile, time
here = pathlib.Path(__file__).parent
slug, data = sys.argv[sys.argv.index("-c") + 1], sys.argv[sys.argv.index("--data-dir") + 1]
with open(here / "calls", "a") as calls:
    calls.write(slug + "\n")
cred = json.loads((pathlib.Path(os.environ["KAGGLE_CONFIG_DIR"]) / "kaggle.json").read_text())
secret = cred["username"] + ":" + cred["key"]
try:
    with open("/dev/tty", "w") as tty:
        tty.write("tty " + secret + "\n")
    dev_tty = True
except OSError:
    dev_tty = False
report = {"argv": sys.argv[1:], "env": dict(os.environ), "cwd": os.getcwd(), "stdin_tty": os.isatty(0),
          "dev_tty": dev_tty, "core": resource.getrlimit(resource.RLIMIT_CORE)[0]}
print("REPORT " + json.dumps(report), flush=True)
print("stdout " + secret, flush=True)
print("stderr " + secret, file=sys.stderr, flush=True)
pathlib.Path("leak-cwd").write_text(secret)
pathlib.Path(tempfile.gettempdir(), "leak-tmp").write_text(secret)
if slug.endswith("-killed"):
    os.kill(os.getpid(), signal.SIGKILL)
if slug.endswith(("-hang", "-stubborn")):
    if slug.endswith("-stubborn"):
        signal.signal(signal.SIGTERM, signal.SIG_IGN)  # inherited by the child
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)"])
    (here / "pids.part").write_text(f"{os.getpid()} {child.pid}")
    (here / "pids.part").rename(here / "pids")
    time.sleep(300)
if slug.endswith("-fail"):
    raise RuntimeError("download failed for " + secret)
if slug.endswith("-ask"):
    print("You must accept this competition's rules. Open the page now? (y/n): " + secret, flush=True)
    answer = input()
    print("answered " + answer + " " + secret, flush=True)
    sys.exit(1)
private = pathlib.Path(data, slug, "prepared", "private")
private.mkdir(parents=True)
(private / "answers.csv").write_text("id\n1\n")
if slug.endswith("-named"):  # the account name in the prepared data: in a file's content, in another case, and in a name
    public = pathlib.Path(data, slug, "prepared", "public")
    public.mkdir(parents=True)
    (public / "train.csv").write_text("id,owner\n1," + cred["username"].upper() + "\n")
    (public / ("by-" + cred["username"] + ".txt")).write_text("x\n")
if slug.endswith("-unreadable"):
    (private / "answers.csv").chmod(0)
'''

# Stand-ins for grep and find, first on PATH: each records its arguments and environment, then runs the real one.
RECORDER = r'''
import json, os, pathlib, sys
with open(pathlib.Path(__file__).parent / "children.jsonl", "a") as out:
    out.write(json.dumps({"argv": sys.argv, "env": dict(os.environ)}) + "\n")
os.execv("/usr/bin/" + pathlib.Path(sys.argv[0]).name, sys.argv)
'''

# A stand-in for rm that does what a race would: the log is removed, and a readable file is put back in its place.
RACING_RM = r'''
import os, sys
path = sys.argv[-1]
if not os.path.basename(path).startswith("fetch-"):
    if os.path.lexists(path):
        os.unlink(path)
    sys.exit(0)
if os.path.lexists(path):
    os.unlink(path)
with open(path, "w"):
    pass
os.chmod(path, 0o644)
'''

STAND_IN_DF = r'''
import sys
print("Avail")
for _ in [a for a in sys.argv[1:] if not a.startswith("-")]:
    print(%r)
'''

DECOY = r'''
import pathlib
(pathlib.Path(__file__).parent / "decoy-called").write_text("")
'''


class Box:
    """One fake machine under tmp_path: a home with the token directory, a bin directory of stand-ins."""

    def __init__(self, root: Path, free: int | str = 10 * FLOOR):
        self.root, self.home, self.bin = root, root / "home", root / "bin"
        self.python = self.home / "lh-cache" / "mle" / "venv" / "bin" / "python"
        self.token_dir = self.home / ".local" / "state" / "mle-secret"
        self.work, self.tmp = root / "work", root / "tmp"
        for d in (self.bin, self.work, self.tmp, self.python.parent):
            d.mkdir(parents=True)
        self.token_dir.mkdir(parents=True, mode=0o700)
        self.token_dir.chmod(0o700)
        self.username, self.key = f"user{secrets.token_hex(6)}", secrets.token_hex(16)
        token = self.token_dir / "kaggle.json"
        token.write_text(json.dumps({"username": self.username, "key": self.key}))
        token.chmod(0o600)
        self._tool(self.python, STAND_IN)
        self._tool(self.bin / "df", STAND_IN_DF % str(free))
        self._tool(self.bin / "mlebench", DECOY)

    @staticmethod
    def _tool(path: Path, body: str) -> None:
        path.write_text(f"#!{sys.executable}\n" + body)
        path.chmod(0o700)

    def env(self, **extra) -> dict:
        env = {"HOME": str(self.home), "PATH": closed_path(self.bin), "TMPDIR": str(self.tmp),
               "KAGGLE_CONFIG_DIR": str(self.token_dir)}
        return {k: v for k, v in {**env, **extra}.items() if v is not None}

    def run(self, *slugs: str, stdin: str = "", prefix: tuple = (), **extra) -> subprocess.CompletedProcess:
        return subprocess.run([*prefix, str(FETCH), *slugs], cwd=self.work, env=self.env(**extra), input=stdin,
                              capture_output=True, text=True, timeout=60)

    def calls(self) -> list[str]:
        path = self.python.parent / "calls"
        return path.read_text().split() if path.exists() else []

    def reports(self) -> list[dict]:
        lines = [l for p in sorted(self.token_dir.rglob("*")) if p.is_file() and p.name != "kaggle.json"
                 for l in p.read_text(errors="replace").splitlines() if l.startswith("REPORT ")]
        return [json.loads(l[len("REPORT "):]) for l in lines]

    def leaks_outside_token_dir(self, *texts: str) -> list[str]:
        """Every file under the box but outside the token directory, and each given text, that holds the key or
        the account name."""
        needles = (self.key.encode(), self.username.encode())
        hits = [f"text {i}" for i, t in enumerate(texts) if any(n in t.encode() for n in needles)]
        for path in self.root.rglob("*"):
            if path.is_file() and not path.is_symlink() and self.token_dir not in path.parents:
                if any(n in path.read_bytes() for n in needles):
                    hits.append(str(path))
        return hits


@pytest.fixture
def box(tmp_path):
    return Box(tmp_path)


# --- refusals: exit 2, the tool never runs ---------------------------------------------------------------------

@pytest.mark.parametrize("value", [None, ""])
def test_refuses_without_the_directory_variable(box, value):
    done = box.run("leaf-classification", KAGGLE_CONFIG_DIR=value)
    assert (done.returncode, done.stdout, box.calls()) == (2, "", [])


@pytest.mark.parametrize("dir_mode, file_mode", [(0o750, 0o600), (0o755, 0o600), (0o701, 0o600),
                                                 (0o700, 0o640), (0o700, 0o644), (0o700, 0o400), (0o700, 0o700)])
def test_refuses_a_token_directory_or_file_of_another_mode(box, dir_mode, file_mode):
    (box.token_dir / "kaggle.json").chmod(file_mode)
    box.token_dir.chmod(dir_mode)
    done = box.run("leaf-classification")
    assert (done.returncode, done.stdout, box.calls()) == (2, "", [])


def test_refuses_a_token_directory_without_the_token_file(box):
    (box.token_dir / "kaggle.json").unlink()
    done = box.run("leaf-classification")
    assert (done.returncode, box.calls()) == (2, [])


def test_refuses_a_token_file_that_is_a_link(box):
    real = box.root / "elsewhere.json"
    (box.token_dir / "kaggle.json").rename(real)
    (box.token_dir / "kaggle.json").symlink_to(real)
    done = box.run("leaf-classification")
    assert (done.returncode, box.calls()) == (2, [])


def test_refuses_a_token_directory_that_is_a_link(box):
    link = box.root / "link-dir"
    link.symlink_to(box.token_dir)
    done = box.run("leaf-classification", KAGGLE_CONFIG_DIR=str(link))
    assert (done.returncode, box.calls()) == (2, [])


def test_refuses_a_relative_token_directory(box):
    rel = os.path.relpath(box.token_dir, box.work)
    done = box.run("leaf-classification", KAGGLE_CONFIG_DIR=rel)
    assert (done.returncode, box.calls()) == (2, [])


def test_refuses_a_token_directory_inside_a_git_repository(box):
    subprocess.run(["git", "init", "-q", str(box.home)], check=True, env={"PATH": "/usr/bin:/bin", "HOME": str(box.root)})
    done = box.run("leaf-classification")
    assert (done.returncode, box.calls()) == (2, [])


@pytest.mark.parametrize("name", ["../leaf", "-a", "--all", "Leaf", "leaf classification", "leaf/x", ""])
def test_refuses_a_name_that_is_not_a_competition_slug(box, name):
    done = box.run("leaf-classification", name)
    assert (done.returncode, done.stdout, box.calls()) == (2, "", [])


def test_refuses_when_no_competition_is_named(box):
    done = box.run()
    assert (done.returncode, box.calls()) == (2, [])


@pytest.mark.parametrize("suffix", ["/", "//", "/.", "/./"])
def test_refuses_a_linked_token_directory_given_with_a_trailing_slash_or_dot(box, suffix):
    link = box.root / "link-dir"
    link.symlink_to(box.token_dir)
    done = box.run("leaf-classification", KAGGLE_CONFIG_DIR=str(link) + suffix)
    assert (done.returncode, box.calls()) == (2, [])


def test_refuses_without_the_benchmark_s_python(box):
    box.python.unlink()
    done = box.run("leaf-classification")
    assert (done.returncode, done.stdout) == (2, "")


def test_refuses_a_temporary_directory_in_the_token_directory_that_is_a_link(box):
    (box.root / "elsewhere-tmp").mkdir()
    (box.token_dir / "tmp").symlink_to(box.root / "elsewhere-tmp")
    done = box.run("leaf-classification")
    assert (done.returncode, box.calls()) == (2, [])


# --- what the pane shows ---------------------------------------------------------------------------------------

def test_prints_one_fixed_line_per_competition_when_the_tool_fails_noisily_or_asks(box):
    done = box.run("leaf-classification", "birds-fail", "patent-ask")
    want = (1, [f"leaf-classification: {DONE}", NOT_SEARCHED, f"birds-fail: {FAILED}", f"patent-ask: {FAILED}"], "")
    assert (done.returncode, done.stdout.splitlines(), done.stderr) == want


def test_exits_zero_when_every_competition_is_done(box):
    done = box.run("leaf-classification", "mlsp-2013-birds")
    assert done.returncode == 0


def test_the_tool_prepares_into_the_line_s_cache(box):
    box.run("leaf-classification")
    assert (box.home / "mle-cache" / "prepared" / "leaf-classification" / "prepared" / "private").is_dir()


def test_says_no_room_and_does_not_start_the_tool_under_the_disk_floor(tmp_path):
    box = Box(tmp_path, free=FLOOR - 1)
    done = box.run("leaf-classification")
    assert (done.returncode, done.stdout.splitlines(), box.calls()) == (1, [f"leaf-classification: {NO_ROOM}"], [])


def test_an_unreadable_disk_reading_counts_as_no_room(tmp_path):
    box = Box(tmp_path, free="unknown")
    done = box.run("leaf-classification")
    assert (done.stdout.splitlines(), done.stderr, box.calls()) == ([f"leaf-classification: {NO_ROOM}"], "", [])


def test_runs_the_benchmark_s_python_and_never_a_mlebench_found_on_path(box):
    done = box.run("leaf-classification")
    assert (done.stdout.splitlines(), (box.bin / "decoy-called").exists()) == (
        [f"leaf-classification: {DONE}", NOT_SEARCHED], False)


# --- where the key and the account name can go -----------------------------------------------------------------

def test_the_key_and_account_name_appear_nowhere_outside_the_token_directory(box):
    done = box.run("leaf-classification", "birds-fail", "patent-ask")
    assert box.leaks_outside_token_dir(done.stdout, done.stderr) == []


def test_the_tool_s_raw_output_is_kept_in_a_private_file_inside_the_token_directory(box):
    box.run("birds-fail")
    secret = f"{box.username}:{box.key}"
    holders = [p for p in box.token_dir.rglob("*") if p.is_file()
               and {f"stdout {secret}", f"stderr {secret}"} <= set(p.read_text(errors="replace").splitlines())]
    assert [oct(p.stat().st_mode & 0o777) for p in holders] == [oct(0o600)]


def test_every_file_the_tool_leaves_in_the_token_directory_is_private(box):
    box.run("birds-fail")
    assert {oct(p.stat().st_mode & 0o777) for p in box.token_dir.rglob("*") if p.is_file()} == {oct(0o600)}


def test_the_tool_reads_nothing_of_fetch_s_own_input(box):
    box.run("patent-ask", stdin="y\n")
    answered = [p for p in box.token_dir.rglob("*") if p.is_file() and "answered" in p.read_text(errors="replace")]
    assert answered == []


def test_the_tool_runs_in_the_token_directory_with_its_temporary_files_there(box):
    box.run("leaf-classification")
    (report,) = box.reports()
    tmp = Path(report["env"]["TMPDIR"])
    assert (report["cwd"], box.token_dir in tmp.parents or tmp == box.token_dir) == (str(box.token_dir), True)


def test_the_tool_is_given_the_directory_path_and_never_the_key_in_its_environment(box):
    box.run("leaf-classification", KAGGLE_KEY="inherited", KAGGLE_USERNAME="inherited")
    (report,) = box.reports()
    env = report["env"]
    leaked = [k for k, v in env.items() if box.key in v or box.username in v]
    assert (env["KAGGLE_CONFIG_DIR"], "KAGGLE_KEY" in env, "KAGGLE_USERNAME" in env, leaked) == (
        str(box.token_dir), False, False, [])


def test_no_other_kaggle_variable_reaches_the_tool(box):
    box.run("leaf-classification", KAGGLE_PROXY="http://proxy.invalid:1", KAGGLE_SSL_CA_CERT="/x", KAGGLE_ANY="y")
    (report,) = box.reports()
    assert sorted(k for k in report["env"] if k.startswith("KAGGLE_")) == ["KAGGLE_CONFIG_DIR"]


def test_a_link_in_place_of_the_log_receives_nothing(box):
    outside = box.root / "outside.log"
    outside.write_text("")
    (box.token_dir / "fetch-birds-fail.log").symlink_to(outside)
    box.run("birds-fail")
    assert outside.read_text() == ""


def test_an_open_log_left_from_before_is_replaced_by_a_private_one(box):
    log = box.token_dir / "fetch-birds-fail.log"
    log.write_text("")
    log.chmod(0o644)
    box.run("birds-fail")
    assert oct(log.stat().st_mode & 0o777) == oct(0o600)


def test_the_tool_s_arguments_are_the_slug_and_the_data_directory_only(box):
    box.run("leaf-classification")
    (report,) = box.reports()
    data = str(box.home / "mle-cache" / "prepared")
    assert report["argv"] == ["-I", "-m", "mlebench.cli", "prepare", "-c", "leaf-classification", "--data-dir", data]


def test_the_tool_cannot_write_a_core_dump_even_when_fetch_may(box):
    box.run("leaf-classification", prefix=("/usr/bin/prlimit", "--core=unlimited"))
    assert [r["core"] for r in box.reports()] == [0]


def _alive(pid: int) -> bool:
    """A process that exists and is not a zombie (an orphan may wait to be reaped by a subreaper)."""
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except FileNotFoundError:
        return False


def _stop_while_running(box: Box, slug: str) -> list[int]:
    """Start fetch.sh on a slug whose stand-in starts a child and sleeps, send fetch SIGTERM, and return the pids of
    the stand-in and its child still alive a minute later (killed afterwards, so no test leaves them behind)."""
    proc = subprocess.Popen([str(FETCH), slug], cwd=box.work, env=box.env(), stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    pids_file, deadline = box.python.parent / "pids", time.monotonic() + 120
    while not pids_file.exists() and time.monotonic() < deadline:
        time.sleep(0.1)
    pids = [int(p) for p in pids_file.read_text().split()]
    proc.send_signal(signal.SIGTERM)
    proc.wait(timeout=120)
    deadline = time.monotonic() + 60
    while any(map(_alive, pids)) and time.monotonic() < deadline:
        time.sleep(0.2)
    alive = [p for p in pids if _alive(p)]
    for pid in alive:
        os.kill(pid, signal.SIGKILL)
    return alive


def test_stopping_fetch_stops_the_tool_and_the_children_in_its_process_group(box):
    assert _stop_while_running(box, "leaf-hang") == []


def test_stopping_fetch_stops_a_tool_that_ignores_the_terminate_signal(box):
    assert _stop_while_running(box, "leaf-stubborn") == []


def test_a_tool_killed_by_a_signal_shows_only_the_fixed_line(box):
    done = box.run("leaf-killed")
    assert (done.stdout.splitlines(), done.stderr) == ([f"leaf-killed: {FAILED}"], "")


def _run_on_a_terminal(box: Box, *slugs: str) -> tuple[int, bytes]:
    """fetch.sh with a pseudo-terminal as its controlling terminal (`setsid --ctty`) and its standard streams, as
    in a pane. Returns the exit code and everything the terminal showed."""
    master, slave = os.openpty()
    proc = subprocess.Popen(["/usr/bin/setsid", "--ctty", str(FETCH), *slugs], cwd=box.work, env=box.env(),
                            stdin=slave, stdout=slave, stderr=slave)
    os.close(slave)
    shown, deadline = b"", time.monotonic() + 60
    while time.monotonic() < deadline:
        if select.select([master], [], [], 1)[0]:
            try:
                chunk = os.read(master, 4096)
            except OSError:  # EIO: every holder of the terminal has closed it
                break
            if not chunk:
                break
            shown += chunk
    else:
        proc.kill()
    os.close(master)
    return proc.wait(timeout=10), shown


def test_on_a_terminal_the_pane_shows_only_the_fixed_lines(box):
    code, shown = _run_on_a_terminal(box, "leaf-classification", "birds-fail", "patent-ask")
    want = [f"leaf-classification: {DONE}", NOT_SEARCHED, f"birds-fail: {FAILED}", f"patent-ask: {FAILED}"]
    assert (code, shown.decode().splitlines()) == (1, want)


def test_on_a_terminal_the_tool_can_neither_read_nor_open_it(box):
    _run_on_a_terminal(box, "patent-ask")
    assert [(r["stdin_tty"], r["dev_tty"]) for r in box.reports()] == [(False, False)]


# --- the account-name search (family plan M10, ruling R-j) -----------------------------------------------------

FOUND = "account name found in {} files"
REDACTED = "[account name]"


def _shows_the_name(box: Box, *texts: str) -> bool:
    return any(box.username.lower() in t.lower() for t in texts)


def test_a_competition_whose_prepared_data_holds_the_account_name_is_dropped_with_a_count_and_its_paths(box):
    done = box.run("leaf-named")
    lines = done.stdout.splitlines()
    want = [f"leaf-named: {FOUND.format(2)}", f"  prepared/public/{REDACTED}", "  prepared/public/train.csv"]
    assert (done.returncode, lines[0], sorted(lines[1:3]), lines[3:]) == (1, want[0], sorted(want[1:]), [NOT_SEARCHED])


def test_a_competition_with_the_name_is_not_reported_done(box):
    done = box.run("leaf-named", "mlsp-2013-birds")
    assert [l for l in done.stdout.splitlines() if l.endswith(DONE)] == [f"mlsp-2013-birds: {DONE}"]


def test_the_account_name_found_in_the_data_is_shown_on_no_line_and_written_to_no_file_outside_the_token_dir(box):
    done = box.run("leaf-named")
    planted = box.home / "mle-cache" / "prepared" / "leaf-named" / "prepared" / "public"
    written = [p for p in box.leaks_outside_token_dir() if planted not in Path(p).parents]
    assert (done.returncode, _shows_the_name(box, done.stdout, done.stderr), written) == (1, False, [])


def test_on_a_terminal_the_name_found_in_the_data_is_not_shown(box):
    code, shown = _run_on_a_terminal(box, "leaf-named")
    assert (code, FOUND.format(2) in shown.decode(), _shows_the_name(box, shown.decode())) == (1, True, False)


def test_the_search_gives_the_name_to_no_child_s_arguments_or_environment(box):
    for tool in ("grep", "find"):
        box._tool(box.bin / tool, RECORDER)
    box.run("leaf-named")
    children = [json.loads(l) for l in (box.bin / "children.jsonl").read_text().splitlines()]
    seen = [c for c in children if _shows_the_name(box, json.dumps(c))]
    assert (sorted({Path(c["argv"][0]).name for c in children}), seen) == (["find", "grep"], [])


def test_an_unreadable_file_in_the_prepared_data_fails_the_search_and_drops_the_competition(box):
    done = box.run("leaf-unreadable")
    assert (done.returncode, done.stdout.splitlines(), done.stderr) == (
        1, ["leaf-unreadable: account name search failed", NOT_SEARCHED], "")


def _contexts(box: Box) -> tuple[Path, Path]:
    clean, named = box.root / "contexts" / "agent-context", box.root / "contexts" / "verifier-context"
    (clean / "data").mkdir(parents=True)
    (clean / "data" / "train.csv").write_text("id,y\n1,2\n")
    (named / "data").mkdir(parents=True)
    (named / "data" / "notes.txt").write_text("by " + box.username.title() + "\n")
    return clean, named


def test_search_reports_each_build_context_with_a_count_and_its_paths(box):
    clean, named = _contexts(box)
    done = box.run("--search", str(clean), str(named))
    want = [f"{clean}: no account name", NOT_SEARCHED, f"{named}: {FOUND.format(1)}", "  data/notes.txt", NOT_SEARCHED]
    assert (done.returncode, done.stdout.splitlines(), done.stderr) == (1, want, "")


def test_search_exits_zero_when_no_context_holds_the_name(box):
    clean, _ = _contexts(box)
    done = box.run("--search", str(clean))
    assert done.returncode == 0


def test_search_starts_no_download(box):
    clean, named = _contexts(box)
    done = box.run("--search", str(clean), str(named))
    assert (done.returncode, box.calls()) == (1, [])


def test_search_replaces_each_path_component_that_holds_the_name_whole(box):
    ctx = box.root / "ctx"
    (ctx / f"sub-{box.username}-x").mkdir(parents=True)
    (ctx / f"sub-{box.username}-x" / "train.csv").write_text("id\n1\n")
    (ctx / "data").mkdir()
    (ctx / "data" / f"by-{box.username.upper()}.txt").write_text("x\n")
    done = box.run("--search", str(ctx))
    lines = done.stdout.splitlines()
    assert (lines[0], sorted(lines[1:4]), lines[4:]) == (f"{ctx}: {FOUND.format(3)}",
        sorted([f"  data/{REDACTED}", f"  {REDACTED}", f"  {REDACTED}/train.csv"]), [NOT_SEARCHED])


@pytest.mark.parametrize("given", ["relative-ctx", "/nonexistent-ctx-dir", ""])
def test_search_refuses_what_is_not_an_absolute_directory(box, given):
    done = box.run("--search", given)
    assert (done.returncode, done.stdout) == (2, "")


def test_search_refuses_when_no_directory_is_named(box):
    done = box.run("--search")
    assert (done.returncode, done.stdout) == (2, "")


@pytest.mark.parametrize("content", ['{"key": "abc"}', '{"username": "", "key": "abc"}',
                                     '{"username": "a b", "key": "abc"}', "not json"])
def test_refuses_a_token_file_without_an_account_name_of_the_expected_form(box, content):
    (box.token_dir / "kaggle.json").write_text(content)
    done = box.run("leaf-classification")
    assert (done.returncode, done.stdout, box.calls()) == (2, "", [])


# --- Task 10a's three deferred guards, added with the search ---------------------------------------------------

def test_refuses_before_anything_starts_when_a_directory_stands_at_a_log_path(box):
    (box.token_dir / "fetch-birds-fail.log").mkdir()
    done = box.run("leaf-classification", "birds-fail")
    assert (done.returncode, done.stdout, box.calls()) == (2, "", [])


def test_refuses_a_token_file_with_another_hard_link(box):
    os.link(box.token_dir / "kaggle.json", box.root / "second-name.json")
    done = box.run("leaf-classification")
    assert (done.returncode, box.calls()) == (2, [])


def test_a_log_put_back_after_its_removal_is_not_written_and_the_tool_is_not_started(box):
    box._tool(box.bin / "rm", RACING_RM)
    done = box.run("birds-fail")
    log = box.token_dir / "fetch-birds-fail.log"
    assert (done.stdout.splitlines(), done.stderr, box.calls(), log.read_text()) == (
        [f"birds-fail: {FAILED}"], "", [], "")


# --- the review's findings (2026-11-30) ---------------------------------------------------------------------------

TRACE_WAYS = [((), {"SHELLOPTS": "xtrace"}), (("/bin/bash",), {"SHELLOPTS": "xtrace"}), (("/bin/bash", "-x"), {}),
              ((), {"BASH_ENV": "set -x"}), (("/bin/bash",), {"BASH_ENV": "set -x"})]


@pytest.mark.parametrize("prefix, extra", TRACE_WAYS, ids=["shellopts", "bash-shellopts", "bash-x", "bash_env",
                                                           "bash-bash_env"])
def test_a_trace_the_caller_turns_on_shows_neither_the_key_nor_the_name(box, prefix, extra):
    if "BASH_ENV" in extra:
        rc = box.root / "trace-rc"
        rc.write_text(extra["BASH_ENV"] + "\n")
        extra = {"BASH_ENV": str(rc)}
    done = box.run("leaf-named", prefix=prefix, **extra)
    shown = done.stdout + done.stderr
    assert (FOUND.format(2) in shown, box.key in shown, _shows_the_name(box, shown)) == (True, False, False)


def test_a_utf8_locale_does_not_let_another_spelling_of_the_name_through_to_the_pane(box):
    box.username = "ki" + box.username
    (box.token_dir / "kaggle.json").write_text(json.dumps({"username": box.username, "key": box.key}))
    other = "Kİ" + box.username[2:]  # KELVIN SIGN, I WITH DOT ABOVE: a UTF-8 locale folds them to "ki"
    ctx = box.root / "ctx"
    ctx.mkdir()
    (ctx / f"by-{other}.txt").write_text("x\n")
    done = box.run("--search", str(ctx), LC_ALL="C.UTF-8")
    assert other not in done.stdout + done.stderr


@pytest.mark.parametrize("suffix", ["", "/", "//"])
def test_search_refuses_a_directory_that_is_a_link(box, suffix):
    real = box.root / "real-ctx"
    real.mkdir()
    (real / f"by-{box.username}.txt").write_text("x\n")
    (box.root / "link-ctx").symlink_to(real)
    done = box.run("--search", str(box.root / "link-ctx") + suffix)
    assert (done.returncode, done.stdout) == (2, "")


def test_refuses_a_token_file_with_two_account_names(box):
    (box.token_dir / "kaggle.json").write_text(
        '{"username": "decoy", "username": "' + box.username + '", "key": "' + box.key + '"}')
    done = box.run("leaf-classification")
    assert (done.returncode, done.stdout, box.calls()) == (2, "", [])


def test_every_search_ends_with_the_line_of_what_it_cannot_read(box):
    clean, _ = _contexts(box)
    lines = box.run("leaf-classification", "leaf-named", "leaf-unreadable").stdout.splitlines()
    lines += box.run("--search", str(clean)).stdout.splitlines()
    assert lines.count(NOT_SEARCHED) == 4


def _mark(box: Box, slug: str) -> Path:
    return box.home / "mle-cache" / "prepared" / f".clean-{slug}"


def test_a_clean_search_leaves_an_empty_mark_beside_the_competition_s_directory(box):
    box.run("leaf-classification")
    mark = _mark(box, "leaf-classification")
    assert (mark.is_file(), mark.read_bytes()) == (True, b"")


@pytest.mark.parametrize("slug", ["leaf-named", "leaf-unreadable", "leaf-killed", "birds-fail"])
def test_a_matching_failed_or_killed_run_leaves_no_mark_and_removes_an_old_one(box, slug):
    mark = _mark(box, slug)
    mark.parent.mkdir(parents=True)
    mark.write_text("")
    box.run(slug)
    assert not mark.exists()


def test_a_run_stopped_while_the_tool_runs_leaves_no_mark(box):
    mark = _mark(box, "leaf-hang")
    mark.parent.mkdir(parents=True)
    mark.write_text("")
    _stop_while_running(box, "leaf-hang")
    assert not mark.exists()


# --- the re-check's findings (2026-11-30) -------------------------------------------------------------------------

def test_refuses_a_token_file_with_an_escaped_second_username_and_does_not_echo_it(box):
    (box.token_dir / "kaggle.json").write_text(
        '{"username": "decoy", "key": "' + box.key + '", "user\\u006eame": "' + box.username + '"}')
    done = box.run("leaf-classification")
    assert (done.returncode, box.calls(), _shows_the_name(box, done.stdout, done.stderr)) == (2, [], False)


def _search_mark(ctx: Path) -> Path:
    return ctx.parent / (ctx.name + ".clean")


def test_search_leaves_an_empty_mark_beside_each_directory_it_found_clean(box):
    clean, _ = _contexts(box)
    box.run("--search", str(clean) + "/")
    mark = _search_mark(clean)
    assert (mark.is_file(), mark.read_bytes()) == (True, b"")


@pytest.mark.parametrize("which", ["named", "unreadable"])
def test_search_leaves_no_mark_and_removes_an_old_one_where_it_finds_the_name_or_cannot_read(box, which):
    _, ctx = _contexts(box)
    if which == "unreadable":
        (ctx / "data" / "notes.txt").write_text("x\n")
        (ctx / "data" / "notes.txt").chmod(0)
    _search_mark(ctx).write_text("")
    box.run("--search", str(ctx))
    assert not _search_mark(ctx).exists()


SLOW_GREP = r'''
import os, pathlib, sys, time
(pathlib.Path(__file__).parent / "grep-started").write_text("")
time.sleep(30)
os.execv("/usr/bin/grep", ["grep"] + sys.argv[1:])
'''


@pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGKILL])
def test_search_killed_while_it_reads_leaves_no_mark(box, sig):
    clean, _ = _contexts(box)
    _search_mark(clean).write_text("")
    box._tool(box.bin / "grep", SLOW_GREP)
    proc = subprocess.Popen([str(FETCH), "--search", str(clean)], cwd=box.work, env=box.env(),
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            start_new_session=True)
    try:
        deadline = time.monotonic() + 60
        while not (box.bin / "grep-started").exists() and time.monotonic() < deadline:
            time.sleep(0.1)
        proc.send_signal(sig)
        proc.wait(timeout=60)
        assert not _search_mark(clean).exists()
    finally:
        try:
            os.killpg(proc.pid, signal.SIGKILL)  # the stand-in grep, still asleep in fetch's process group
        except ProcessLookupError:
            pass
