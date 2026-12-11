from __future__ import annotations

import hashlib
import json
import subprocess
import tomllib
from pathlib import Path

import pytest

from experiments.seed_select import host_preflight


def _pinned_standin(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    binary = tmp_path / "codex-standin"
    binary.write_bytes(b"offline native-cli stand-in")
    monkeypatch.setattr(
        host_preflight.host_transport,
        "REVIEWED_BINARY_SHA256",
        hashlib.sha256(binary.read_bytes()).hexdigest(),
    )
    return binary


def _completed(argv, returncode=0, stdout="", stderr=""):
    return subprocess.CompletedProcess(argv, returncode, stdout, stderr)


def test_profile_safely_quotes_paths_and_matches_the_restrictive_grants(tmp_path):
    candidate = tmp_path / 'candidate "quoted"\nline'
    scratch = tmp_path / "scratch"
    result = tmp_path / "output" / "result.txt"
    codex_home = tmp_path / "codex-home"
    records = tmp_path / "records"
    home = tmp_path / "home"
    configs = host_preflight._profile_configs(candidate, scratch, result, codex_home, records, home)

    parsed = tomllib.loads("\n".join(configs))
    filesystem = parsed["permissions"]["seed"]["filesystem"]
    assert filesystem[":root"] == "deny"
    assert filesystem[":minimal"] == "read"
    assert filesystem[str(candidate)] == "write"
    assert filesystem[str(scratch)] == "write"
    assert filesystem[str(result)] == "write"
    assert filesystem[str(codex_home)] == "deny"
    assert filesystem[str(records)] == "deny"
    assert filesystem[str(home)] == "deny"
    assert parsed["permissions"]["seed"]["network"]["enabled"] is False
    assert parsed["shell_environment_policy"]["inherit"] == "none"
    assert '"quoted"\nline' not in configs[1]
    assert '\\"quoted\\"\\nline' in configs[1]
    profile = host_preflight._report_profile(
        configs,
        {
            "candidate": candidate,
            "scratch": scratch,
            "result-file": result,
            "codex-home": codex_home,
            "private-records": records,
            "home": home,
        },
    )
    rendered = " ".join(profile["config_arguments_template"])
    assert "<candidate>" in rendered
    assert "quoted" not in rendered


def test_preflight_uses_only_fixed_offline_calls_and_writes_a_portable_receipt(
    tmp_path, monkeypatch
):
    binary = _pinned_standin(tmp_path, monkeypatch)
    calls = []

    def fake_run(argv, **kwargs):
        calls.append((argv, kwargs))
        assert set(kwargs["env"]) == {"HOME", "CODEX_HOME", "TMPDIR", "PATH", "LANG"}
        assert kwargs["env"]["PATH"] == "/usr/bin:/bin"
        assert kwargs["stdin"] is subprocess.DEVNULL
        assert kwargs["timeout"] == host_preflight._TIMEOUT_SECONDS
        if argv[1:4] == ["app-server", "--strict-config", "--print-startup-config"]:
            return _completed(argv, stdout='{"appServerVersion":"0.171.0"}')
        assert argv[1:4] == ["sandbox", "-P", "seed"]
        assert argv[-4:] == ["--", "/bin/sh", "-c", host_preflight._COMMAND]
        candidate = Path(argv[argv.index("-C") + 1])
        (candidate / "edited.txt").write_text(
            (candidate / "input.txt").read_text(encoding="utf-8"), encoding="utf-8"
        )
        return _completed(argv, stdout="seed-select synthetic host preflight\n")

    monkeypatch.setattr(host_preflight.subprocess, "run", fake_run)
    out = tmp_path / "preflight.json"
    assert host_preflight.main(["--out", str(out), "--binary", str(binary)]) == 0

    receipt = json.loads(out.read_text(encoding="utf-8"))
    assert receipt["format"] == host_preflight.FORMAT
    assert receipt["status"] == "passed"
    assert receipt["binary"]["observed_sha256"] == hashlib.sha256(binary.read_bytes()).hexdigest()
    assert len(receipt["profile"]["sha256"]) == 64
    assert "<candidate>" in " ".join(receipt["profile"]["config_arguments_template"])
    assert "seed-select-host-preflight-" not in out.read_text(encoding="utf-8")
    assert receipt["checks"]["sandbox_edit"]["candidate_edit_matches_fixed_input"] is True
    assert receipt["checks"]["strict_startup_config"]["app_server_version"] == "0.171.0"
    assert receipt["checks"]["strict_startup_config"]["version_matches_reviewed_pin"] is True
    assert len(calls) == 2
    assert all(call[0][0] == str(binary.resolve()) for call in calls)
    assert not any("auth" in arg or "thread/start" in arg for argv, _ in calls for arg in argv)


def test_preflight_stops_after_strict_config_failure_and_records_the_reason(tmp_path, monkeypatch):
    binary = _pinned_standin(tmp_path, monkeypatch)
    calls = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        return _completed(
            argv,
            returncode=65,
            stdout='{"appServerVersion":"0.171.0"}',
            stderr="strict config rejected setting",
        )

    monkeypatch.setattr(host_preflight.subprocess, "run", fake_run)
    report = host_preflight.run_preflight(binary)

    assert report["status"] == "unsupported"
    assert report["failure"] == (
        "strict startup-config validation failed or did not report the pinned appServerVersion"
    )
    assert report["checks"]["strict_startup_config"]["exit_code"] == 65
    assert "strict config rejected setting" in report["checks"]["strict_startup_config"]["stderr"]
    assert len(calls) == 1


def test_success_exit_without_the_pinned_startup_version_is_refused(tmp_path, monkeypatch):
    binary = _pinned_standin(tmp_path, monkeypatch)
    calls = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        return _completed(argv, stdout='{"appServerVersion":"0.174.0"}')

    monkeypatch.setattr(host_preflight.subprocess, "run", fake_run)
    report = host_preflight.run_preflight(binary)

    assert report["status"] == "unsupported"
    assert report["checks"]["strict_startup_config"]["exit_code"] == 0
    assert report["checks"]["strict_startup_config"]["version_matches_reviewed_pin"] is False
    assert len(calls) == 1


def test_preflight_records_native_sandbox_setup_failure(tmp_path, monkeypatch):
    binary = _pinned_standin(tmp_path, monkeypatch)
    calls = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        if argv[1] == "app-server":
            return _completed(argv, stdout='{"appServerVersion":"0.171.0"}')
        return _completed(argv, returncode=101, stderr="bwrap: loopback setup denied")

    monkeypatch.setattr(host_preflight.subprocess, "run", fake_run)
    report = host_preflight.run_preflight(binary)

    assert report["status"] == "unsupported"
    assert report["failure"] == "normal native sandbox did not complete the fixed candidate edit"
    assert report["checks"]["sandbox_edit"]["exit_code"] == 101
    assert "loopback setup denied" in report["checks"]["sandbox_edit"]["stderr"]
    assert report["checks"]["sandbox_edit"]["candidate_edit_matches_fixed_input"] is False
    assert len(calls) == 2


def test_preflight_binds_the_digest_before_invoking_the_binary(tmp_path, monkeypatch):
    binary = tmp_path / "wrong-codex"
    binary.write_bytes(b"not the reviewed native binary")
    monkeypatch.setattr(host_preflight.subprocess, "run", pytest.fail)

    report = host_preflight.run_preflight(binary)

    assert report["status"] == "unsupported"
    assert report["binary"]["observed_sha256"] == hashlib.sha256(binary.read_bytes()).hexdigest()
    assert report["failure"] == "binary digest does not match the reviewed Codex 0.171.0 pin"


def test_launch_errors_remove_private_temporary_paths(tmp_path, monkeypatch):
    root = tmp_path / "private-temp-root"

    def fail_run(*args, **kwargs):
        raise OSError(f"cannot launch from {root}")

    monkeypatch.setattr(host_preflight.subprocess, "run", fail_run)
    result = host_preflight._run_check(
        ["/opt/codex"], cwd=root, env={}, root=root
    )

    assert result["launch_error"] == "OSError: cannot launch from <private-temp>"
    assert str(root) not in json.dumps(result)


def test_cli_refuses_to_overwrite_an_existing_receipt(tmp_path, monkeypatch):
    out = tmp_path / "already-there.json"
    out.write_text("keep", encoding="utf-8")
    monkeypatch.setattr(host_preflight, "run_preflight", lambda _: {"status": "unsupported"})

    with pytest.raises(SystemExit, match="2"):
        host_preflight.main(["--out", str(out), "--binary", str(tmp_path / "unused")])
    assert out.read_text(encoding="utf-8") == "keep"
