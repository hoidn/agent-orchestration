"""Suite-wide options. `--sample PERCENT` runs a random share of the collected tests.

The seed changes after every passing run. A run that fails or is interrupted keeps
its seed, so the next `--sample` run repeats the same tests until they pass.

Provider guard: for the whole session the test process's own PATH starts with a directory of blocking
`claude`, `codex`, `omp`, `pi` and `agy` stubs (`<basetemp>/provider-guard/bin`). A stub logs its name, argv, the
current test (`PYTEST_CURRENT_TEST`, when the environment kept it) and its parent's command line to
`<basetemp>/provider-guard/calls.log` and exits 97, and the controller fails the run when that log is not
empty. Tests that install their own stand-ins put them before the stubs, and tests that need "no provider on
PATH" use `tests.agent_session_shims.closed_path`, which never includes the stubs. Opt-in live smoke tests
need `ORC_TEST_ALLOW_REAL_PROVIDERS=1`, which turns the guard off.
"""

import os
from pathlib import Path
import re

import pytest

from tests.sampling import choose_seed, keep, record_outcome

GUARDED_CLIS = ("claude", "codex", "omp", "pi", "agy")
GUARD_LOG_ENV = "ORC_TEST_PROVIDER_GUARD_LOG"
GUARD_STUB = """#!/bin/sh
printf '%s argv=[%s] test=[%s] parent=[%s]\\n' "$(basename "$0")" "$*" "${{PYTEST_CURRENT_TEST:-unknown}}" \\
  "$(tr '\\0' ' ' < /proc/$PPID/cmdline 2>/dev/null)" >> "${{ORC_TEST_PROVIDER_GUARD_LOG:-{log}}}"
echo "test provider guard: $(basename "$0") is blocked; install a stand-in or use closed_path()" >&2
exit 97
"""

# Modules whose in-process memo folds must stay equal to their bytes (tests/memo_fold_guard.py).
_FOLD_GUARDED = re.compile(r"test_(workflow_evaluated_|workflow_host_input|workflow_python_|workflow_run_ref_"
                           r"|dashboard_|cli_dashboard_command|cli_report_command)")
# Modules whose replay-free start views are recomputed with the replay.
_START_VIEW_GUARDED = re.compile(r"kill|resume|recovery|invalidate|parallel")


def pytest_addoption(parser):
    group = parser.getgroup("sampling")
    group.addoption("--sample", type=float, default=None, metavar="PERCENT",
                    help="run a random PERCENT of the collected tests; the seed is kept "
                         "until a run passes, then redrawn")
    group.addoption("--sample-seed", type=int, default=None, metavar="SEED",
                    help="use this seed for --sample instead of the kept or a new one")


def _is_controller(config) -> bool:
    return not hasattr(config, "workerinput")


def _install_provider_guard(config) -> None:
    guard = config._tmp_path_factory.getbasetemp() / "provider-guard"
    (guard / "bin").mkdir(parents=True)
    log = guard / "calls.log"
    for cli in GUARDED_CLIS:
        (guard / "bin" / cli).write_text(GUARD_STUB.format(log=log), encoding="utf-8")
        (guard / "bin" / cli).chmod(0o755)
    os.environ["PATH"] = os.pathsep.join([str(guard / "bin"), os.environ.get("PATH", "")])
    os.environ[GUARD_LOG_ENV] = str(log)


def _guard_hits() -> list[str]:
    log = Path(os.environ.get(GUARD_LOG_ENV, "/nonexistent"))
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


@pytest.hookimpl(trylast=True)       # after the tmpdir plugin has set up the basetemp factory
def pytest_configure(config):
    # xdist workers are started later by the controller and inherit its PATH and log variable.
    if _is_controller(config) and os.environ.get("ORC_TEST_ALLOW_REAL_PROVIDERS") != "1":
        _install_provider_guard(config)
    config.sample_seed_reused = False
    if config.getoption("sample") is None:
        return
    if not _is_controller(config):
        config.option.sample_seed = config.workerinput["orc_sample_seed"]
        config.sample_seed_reused = config.workerinput["orc_sample_seed_reused"]
        return
    if config.getoption("sample_seed") is None:
        seed, reused = choose_seed(config.rootpath, config.getoption("sample"))
        config.option.sample_seed, config.sample_seed_reused = seed, reused


@pytest.hookimpl(optionalhook=True)
def pytest_configure_node(node):
    """Send the controller's resolved seed to each xdist worker before it collects items."""
    config = node.config
    if config.getoption("sample") is None:
        return
    node.workerinput["orc_sample_seed"] = config.getoption("sample_seed")
    node.workerinput["orc_sample_seed_reused"] = config.sample_seed_reused


def pytest_collection_modifyitems(config, items):
    percent = config.getoption("sample")
    if percent is None:
        return
    seed = config.getoption("sample_seed")
    dropped = [item for item in items if not keep(item.nodeid, percent, seed)]
    items[:] = [item for item in items if keep(item.nodeid, percent, seed)]
    config.hook.pytest_deselected(items=dropped)


def _make_removable(root: Path) -> None:
    """Give the owner rwx on every directory under `root`, so pytest can delete the tree later. Its own cleanup
    makes only the entry it failed to delete writable, never a read-only parent, so a folder inside a sealed one (a
    provider environment snapshot's `rootfs`) stayed forever as `pytest-of-<user>/garbage-*`."""
    for dirpath, dirnames, _ in os.walk(root):
        for name in dirnames:               # before os.walk lists them
            path = os.path.join(dirpath, name)
            try:
                if not os.path.islink(path):
                    os.chmod(path, os.stat(path).st_mode | 0o700)
            except FileNotFoundError:       # removed meanwhile by a test's leftover child process
                pass


def pytest_sessionfinish(session, exitstatus):
    config = session.config
    # Each process fixes its own basetemp (an xdist worker's `popen-gw<N>`); the controller only when tests ran in it.
    if not _is_controller(config) or not getattr(config.option, "numprocesses", None):
        _make_removable(config._tmp_path_factory.getbasetemp())
    if _is_controller(config) and _guard_hits():
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
        exitstatus = session.exitstatus
    if config.getoption("sample") is not None and _is_controller(config):
        record_outcome(config.rootpath, config.getoption("sample"),
                       config.getoption("sample_seed"), passed=exitstatus == 0)


def pytest_terminal_summary(terminalreporter, exitstatus, config):
    hits = _guard_hits() if _is_controller(config) else []
    if hits:
        terminalreporter.section("provider guard: a test process launched a real provider CLI name", red=True)
        for line in hits:
            terminalreporter.write_line(line)
    if config.getoption("sample") is None:
        return
    seed = config.getoption("sample_seed")
    origin = "kept from the last run, which did not pass" if config.sample_seed_reused else "new"
    after = ("the next --sample run draws a new seed" if exitstatus == 0
             else "the next --sample run repeats these tests")
    terminalreporter.write_line(
        f"sample: {config.getoption('sample'):g}% of the collected tests, seed {seed} ({origin}); {after}")


@pytest.fixture(autouse=True)
def _evaluated_fast_path_guards(request, monkeypatch):
    """Check the evaluated runtime's shared-state fast paths in the modules that exercise them."""
    module = request.node.path.name
    if not _FOLD_GUARDED.match(module):
        yield
        return
    from tests.memo_fold_guard import FoldGuard, install_start_view_guard

    guard = FoldGuard(monkeypatch)
    if _START_VIEW_GUARDED.search(module):
        install_start_view_guard(monkeypatch)
    yield
    guard.check(request.node.nodeid)
