"""Retry inside a run (design run_retry, RT1 to RT16): the stand-in kit through the public command line."""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from tests.agent_session_shims import closed_path
from tests.stand_in_kit import REPO, RUN, build_kit, kill_call_processes, resume_lines, start_cli


def _run(kit, *flags: str, timeout: float = 120) -> subprocess.CompletedProcess:
    process = start_cli(kit, *RUN, "--no-chat", *flags)
    stdout, stderr = process.communicate(timeout=timeout)
    return subprocess.CompletedProcess(process.args, process.returncode, stdout, stderr)


def _resume(kit, *flags: str) -> subprocess.CompletedProcess:
    process = start_cli(kit, "resume", _run_root(kit).name, "--no-chat", *flags)
    stdout, stderr = process.communicate(timeout=120)
    return subprocess.CompletedProcess(process.args, process.returncode, stdout, stderr)


def _run_root(kit) -> Path:
    (root,) = (kit.ws / ".orchestrate" / "runs").iterdir()
    return root


def _memo(run_root: Path) -> list[dict]:
    path = run_root / "memo.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.endswith("}")]


def _serial(run_root: Path) -> list[tuple]:
    """The serial call's rows and the terminal rows, in journal order: (record, attempt or outcome)."""
    return [(row["record"], row.get("attempt", row.get("outcome"))) for row in _memo(run_root)
            if row["record"] == "terminal" or (row.get("identity") and "par-map" not in row["identity"]
                                               and row["record"] in {"started", "failed", "committed"})]


def _wait_for(predicate, process: subprocess.Popen, timeout: float = 60) -> None:
    deadline = time.monotonic() + timeout
    while not predicate():
        if process.poll() is not None:
            raise AssertionError(f"the run exited {process.returncode}: {process.communicate()[1]}")
        if time.monotonic() > deadline:
            raise AssertionError("the condition did not hold in time")
        time.sleep(0.05)


def _serial_failed(kit, attempt: int = 1):
    runs = kit.ws / ".orchestrate" / "runs"
    return lambda: runs.exists() and any(row[0] == "failed" and row[1] == attempt
                                         for root in runs.iterdir() for row in _serial(root))


@pytest.fixture
def kit(tmp_path):
    kit = build_kit(tmp_path)
    yield kit
    kill_call_processes(kit)


SUCCEEDED = [("started", 1), ("failed", 1), ("started", 2), ("committed", 2), ("terminal", "completed")]


def test_a_call_that_fails_once_completes_without_a_person(kit) -> None:
    kit.plan({"serial": "fail_first:1"})

    result = _run(kit, "--max-retries", "1", "--retry-delay", "0")

    assert (result.returncode, kit.launches("serial")) == (0, 2), result.stderr


def test_the_journal_shows_two_attempts_of_one_effect(kit) -> None:
    kit.plan({"serial": "fail_first:1"})

    result = _run(kit, "--max-retries", "1", "--retry-delay", "0")

    run_root = _run_root(kit)
    assert _serial(run_root) == SUCCEEDED, result.stderr
    attempts = {row["attempt"]: run_root / Path(row["result_path"]).parent
                for row in _memo(run_root) if row["record"] == "started" and "par-map" not in row["identity"]}
    assert b"stand-in failure" in (attempts[1] / "stderr.txt").read_bytes()
    assert not (attempts[1] / "result.json").exists()
    assert (attempts[2] / "result.json").is_file()
    assert b"stand-in failure" not in (attempts[2] / "stderr.txt").read_bytes()


def test_resume_of_a_run_killed_between_the_attempts_starts_the_next_attempt(kit) -> None:
    kit.plan({"serial": "fail_first:1"})
    process = start_cli(kit, *RUN, "--no-chat", "--max-retries", "1", "--retry-delay", "600000")
    _wait_for(_serial_failed(kit), process)
    process.send_signal(signal.SIGKILL)
    process.communicate(timeout=60)

    resumed = _resume(kit)

    assert resumed.returncode == 0, resumed.stderr
    assert (_serial(_run_root(kit)), kit.launches("serial")) == (SUCCEEDED, 2)


