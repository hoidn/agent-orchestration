"""The stand-in kit itself, through the public command line."""
from __future__ import annotations

import json
from pathlib import Path

from tests.stand_in_kit import RUN, build_kit, call_processes, resume_args, start_cli


def test_a_run_of_the_kit_returns_the_serial_report(tmp_path: Path) -> None:
    kit = build_kit(tmp_path)

    stdout, stderr = start_cli(kit, *RUN).communicate(timeout=120)

    assert json.loads(stdout.splitlines()[-1]) == "reviews/serial.md", stderr


def test_a_failed_item_fails_the_run_and_resume_completes_it(tmp_path: Path) -> None:
    kit = build_kit(tmp_path)
    kit.plan({"item1": "fail"})
    failed = start_cli(kit, *RUN)
    _, stderr = failed.communicate(timeout=120)
    assert failed.returncode == 1, stderr
    kit.plan({})

    resumed = start_cli(kit, *resume_args(stderr))
    stdout, stderr = resumed.communicate(timeout=120)

    assert (resumed.returncode, stdout.splitlines()[-1]) == (0, '"reviews/serial.md"'), stderr


def test_a_blocked_call_is_found_by_its_result_locator(tmp_path: Path) -> None:
    kit = build_kit(tmp_path)
    kit.plan({"item0": "block"})
    process = start_cli(kit, *RUN)
    kit.wait_started("item0", process=process)
    try:
        assert int((kit.control / "started-item0").read_text()) in call_processes(kit)
    finally:
        kit.release("item0")
        process.communicate(timeout=120)