def test_retries_used_up_end_the_run_as_today(kit) -> None:
    kit.plan({"serial": "fail"})

    result = _run(kit, "--max-retries", "2", "--retry-delay", "0")

    run_root = _run_root(kit)
    assert result.returncode == 1, result.stderr
    assert _serial(run_root) == [("started", 1), ("failed", 1), ("started", 2), ("failed", 2), ("started", 3),
                                 ("failed", 3), ("terminal", "failed")]
    (terminal,) = [row for row in _memo(run_root) if row["record"] == "terminal"]
    assert terminal["code"] == "provider_exit_nonzero"
    assert len(resume_lines(result.stderr)) == 1


def test_max_retries_zero_makes_one_attempt(kit) -> None:
    kit.plan({"serial": "fail_first:1"})

    result = _run(kit, "--max-retries", "0", "--retry-delay", "0")

    assert (result.returncode, kit.launches("serial")) == (1, 1), result.stderr
    assert _serial(_run_root(kit)) == [("started", 1), ("failed", 1), ("terminal", "failed")]


# A prompt names its result path, which holds the run id; one fixed id lets two runs' input digests be compared.
FIXED_RUN_ID = ("import sys\nfrom orchestrator.state import StateManager\n"
                "StateManager._generate_run_id = staticmethod(lambda: '20261209T000000Z-fixed0')\n"
                "from orchestrator.cli.main import main\nsys.exit(main(sys.argv[1:]))")


def test_the_digests_do_not_depend_on_the_flags(tmp_path) -> None:
    def first_starts(max_retries: str) -> tuple:
        kit = build_kit(tmp_path / f"retries{max_retries}")
        env = {**os.environ, "PATH": closed_path(kit.bin), "PYTHONPATH": str(REPO), "STAND_IN_KIT": str(kit.control)}
        argv = [sys.executable, "-B", "-c", FIXED_RUN_ID, *RUN, "--no-chat", "--max-retries", max_retries,
                "--retry-delay", "0"]
        ran = subprocess.run(argv, cwd=kit.ws, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                             timeout=120)
        assert ran.returncode == 0, ran.stderr
        run_root = _run_root(kit)
        header = json.loads((run_root / "run.json").read_text(encoding="utf-8"))
        return header["program_digest"], {row["identity"]: row["input_digest"] for row in _memo(run_root)
                                          if row["record"] == "started" and row["attempt"] == 1}

    none, three = first_starts("0"), first_starts("3")

    assert none == three and len(none[1]) == 4


def test_a_run_failed_without_retries_is_resumed_with_them(kit) -> None:
    kit.plan({"serial": "fail_first:2"})
    failed = _run(kit, "--max-retries", "0")
    assert (failed.returncode, kit.launches("serial")) == (1, 1), failed.stderr

    resumed = _resume(kit, "--max-retries", "1", "--retry-delay", "0")

    assert (resumed.returncode, kit.launches("serial")) == (0, 3), resumed.stderr
    assert _serial(_run_root(kit)) == [("started", 1), ("failed", 1), ("terminal", "failed"), ("started", 2),
                                       ("failed", 2), ("started", 3), ("committed", 3), ("terminal", "completed")]


@pytest.mark.parametrize(("base_ms", "k", "expected"), [
    (30000, 1, 30000), (30000, 2, 60000), (30000, 3, 120000), (30000, 6, 600000), (900000, 2, 900000), (0, 1, 0)])
def test_the_delay_doubles_up_to_ten_minutes(base_ms: int, k: int, expected: int) -> None:
    from orchestrator.workflow.evaluated import retry

    assert retry.delay_ms(base_ms, k) == expected
